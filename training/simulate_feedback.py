"""用当前模型 + 留出反馈样本模拟用户会话，产出反馈日志（stdout）。

模拟规则（贴近真实打字行为）：
- 对每个 (ctx, syl) 跑 beam=5 得候选列表
- 若真实目标在候选里：action=select, sel=其在候选中的排名（rank=0 → top-1 命中，无梯度）
- 若不在候选里：action=out_of_list, target=真实串（w=λ_out，等价于"逐字点选拼出来"）

用法：
    python simulate_feedback.py --pairs data/pairs_feedback.jsonl --n 8000 > data/feedback.jsonl
"""

import argparse
import json
import sys
import time

from dataset import Vocab, load_pairs
from infer_cpu import Decoder


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", default="data/pairs_feedback.jsonl")
    ap.add_argument("--n", type=int, default=8000)
    ap.add_argument("--beam", type=int, default=5)
    args = ap.parse_args()

    v = Vocab("vocab.json")
    d = Decoder(v)
    recs = load_pairs(args.pairs)[:args.n]

    n_hit, n_out, n_top1 = 0, 0, 0
    t0 = time.time()
    out = sys.stdout
    for i, r in enumerate(recs):
        target = "".join(r["out"])
        cands = d.beam(r["ctx"], r["syl"], beam=args.beam)
        cand_meta = [{"t": c, "s": -float(i + 1), "src": "neural"}
                     for i, c in enumerate(cands)]
        if target in cands:
            rank = cands.index(target)
            ev = {"ts": 0, "platform": "win", "app": "sim",
                  "ctx": r["ctx"], "syl": r["syl"], "cands": cand_meta,
                  "sel": rank, "action": "select"}
            n_hit += 1
            if rank == 0:
                n_top1 += 1
        else:
            ev = {"ts": 0, "platform": "win", "app": "sim",
                  "ctx": r["ctx"], "syl": r["syl"], "cands": cand_meta,
                  "target": target, "action": "out_of_list"}
            n_out += 1
        out.write(json.dumps(ev, ensure_ascii=False) + "\n")
        if (i + 1) % 1000 == 0:
            print(f"[{i+1}] 命中 {n_hit}/{i+1}  top-1 {n_top1}  "
                  f"列表外 {n_out}  {(time.time()-t0):.0f}s", file=sys.stderr)

    print(f"完成: 总 {len(recs)}  命中 {n_hit}（top-1 {n_top1}）  "
          f"列表外 {n_out}  耗时 {(time.time()-t0):.0f}s", file=sys.stderr)


if __name__ == "__main__":
    main()
