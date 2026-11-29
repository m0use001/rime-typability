"""构建 2.0 字母级词表（结果写 stdout，由 shell 重定向落盘）。

用法：
    python build_vocab2.py > vocab2.json

设计（docs/PLAN-2.0.md D1）：
  - 汉字表沿用 vocab.json 的 char2id（与 1.x 对照可比），末尾追加 <sep>
    作为「拼音段 | 右上下文」的分界标记；
  - 字母表 = <pad>(0) + 26 个小写字母。连续拼音不再预切分——切分交给模型；
  - 1.x 的 vocab.json / 音节路径保持原样（在线引擎还在用）。
"""

import argparse
import json
import sys

LETTERS = "abcdefghijklmnopqrstuvwxyz"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", default="data/pairs2.jsonl")
    ap.add_argument("--base-vocab", default="vocab.json")
    args = ap.parse_args()

    with open(args.base_vocab, encoding="utf-8") as f:
        old = json.load(f)
    char2id = dict(old["char2id"])
    if "<sep>" not in char2id:
        char2id["<sep>"] = len(char2id)

    letter2id = {"<pad>": 0}
    for i, c in enumerate(LETTERS):
        letter2id[c] = i + 1

    n = 0
    with open(args.pairs, encoding="utf-8") as f:
        for _ in f:
            n += 1

    vocab = {
        "char2id": char2id,
        "letter2id": letter2id,
        "meta": {
            "repr": "letters",
            "pairs": n,
            "char_size": len(char2id),
            "letter_size": len(letter2id),
        },
    }
    json.dump(vocab, sys.stdout, ensure_ascii=False)
    print(f"样本 {n}  汉字表 {len(char2id)}（沿用 1.x + <sep>）"
          f"  字母表 {len(letter2id)}", file=sys.stderr)


if __name__ == "__main__":
    main()
