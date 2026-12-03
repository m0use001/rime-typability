"""场景画像聚合（ROADMAP 2.9 路线 A 的分析层）。

从 feedback.jsonl 按前台 App 聚合用户实选文本，产出 data/app_profiles.json：
    {"WeChat.exe": {"电脑": 12, ...}, ...}

serving 侧（server.py apply_app_prior）用它把本 App 高频词浮到神经候选前部。
跑在 nightly（S2.5）：python app_profile.py data/feedback_raw_snapshot.jsonl

顺带产出一份歧义诊断（同拼音不同 App 选不同结果的规模）到 stderr，
回答"场景信号有没有信号"——没有差异就没有先验收益。
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

# 词至少出现这么多次才进画像（噪声地板，与 server 的 APP_MIN_COUNT 一致）
MIN_COUNT = 3
# 每 App 最多保留多少词（画像文件体量控制）
TOP_K = 300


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
        app = (ev.get("app") or "").strip()
        if not app:
            continue  # P0 之前的历史事件没有 app，跳过
        out.append(ev)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("feedback", help="feedback.jsonl（或 nightly 的快照）")
    ap.add_argument("--out", default="data/app_profiles.json")
    args = ap.parse_args()

    events = load_events(args.feedback)
    # App → 词频（select 用实选词；commit 用上屏文本——两者都是"用户在此 App 要什么"）
    prof = defaultdict(Counter)
    for ev in events:
        app = ev["app"]
        if ev.get("action") == "select" and ev.get("sel_text"):
            prof[app][ev["sel_text"]] += 1
        elif ev.get("action") == "commit" and ev.get("text"):
            prof[app][ev["text"]] += 1

    out = {}
    for app, cnt in prof.items():
        words = {w: c for w, c in cnt.most_common(TOP_K) if c >= MIN_COUNT}
        if words:
            out[app] = words

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(
        json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")

    # ---- 歧义诊断（stderr）：场景信号有没有信息量 ----
    # 同一 sel_text 的全局占比 vs 在某 App 内的占比：若几乎处处同分布，
    # 场景先验无收益；反之有。这里报告"App 特异词"的规模。
    total_by_word = Counter()
    for cnt in prof.values():
        for w, c in cnt.items():
            total_by_word[w] += c
    n_specific = 0
    for app, words in out.items():
        app_total = sum(prof[app].values())
        for w, c in words.items():
            glob_share = total_by_word[w] and c / total_by_word[w]
            # App 内占比显著高于全局占比（>2x）→ 该 App 特异用词
            if app_total and glob_share and c / app_total > 2 * glob_share:
                n_specific += 1
    apps = sorted(out, key=lambda a: -sum(out[a].values()))
    print(f"[app_profile] events={len(events)} apps={len(out)} "
          f"app-specific words={n_specific}", file=sys.stderr)
    for a in apps[:8]:
        print(f"  {a}: {sum(out[a].values())} hits, "
              f"top={list(out[a])[:5]}", file=sys.stderr)
    if not out:
        print("[app_profile] no app-tagged events yet "
              "(P0 deployed 2026-12-03, need accumulation)", file=sys.stderr)


if __name__ == "__main__":
    main()
