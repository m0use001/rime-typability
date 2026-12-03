"""场景先验验证（ROADMAP 2.9 路线 A 的证据链）。

用真实 feedback 事件回答：把本 App 的场景画像作先验，能否把用户实际选的词
排得更靠前？做法对齐 M8 replay 的思路——同一批事件、同一模型，只切换
"是否施加上下文 App 先验"，比较选中项的神经 rank。

防泄漏：画像只用【前 70%】事件构建，评测只在【后 30%】事件上做。
无 app 标签的事件、单字母输入、切不出音节的事件一律跳过。

用法：
    python replay_app.py                     # 读 feedback.jsonl + model_active
    python replay_app.py --prefix _max320_int8 --frac 0.7
"""

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

import numpy as np

# 复用 serving 的解码器（与线上完全同构）
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dataset import Vocab2
from infer_cpu import DecoderV2

MIN_COUNT = 3      # 与 server.APP_MIN_COUNT / app_profile.MIN_COUNT 一致


def rank_of(cands, target):
    """target 在候选列表中的名次（0=第一）；不在列表返回 -1。"""
    for i, c in enumerate(cands):
        if c == target:
            return i
    return -1


def apply_prior(cands, prof):
    """与 server.apply_app_prior 完全一致的语义（保持两边口径统一）。"""
    if not prof:
        return cands
    matched = [c for c in cands if prof.get(c, 0) >= MIN_COUNT]
    if not matched:
        return cands
    rest = [c for c in cands if prof.get(c, 0) < MIN_COUNT]
    matched.sort(key=lambda c: -prof[c])
    return matched + rest


def load_events(path):
    p = Path(path)
    if not p.exists():
        return []
    out = []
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
        if not (ev.get("app") or "").strip():
            continue
        if not ev.get("sel_text") or not ev.get("input"):
            continue
        if len(ev["input"]) < 2:
            continue
        out.append(ev)
    return out


def build_profile(events):
    prof = {}
    for ev in events:
        app = ev["app"].strip()
        w = ev["sel_text"]
        prof.setdefault(app, Counter())[w] += 1
    return {a: dict(c) for a, c in prof.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--feedback", default=str(Path(
        os.environ.get("APPDATA", ""), "Rime", "typability", "feedback.jsonl")))
    ap.add_argument("--prefix", default="auto")
    ap.add_argument("--frac", type=float, default=0.7, help="画像构建用前 N 比例")
    ap.add_argument("--beam", type=int, default=5)
    args = ap.parse_args()

    if args.prefix == "auto":
        ptr = Path(__file__).resolve().parent / "model_active.txt"
        try:
            args.prefix = ptr.read_text(encoding="utf-8").strip()
        except OSError:
            args.prefix = ""

    events = load_events(args.feedback)
    if len(events) < 4:
        print(f"[replay_app] only {len(events)} usable app-tagged select events; "
              f"need >=4. P0 deployed 2026-12-03 -- accumulate more first.",
              file=sys.stderr)
        return

    cut = max(1, int(len(events) * args.frac))
    train_ev, eval_ev = events[:cut], events[cut:]
    profiles = build_profile(train_ev)
    print(f"[replay_app] events={len(events)} train={len(train_ev)} "
          f"eval={len(eval_ev)} apps={len(profiles)}", file=sys.stderr)

    dec = DecoderV2(Vocab2("vocab2.json"), prefix=args.prefix)
    base_hits = prior_hits = total = 0
    base_mrr = prior_mrr = 0.0
    base_r1 = prior_r1 = 0
    for ev in eval_ev:
        py = "".join(ch for ch in ev["input"].lower() if "a" <= ch <= "z")
        if len(py) < 2:
            continue
        # est 用与 serving 相同的粗估；事件里没有音节数，按 len//3
        est = max(1, len(py) // 3)
        try:
            cands = dec.beam(ev.get("ctx", "")[-64:], py, est_syl=est,
                             beam=args.beam)
        except Exception:
            continue
        if not cands:
            continue
        target = ev["sel_text"]
        b = rank_of(cands, target)
        p = rank_of(apply_prior(cands, profiles.get(ev["app"].strip())), target)
        total += 1
        if b >= 0:
            base_hits += 1
            base_mrr += 1.0 / (b + 1)
            if b == 0:
                base_r1 += 1
        if p >= 0:
            prior_hits += 1
            prior_mrr += 1.0 / (p + 1)
            if p == 0:
                prior_r1 += 1
        print(f"  {ev['app']:<18} in={ev['input']:<10} target={target} "
              f"rank base={b} prior={p}", file=sys.stderr)

    if not total:
        print("[replay_app] no evaluable eval events", file=sys.stderr)
        return
    print("\n=== 结果 ===", file=sys.stderr)
    print(f"eval n={total}", file=sys.stderr)
    print(f"命中率(in-list): base={base_hits/total:.1%} "
          f"prior={prior_hits/total:.1%}", file=sys.stderr)
    print(f"top-1: base={base_r1/total:.1%} prior={prior_r1/total:.1%}",
          file=sys.stderr)
    print(f"MRR: base={base_mrr/total:.3f} prior={prior_mrr/total:.3f}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
