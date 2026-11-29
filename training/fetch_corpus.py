"""从维基百科流式抽取中文纯文本语料（结果写 stdout，由 shell 重定向落盘）。

用法（用 hf-mirror 端点）：
    HF_ENDPOINT=https://hf-mirror.com python fetch_corpus.py --articles 3000 > data/wiki.txt

只输出含足够汉字的段落，每段一行。语料仅用于本地训练，不入库。
"""

import argparse
import os
import re
import sys

HAN_RE = re.compile(r"[\u4e00-\u9fff]")
JUNK_RE = re.compile(r"\[\d+\]|\{\{[^}]*\}\}|<[^>]+>")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--articles", type=int, default=3000)
    ap.add_argument("--min-han", type=int, default=10, help="段落至少多少个汉字才保留")
    args = ap.parse_args()

    # hf-mirror 端点必须在 import datasets 之前生效
    os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
    from datasets import load_dataset

    ds = load_dataset(
        "wikimedia/wikipedia", "20231101.zh", split="train", streaming=True
    )

    n_art = 0
    n_para = 0
    n_char = 0
    for row in ds:
        text = row.get("text", "")
        for para in text.split("\n"):
            para = JUNK_RE.sub("", para).strip()
            if para.count("\u3000"):
                para = para.replace("\u3000", "")
            han = len(HAN_RE.findall(para))
            if han < args.min_han or han < len(para) * 0.9:
                continue  # 丢弃汉字占比低的段落（表格/链接残留）
            print(para)
            n_para += 1
            n_char += han
        n_art += 1
        if n_art % 200 == 0:
            print(f"已处理 {n_art} 篇 / {n_para} 段 / {n_char} 字", file=sys.stderr)
        if n_art >= args.articles:
            break

    print(f"完成: {n_art} 篇 / {n_para} 段 / {n_char} 汉字", file=sys.stderr)


if __name__ == "__main__":
    main()
