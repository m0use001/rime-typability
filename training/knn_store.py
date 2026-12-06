"""kNN 用户记忆库（ROADMAP 2.2）：零重训的"相似召回"。

从 feedback 的 select 事件抽 (input 拼音, sel_text 实选词, ctx 左上文) 三元组，
聚合成 data/knn_store.json：
    {"<拼音串>": [{"t": 候选, "n": 次数, "x": 最近一次左上下文(尾 24 字)}]}

serving 侧（server.py knn_lookup）在当前 (ctx, input) 下查表：
  - 拼音精确匹配（同输入的历史实选 → 该词对这个输入合法）
  - ctx 重叠（公共后缀长）决定强/弱信号
模型管风格，kNN 管记忆：beam 不出的新词/人名/项目术语，打过两次就能进
候选列表（M8 数据：命中@1 仅 10.5%，缺知识不缺排序——这是补知识的路）。

隐私：库 = 用户自己的历史，data/ 下 gitignored，全本地。
nightly S2.5 一起跑；也可手动：python knn_store.py <feedback.jsonl>
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

TOP_K = 6      # 每个 input 最多记几条文本（高频头部记忆最可靠）
MIN_N = 2      # 进库最低次数：打一次可能是误选，两次才算记忆
CTX_TAIL = 24  # 存左上下文尾部（公共后缀比对的原料）


def events_to_triples(events):
    """feedback 事件 -> [(input, sel_text, ctx尾)]，只留 select+汉字文本。"""
    out = []
    for ev in events:
        if ev.get("action") != "select":
            continue
        text = (ev.get("sel_text") or "").strip()
        # 与 serving 同构归一化：只留 a-z（撇号/原始输入差异会让键查不中）
        inp = "".join(ch for ch in (ev.get("input") or "").lower()
                      if "a" <= ch <= "z")
        if not text or len(inp) < 2:
            continue
        if not any("\u4e00" <= ch <= "\u9fff" for ch in text):
            continue  # emoji/符号是附带物，不做记忆
        out.append((inp, text, (ev.get("ctx") or "")[-CTX_TAIL:]))
    return out


def build_store(events):
    """feedback 事件列表 -> store dict。main 与 replay 共用，保证口径一致。"""
    triples = events_to_triples(events)
    counts = defaultdict(Counter)
    last_ctx = {}
    for inp, text, ctx in triples:
        counts[inp][text] += 1
        last_ctx[(inp, text)] = ctx
    store = {}
    for inp, cnt in counts.items():
        items = [{"t": t, "n": n, "x": last_ctx[(inp, t)]}
                 for t, n in cnt.most_common(TOP_K) if n >= MIN_N]
        if items:
            store[inp] = items
    return store


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("feedback")
    ap.add_argument("--out", default="data/knn_store.json")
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

    store = build_store(events)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(
        json.dumps(store, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8")

    n_texts = sum(len(v) for v in store.values())
    print(f"[knn_store] events={len(events)} inputs={len(store)} "
          f"entries={n_texts}", file=sys.stderr)


if __name__ == "__main__":
    main()
