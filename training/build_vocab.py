"""从 pairs.jsonl 构建词表（结果写 stdout，由 shell 重定向落盘）。

用法：
    python build_vocab.py --char-size 8000 > data/vocab.json

汉字表按频次取前 N（覆盖 99.9% 日常文本）；音节表全量收录（无调拼音约 410 个）。
特殊 token 占用低位 id，训练与推理共用。
"""

import argparse
import json
import sys
from collections import Counter

# 汉字侧特殊 token（<pad>=0 方便 padding mask 直接用 id==0 判断）
CHAR_SPECIALS = ["<pad>", "<bos>", "<eos>", "<unk>"]
# 音节侧特殊 token：<sep> 分隔上文与音节
SYL_SPECIALS = ["<pad>", "<sep>", "<unk>"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", default="pairs.jsonl")
    ap.add_argument("--char-size", type=int, default=8000)
    args = ap.parse_args()

    char_cnt = Counter()
    syl_cnt = Counter()
    n = 0
    with open(args.pairs, encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            char_cnt.update(rec["out"])
            char_cnt.update(rec["ctx"])
            syl_cnt.update(rec["syl"])
            n += 1

    chars = [c for c, _ in char_cnt.most_common(args.char_size - len(CHAR_SPECIALS))]
    syls = [s for s, _ in syl_cnt.most_common()]
    vocab = {
        "char2id": {c: i for i, c in enumerate(CHAR_SPECIALS + chars)},
        "syl2id": {s: i for i, s in enumerate(SYL_SPECIALS + syls)},
        "char_specials": CHAR_SPECIALS,
        "syl_specials": SYL_SPECIALS,
        "meta": {
            "pairs": n,
            "hanzi_unique": len(char_cnt),
            "syl_unique": len(syl_cnt),
            "char_size": len(CHAR_SPECIALS) + len(chars),
            "syl_size": len(SYL_SPECIALS) + len(syls),
        },
    }
    json.dump(vocab, sys.stdout, ensure_ascii=False)
    print(file=sys.stderr)
    print(f"样本 {n}  汉字表 {vocab['meta']['char_size']}"
          f"  音节表 {vocab['meta']['syl_size']}", file=sys.stderr)


if __name__ == "__main__":
    main()
