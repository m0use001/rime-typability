"""模拟真实用户的集中分布反馈：高频个人短语反复打（Zipf），而非 wiki 均匀采样。

- 从 pairs_feedback.jsonl 抽 N_user 个短语作为"用户词表"（Zipf 权重：少数高频）
- 前 80% 短语进反馈（用户打 → select/out_of_list 事件）
- 后 20% 短语写成 data/pairs_user_test.jsonl（个性化泛化测试：没进反馈的
  短语是否也被拉到 top-1？区分"记住用户词"和"学会用户风格"）
- 同一短语重复打：事件重复产生，聚合时由 1/√n 衰减（与真实一致）
- beam 按短语缓存：160 个唯一短语只跑 160 次 beam，秒级完成

用法：
    python simulate_user.py --pairs data/pairs_feedback.jsonl --sessions 8000 \
        > data/feedback_user.jsonl
"""

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

from dataset import Vocab, load_pairs
from infer_cpu import Decoder

DATA_DIR = Path(__file__).resolve().parent / "data"
# 字面量常量名（写文件的路径不允许来自任何变量）
USER_TEST_NAME = "pairs_user_test.jsonl"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", default="data/pairs_feedback.jsonl")
    ap.add_argument("--n-user", type=int, default=200, help="用户词表大小")
    ap.add_argument("--sessions", type=int, default=8000)
    ap.add_argument("--beam", type=int, default=5)
    ap.add_argument("--zipf-s", type=float, default=1.2)
    ap.add_argument("--seed", type=int, default=23)
    args = ap.parse_args()

    rng = np.random.Generator(np.random.PCG64(args.seed))
    v = Vocab("vocab.json")
    d = Decoder(v)

    recs = load_pairs(args.pairs)
    perm = rng.permutation(len(recs))
    user = [recs[i] for i in perm[:args.n_user]]
    n_train = int(args.n_user * 0.8)
    user_train, user_test = user[:n_train], user[n_train:]

    # 用户测试短语（不进反馈），供个性化泛化评测
    DATA_DIR.mkdir(exist_ok=True)
    out_path = DATA_DIR / USER_TEST_NAME
    if not str(out_path).startswith(str(DATA_DIR)):  # 显式包含校验
        raise SystemExit(f"路径越界: {out_path}")
    lines = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in user_test)
    out_path.write_text(lines, encoding="utf-8")
    print(f"用户词表 {len(user)}（反馈 {len(user_train)} / 测试 {len(user_test)}）",
          file=sys.stderr)

    # Zipf 权重：rank 越小越常打
    ranks = np.arange(1, len(user_train) + 1)
    weights = 1.0 / (ranks ** args.zipf_s)
    draw = rng.choice(len(user_train), size=args.sessions, p=weights / weights.sum())

    # beam 按短语缓存（同 (ctx,syl) 候选不变）
    t0 = time.time()
    ev_cache = {}
    for i, r in enumerate(user_train):
        target = "".join(r["out"])
        cands = d.beam(r["ctx"], r["syl"], beam=args.beam)
        cand_meta = [{"t": c, "s": -float(j + 1), "src": "neural"}
                     for j, c in enumerate(cands)]
        if target in cands:
            ev_cache[i] = {"ctx": r["ctx"], "syl": r["syl"], "cands": cand_meta,
                           "sel": cands.index(target), "action": "select"}
        else:
            ev_cache[i] = {"ctx": r["ctx"], "syl": r["syl"], "cands": cand_meta,
                           "target": target, "action": "out_of_list"}
    print(f"beam 缓存 {len(ev_cache)} 短语，{(time.time()-t0):.0f}s", file=sys.stderr)

    out = sys.stdout
    n_hit = n_out = n_top1 = 0
    for ts, idx in enumerate(draw):
        ev = dict(ev_cache[int(idx)])
        ev["ts"] = ts
        ev["platform"] = "win"
        ev["app"] = "sim_user"
        out.write(json.dumps(ev, ensure_ascii=False) + "\n")
        if ev["action"] == "select":
            n_hit += 1
            if ev["sel"] == 0:
                n_top1 += 1
        else:
            n_out += 1

    uniq_hit = sum(1 for e in ev_cache.values() if e["action"] == "select")
    uniq_top1 = sum(1 for e in ev_cache.values()
                    if e["action"] == "select" and e["sel"] == 0)
    uniq_out = len(ev_cache) - uniq_hit
    print(f"会话 {args.sessions}: 命中 {n_hit}（top-1 {n_top1}）  列表外 {n_out}",
          file=sys.stderr)
    print(f"唯一短语: 命中 {uniq_hit}（top-1 {uniq_top1}）  列表外 {uniq_out}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
