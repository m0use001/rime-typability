"""2.0 pilot 评测：分桶报告（与 eval_model.py 同表结构，输入走字母级路径）。

干净留出集（无 tag 字段）取尾部 --n 条；硬集（带 tag）全量。
用法：
    python eval_v2.py --prefix _flash --pairs data/pairs_holdout.jsonl
    python eval_v2.py --prefix _flash --pairs data/pairs_hard.jsonl
"""

import argparse
import time

import numpy as np

from dataset import Vocab2, load_pairs
from infer_cpu import DecoderV2

ORDER = ["clean", "trunc", "abbrev", "fuzzy", "typo", "single", "lenreg"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vocab", default="vocab2.json")
    ap.add_argument("--prefix", default="", help="onnx 文件名后缀（pilot 隔离）")
    ap.add_argument("--n", type=int, default=500)
    ap.add_argument("--beam", type=int, default=2)
    ap.add_argument("--pairs", default="data/pairs_holdout.jsonl")
    args = ap.parse_args()

    v = Vocab2(args.vocab)
    d = DecoderV2(v, prefix=args.prefix)

    recs = load_pairs(args.pairs, limit=None)
    if all("tag" not in r for r in recs[:50]):
        recs = recs[-args.n:]

    lat, pos_ok, pos_tot = {}, {}, {}
    top1, top5, cnt = {}, {}, {}
    for r in recs:
        tag = r.get("tag", "clean")
        tgt = "".join(r["out"])
        py = (r.get("raw") or "".join(r["syl"])).lower()
        ca = r.get("ctx_after") or ""
        # 预期音节数：硬集记录保留原始 syl 计数；typo 桶整串一个假音节 → 退化估计
        if tag == "typo" or not r.get("syl"):
            est = None  # DecoderV2 按 len(py)//3 估
        else:
            est = len(r["syl"])
        t0 = time.perf_counter()
        results = d.beam(r["ctx"], py, ca=ca, est_syl=est, beam=args.beam)
        dt = (time.perf_counter() - t0) * 1000
        pred = results[0] if results else ""
        n = min(len(pred), len(tgt))
        pos_ok[tag] = pos_ok.get(tag, 0) + sum(1 for i in range(n) if pred[i] == tgt[i])
        pos_tot[tag] = pos_tot.get(tag, 0) + len(tgt)
        top1[tag] = top1.get(tag, 0) + (pred == tgt)
        top5[tag] = top5.get(tag, 0) + (tgt in results)
        cnt[tag] = cnt.get(tag, 0) + 1
        lat.setdefault(tag, []).append(dt)

    print(f"模型: v2{args.prefix}  beam={args.beam}  总样本 {len(recs)}")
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
