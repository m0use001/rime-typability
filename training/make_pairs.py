"""语料 → 拼音/汉字对齐样本（结果写 stdout，由 shell 重定向落盘）。

把原始中文语料切成 IME 决策点形态的样本：给定「已上屏上文」+「当前段的音节序列」，
目标是对应的汉字序列。这直接对应推理时的输入输出。

用法：
    python make_pairs.py --source raw --limit 2000000 > pairs.jsonl

路径安全：脚本只【读】语料（路径是本文件内的字面量分支），不写任何文件，
输出走 stdout。统计信息走 stderr，不污染数据流。

输出每行：
    {"src": "raw", "ctx": "...", "syl": ["wo", "xiang"], "out": ["我", "想"]}
"""

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np
from pypinyin import lazy_pinyin
from zhconv import convert as zh_convert

DATA_DIR = Path(__file__).resolve().parent / "data"
SPLIT_RE = re.compile(r"[。！？；\n]+")
HAN_RE = re.compile(r"[\u4e00-\u9fff]")

SOURCES = ("raw", "wiki", "wiki_big", "wiki_full", "feedback_src", "holdout_src", "personal")


def iter_sentences(path: Path, limit_chars: int):
    """按标点切句，只保留有汉字的句子。"""
    total = 0
    buf = []
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            for sent in SPLIT_RE.split(line):
                sent = "".join(ch for ch in sent if HAN_RE.match(ch))
                if len(sent) < 4:
                    continue
                sent = zh_convert(sent, "zh-cn")  # zh 维基混有繁体，统一转简体
                buf.append(sent)
                total += len(sent)
                if total >= limit_chars:
                    break
            if total >= limit_chars:
                break
    return buf


def segment(sent, rng, min_len=2, max_len=12):
    """在句内随机取一段作为「本次输入」，返回（左文, 目标段, 右文）。"""
    n = len(sent)
    span = int(rng.integers(min_len, min(max_len, n) + 1))
    start = int(rng.integers(0, n - span + 1))
    return sent[:start], sent[start:start + span], sent[start + span:]


def resolve_corpus(source: str) -> Path:
    """source 只选分支；路径值全部是字面量。"""
    if source == "raw":
        return DATA_DIR / "raw.txt"
    if source == "wiki":
        return DATA_DIR / "wiki.txt"
    if source == "wiki_big":
        return DATA_DIR / "wiki_big.txt"
    if source == "wiki_full":
        return DATA_DIR / "wiki_full.txt"
    if source == "feedback_src":
        return DATA_DIR / "feedback_src.txt"
    if source == "holdout_src":
        return DATA_DIR / "holdout_src.txt"
    if source == "personal":
        return DATA_DIR / "personal.txt"
    raise SystemExit(f"未知 source: {source}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, choices=SOURCES)
    ap.add_argument("--limit", type=int, default=2_000_000, help="最多处理多少个汉字")
    ap.add_argument("--per-sent", type=int, default=3, help="每句采样几个决策点")
    ap.add_argument("--min-len", type=int, default=4, help="目标段最短几个字（治早停：避免短目标把 eos 训得太强）")
    ap.add_argument("--max-len", type=int, default=16)
    ap.add_argument("--ctx-max", type=int, default=64, help="上文最多保留多少字")
    ap.add_argument("--seed", type=int, default=17)
    ap.add_argument("--right-ctx", action="store_true",
                    help="记录光标右侧文本（改稿右上下文，2.0 字母级训练用）")
    args = ap.parse_args()

    corpus = resolve_corpus(args.source)
    if not corpus.exists():
        sys.exit(f"语料不存在: {corpus}")

    rng = np.random.Generator(np.random.PCG64(args.seed))
    sents = iter_sentences(corpus, args.limit)
    print(f"句子数: {len(sents)}  汉字数: {sum(len(s) for s in sents)}", file=sys.stderr)

    n = 0
    out = sys.stdout
    for sent in sents:
        for _ in range(args.per_sent):
            ctx, span, rest = segment(sent, rng, min_len=args.min_len, max_len=args.max_len)
            if not span:
                continue
            syl = lazy_pinyin(span)
            # 音节串必须与汉字一一对应，否则对齐不可靠
            if len(syl) != len(span):
                continue
            if any(len(s) == 0 for s in syl):
                continue
            rec = {
                "src": args.source,
                "ctx": ctx[-args.ctx_max:] if args.ctx_max else "",
                "syl": syl,
                "out": list(span),
            }
            if args.right_ctx:
                rec["ctx_after"] = rest[:args.ctx_max]
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            n += 1

    print(f"写出样本: {n}", file=sys.stderr)


if __name__ == "__main__":
    main()
