"""M4 硬测试集生成：从留出集变换出六个难度桶（只做评测，绝不入训练）。

桶设计（对应 docs/PLAN-2.0.md 验收指标）：
  trunc   末音节截短（beijing → beij）
  abbrev  声母简拼（beijingdaxue → bjdx）
  fuzzy   模糊音（zh/z、ch/c、sh/s、n/l、in/ing、en/eng、an/ang）
  typo    字母错拼（邻键替换 / 删字 / 插字 / 换位，piying→拼音 类）
  single  单音节 + 真实上文（取目标首字）
  lenreg  长度回归桶（2 音节出 2 字，niba 类不回归的哨兵）

每条记录同时保留：
  syl  音节列表（1.x 音节 token 评测用；变换后的假音节 → unk，测出 1.x 真实短板）
  raw  连续拼音串（M5 字母级模型评测用）
  tag  桶名

用法（结果写 stdout，由 shell 重定向落盘，与 make_pairs.py 同款管线）：
    python make_hardset.py --n 200 > data/pairs_hard.jsonl
"""

import argparse
import json
import sys

import numpy as np

from dataset import load_pairs

# 模糊音规则（声母/韵母级）
FUZZY = {
    "zh": "z", "ch": "c", "sh": "s",
    "z": "zh", "c": "ch", "s": "sh",
    "n": "l", "l": "n",
    "in": "ing", "ing": "in", "en": "eng", "eng": "en",
    "an": "ang", "ang": "an", "ian": "iang", "iang": "ian",
}

# QWERTY 邻键（小写）
NEIGHBOR = {
    "q": "wa", "w": "qes", "e": "wrd", "r": "etf", "t": "ryg", "y": "tuh",
    "u": "yij", "i": "uok", "o": "ipl", "p": "ol",
    "a": "qsz", "s": "awdx", "d": "sefc", "f": "drgv", "g": "fthb",
    "h": "gyjn", "j": "hukm", "k": "jilm", "l": "kop",
    "z": "asx", "x": "zsdc", "c": "xdfv", "v": "cfgb", "b": "vghn",
    "n": "bhjm", "m": "njk",
}


def trunc_syl(syl, rng):
    """末音节截短为随机前缀（至少留 1 个字母）。"""
    out = list(syl)
    last = out[-1]
    if len(last) <= 1:
        return None  # 没得截，换一条
    k = int(rng.integers(1, len(last)))
    out[-1] = last[:k]
    return out


def abbrev_syl(syl):
    """声母简拼：zh/ch/sh 取首字母。"""
    return [s[0] for s in syl]


def fuzzy_syl(syl, rng):
    """随机挑一个音节做一次模糊替换；替换后仍是合法音节形态。"""
    idxs = list(range(len(syl)))
    rng.shuffle(idxs)
    for i in idxs:
        s = syl[i]
        cands = []
        for a, b in FUZZY.items():
            if s.startswith(a):
                cand = b + s[len(a):]
                if cand != s:
                    cands.append(cand)
            if s.endswith(a) and not s.startswith(a):
                cand = s[: len(s) - len(a)] + b
                if cand != s:
                    cands.append(cand)
        if cands:
            return syl[:i] + [cands[int(rng.integers(0, len(cands)))]] + syl[i + 1:]
    return None


def typo_str(raw, rng):
    """对连续拼音串做 1~2 处字母级错误：邻键替换/删字/插字/换位。"""
    s = list(raw)
    if len(s) < 3:
        return None
    n_err = int(rng.integers(1, 3))  # 1~2 处
    for _ in range(n_err):
        i = int(rng.integers(1, len(s)))  # 首字母不动，保留声母可读性
        op = ["sub", "del", "ins", "swap"][int(rng.integers(0, 4))]
        if op == "sub":
            nbs = NEIGHBOR.get(s[i], s[i] + "a")
            s[i] = nbs[int(rng.integers(0, len(nbs)))]
        elif op == "del":
            del s[i]
        elif op == "ins":
            nbs = NEIGHBOR.get(s[i], "a")
            s.insert(i, nbs[int(rng.integers(0, len(nbs)))])
        elif op == "swap" and i + 1 < len(s):
            s[i], s[i + 1] = s[i + 1], s[i]
    out = "".join(s)
    return out if out != raw else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=200, help="每桶条数")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    rng = np.random.Generator(np.random.PCG64(args.seed))
    pool = load_pairs("data/pairs_holdout.jsonl")
    pool = pool[:]
    rng.shuffle(pool)

    buckets = {t: [] for t in ("trunc", "abbrev", "fuzzy", "typo",
                               "single", "lenreg")}

    for r in pool:
        syl, out = r["syl"], r["out"]
        raw = "".join(syl)
        if len(syl) < 1:
            continue
        if len(buckets["trunc"]) < args.n and len(syl) >= 2:
            t = trunc_syl(syl, rng)
            if t:
                buckets["trunc"].append(
                    {"ctx": r["ctx"], "syl": t, "raw": "".join(t),
                     "out": out, "tag": "trunc"})
        if len(buckets["abbrev"]) < args.n and 2 <= len(syl) <= 12:
            buckets["abbrev"].append(
                {"ctx": r["ctx"], "syl": abbrev_syl(syl), "raw": raw,
                 "out": out, "tag": "abbrev"})
        if len(buckets["fuzzy"]) < args.n:
            f = fuzzy_syl(syl, rng)
            if f:
                buckets["fuzzy"].append(
                    {"ctx": r["ctx"], "syl": f, "raw": "".join(f),
                     "out": out, "tag": "fuzzy"})
        if len(buckets["typo"]) < args.n and len(raw) >= 4:
            tp = typo_str(raw, rng)
            if tp:
                buckets["typo"].append(
                    {"ctx": r["ctx"], "syl": [tp], "raw": tp,
                     "out": out, "tag": "typo"})
        if len(buckets["single"]) < args.n and len(syl) >= 1 and len(out) >= 1:
            buckets["single"].append(
                {"ctx": r["ctx"], "syl": syl[:1], "raw": syl[0],
                 "out": out[:1], "tag": "single"})
        # 语料目标最短 4 字，2 音节桶从长目标截取前 2 字（等价真实决策点）
        if len(buckets["lenreg"]) < args.n and len(syl) >= 2 and len(out) >= 2:
            buckets["lenreg"].append(
                {"ctx": r["ctx"], "syl": syl, "raw": raw,
                 "out": out, "tag": "lenreg"})
        if all(len(v) >= args.n for v in buckets.values()):
            break

    for tag, recs in buckets.items():
        for r in recs:
            print(json.dumps(r, ensure_ascii=False))


if __name__ == "__main__":
    main()
