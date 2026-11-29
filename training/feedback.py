"""反馈日志 schema 与聚合（M3 数据面）。

一条日志 = 一个决策点（docs 技术方案的定义）：

    {"ts": 1731470000, "platform": "win", "app": "WeChat",
     "ctx": "今天很累", "syl": ["wo", "xiang", "chi", "fan"],
     "cands": [{"t": "我想吃饭", "s": -0.5, "src": "neural"}, ...],
     "sel": 0, "action": "select"}

动作语义与训练权重：
- select   选中 cands[sel]。sel=0 → 无梯度（模型已对，防自激）；
           sel>0 → w = min(log2(sel+1), 4)
- out_of_list   想要的串不在候选（真实日志里由聚合器从「连续单字 select」
           推断；模拟器直接产出），目标串记在 target，w = LAMBDA_OUT
- delete / esc  硬负样本，M3 仅记录不训练（负样本需要 unlikelihood loss，TODO）

聚合规则：
- 同一 (ctx, syl, target) 指纹去重，重复 n 次权重乘 1/sqrt(n)（防刷权重）
- 输出训练样本 {"ctx", "syl", "out", "w"}
"""

import hashlib
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

LAMBDA_OUT = 4.0   # 列表外权重（比最深的 rank 权重高一档）
W_CAP = 4.0        # rank 权重封顶（sel 排得再后面也就这么多）


def load_events(path):
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line:
            yield json.loads(line)


def select_weight(sel: int) -> float:
    """选中项排名 → 训练权重。sel=0（第一候选）无梯度。"""
    if sel <= 0:
        return 0.0
    return min(math.log2(sel + 1), W_CAP)


def _fingerprint(ctx, syl, target):
    h = hashlib.sha256()
    h.update(ctx.encode("utf-8"))
    h.update("|".join(syl).encode("utf-8"))
    h.update(target.encode("utf-8"))
    return h.hexdigest()


def events_to_samples(events, lambda_out: float = LAMBDA_OUT):
    """事件流 → 去重加权训练样本。"""
    groups = defaultdict(list)
    for ev in events:
        action = ev.get("action")
        if action == "select":
            cands = ev.get("cands") or []
            sel = ev.get("sel", 0)
            if sel >= len(cands):
                continue
            target = cands[sel]["t"]
            w = select_weight(sel)
        elif action == "out_of_list":
            target = ev.get("target", "")
            w = lambda_out
        else:
            continue  # delete/esc 暂不训练
        if not target or w <= 0:
            continue
        fp = _fingerprint(ev.get("ctx", ""), ev.get("syl") or [], target)
        groups[fp].append({"ctx": ev.get("ctx", ""), "syl": ev["syl"],
                           "out": list(target), "w": w})

    samples = []
    for items in groups.values():
        rep = len(items)
        s = dict(items[0])
        s["w"] = items[0]["w"] / math.sqrt(rep)  # 重复衰减
        samples.append(s)
    return samples


def load_samples(path, lambda_out: float = LAMBDA_OUT):
    return events_to_samples(load_events(path), lambda_out)


if __name__ == "__main__":
    # 聚合统计（stdout），用于人工核对日志质量
    path = sys.argv[1] if len(sys.argv) > 1 else "data/feedback.jsonl"
    evs = list(load_events(path))
    samples = events_to_samples(evs)
    n_sel = sum(1 for e in evs if e.get("action") == "select")
    n_out = sum(1 for e in evs if e.get("action") == "out_of_list")
    n_pos = sum(1 for e in evs if e.get("action") == "select" and e.get("sel", 0) == 0)
    ranks = [e["sel"] for e in evs if e.get("action") == "select" and e.get("sel", 0) > 0]
    print(f"事件 {len(evs)}  select {n_sel}（其中 top-1 直接命中 {n_pos}）  "
          f"列表外 {n_out}", file=sys.stderr)
    if ranks:
        print(f"非零排名均值 {sum(ranks)/len(ranks):.2f}", file=sys.stderr)
    print(f"去重后训练样本 {samples and len(samples)}", file=sys.stderr)
    for s in samples[:5]:
        print(json.dumps(s, ensure_ascii=False))
