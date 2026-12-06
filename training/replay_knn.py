"""kNN 用户记忆的证据链（ROADMAP 2.2，对齐 M8/replay_app 口径）。

同一批真实 select 事件、同一模型，只切换"是否叠加 kNN 记忆"：
  前 70% 事件建库，后 30% 事件评测（时间切分防泄漏）。
指标：
  命中率 = 实选词在神经列表内（kNN 能把 beam 不出的词补进列表 → 直接涨）
  rescued = 实选词 baseline 不在列表、kNN 补进来了的数量（列表外惩罚的反面）
  top-1 / MRR = 排序层面的收益

用法：python replay_knn.py [--prefix _max320_int8] [--beam 5]
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / ".." / "engine"))

from knn_store import build_store          # noqa: E402
import server                              # noqa: E402  (chdir 到 training/)
from dataset import Vocab2                 # noqa: E402
from infer_cpu import DecoderV2            # noqa: E402


def normalize(inp):
    return "".join(ch for ch in (inp or "").lower() if "a" <= ch <= "z")


def rank_of(cands, target):
    for i, c in enumerate(cands):
        if c == target:
            return i
    return -1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--feedback", default=str(Path(
        os.environ.get("APPDATA", ""), "Rime", "typability", "feedback.jsonl")))
    ap.add_argument("--prefix", default="auto")
    ap.add_argument("--frac", type=float, default=0.7)
    ap.add_argument("--beam", type=int, default=5)
    args = ap.parse_args()

    if args.prefix == "auto":
        try:
            args.prefix = (Path("..") / "engine" / "model_active.txt"
                           ).read_text(encoding="utf-8").strip()
        except OSError:
            args.prefix = ""

    events = []
    p = Path(args.feedback)
    if p.exists():
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            if ev.get("action") != "select":
                continue
            if not ev.get("sel_text") or len(normalize(ev.get("input"))) < 2:
                continue
            events.append(ev)

    if len(events) < 20:
        print(f"[replay_knn] only {len(events)} select events", file=sys.stderr)
        return

    cut = int(len(events) * args.frac)
    train_ev, eval_ev = events[:cut], events[cut:]
    store = build_store(train_ev)
    server.KNN_STORE = store  # apply_knn 读模块全局；这里直接注入
    print(f"[replay_knn] events={len(events)} train={len(train_ev)} "
          f"eval={len(eval_ev)} store_inputs={len(store)}", file=sys.stderr)

    dec = DecoderV2(Vocab2("vocab2.json"), prefix=args.prefix)
    n = 0
    base_in = knn_in = base_top1 = knn_top1 = rescued = 0
    base_mrr = knn_mrr = 0.0
    for ev in eval_ev:
        py = normalize(ev["input"])
        ctx = (ev.get("ctx") or "")[-48:]
        target = ev["sel_text"]
        try:
            cands = dec.beam(ctx, py, est_syl=max(1, len(py) // 3), beam=args.beam)
        except Exception:
            continue
        merged = server.apply_knn(cands, py, ctx)
        b, k = rank_of(cands, target), rank_of(merged, target)
        n += 1
        if b >= 0:
            base_in += 1
            base_mrr += 1.0 / (b + 1)
            if b == 0:
                base_top1 += 1
        if k >= 0:
            knn_in += 1
            knn_mrr += 1.0 / (k + 1)
            if k == 0:
                knn_top1 += 1
        if b < 0 <= k:
            rescued += 1
            print(f"  rescued: in={py} ctx=...{ctx[-12:]} target={target} "
                  f"rank={k}", file=sys.stderr)

    if not n:
        print("[replay_knn] nothing evaluated", file=sys.stderr)
        return
    print("\n=== 结果 ===", file=sys.stderr)
    print(f"eval n={n}", file=sys.stderr)
    print(f"命中率: base={base_in/n:.1%} knn={knn_in/n:.1%} "
          f"(+{knn_in-base_in} rescued={rescued})", file=sys.stderr)
    print(f"top-1: base={base_top1/n:.1%} knn={knn_top1/n:.1%}",
          file=sys.stderr)
    print(f"MRR: base={base_mrr/n:.3f} knn={knn_mrr/n:.3f}", file=sys.stderr)


if __name__ == "__main__":
    main()
