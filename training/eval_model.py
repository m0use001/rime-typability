"""M4 评测：分桶报告 top-1 整串命中 / top-5 包含 / 逐位准确率 / 延迟分位。

干净留出集（无 tag 字段）取尾部 --n 条；硬集（带 tag）全量分桶。
用法：
    python eval_model.py --n 500 --beam 2                          # 干净集
    python eval_model.py --pairs data/pairs_hard.jsonl --beam 2    # 硬集分桶
"""

import argparse
import time

import numpy as np

from dataset import Vocab, load_pairs
from infer_cpu import Decoder

ORDER = ["clean", "trunc", "abbrev", "fuzzy", "typo", "single", "lenreg"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--beam", type=int, default=0)
    ap.add_argument("--pairs", default="data/pairs_holdout.jsonl",
                    help="评测样本集（默认留出集，避免污染）")
    args = ap.parse_args()

    v = Vocab("vocab.json")
    d = Decoder(v)

    recs = load_pairs(args.pairs, limit=None)
    if all("tag" not in r for r in recs[:50]):
        recs = recs[-args.n:]  # 干净集取尾部（训练未固定）

    lat, pos_ok, pos_tot = {}, {}, {}
    top1, top5, cnt = {}, {}, {}
    for r in recs:
        tag = r.get("tag", "clean")
        tgt = "".join(r["out"])
        t0 = time.perf_counter()
        if args.beam > 0:
            results = d.beam(r["ctx"], r["syl"], beam=args.beam)
            pred = results[0] if results else ""
            hit5 = tgt in results
        else:
            pred = d.greedy(r["ctx"], r["syl"])
            hit5 = pred == tgt
        dt = (time.perf_counter() - t0) * 1000

        n = min(len(pred), len(tgt))
        pos_ok[tag] = pos_ok.get(tag, 0) + sum(1 for i in range(n) if pred[i] == tgt[i])
        pos_tot[tag] = pos_tot.get(tag, 0) + len(tgt)
        top1[tag] = top1.get(tag, 0) + (pred == tgt)
        top5[tag] = top5.get(tag, 0) + bool(hit5)
        cnt[tag] = cnt.get(tag, 0) + 1
        lat.setdefault(tag, []).append(dt)

    print(f"模型: 1.x  beam={args.beam}  总样本 {len(recs)}")
    print("| 桶 | n | top-1 | top-5 | 逐位 | P50(ms) | P95(ms) |")
    print("|---|---|---|---|---|---|---|")
    for tag in ORDER:
        if tag not in cnt:
            continue
        l = np.array(lat[tag])
        print(f"| {tag} | {cnt[tag]} | {top1[tag]/cnt[tag]:.1%} | "
              f"{top5[tag]/cnt[tag]:.1%} | {pos_ok[tag]/pos_tot[tag]:.1%} | "
              f"{np.percentile(l, 50):.1f} | {np.percentile(l, 95):.1f} |")


if __name__ == "__main__":
    main()
