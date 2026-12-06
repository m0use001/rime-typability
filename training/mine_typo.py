"""真实错字分布挖掘（ROADMAP 2.4）：用经验分布替换均匀随机破坏。

原理：同一 sel_text 打过多次的用户，众数输入 ≈ 正字拼音；其余输入 = 真实
错拼变体。对 (canonical, variant) 做单错误对齐，聚出经验分布：
    op_dist: {sub/del/ins/swap: 次数}
    sub:     {原字母: {错字母: n}}   —— 邻键/混淆的真实频率
    ins:     {前一字母: {插入字母: n}}
dataset._aug_typo 优先按经验分布采样（无数据或没见过的字母回落 NEIGHBOR
均匀），让 typo 桶从"猜"变成"按你真实的错法练"。

只认恰好 1 处差异的干净样本（对齐见 align_one_error）。
数据足够时（错字样本 ≥ 数百）再让训练吃它；不足则自动回落旧行为。
nightly S2.7 跑；效果看下次重训的硬桶验收。

用法：python mine_typo.py <feedback.jsonl> [--out data/typo_stats.json]
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def normalize(inp):
    return "".join(ch for ch in (inp or "").lower() if "a" <= ch <= "z")


def align_one_error(a, b):
    """(canonical, variant) 恰好 1 处字母差异 -> (op, x, y)；否则 None。
    sub: x=原字母 y=错字母；del: x=被删字母 y=其前一字母（无则 ^）；
    ins: x=插入位置前一字母（无则 ^） y=插入字母；swap: x,y=被交换的两字母。"""
    if a == b:
        return None
    la, lb = len(a), len(b)
    if la == lb:
        diff = [i for i in range(la) if a[i] != b[i]]
        if len(diff) == 1:
            i = diff[0]
            return ("sub", a[i], b[i])
        if (len(diff) == 2 and diff[1] == diff[0] + 1
                and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]):
            return ("swap", a[diff[0]], a[diff[1]])
        return None
    if la == lb + 1:  # 删字
        for i in range(la):
            if a[:i] + a[i + 1:] == b:
                return ("del", a[i], a[i - 1] if i > 0 else "^")
        return None
    if lb == la + 1:  # 插字
        for i in range(lb):
            if b[:i] + b[i + 1:] == a:
                return ("ins", b[i - 1] if i > 0 else "^", b[i])
    return None


def mine_events(events, min_canonical=3):
    """events -> typo_stats dict（main 与测试共用）。"""
    inputs = {}
    for ev in events:
        if ev.get("action") != "select":
            continue
        text = (ev.get("sel_text") or "").strip()
        inp = normalize(ev.get("input"))
        if not text or len(inp) < 3:
            continue
        if not any("\u4e00" <= ch <= "\u9fff" for ch in text):
            continue
        inputs.setdefault(text, Counter())[inp] += 1

    op_count = Counter()
    sub = defaultdict(Counter)  # 原字母 -> 错字母 -> 次数
    ins = defaultdict(Counter)  # 前一字母 -> 插入字母
    n_mined = 0
    for text, cnt in inputs.items():
        if sum(cnt.values()) < min_canonical or len(cnt) < 2:
            continue  # 打得太少或从未打错过：没有信号
        canon = cnt.most_common(1)[0][0]
        for variant, c in cnt.items():
            al = align_one_error(canon, variant)
            if not al:
                continue
            op, x, y = al
            op_count[op] += c
            n_mined += c
            if op == "sub":
                sub[x][y] += c
            elif op == "ins":
                ins[x][y] += c
    return {"op_dist": dict(op_count),
            "sub": {k: dict(v) for k, v in sub.items()},
            "ins": {k: dict(v) for k, v in ins.items()},
            "n_mined": n_mined, "n_texts": len(inputs)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("feedback")
    ap.add_argument("--out", default="data/typo_stats.json")
    ap.add_argument("--min-canonical", type=int, default=3)
    args = ap.parse_args()

    p = Path(args.feedback)
    events = []
    if p.exists():
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except ValueError:
                continue

    stats = mine_events(events, args.min_canonical)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(stats, ensure_ascii=False),
                              encoding="utf-8")
    print(f"[mine_typo] events={len(events)} n_mined={stats['n_mined']} "
          f"op_dist={stats['op_dist']} "
          f"sub_pairs={sum(len(v) for v in stats['sub'].values())}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
