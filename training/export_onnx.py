"""把 model.pt 导出为 ONNX（编码器 / 解码器两张图，CPU 推理用）。

用法：
    python export_onnx.py
产出（字面量文件名，cwd=training/）：
    onnx_enc.onnx  : (ctx_ids, ctx_mask, syl_ids, syl_mask) -> memory
    onnx_dec.onnx  : (memory, dec_ids) -> logits

烟测阶段解码走整段重算（O(U²) 次前向，U≤48 可接受）；
K/V 缓存拆图等以后按延迟基准再上。
"""

import sys
from pathlib import Path

import torch

from model import Config, Model

ENC = "onnx_enc.onnx"
INIT = "onnx_dec_init.onnx"
STEP = "onnx_dec_step.onnx"


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--ckpt", default="model.pt")
    ap.add_argument("--prefix", default="", help="产物名后缀（pilot 隔离用）")
    args = ap.parse_args()

    if Path.cwd().resolve() != Path(__file__).resolve().parent:
        sys.exit("必须在 training/ 目录下运行")
    ENC = f"onnx_enc{args.prefix}.onnx"
    INIT = f"onnx_dec_init{args.prefix}.onnx"
    STEP = f"onnx_dec_step{args.prefix}.onnx"

    ck = torch.load(args.ckpt, map_location="cpu", weights_only=True)
    cfg = Config(**ck["cfg"])
    model = Model(cfg)
    model.load_state_dict(ck["state"])
    model.eval()

    # ---- M7.5 阶段二：上文/拼音两张图（跨键击缓存用）----
    # enc_ctx: (ctx_ids[B,C], ctx_mask[B,C]) -> (mem_ctx, ek, ev)  上文只算一次
    # enc_tail: (ctx_mem, ctx_k, ctx_v, ctx_mask, py_ids, py_mask) -> mem
    # 等价性已验证（与联合编码差 <=1.4e-06，见 PLAN-2.0 M7.5 记录）。
    ENC_CTX = f"onnx_enc_ctx{args.prefix}.onnx"
    ENC_TAIL = f"onnx_enc_tail{args.prefix}.onnx"
    L, H, DK = cfg.enc_layers, cfg.heads, cfg.d // cfg.heads
    D = cfg.d
    C, P = 16, 8

    class EncCtx(torch.nn.Module):
        def forward(self, ctx_ids, ctx_mask):
            return model.enc_ctx(ctx_ids, ctx_mask)

    class EncTail(torch.nn.Module):
        def forward(self, ctx_mem, ctx_k, ctx_v, ctx_mask, py_ids, py_mask):
            return model.enc_tail(ctx_mem, ctx_k, ctx_v, ctx_mask,
                                  py_ids, py_mask)

    ctx_ids = torch.zeros(1, C, dtype=torch.long); ctx_ids[:, :C] = 7
    ctx_mask = torch.ones(1, C, dtype=torch.long)
    py_ids = torch.zeros(1, P, dtype=torch.long); py_ids[:, :P] = 5
    py_mask = torch.ones(1, P, dtype=torch.long)
    with torch.no_grad():
        mem0, ek0, ev0 = model.enc_ctx(ctx_ids, ctx_mask)
    torch.onnx.export(
        EncCtx(), (ctx_ids, ctx_mask), ENC_CTX,
        input_names=["ctx_ids", "ctx_mask"],
        output_names=["ctx_mem", "ctx_k", "ctx_v"],
        dynamic_axes={
            "ctx_ids": {0: "B", 1: "C"}, "ctx_mask": {0: "B", 1: "C"},
            "ctx_mem": {0: "B", 1: "C"},
            "ctx_k": {0: "L", 1: "B", 3: "C"},
            "ctx_v": {0: "L", 1: "B", 3: "C"},
        },
        opset_version=18,
    )
    torch.onnx.export(
        EncTail(), (mem0, ek0, ev0, ctx_mask, py_ids, py_mask), ENC_TAIL,
        input_names=["ctx_mem", "ctx_k", "ctx_v", "ctx_mask",
                     "py_ids", "py_mask"],
        output_names=["memory"],
        dynamic_axes={
            "ctx_mem": {0: "B", 1: "C"},
            "ctx_k": {0: "L", 1: "B", 3: "C"},
            "ctx_v": {0: "L", 1: "B", 3: "C"},
            "ctx_mask": {0: "B", 1: "C"},
            "py_ids": {0: "B", 1: "P"}, "py_mask": {0: "B", 1: "P"},
            "memory": {0: "B", 1: "M"},
        },
        opset_version=18,
    )
    print(f"exported {ENC_CTX}, {ENC_TAIL}", file=sys.stderr)

    B, T, S, U = 1, 16, 8, 8
    # 紧排联合序列：ctx 汉字 + 音节，pad 只在末尾（与训练/推理一致）
    char_ids = torch.zeros(B, T + S, dtype=torch.long)
    char_ids[:, :T] = 7  # 非 0 的假 ctx
    syl_tok = torch.zeros(B, T + S, dtype=torch.long)
    syl_tok[:, T:] = 5  # 非 0 的假音节
    dec_ids = torch.zeros(B, U, dtype=torch.long)

    enc_mask = torch.zeros(B, T + S, T + S, dtype=torch.bool)

    class Enc(torch.nn.Module):
        def forward(self, char_ids, syl_tok, enc_mask):
            mem, mem_mask = model.encode(char_ids, syl_tok, enc_mask)
            return mem, mem_mask

    class DecInit(torch.nn.Module):
        def forward(self, tok, memory, mem_mask):
            ck, cv = model.cross_kv(memory)
            logits, sk, sv = model.init_step(tok, ck, cv, mem_mask)
            return logits, sk, sv, ck, cv

    class DecStep(torch.nn.Module):
        def forward(self, tok, pos, sk, sv, ck, cv, mem_mask):
            # pos 以 [1] 传入（0 维标量会让 dynamo 的 dynamic-axes 处理崩掉）
            return model.next_step(tok, sk, sv, ck, cv, mem_mask, pos[0])

    torch.onnx.export(
        Enc(), (char_ids, syl_tok, enc_mask), ENC,
        input_names=["char_ids", "syl_tok", "enc_mask"],
        output_names=["memory", "mem_mask"],
        dynamic_axes={
            "char_ids": {0: "B", 1: "L"}, "syl_tok": {0: "B", 1: "L"},
            "enc_mask": {0: "B", 1: "L", 2: "L"},
            "memory": {0: "B", 1: "L"},
        },
        opset_version=18,
    )

    L, H, DK = cfg.dec_layers, cfg.heads, cfg.d // cfg.heads
    M = T + S
    from torch.export import Dim
    Bd = Dim("B", min=1)
    Td = Dim("T", min=1)
    Md = Dim("M", min=1)
    torch.onnx.export(
        DecInit(),
        (torch.zeros(B, 1, dtype=torch.long),
         torch.zeros(B, M, cfg.d), torch.zeros(B, M, dtype=torch.long)),
        INIT,
        input_names=["tok", "memory", "mem_mask"],
        output_names=["logits", "sk", "sv", "ck", "cv"],
        dynamic_axes={
            "tok": {0: "B"}, "memory": {0: "B", 1: "M"},
            "mem_mask": {0: "B", 1: "M"}, "logits": {0: "B"},
            "sk": {1: "B"}, "sv": {1: "B"}, "ck": {1: "B"}, "cv": {1: "B"},
        },
        opset_version=18,
    )
    torch.onnx.export(
        DecStep(),
        (torch.zeros(B, 1, dtype=torch.long),
         torch.ones(1, dtype=torch.long),
         torch.zeros(L, B, H, 1, DK), torch.zeros(L, B, H, 1, DK),
         torch.zeros(L, B, H, M, DK), torch.zeros(L, B, H, M, DK),
         torch.zeros(B, M, dtype=torch.long)),
        STEP,
        input_names=["tok", "pos", "sk", "sv", "ck", "cv", "mem_mask"],
        output_names=["logits", "sk_out", "sv_out"],
        # dynamic_axes 处理不了 5 维张量上的单例动态维（缓存长度 T），
        # 必须用 torch.export 的 dynamic_shapes；且键只能是输入名
        dynamic_shapes={
            "tok": {0: Bd}, "pos": None,
            "sk": {1: Bd, 3: Td}, "sv": {1: Bd, 3: Td},
            "ck": {1: Bd, 3: Md}, "cv": {1: Bd, 3: Md},
            "mem_mask": {0: Bd, 1: Md},
        },
        opset_version=18,
    )
    # dynamo 导出器把权重放外部 .data；内联回单文件，部署时模型=一个文件
    import onnx
    for path in (ENC, INIT, STEP):
        g = onnx.load(path, load_external_data=True)
        onnx.save(g, path)  # 内联后的单文件
    print(f"导出完成: {ENC}, {INIT}, {STEP}", file=sys.stderr)
    print(f"词表 char={cfg.char_size} syl={cfg.syl_size} d={cfg.d}", file=sys.stderr)


if __name__ == "__main__":
    main()
