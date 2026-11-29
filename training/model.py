"""Typability 生成模型：音节 + 上文条件的 encoder-decoder。

设计约束（承接 docs 技术方案）：
  - 小规模：默认 4+4 层、d=256，约 12M 参数，CPU 推理可接受
  - 编码器吃「上文汉字 + [SEP] + 音节」，汉字与音节用独立 embedding
  - 解码器 cross-attend 编码器，自回归逐字生成
  - 位置编码用 RoPE（免训练长度外推）
  - 全部是纯张量运算，可干净导出 ONNX（为将来 NAR / 手机端留余地）
"""

import json
import math
from dataclasses import dataclass

import torch
import torch.nn as nn
import torch.nn.functional as F


@dataclass
class Config:
    char_size: int
    syl_size: int
    d: int = 256
    heads: int = 8
    enc_layers: int = 4
    dec_layers: int = 4
    ffn_mult: int = 4
    dropout: float = 0.1
    max_len: int = 256

    @staticmethod
    def from_vocab(path):
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        return Config(char_size=v["meta"]["char_size"], syl_size=v["meta"]["syl_size"])


def rope(x, offset=0):
    """标准 RoPE，作用在 [B, H, T, D] 上。offset 供自回归增量解码用。"""
    b, h, t, d = x.shape
    half = d // 2
    pos = torch.arange(offset, offset + t, device=x.device, dtype=torch.float32)
    inv = torch.exp(
        -math.log(10000.0) * torch.arange(0, half, device=x.device, dtype=torch.float32) / half
    )
    ang = pos[:, None] * inv[None, :]  # [T, half]
    cos = ang.cos()[None, None]
    sin = ang.sin()[None, None]
    x1, x2 = x[..., :half], x[..., half:]
    return torch.cat([x1 * cos - x2 * sin, x1 * sin + x2 * cos], dim=-1)


class Attn(nn.Module):
    def __init__(self, cfg, causal=False):
        super().__init__()
        self.h = cfg.heads
        self.dk = cfg.d // cfg.heads
        self.causal = causal
        self.qkv = nn.Linear(cfg.d, cfg.d * 3)
        self.proj = nn.Linear(cfg.d, cfg.d)
        self.drop = nn.Dropout(cfg.dropout)
        self.scale = self.dk ** -0.5

    def forward(self, x, mem=None, mem_mask=None, mask=None, bias=None):
        b, t, d = x.shape
        if mem is None:
            # 自注意力：q/k/v 同源
            q, k, v = self.qkv(x).chunk(3, -1)
        else:
            # 交叉注意力：q 来自解码器，k/v 来自编码器记忆
            q = self.qkv(x).chunk(3, -1)[0]
            _, k, v = self.qkv(mem).chunk(3, -1)

        q = q.view(b, t, self.h, self.dk).transpose(1, 2)
        k = k.view(-1, k.shape[1], self.h, self.dk).transpose(1, 2)
        v = v.view(-1, v.shape[1], self.h, self.dk).transpose(1, 2)

        q, k = rope(q), rope(k)
        att = torch.matmul(q, k.transpose(-1, -2)) * self.scale

        if bias is not None:
            # M7.5：加性 float 偏置（0 / -1e4）。bool masked_fill 的
            # Where/Expand 会破坏 ORT 的注意力融合（实测 enc 慢 2.5x），
            # 加性偏置是可融合的标准模式。
            att = att + bias
        elif mask is not None:
            # 兼容 [B,L] 与已扩展好的 [B,1,1,L] 两种形态
            if mask.dim() == 2:
                att = att.masked_fill(mask[:, None, None, :], float("-inf"))
            else:
                att = att.masked_fill(mask, float("-inf"))
        elif self.causal and mem is None:
            tt = t
            cm = torch.triu(torch.ones(tt, tt, device=x.device, dtype=torch.bool), 1)
            att = att.masked_fill(cm, float("-inf"))
        if mem_mask is not None:
            pad = (mem_mask == 0)[:, None, None, :]
            att = att.masked_fill(pad, float("-inf"))

        out = torch.matmul(self.drop(att.softmax(-1)), v)
        out = out.transpose(1, 2).contiguous().view(b, t, d)
        return self.proj(out)


class Block(nn.Module):
    def __init__(self, cfg, causal=False, cross=False):
        super().__init__()
        self.self_attn = Attn(cfg, causal=causal)
        self.cross_attn = Attn(cfg) if cross else None
        self.n1 = nn.LayerNorm(cfg.d)
        self.n2 = nn.LayerNorm(cfg.d)
        self.n3 = nn.LayerNorm(cfg.d) if cross else None
        self.ffn = nn.Sequential(
            nn.Linear(cfg.d, cfg.d * cfg.ffn_mult),
            nn.GELU(),
            nn.Linear(cfg.d * cfg.ffn_mult, cfg.d),
        )
        self.drop = nn.Dropout(cfg.dropout)

    def forward(self, x, mask=None, mem=None, mem_mask=None, bias=None):
        x = x + self.drop(self.self_attn(self.n1(x), mask=mask, bias=bias))
        if self.cross_attn is not None:
            x = x + self.drop(self.cross_attn(self.n2(x), mem=mem, mem_mask=mem_mask))
        x = x + self.drop(self.ffn(self.n3(x) if self.n3 else x))
        return x


class Model(nn.Module):
    def __init__(self, cfg: Config):
        super().__init__()
        self.cfg = cfg
        self.char_emb = nn.Embedding(cfg.char_size, cfg.d, padding_idx=0)
        self.syl_emb = nn.Embedding(cfg.syl_size, cfg.d, padding_idx=0)
        self.enc_blocks = nn.ModuleList([Block(cfg) for _ in range(cfg.enc_layers)])
        self.dec_blocks = nn.ModuleList(
            [Block(cfg, causal=True, cross=True) for _ in range(cfg.dec_layers)]
        )
        self.enc_norm = nn.LayerNorm(cfg.d)
        self.dec_norm = nn.LayerNorm(cfg.d)
        self.out = nn.Linear(cfg.d, cfg.char_size, bias=False)
        self.out.weight = self.char_emb.weight  # 权重绑定，省参数
        self.drop = nn.Dropout(cfg.dropout)

    def encode(self, char_ids, syl_tok, mask_full=None):
        """紧排联合序列 → 记忆。

        char_ids [B,L]：ctx 汉字 id（音节位置与 pad 区为 0）
        syl_tok  [B,L]：音节 id（ctx 位置与 pad 区为 0）
        任一位置两表中至多一个非零（两个表的 padding_idx 都是 0 = 零向量），
        所以 embedding 直接相加即是按类型取表。syl 紧跟真实 ctx 之后，
        pad 只出现在整段末尾——训练与推理的 RoPE 相对距离完全一致。

        mask_full [B,L,L]（True=屏蔽）：M7.5 的 prefix-LM 掩码。给了就用它
        （左文不看拼音 → 上文 K/V 可跨键击缓存）；None 时退化为纯 pad 掩码。
        """
        e = self.char_emb(char_ids) + self.syl_emb(syl_tok)
        m = ((char_ids != 0) | (syl_tok != 0)).long()
        pad = (m == 0)[:, None, None, :]
        bias = None
        if mask_full is not None:
            # [B,L,L] bool → [B,1,L,L] float 加性偏置（head 维广播）
            bias = mask_full[:, None, :, :].to(self.char_emb.weight.dtype) * -1e4
        x = self.drop(e)
        for blk in self.enc_blocks:
            x = blk(x, mask=pad, bias=bias)
        return self.enc_norm(x), m

    def decode(self, dec_ids, mem, mem_mask):
        """[B,U] 目标前缀 → logits [B,U,V]

        自注意力的因果掩码由 Block(causal=True) 内部生成；解码输入右侧 padding
        的位置输出不参与 loss（ignore_index），无需额外 pad 掩码。
        """
        x = self.drop(self.char_emb(dec_ids))
        for blk in self.dec_blocks:
            x = blk(x, mem=mem, mem_mask=mem_mask)
        return self.out(self.dec_norm(x))

    def forward(self, char_ids, syl_tok, dec_ids, mask_full=None):
        mem, mem_mask = self.encode(char_ids, syl_tok, mask_full)
        return self.decode(dec_ids, mem, mem_mask)

    # ------------------------------------------------------------------
    # 增量解码（KV 缓存）：与 decode() 数值等价，但每步只算 1 个 token。
    # 缓存布局：sk/sv [L,B,H,T,dk]（自注意力，随步增长），
    #           ck/cv [L,B,H,M,dk]（cross-attention 对 mem，只算一次）。
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # M7.5 阶段二：把联合编码拆成「上文一次性编码（可跨键击缓存）」+
    # 「拼音增量编码」。数学上与 prefix-LM 联合编码等价，但上文只算一次，
    # 且两张图都没有动态形状掩码输入 → ORT 融合不被打散。
    # ------------------------------------------------------------------

    def enc_ctx(self, ctx_ids, ctx_mask):
        """纯上文编码 → (最终层输出, 逐层 K/V)。形状只依赖 C，与拼音无关。

        返回 mem [B,C,d]、ek/ev [L,B,H,C,dk]（k 已按上文位置施加 RoPE）。
        """
        b, c, d = ctx_ids.shape[0], ctx_ids.shape[1], self.cfg.d
        h, dk = self.cfg.heads, d // self.cfg.heads
        x = self.drop(self.char_emb(ctx_ids))
        pad = (ctx_mask == 0)[:, None, None, :]
        ks, vs = [], []
        for blk in self.enc_blocks:
            q, k, v = blk.self_attn.qkv(blk.n1(x)).chunk(3, -1)
            q = q.view(b, c, h, dk).transpose(1, 2)
            k = k.view(b, c, h, dk).transpose(1, 2)
            v = v.view(b, c, h, dk).transpose(1, 2)
            q, k = rope(q), rope(k)
            ks.append(k)
            vs.append(v)
            att = torch.matmul(q, k.transpose(-1, -2)) * blk.self_attn.scale
            att = att.masked_fill(pad, float("-inf"))
            out = torch.matmul(blk.self_attn.drop(att.softmax(-1)), v)
            out = out.transpose(1, 2).contiguous().view(b, c, d)
            x = x + blk.drop(blk.self_attn.proj(out))
            x = x + blk.drop(blk.ffn(x))
        return self.enc_norm(x), torch.stack(ks, 0), torch.stack(vs, 0)

    def enc_tail(self, ctx_mem, ctx_k, ctx_v, ctx_mask, py_ids, py_mask):
        """拼音增量编码：拼音位置对上文（缓存 K/V）+ 拼音自己（双向）做注意力。

        与联合编码等价：联合布局里拼音看的正是「上文全部 + 拼音全部」，
        上文看的只有上文（prefix-LM 掩码保证）。故上文缓存合法。
        拼音位置 c..c+p-1 的 RoPE 与联合布局一致（offset=c）。

        返回 mem [B,C+P,d]（交叉注意力的 memory）。
        """
        b, c, d = ctx_mem.shape
        p = py_ids.shape[1]
        h, dk = self.cfg.heads, d // self.cfg.heads
        # 与联合布局严格一致：拼音位置 = char_emb(0) + syl_emb(字母)。
        # 注意 char_emb(0) 并非零向量（与输出层权重绑定，训练中被推离零），
        # 漏掉它会使拼音段整体漂移（实测层间差 0.4~2.0）。
        x_py = self.drop(
            self.char_emb(torch.zeros_like(py_ids)) + self.syl_emb(py_ids))
        pad_ctx = (ctx_mask == 0)[:, None, None, :]
        pad_py = (py_mask == 0)[:, None, None, :]
        for li, blk in enumerate(self.enc_blocks):
            q, k, v = blk.self_attn.qkv(blk.n1(x_py)).chunk(3, -1)
            q = q.view(b, p, h, dk).transpose(1, 2)
            k = k.view(b, p, h, dk).transpose(1, 2)
            v = v.view(b, p, h, dk).transpose(1, 2)
            q, k = rope(q, offset=c), rope(k, offset=c)
            kk = torch.cat([ctx_k[li], k], dim=2)
            vv = torch.cat([ctx_v[li], v], dim=2)
            att = torch.matmul(q, kk.transpose(-1, -2)) * blk.self_attn.scale
            att = att.masked_fill(torch.cat([pad_ctx, pad_py], dim=-1), float("-inf"))
            out = torch.matmul(blk.self_attn.drop(att.softmax(-1)), vv)
            out = out.transpose(1, 2).contiguous().view(b, p, d)
            x_py = x_py + blk.drop(blk.self_attn.proj(out))
            x_py = x_py + blk.drop(blk.ffn(x_py))
        return torch.cat([ctx_mem, self.enc_norm(x_py)], dim=1)

    def cross_kv(self, mem):
        """每个解码层对 mem 的 cross k/v（k 已按 mem 位置施加 RoPE）。"""
        b, m, d = mem.shape
        h, dk = self.cfg.heads, self.cfg.d // self.cfg.heads
        ks, vs = [], []
        for blk in self.dec_blocks:
            _, k, v = blk.cross_attn.qkv(mem).chunk(3, -1)
            ks.append(rope(k.view(b, m, h, dk).transpose(1, 2), 0))
            vs.append(v.view(b, m, h, dk).transpose(1, 2))
        return torch.stack(ks, 0), torch.stack(vs, 0)

    def init_step(self, tok, ck, cv, mem_mask):
        """增量第一步：tok=[BOS]（位置 0）。单 token 自注意 softmax 后恒取 v。
        返回 logits [B,1,V] 与初始缓存 sk,sv [L,B,H,1,dk]。"""
        x = self.drop(self.char_emb(tok))
        b, t, d = x.shape
        h, dk = self.cfg.heads, self.cfg.d // self.cfg.heads
        pos = torch.zeros((), dtype=torch.long, device=x.device)
        sks, svs = [], []
        for li, blk in enumerate(self.dec_blocks):
            q, k, v = blk.self_attn.qkv(blk.n1(x)).chunk(3, -1)
            k = rope_one(k.view(b, t, h, dk).transpose(1, 2), pos)
            v = v.view(b, t, h, dk).transpose(1, 2)
            out = v.transpose(1, 2).contiguous().view(b, t, d)  # 单 key 注意力 = v
            x = x + blk.drop(blk.self_attn.proj(out))
            qc = blk.cross_attn.qkv(blk.n2(x)).chunk(3, -1)[0]
            qc = rope_one(qc.view(b, t, h, dk).transpose(1, 2), pos)
            attc = torch.matmul(qc, ck[li].transpose(-1, -2)) * (dk ** -0.5)
            attc = attc.masked_fill((mem_mask == 0)[:, None, None, :], float("-inf"))
            oc = torch.matmul(attc.softmax(-1), cv[li])
            oc = oc.transpose(1, 2).contiguous().view(b, t, d)
            x = x + blk.drop(blk.cross_attn.proj(oc))
            x = x + blk.drop(blk.ffn(blk.n3(x)))
            sks.append(k)
            svs.append(v)
        return self.out(self.dec_norm(x)), torch.stack(sks, 0), torch.stack(svs, 0)

    def next_step(self, tok, sk, sv, ck, cv, mem_mask, pos):
        """增量后续步：tok 是上一步选出的 token，pos 是它的绝对位置。
        返回 logits 与更新后的 sk,sv（增长 1）。"""
        x = self.drop(self.char_emb(tok))
        b, t, d = x.shape
        h, dk = self.cfg.heads, self.cfg.d // self.cfg.heads
        sks, svs = [], []
        for li, blk in enumerate(self.dec_blocks):
            q, k, v = blk.self_attn.qkv(blk.n1(x)).chunk(3, -1)
            q = rope_one(q.view(b, t, h, dk).transpose(1, 2), pos)
            k = rope_one(k.view(b, t, h, dk).transpose(1, 2), pos)
            v = v.view(b, t, h, dk).transpose(1, 2)
            skn = torch.cat([sk[li], k], dim=2)
            svn = torch.cat([sv[li], v], dim=2)
            att = torch.matmul(q, skn.transpose(-1, -2)) * (dk ** -0.5)
            out = torch.matmul(att.softmax(-1), svn)
            out = out.transpose(1, 2).contiguous().view(b, t, d)
            x = x + blk.drop(blk.self_attn.proj(out))
            qc = blk.cross_attn.qkv(blk.n2(x)).chunk(3, -1)[0]
            qc = rope_one(qc.view(b, t, h, dk).transpose(1, 2), pos)
            attc = torch.matmul(qc, ck[li].transpose(-1, -2)) * (dk ** -0.5)
            attc = attc.masked_fill((mem_mask == 0)[:, None, None, :], float("-inf"))
            oc = torch.matmul(attc.softmax(-1), cv[li])
            oc = oc.transpose(1, 2).contiguous().view(b, t, d)
            x = x + blk.drop(blk.cross_attn.proj(oc))
            x = x + blk.drop(blk.ffn(blk.n3(x)))
            sks.append(skn)
            svs.append(svn)
        return self.out(self.dec_norm(x)), torch.stack(sks, 0), torch.stack(svs, 0)


def rope_one(x, pos):
    """单 token 的 RoPE：x [B,H,1,dk]，pos 为标量张量（绝对位置）。"""
    half = x.shape[-1] // 2
    inv = torch.exp(
        -math.log(10000.0) * torch.arange(0, half, dtype=torch.float32, device=x.device) / half
    )
    ang = pos.to(x.dtype) * inv  # [half]
    cos, sin = ang.cos(), ang.sin()
    x1, x2 = x[..., :half], x[..., half:]
    return torch.cat([x1 * cos - x2 * sin, x1 * sin + x2 * cos], -1)


def n_params(model):
    return sum(p.numel() for p in model.parameters())
