#!/usr/bin/env python3
"""S1 睡眠巩固·重放评估：夜间用"解除白天限制"的重设置重放用户事件。

白天：max320_int8，ctx=64，beam=2，9ms 预算。
夜间：同一 plm 权重，ctx=128，beam=8，不限时——重模型不是更大参数，
是**解除资源限制后的同一个人**（这正是睡眠巩固的比喻）。

对每条 select 事件（词级，2+ 汉字）重放并记录：
  rank_light -- 当时小模型给的名次（sel+1，日志直读）
  rank_heavy -- 重设置重放后，用户所选词的名次
  heavy_top  -- 重设置的首选

产出：
  data/replay_heavy.jsonl  逐事件记录（S3 蒸馏信号的原料）
  stdout 汇总：重设置能挽回多少名次 = 蒸馏空间的量化

用法（cwd=training/）：
    python nightly_replay.py                # 全量重放
    python nightly_replay.py --limit 500    # 抽样
"""
import argparse
import json
import math
import os
import sys
import time
from collections import Counter
from pathlib import Path

from dataset import Vocab2
from infer_cpu import DecoderV2

LOG_PATH = Path(os.environ.get("APPDATA", "")) / "Rime" / "typability" / "feedback.jsonl"
OUT_FILE = Path("data") / "replay_heavy.jsonl"
CTX_HEAVY = 128   # 夜间上文长度（训练分布上限）
BEAM_HEAVY = 8
OUT_RANK = 9      # 与 M8 口径一致：列表外封顶


def is_cjk2(s):
    return len(s) >= 2 and all("\u4e00" <= ch <= "\u9fff" for ch in s)


def load_events(limit):
    """词级 select 事件：sel_text 为 2+ 汉字、input 全字母。"""
    events = []
    for line in LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get("action") != "select":
            continue
        sel_text = e.get("sel_text") or ""
        raw = (e.get("input") or "").lower()
        if not is_cjk2(sel_text) or not raw.isascii() or not raw.isalpha():
            continue
        events.append(e)
        if limit and len(events) >= limit:
            break
    return events


def rank_of(tgt, results):
    for i, cand in enumerate(results, 1):
        if cand == tgt:
            return i
    return OUT_RANK


def wilcoxon(diffs):
    d = [x for x in diffs if x != 0]
    n = len(d)
    if n == 0:
        return 0, 0.0, 1.0
    order = sorted(range(n), key=lambda i: abs(d[i]))
    ranks = [0.0] * n
    i = tie = 0
    while i < n:
        j = i
        while j + 1 < n and abs(d[order[j + 1]]) == abs(d[order[i]]):
            j += 1
        avg = (i + j) / 2 + 1
        t = j - i + 1
        tie += t ** 3 - t
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    w_plus = sum(ranks[i] for i in range(n) if d[i] > 0)
    mu = n * (n + 1) / 4
    var = n * (n + 1) * (2 * n + 1) / 24 - tie / 48
    if var <= 0:
        return n, w_plus, 1.0
    z = (w_plus - mu) / math.sqrt(var)
    return n, z, 2 * (1 - 0.5 * (1 + math.erf(abs(z) / math.sqrt(2))))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="只重放前 N 条（0=全量）")
    ap.add_argument("--prefix", default="_max320_plm", help="重设置用权重")
    args = ap.parse_args()

    events = load_events(args.limit)
    print(f"词级事件 {len(events)} 条（重设置 ctx={CTX_HEAVY} beam={BEAM_HEAVY}）")
    if not events:
        sys.exit("无事件")

    v = Vocab2("vocab2.json")
    heavy = DecoderV2(v, prefix=args.prefix)

    rows, t0 = [], time.perf_counter()
    for i, e in enumerate(events, 1):
        sel_text = e["sel_text"]
        try:
            results = heavy.beam(e.get("ctx") or "", e["input"].lower(),
                                 est_syl=max(1, len(e["input"]) // 3),
                                 beam=BEAM_HEAVY)
        except Exception:
            continue
        rank_heavy = rank_of(sel_text, results)
        # 公平口径：白天名次只数**模型自己的候选**（src=typability），
        # 混合菜单名次（sel+1，含原生词库）留作参考——原生大词库底座
        # 本来就强，混着比会把"词库的功劳"算到小模型头上。
        model_cands = [c.get("t") for c in (e.get("cands") or [])
                       if c.get("src") == "typability"]
        rank_light_model = rank_of(sel_text, model_cands)
        rows.append({
            "ctx": e.get("ctx") or "",
            "raw": e["input"].lower(),
            "out": sel_text,
            "rank_light": rank_light_model,
            "rank_menu": int(e.get("sel", 0)) + 1,
            "rank_heavy": rank_heavy,
            "heavy_top": results[0] if results else "",
        })
        if i % 200 == 0:
            print(f"  ... {i}/{len(events)} ({time.perf_counter()-t0:.0f}s)",
                  file=sys.stderr)

    # ---- 汇总 ----
    n = len(rows)
    better = sum(1 for r in rows if r["rank_heavy"] < r["rank_light"])
    worse = sum(1 for r in rows if r["rank_heavy"] > r["rank_light"])
    same = n - better - worse
    top_fixed = sum(1 for r in rows
                    if r["rank_light"] > 1 and r["rank_heavy"] == 1)
    ml, mh = (sum(r["rank_light"] for r in rows) / n,
              sum(r["rank_heavy"] for r in rows) / n)
    nl, z, p = wilcoxon([r["rank_light"] - r["rank_heavy"] for r in rows])

    print()
    print("## 夜间重放报告（重设置 vs 白天小模型，同一权重）")
    print(f"样本 {n}：重设置更好 {better} / 更差 {worse} / 持平 {same}")
    print(f"平均 rank：白天 {ml:.2f} → 重设置 {mh:.2f}")
    print(f"白天非第一、重设置能救回第一的：{top_fixed} 条"
          f"（{top_fixed/n:.1%}）← 这是蒸馏的直接目标")
    print(f"Wilcoxon：n={nl}  z={z:.2f}  p={p:.4f}"
          + ("（显著）" if p < 0.05 else "（不显著）"))

    OUT_FILE.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
        encoding="utf-8")
    print(f"\n逐事件记录 → {OUT_FILE}（S3 蒸馏信号的原料）")


if __name__ == "__main__":
    main()
