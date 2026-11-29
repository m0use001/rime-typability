"""M6.5：三张 ONNX 图 int8 动态量化（不动底座权重，只压推理）。

用法：
    python quantize_onnx.py --prefix _max320

产物：onnx_{enc,dec_init,dec_step}{prefix}_int8.onnx。
门禁：硬集 top-1 回退 ≤1pt 才采用（eval_v2 对比 fp32/int8）。
"""

import argparse
import sys
from pathlib import Path

from onnxruntime.quantization import QuantType, quantize_dynamic


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefix", default="_max320")
    args = ap.parse_args()

    if not Path.cwd().resolve() == Path(__file__).resolve().parent:
        sys.exit("必须在 training/ 目录下运行")

    for name in ("onnx_enc", "onnx_dec_init", "onnx_dec_step"):
        src = f"{name}{args.prefix}.onnx"
        dst = f"{name}{args.prefix}_int8.onnx"
        if not Path(src).exists():
            sys.exit(f"缺图: {src}")
        print(f"量化 {src} -> {dst}", file=sys.stderr)
        quantize_dynamic(src, dst, weight_type=QuantType.QInt8)
    print("done", file=sys.stderr)


if __name__ == "__main__":
    main()
