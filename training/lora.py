"""手写 LoRA 旁路（ROADMAP 2.3，无 peft 依赖）。

画像对象化：底座彻底冻结（抗遗忘、门禁更稳），个性化 = 一个几 MB 的
adapter 文件（model_{tag}_lora.pt），可导出/合并/回滚/同步——3.x 多端同步的钥匙。

只挂注意力 qkv/proj 和 FFN 两层（吴恩达式惯例：低秩足够）。B 矩阵零初始化
→ 挂上适配器后初始行为与底座完全一致。发布前 merge 回底座（ONNX 路径零改动）。
"""

import torch
import torch.nn as nn


class LoRALinear(nn.Module):
    """W'x = Wx + (x @ A^T) @ B^T * (alpha/r)。"""

    def __init__(self, base: torch.nn.Linear, r=8, alpha=16.0, dropout=0.0):
        super().__init__()
        self.base = base
        for p in self.base.parameters():
            p.requires_grad_(False)
        self.lora_a = torch.nn.Parameter(torch.zeros(r, base.in_features))
        self.lora_b = torch.nn.Parameter(torch.zeros(base.out_features, r))
        self.scale = alpha / r
        torch.nn.init.kaiming_uniform_(self.lora_a, a=5 ** 0.5)
        self.drop = torch.nn.Dropout(dropout) if dropout else torch.nn.Identity()

    def forward(self, x):
        return self.base(x) + self.drop(x) @ self.lora_a.T \
            @ self.lora_b.T * self.scale


# LoRA 目标：注意力 qkv/proj + FFN 两层（嵌入/LayerNorm/out 不动——
# out 与 char_emb 权重绑定，动它会连带改词表向量，破坏底座冻结的初衷）
_LORA_SUFFIX = ("qkv", "proj", "ffn.0", "ffn.2")


def apply_lora(model, r=8, alpha=16.0):
    """把目标 nn.Linear 换成 LoRALinear；冻结其余全部参数。返回注入数量。"""
    for p in model.parameters():
        p.requires_grad_(False)
    n = 0
    for name, mod in list(model.named_modules()):
        if not isinstance(mod, torch.nn.Linear):
            continue
        if not (name.endswith("qkv") or name.endswith("proj")
                or name.endswith("ffn.0") or name.endswith("ffn.2")):
            continue
        parent = model.get_submodule(name.rsplit(".", 1)[0]) if "." in name \
            else model
        setattr(parent, name.rsplit(".", 1)[-1], LoRALinear(mod, r=r, alpha=alpha))
        n += 1
    return n


def lora_state(model):
    """只取适配器参数（画像对象 = 这几 MB）。"""
    return {k: v for k, v in model.state_dict().items() if ".lora_" in k}


def load_lora(model, state):
    """strict=False：只灌 lora_a/lora_b，底座权重不动。"""
    missing, unexpected = model.load_state_dict(state, strict=False)
    assert not missing, f"lora state 不匹配: {missing[:4]}"


def merge_lora(model):
    """B@A 并进底座权重并摘掉旁路（发布/导出 ONNX 前调用，形状不变）。"""
    n = 0
    for name, mod in list(model.named_modules()):
        if not isinstance(mod, LoRALinear):
            continue
        with torch.no_grad():
            mod.base.weight.add_(mod.lora_b @ mod.lora_a * mod.scale)
        parent = model.get_submodule(name.rsplit(".", 1)[0]) if "." in name \
            else model
        setattr(parent, name.rsplit(".", 1)[-1], mod.base)
        n += 1
    return n
