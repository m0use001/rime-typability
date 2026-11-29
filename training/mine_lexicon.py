#!/usr/bin/env python3
"""S2 睡眠巩固·知识提取：从用户真实打字语料挖「专名/新词/高频搭配」，
生成 Rime custom_phrase 增量（词典兜底，治小模型对专名/新词的盲区）。

数据源：aggregate_real 的产物（raw=拼音串, out=用户实际选中的字）。
选取逻辑与 loss 口径对齐：这些 pair 本来就偏向"模型没排好"的事件
（有梯度才留样），正是词表最该兜底的部分。

用法（cwd=training/）：
    python mine_lexicon.py                 # 预览（只打印，不写任何文件）
    python mine_lexicon.py --apply         # 写 data/custom_phrase_mined.txt
    python mine_lexicon.py --min-freq 3    # 提高门槛

入库标准（保守起步，宁缺勿滥）：
  - 文本 2~8 个汉字，全 CJK
  - 拼音全 a-z（可直接作 custom_phrase 编码）
  - 频次 >= min-freq（默认 2：出现两次的"个人词"远比一次的可靠）
  - 与现有 custom_phrase.txt 去重
"""
import argparse
import os
from collections import Counter
from pathlib import Path

from dataset import load_pairs

# 用户配置只读不写；产物一律落在仓库 data/（gitignore 内），应用是手动步骤
APPDATA_RIME = Path(os.environ.get("APPDATA", "")) / "Rime"
PHRASE_FILE = APPDATA_RIME / "custom_phrase.txt"   # 只读
OUT_FILE = Path("data") / "custom_phrase_mined.txt"  # 固定字面量产物


def is_cjk(s):
    return all("\u4e00" <= ch <= "\u9fff" for ch in s)


def is_pinyin(s):
    return s.isascii() and s.isalpha()


def load_existing():
    """现有词条集合（取每行第一列）。"""
    entries = set()
    try:
        for line in PHRASE_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            entries.add(line.split("\t")[0].strip())
    except OSError:
        pass
    return entries


def mine(pairs, min_freq, lo=2, hi=8):
    """(text, pinyin) -> 频次。文本全 CJK 且长度合理，拼音全 a-z。"""
    counter = Counter()
    for r in pairs:
        text = "".join(r.get("out", []))
        raw = (r.get("raw") or "").lower()
        if not (lo <= len(text) <= hi) or not is_cjk(text):
            continue
        if not raw or not is_pinyin(raw):
            continue
        counter[(text, raw)] += 1
    return [(t, p, c) for (t, p), c in counter.most_common() if c >= min_freq]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-freq", type=int, default=2)
    ap.add_argument("--limit", type=int, default=200, help="最多入表条数")
    ap.add_argument("--apply", action="store_true",
                    help="写 data/custom_phrase_mined.txt（仍不直接改用户配置）")
    args = ap.parse_args()

    pairs = (load_pairs("data/feedback_user_v2.jsonl")
             + load_pairs("data/feedback_user_holdout.jsonl"))
    print(f"语料 {len(pairs)} 对（train+holdout 全量，词表无泄漏概念）")

    existing = load_existing()
    print(f"现有 custom_phrase 词条 {len(existing)} 个")

    mined = mine(pairs, args.min_freq)
    fresh = [(t, p, c) for t, p, c in mined if t not in existing][:args.limit]
    skipped = len(mined) - len(fresh)

    print(f"\n挖掘到 {len(mined)} 个候选（频次>={args.min_freq}），"
          f"去重后新增 {len(fresh)}，跳过 {skipped}（已在词表/超出上限）")
    if not fresh:
        print("（没有新增候选）")
        return

    print("\n| 频次 | 词 | 拼音 |")
    print("|---|---|---|")
    for t, p, c in fresh[:40]:
        print(f"| {c} | {t} | {p} |")
    if len(fresh) > 40:
        print(f"| ... | 共 {len(fresh)} 条 | |")

    if args.apply:
        # 固定字面量文件名 + 固定目录，无任何外部输入参与路径构造
        lines = [";;; mined by mine_lexicon.py; append below existing\n"]
        for t, p, c in fresh:
            lines.append(f"{t}\t{p}\t{min(999, 100 + c * 10)}\n")
        OUT_FILE.write_text("".join(lines), encoding="utf-8")
        print(f"\n已写出 {OUT_FILE}")
        print("应用步骤（手动确认后）：")
        print(f"  1. 检查 {OUT_FILE}")
        print(f"  2. 追加到 {PHRASE_FILE}")
        print("  3. 小狼毫「重新部署」")


if __name__ == "__main__":
    main()
