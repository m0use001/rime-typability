"""统计音节单字频率（Viterbi 切分的先验），写 data/syl_freq.json。

从训练对里数每个音节的出现次数。Viterbi 用 log(count) 打分：
常用音节（shi/de/wo）得分高，罕音节（yo/fiao）得分低——罕音节凑出来的
错误切分（cai+yo）自然被频率地板挡掉，引擎返回空 → 回落原生候选。

用法：
    python make_syl_freq.py > data/syl_freq.json
"""

import json
import sys
from collections import Counter
from pathlib import Path

from dataset import load_pairs


def main():
    recs = load_pairs("pairs.jsonl")
    c = Counter()
    for r in recs:
        c.update(r["syl"])
    total = sum(c.values())
    out = Path("data") / "syl_freq.json"
    out.write_text(
        json.dumps({"total": total, "freq": dict(c.most_common())},
                   ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"音节种数: {len(c)}  总出现: {total}", file=sys.stderr)
    print(f"top10: {c.most_common(10)}", file=sys.stderr)


if __name__ == "__main__":
    main()
