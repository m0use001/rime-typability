"""M7.1：真实反馈日志 → v2 训练样本 / 留出集（纯 stdout 管线）。

**语义核心（2026-11-16 修正）**：训练信号来自"用户最终留下并上屏的文本"，
而不是"用户曾经点过什么"。用户在斟酌词句时会反复试选再删——那是探索，不是
错误偏好，把试选当正样本会教模型去推用户没要的候选。

事件流重建（按时间序）：
  select A          → A 进入"待定"列表
  delete            → 最近一次 select（或与 sel_text 匹配的那个）标为斟酌，丢弃
  commit text       → 提交即事实：待定里文本出现在 commit text 中的 = 确认选择
                      （用它当时的候选排名算 rank loss）；一个都没出现 = 列表外
  commit 后又 delete 同文本 → 连上屏都撤了 → 丢弃

delete 永远不当负样本（需要 unlikelihood loss，另议），只用来剔除斟酌。

聚合规则（沿用 feedback.py 语义，输入侧换 v2 的 raw）：
- 确认选择且 rank>0 → w = min(log2(rank+1), 4)
- 指纹去重 + 1/sqrt(n) 重复衰减
- 训练/留出按指纹哈希确定性切分（可复现、互不重叠）：
  留出集 = "个性化收益"的度量轴，通用 holdout = "能力没坏"的安全轴。

用法（结果写 stdout，由 shell 重定向落盘）：
    python aggregate_real.py feedback.jsonl              > data/feedback_user_v2.jsonl
    python aggregate_real.py feedback.jsonl --split holdout > data/feedback_user_holdout.jsonl
"""

import argparse
import hashlib
import json
import math
import sys
from collections import defaultdict

W_CAP = 4.0
LAMBDA_OUT = 4.0


def select_weight(sel):
    if sel <= 0:
        return 0.0
    return min(math.log2(sel + 1), W_CAP)


def _fp(ctx, raw, target):
    h = hashlib.sha256()
    h.update(ctx.encode("utf-8"))
    h.update(raw.encode("utf-8"))
    h.update(target.encode("utf-8"))
    return h.hexdigest()


def _is_hanzi(s):
    return any("一" <= c <= "鿿" for c in s)


def _sessions(events):
    """事件流 → (确认样本列表, 统计)。会话 = 上屏为界的一段连续试选。"""
    pending = []          # 待定的 select：[{"ctx","raw","target","rank","tentative"}]
    confirmed = []        # 已确认的样本
    stats = defaultdict(int)

    for ev in events:
        action = ev.get("action")
        if action == "select":
            sel = ev.get("sel", 0)
            target = (ev.get("sel_text") or "").strip()
            raw = (ev.get("input") or "").strip().lower()
            stats["select"] += 1
            # raw 必须含字母：否则整行无可用 token（引号/标点等）→ 训练时 NaN
            if not target or not raw or not any("a" <= c <= "z" for c in raw):
                stats["skip_nonpinyin"] += 1
                continue
            pending.append({"ctx": ev.get("ctx", ""), "raw": raw,
                            "target": target, "rank": sel, "tentative": False})
        elif action == "delete":
            stats["delete"] += 1
            dtxt = (ev.get("sel_text") or "").strip()
            # 优先匹配同文本的待定选择，否则视为删除最近一次选择
            hit = None
            for p in reversed(pending):
                if dtxt and p["target"] == dtxt:
                    hit = p
                    break
            if hit is None and pending:
                hit = pending[-1]
            if hit is not None:
                hit["tentative"] = True
            # 上屏后又删同文本 → 连上屏都撤了
            for c in confirmed:
                if dtxt and c["out_text"] == dtxt:
                    c["tentative"] = True
        elif action == "commit":
            text = (ev.get("text") or "").strip()
            stats["commit"] += 1
            if not text:
                continue
            # 待定里文本出现在 commit text 中 → 候选确认
            matches = [p for p in pending
                       if (not p["tentative"]) and p["target"] and p["target"] in text]
            # 只保留"极大"匹配：试选"了"后上屏"了吗"时，"了"是"了吗"的子串，
            # 它是斟酌而不是最终选择——否则会把被否掉的候选也教给模型。
            maximal = [p for p in matches
                       if not any(q is not p and p["target"] in q["target"]
                                  for q in matches)]
            # 同一文本被反复选 → 只留最后一次
            by_text = {}
            for p in maximal:
                by_text[p["target"]] = p
            for p in by_text.values():
                confirmed.append({"ctx": p["ctx"], "raw": p["raw"],
                                  "out": list(p["target"]), "rank": p["rank"],
                                  "out_text": p["target"], "tentative": False,
                                  "kind": "select"})
            kept_texts = set(by_text.keys())
            pending = [p for p in pending if p["target"] not in kept_texts]
            # 一个都没对上 → 列表外（只认汉字，英文/数字原样上屏不算）
            if not by_text and _is_hanzi(text):
                last_raw = ""
                for p in reversed(pending):
                    last_raw = p["raw"]
                    break
                if not last_raw:
                    for c in reversed(confirmed):
                        if c["out_text"]:
                            last_raw = c["raw"]
                            break
                if last_raw and any("a" <= c <= "z" for c in last_raw):
                    stats["out_of_list"] += 1
                    confirmed.append({"ctx": "", "raw": last_raw,
                                      "out": list(text), "rank": 99,
                                      "out_text": text, "tentative": False,
                                      "kind": "out_of_list"})
        else:
            stats[action] = stats.get(action, 0) + 1

    stats["abandoned"] = len(pending)  # 试过但从未上屏（斟酌/放弃）
    return confirmed, stats


def aggregate(events):
    confirmed, stats = _sessions(events)
    groups = defaultdict(list)
    for c in confirmed:
        if c["tentative"]:
            stats["dropped_tentative"] += 1
            continue
        if c["kind"] == "out_of_list":
            w = LAMBDA_OUT
        else:
            w = select_weight(c["rank"])
        if w <= 0:
            stats["no_gradient"] += 1
            continue
        key = _fp(c["ctx"], c["raw"], "".join(c["out"]))
        groups[key].append({"ctx": c["ctx"], "raw": c["raw"],
                             "out": list(c["out"]), "w": w, "tag": "user"})
    samples = []
    for items in groups.values():
        s = dict(items[0])
        s["w"] = items[0]["w"] / math.sqrt(len(items))
        samples.append(s)
    stats["samples"] = len(samples)
    return samples, stats


def split_samples(samples, holdout_ratio):
    """按指纹哈希确定性切分：同样的输入永远得到同样的切分。"""
    train, holdout = [], []
    for s in samples:
        h = int(hashlib.sha256(
            (s["ctx"] + "|" + s["raw"] + "|" + "".join(s["out"])).encode("utf-8")
        ).hexdigest()[:8], 16)
        if (h % 100) < int(holdout_ratio * 100):
            holdout.append(s)
        else:
            train.append(s)
    return train, holdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log", help="logger jsonl 路径")
    ap.add_argument("--min-w", type=float, default=0.05,
                    help="低于此权重的样本丢弃")
    ap.add_argument("--holdout-ratio", type=float, default=0.15,
                    help="留出比例（按指纹哈希确定性切分）")
    ap.add_argument("--split", choices=("train", "holdout"), default="train",
                    help="输出训练部分还是留出部分")
    args = ap.parse_args()

    events = []
    with open(args.log, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    pass  # 半行（崩溃/并发残留）跳过
    events.sort(key=lambda e: e.get("ts", 0))

    samples, stats = aggregate(events)
    kept = [s for s in samples if s["w"] >= args.min_w]
    train, holdout = split_samples(kept, args.holdout_ratio)
    out = train if args.split == "train" else holdout
    for s in out:
        print(json.dumps(s, ensure_ascii=False))
    print(f"事件 {len(events)}  {dict(stats)}  训练 {len(train)}  "
          f"留出 {len(holdout)}  输出[{args.split}] {len(out)}", file=sys.stderr)


if __name__ == "__main__":
    main()
