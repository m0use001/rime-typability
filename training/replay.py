#!/usr/bin/env python3
"""M8: replay.py -- 反事实重放证据链。

同一批真实用户事件（holdout），分别喂固定基座与个性化模型，
取"用户实际选中的候选"在两模型候选列表里的名次，做配对 rank 差 +
Wilcoxon signed-rank 检验。个性化有没有用，这张表说了算。

统计口径（与 loss 定义一致）：
  rank = 真值在 beam 候选列表中的 1-based 名次；不在列表 = 封顶 OUT_RANK
        （列表外更高惩罚）。
  只用 holdout：训练 split 用过的样本会被剔除（否则个性化赢在自己
  训练数据上是循环论证）。
"""
import argparse
import json
import math
import sys
import time

import numpy as np

from dataset import Vocab2, load_pairs
from infer_cpu import DecoderV2

OUT_RANK = 9   # beam=8，列表外封顶第 9 名


def key_of(r):
    return (r.get("ctx", ""), r.get("raw", ""), "".join(r.get("out", [])))


def load_clean_holdout(holdout_path, train_path):
    """holdout 中剔除曾出现在训练 split 的样本（防循环论证）。"""
    seen = {key_of(r) for r in load_pairs(train_path)}
    recs, dropped = [], 0
    for r in load_pairs(holdout_path):
        if key_of(r) in seen:
            dropped += 1
            continue
        recs.append(r)
    return recs, dropped


def rank_of(tgt, results):
    """真值在候选列表的 1-based 名次；不在列表 = 封顶 OUT_RANK。"""
    for i, cand in enumerate(results, 1):
        if cand == tgt:
            return i
    return OUT_RANK


def wilcoxon_signed_rank(diffs):
    """Wilcoxon signed-rank（正态近似，含同分校正）。返回 (n, W+, z, p)。"""
    d = [x for x in diffs if x != 0]
    n = len(d)
    if n == 0:
        return 0, 0.0, 0.0, 1.0
    order = sorted(range(n), key=lambda i: abs(d[i]))
    ranks = [0.0] * n
    i = 0
    tie_correction = 0.0
    while i < n:
        j = i
        while j + 1 < n and abs(d[order[j + 1]]) == abs(d[order[i]]):
            j += 1
        avg_rank = (i + j) / 2 + 1          # 1-based 平均秩
        t = j - i + 1
        tie_correction += t ** 3 - t
        for k2 in range(i, j + 1):
            ranks[order[k2]] = avg_rank
        i = j + 1
    w_plus = sum(ranks[i] for i in range(n) if d[i] > 0)
    mu = n * (n + 1) / 4
    var = n * (n + 1) * (2 * n + 1) / 24 - tie_correction / 48
    if var <= 0:
        return n, w_plus, 0.0, 1.0
    z = (w_plus - mu) / math.sqrt(var)
    p = 2 * (1 - 0.5 * (1 + math.erf(abs(z) / math.sqrt(2))))
    return n, w_plus, z, p


def replay_one(d, r):
    tgt = "".join(r["out"])
    py = (r.get("raw") or "").lower()
    est = len(r["syl"]) if r.get("syl") else None
    results = d.beam(r["ctx"], py, est_syl=est, beam=OUT_RANK - 1)
    return rank_of(tgt, results)


def main():
    ap = argparse.ArgumentParser(description="paired replay: base vs personalized")
    ap.add_argument("--base", default="_max320_int8")
    ap.add_argument("--pers", default="_max320_nightly_int8")
    ap.add_argument("--holdout", default="data/feedback_user_holdout.jsonl")
    ap.add_argument("--train", default="data/feedback_user_v2.jsonl")
    args = ap.parse_args()

    recs, dropped = load_clean_holdout(args.holdout, args.train)
    print(f"holdout {len(load_pairs(args.holdout))} 条，剔除曾训练 {dropped} 条，"
          f"净评测 {len(recs)} 条")
    if not recs:
        sys.exit("无可用样本")

    v = Vocab2("vocab2.json")
    d_base = DecoderV2(v, prefix=args.base)
    d_pers = DecoderV2(v, prefix=args.pers)

    rows, t0 = [], time.perf_counter()
    for i, r in enumerate(recs, 1):
        rb = replay_one(d_base, r)
        rp = replay_one(d_pers, r)
        rows.append((r, rb, rp))
        if i % 25 == 0:
            print(f"  ... {i}/{len(recs)} ({time.perf_counter()-t0:.0f}s)",
                  file=sys.stderr)

    # ---- 描述统计 ----
    def stats(ranks):
        ranks = np.array(ranks)
        return (int((ranks == 1).sum()), int((ranks <= 3).sum()),
                float(np.mean(1.0 / ranks)))
    b1, b3, bmrr = stats([rb for _, rb, _ in rows])
    p1, p3, pmrr = stats([rp for _, _, rp in rows])
    wins = sum(1 for _, rb, rp in rows if rp < rb)
    losses = sum(1 for _, rb, rp in rows if rp > rb)
    ties = len(rows) - wins - losses

    # ---- Wilcoxon ----
    diffs = [rb - rp for _, rb, rp in rows]
    n, w_plus, z, p = wilcoxon_signed_rank(diffs)
    mean_rb = float(np.mean([rb for _, rb, _ in rows]))
    mean_rp = float(np.mean([rp for _, _, rp in rows]))

    print()
    print("## 反事实重放报告（holdout，未参与个性化训练）")
    print(f"样本：{len(rows)}（win/loss/tie = {wins}/{losses}/{ties}）")
    print()
    print("| 指标 | 基座 | 个性化 | Δ |")
    print("|---|---|---|---|")
    print(f"| 命中@1 | {b1} ({b1/len(rows):.1%}) | {p1} ({p1/len(rows):.1%}) | "
          f"{p1-b1:+d} |")
    print(f"| 命中@3 | {b3} ({b3/len(rows):.1%}) | {p3} ({p3/len(rows):.1%}) | "
          f"{p3-b3:+d} |")
    print(f"| MRR | {bmrr:.3f} | {pmrr:.3f} | {pmrr-bmrr:+.3f} |")
    print(f"| 平均 rank（越低越好） | {mean_rb:.2f} | {mean_rp:.2f} | "
          f"{mean_rp-mean_rb:+.2f} |")
    print()
    print("Wilcoxon signed-rank（H0: 个性化不改变 rank）")
    print(f"  有效对 n={n}（剔 0 差 {len(rows)-n}）  W+={w_plus:.0f}  "
          f"z={z:.2f}  p={p:.4f}")
    if p < 0.05:
        verdict = "显著（p<0.05）" + ("，个性化优" if z > 0 else "，个性化劣")
    else:
        verdict = "不显著（p>=0.05），当前样本量不足以区分"
    print(f"  判定：{verdict}")


if __name__ == "__main__":
    main()
