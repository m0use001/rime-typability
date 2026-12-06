"""融合排序（2.6-lite 证据门控提顶）的离线对比（对齐 replay_knn 口径）。

用 feedback 事件里记录的完整候选列表重建"当时的显示序"：
  旧策略（A 方案）：原生在前，神经全在原生之后
  新策略：强 kNN 证据（≥3）的神经候选提顶到原生之上，其余不变
比较实选词的名次。时间切分 70/30 防泄漏。

注意：原生候选取自事件日志（当时的真实显示），神经候选来自现在重放
（beam+kNN），所以这是策略对比而非端到端复现——足以回答"提顶值不值"。

用法：python replay_fusion.py [--prefix _max320_int8]
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / ".." / "engine"))

from knn_store import build_store          # noqa: E402
import server                              # noqa: E402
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
            cands = ev.get("cands") or []
            if not cands or len(normalize(ev.get("input"))) < 2:
                continue
            events.append(ev)

    cut = int(len(events) * 0.7)
    train_ev, eval_ev = events[:cut], events[cut:]
    store = build_store(train_ev)
    server.KNN_STORE = store
    print(f"[replay_fusion] eval={len(eval_ev)} store_inputs={len(store)}",
          file=sys.stderr)

    dec = DecoderV2(Vocab2("vocab2.json"), prefix=args.prefix)
    n = 0
    old_top1 = new_top1 = old_mrr = new_mrr = 0.0
    promoted_better = promoted_worse = 0
    for ev in eval_ev:
        py = normalize(ev["input"])
        ctx = (ev.get("ctx") or "")[-48:]
        target = ev["sel_text"]
        try:
            neural = dec.beam(ctx, py, est_syl=max(1, len(py) // 3),
                              beam=args.beam)
        except Exception:
            continue
        neural = server.apply_knn(neural, py, ctx)
        natives = [c["t"] for c in ev["cands"] if c.get("src") != "typability"]
        if not natives:
            continue
        strong = [t for t in neural
                  if server.candidate_evidence(t, py, ctx, ev.get("app", "")) >= 3]
        old = natives + [t for t in neural if t not in natives]
        new = strong + [t for t in natives + neural if t not in strong]
        ro, rn = rank_of(old, target), rank_of(new, target)
        if ro < 0 and rn < 0:
            continue
        n += 1
        old_mrr += 1.0 / (ro + 1) if ro >= 0 else 0.0
        new_mrr += 1.0 / (rn + 1) if rn >= 0 else 0.0
        old_top1 += 1 if ro == 0 else 0
        new_top1 += 1 if rn == 0 else 0
        if ro > 0 and rn < ro:
            promoted_better += 1
        elif rn > ro:
            promoted_worse += 1

    if not n:
        print("[replay_fusion] nothing evaluated", file=sys.stderr)
        return
    print("\n=== 结果（新旧提顶策略对比）===", file=sys.stderr)
    print(f"eval n={n}", file=sys.stderr)
    print(f"top-1: old={old_top1/n:.1%} new={new_top1/n:.1%}", file=sys.stderr)
    print(f"MRR: old={old_mrr/n:.3f} new={new_mrr/n:.3f}", file=sys.stderr)
    print(f"target 上移事件={promoted_better} 下移事件={promoted_worse}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
