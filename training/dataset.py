"""词表加载与张量化（训练、推理共用）。"""

import json

import numpy as np
from pathlib import Path

CTX_MAX = 128  # 上文最多 token（右侧截断保留末尾）
SYL_MAX = 32   # 音节最多 token
OUT_MAX = 64   # 输出最多 token

# ---- 2.0 字母级（M5）----
PINYIN_MAX = 96     # 拼音字母段上限
CTX_AFTER_MAX = 48  # 右上下文（改稿场景）上限
TOTAL_MAX = 224     # 编码器联合序列总长上限（左文+字母+sep+右文）


class Vocab:
    def __init__(self, path="vocab.json"):
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        self.char2id = v["char2id"]
        self.syl2id = v["syl2id"]
        self.id2char = {i: c for c, i in self.char2id.items()}
        self.pad = self.char2id["<pad>"]
        self.bos = self.char2id["<bos>"]
        self.eos = self.char2id["<eos>"]
        self.unk = self.char2id["<unk>"]
        self.syl_sep = self.syl2id["<sep>"]
        self.syl_unk = self.syl2id["<unk>"]

    def enc_chars(self, chars):
        return [self.char2id.get(c, self.unk) for c in chars]

    def enc_syl(self, syls):
        return [self.syl2id.get(s, self.syl_unk) for s in syls]

    def dec_chars(self, ids):
        special = {"<pad>", "<bos>", "<eos>", "<unk>"}
        return "".join(self.id2char.get(i, "") for i in ids
                       if self.id2char.get(i) not in special)


def load_pairs(path="pairs.jsonl", limit=None):
    recs = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            recs.append(json.loads(line))
            if limit and len(recs) >= limit:
                break
    return recs


def _pad(seqs, pad_id, max_len=None):
    """右侧 padding；超出 max_len 的序列整体截断（保留前 max_len 个）。"""
    import torch
    m = max(len(s) for s in seqs)
    if max_len:
        m = min(m, max_len)
    ids = torch.full((len(seqs), m), pad_id, dtype=torch.long)
    for i, s in enumerate(seqs):
        s = s[:m]
        ids[i, : len(s)] = torch.tensor(s, dtype=torch.long)
    return ids


def make_batch(recs, vocab: Vocab, device="cpu"):
    """一个 batch 的张量。编码器输入是紧排联合序列：
    [ctx 汉字][音节][末尾 pad]，syl 紧跟真实 ctx——与推理布局完全一致。"""
    char_seq, syl_seq = [], []
    for r in recs:
        c = vocab.enc_chars(r["ctx"])[-CTX_MAX:]
        s = vocab.enc_syl(r["syl"])[:SYL_MAX]
        char_seq.append(c + [0] * len(s))
        syl_seq.append([0] * len(c) + s)

    char_ids = _pad(char_seq, vocab.pad)
    syl_tok = _pad(syl_seq, 0)

    out = [vocab.enc_chars(r["out"])[:OUT_MAX] for r in recs]

    # dec_in 与 labels 必须等长（teacher forcing 的错位对齐）：
    # dec_in = [BOS, y0..y_{n-2}]，labels = [y0..y_{n-1}, EOS]
    # 注意 OUT_MAX 是 dec_in 的上限；labels 相应取 OUT_MAX 个（末尾 eos 挤掉最长的字）
    dec_in = [[vocab.bos] + o[: OUT_MAX - 1] for o in out]
    labels = [o[: OUT_MAX - 1] + [vocab.eos] for o in out]
    dec_ids = _pad(dec_in, vocab.pad)
    labels = _pad(labels, -100)  # CE ignore_index
    return {
        "char_ids": char_ids.to(device),
        "syl_tok": syl_tok.to(device),
        "dec_ids": dec_ids.to(device),
        "labels": labels.to(device),
    }


# ==================== 2.0 字母级（M5） ====================

class Vocab2(Vocab):
    """2.0 字母级词表（vocab2.json）：char2id 沿用 1.x + <sep>，
    letter2id = <pad> + 26 字母。音节切分不再发生在输入侧。"""

    def __init__(self, path="vocab2.json"):
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        self.char2id = v["char2id"]
        self.letter2id = v["letter2id"]
        self.id2char = {i: c for c, i in self.char2id.items()}
        self.pad = self.char2id["<pad>"]
        self.bos = self.char2id["<bos>"]
        self.eos = self.char2id["<eos>"]
        self.unk = self.char2id["<unk>"]
        self.sep = self.char2id["<sep>"]

    def enc_letters(self, s):
        """拼音串 → 字母 id。非 a-z 字符上游负责剥离；未知字母落 pad（=masked）。"""
        return [self.letter2id.get(c, 0) for c in s]


# 模糊音规则（与 make_hardset.py 同表；训练增强用）
FUZZY = {
    "zh": "z", "ch": "c", "sh": "s",
    "z": "zh", "c": "ch", "s": "sh",
    "n": "l", "l": "n",
    "in": "ing", "ing": "in", "en": "eng", "eng": "en",
    "an": "ang", "ang": "an", "ian": "iang", "iang": "ian",
}

# QWERTY 邻键（小写；错拼增强用）
NEIGHBOR = {
    "q": "wa", "w": "qes", "e": "wrd", "r": "etf", "t": "ryg", "y": "tuh",
    "u": "yij", "i": "uok", "o": "ipl", "p": "ol",
    "a": "qsz", "s": "awdx", "d": "sefc", "f": "drgv", "g": "fthb",
    "h": "gyjn", "j": "hukm", "k": "jilm", "l": "kop",
    "z": "asx", "x": "zsdc", "c": "xdfv", "v": "cfgb", "b": "vghn",
    "n": "bhjm", "m": "njk",
}

# 在线增强概率：总污染率 ≈ 1-(0.8*0.95^3) ≈ 28%，干净样本保底（PLAN-2.0 D1）
P_TRUNC, P_ABBREV, P_FUZZY, P_TYPO, P_DROP_AFTER = 0.2, 0.05, 0.05, 0.05, 0.6


def _aug_fuzzy(syl, rng):
    """随机挑一个音节做一次模糊替换（替换后仍是合法音节形态）。"""
    idxs = list(range(len(syl)))
    rng.shuffle(idxs)
    for i in idxs:
        s = syl[i]
        cands = []
        for a, b in FUZZY.items():
            if s.startswith(a):
                cands.append(b + s[len(a):])
            if s.endswith(a) and not s.startswith(a):
                cands.append(s[: len(s) - len(a)] + b)
        cands = [c for c in cands if c != s]
        if cands:
            return syl[:i] + [cands[int(rng.integers(0, len(cands)))]] + syl[i + 1:]
    return None


_TYPO_STATS = None


def _typo_stats():
    """2.4：真实错字分布（mine_typo.py 从 feedback 挖，data/typo_stats.json）。
    缺文件/坏文件回落 None（旧均匀路径）。"""
    global _TYPO_STATS
    if _TYPO_STATS is None:
        try:
            with open(Path(__file__).parent / "data" / "typo_stats.json",
                      encoding="utf-8") as f:
                _TYPO_STATS = json.load(f)
        except (OSError, ValueError):
            _TYPO_STATS = {}
    return _TYPO_STATS


def _empirical_pick(table, from_ch, rng):
    """经验混淆表里有 from_ch 就按权重采样；没有回落邻键。"""
    row = table.get(from_ch)
    if not row:
        return None
    ks = list(row)
    ws = [row[k] for k in ks]
    return ks[int(rng.choice(len(ks), p=[w / sum(ws) for w in ws]))]


def _aug_typo(raw, rng):
    """连续拼音串上做 1 处字母级错误。2.4：op 与替换字母优先按真实分布
    （mine_typo 挖的 data/typo_stats.json）——真实错法 ~52% 漏字/45% 多字，
    均匀随机的 sub 为主严重失真。没数据的字母回落 NEIGHBOR。"""
    s = list(raw)
    if len(s) < 3:
        return raw
    st = _typo_stats()
    i = int(rng.integers(1, len(s)))  # 首字母不动，保留声母可读性
    ops = st.get("op_dist") or {}
    if ops and sum(ops.values()) >= 50:
        names = list(ops)
        w = [ops[o] for o in names]
        op = names[int(rng.choice(len(names), p=[x / sum(w) for x in w]))]
    else:
        op = ["sub", "del", "ins", "swap"][int(rng.integers(0, 4))]
    if op == "sub":
        nbs = _empirical_pick(st.get("sub") or {}, s[i], rng)
        if nbs is None:
            nbs = NEIGHBOR.get(s[i], s[i] + "a")
        s[i] = nbs[int(rng.integers(0, len(nbs)))]
    elif op == "del":
        del s[i]
    elif op == "ins":
        nbs = _empirical_pick(st.get("ins") or {},
                              s[i - 1] if i > 0 else "^", rng)
        if nbs is None:
            nbs = NEIGHBOR.get(s[i], "a")
        s.insert(i, nbs[int(rng.integers(0, len(nbs)))])
    elif op == "swap" and i + 1 < len(s):
        s[i], s[i + 1] = s[i + 1], s[i]
    return "".join(s)


def _empirical(st, table, ch):
    row = (st.get(table) or {}).get(ch)
    if not row:
        return None
    ks = list(row)
    return [k for _ in [0] for k in [ks for ks in row]] if False else list(row)


def augment_rec(r, rng, p_typo=P_TYPO):
    """单条样本的在线增强（只动输入，目标不变；验证/评测永远干净）。
    - 末音节截短 / 全串简拼 / 模糊音 / 字母错拼（覆盖 trunc/abbrev/fuzzy/typo 四类硬况）
    - 右上下文以 P_DROP_AFTER 概率丢弃（运行时拿不到右侧是常态，防分布偏移）"""
    r = dict(r)
    # 反馈样本只有 raw（无 syl）；语料样本两者都有
    syl = list(r["syl"]) if "syl" in r else []
    if syl and len(syl[-1]) > 1 and rng.random() < P_TRUNC:
        syl[-1] = syl[-1][: int(rng.integers(1, len(syl[-1])))]
    if syl and rng.random() < P_ABBREV:
        syl = [s[0] for s in syl]
    if syl and rng.random() < P_FUZZY:
        syl = _aug_fuzzy(syl, rng) or syl
    if syl:
        raw = "".join(syl)
        if len(raw) >= 3 and rng.random() < p_typo:
            raw = _aug_typo(raw, rng)
        r["raw"] = raw
    elif r.get("raw"):
        # 反馈样本：raw 已存在，只做错拼增强
        if len(r["raw"]) >= 3 and rng.random() < p_typo:
            r["raw"] = _aug_typo(r["raw"], rng)
    if r.get("ctx_after") and rng.random() < P_DROP_AFTER:
        r["ctx_after"] = ""
    return r


def _pack_v2(vocab, r):
    """单条 2.0 输入 →（char 序列, letter 序列, 左文长度, 拼音长度），紧排布局：
    [左文汉字][拼音字母][<sep>][右文汉字]，pad 只在末尾。
    兜底：若整行没有任何有效 token（ctx 与 raw 都空/无字母），补一个占位字母——
    否则该行注意力全 -inf → softmax 出 NaN → 污染整个 batch 的 loss。"""
    cb = vocab.enc_chars(r["ctx"])[-CTX_MAX:]
    raw = (r.get("raw") or "".join(r.get("syl") or [])).lower()
    py = vocab.enc_letters(raw)[:PINYIN_MAX]
    if not cb and not any(py):
        py = [vocab.letter2id.get("a", 1)]
    room = TOTAL_MAX - len(cb) - len(py) - 1
    ca = vocab.enc_chars(r.get("ctx_after") or "")[: max(0, min(CTX_AFTER_MAX, room))]
    has_ca = bool(ca) or bool(r.get("ctx_after"))
    chars = cb + [0] * len(py)
    letters = [0] * len(cb) + py
    if has_ca:  # 有右文（哪怕被预算截到 0 字）就放分界符，保住"右侧有东西"的信号
        chars += [vocab.sep] + ca
        letters += [0] * (1 + len(ca))
    return chars, letters, len(cb), len(py)


def build_prefix_mask(ctx_len, py_len, total, device=None):
    """prefix-LM 掩码（True = 屏蔽），M7.5 的核心。

    左文 token 只看左文 → 其表示与拼音无关 → K/V 可跨键击缓存；
    拼音 token 看 左文+拼音（拼音内部仍双向）；
    右文/分界符全看（它们不参与缓存）。
    """
    import torch
    idx = torch.arange(total, device=device)
    cl = torch.as_tensor(list(ctx_len), device=device, dtype=torch.long)[:, None, None]
    pe = cl + torch.as_tensor(list(py_len), device=device, dtype=torch.long)[:, None, None]
    i = idx[None, :, None]
    j = idx[None, None, :]
    q_left = i < cl
    q_py = (i >= cl) & (i < pe)
    return (q_left & (j >= cl)) | (q_py & (j >= pe))


def prefix_mask_np(ctx_len, py_len, total):
    """build_prefix_mask 的 numpy 版（推理侧构造 ONNX 输入用）。"""
    i = np.arange(total).reshape(1, total, 1)
    j = np.arange(total).reshape(1, 1, total)
    cl = np.array([ctx_len], dtype=np.int64).reshape(1, 1, 1)
    pe = np.array([ctx_len + py_len], dtype=np.int64).reshape(1, 1, 1)
    q_left = i < cl
    q_py = (i >= cl) & (i < pe)
    return (q_left & (j >= cl)) | (q_py & (j >= pe))


def make_batch2(recs, vocab: Vocab2, device="cpu", rng=None, p_typo=P_TYPO):
    """2.0 字母级 batch。rng 非空时做在线增强（训练专用）。"""
    char_seq, letter_seq, ctx_lens, py_lens = [], [], [], []
    for r in recs:
        if rng is not None:
            r = augment_rec(r, rng, p_typo=p_typo)
        chars, letters, cl, pl = _pack_v2(vocab, r)
        char_seq.append(chars)
        letter_seq.append(letters)
        ctx_lens.append(cl)
        py_lens.append(pl)

    char_ids = _pad(char_seq, vocab.pad)
    syl_tok = _pad(letter_seq, 0)
    enc_mask = build_prefix_mask(ctx_lens, py_lens, char_ids.shape[1], device)

    out = [vocab.enc_chars(r["out"])[:OUT_MAX] for r in recs]
    dec_in = [[vocab.bos] + o[: OUT_MAX - 1] for o in out]
    labels = [o[: OUT_MAX - 1] + [vocab.eos] for o in out]
    dec_ids = _pad(dec_in, vocab.pad)
    labels = _pad(labels, -100)
    return {
        "char_ids": char_ids.to(device),
        "syl_tok": syl_tok.to(device),
        "enc_mask": enc_mask,
        "dec_ids": dec_ids.to(device),
        "labels": labels.to(device),
    }
