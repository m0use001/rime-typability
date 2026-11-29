# training/ — Typability 模型训练线

模型侧唯一工作目录。所有产物（语料、权重、日志）按仓库 `.gitignore` 排除，绝不入库。

## 目标

音节条件 + 上文条件的汉字序列生成器（encoder-decoder，seq2seq）：

- 输入：`(上文 ≤64 字, 标准化无调音节序列)`
- 输出：汉字序列（自回归，beam search 取 top-k）
- 部署：ONNX，CPU 推理（RTX 5060 只用于训练/评测，见 docs 设计定稿）

## 管线

```
raw 语料 (txt)
  └─ make_pairs.py     → pairs.jsonl   {syl: [...], out: [...], ctx: [...]}
      └─ build_vocab.py → vocab.json   汉字表 + 音节表
          └─ train.py   → ckpt + 最终权重
              └─ export_onnx.py → model.onnx (encoder + decoder 两张图)
                  └─ infer_cpu.py / eval_model.py
```

## 环境

Python 3.12（系统 3.14 装不了 torch；RTX 5060 是 Blackwell sm_120，必须 cu128+）：

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe torch --index-url https://download.pytorch.org/whl/cu128
uv pip install --python .venv/Scripts/python.exe pypinyin numpy onnx onnxruntime datasets
```

验证（期望 `True` 与 `(12, 0)`）：

```powershell
.venv\Scripts\python.exe -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.get_device_capability())"
```

## 约束（承接 docs 技术方案）

- 音节归一化交给 Rime syllabifier，模型只见规范无调拼音
- 学习信号 = 加权 MLE：`w = min(log2(rank+1), 4)`，列表外 `w = λ_out`
- 推理逻辑保持薄：tokenize → ONNX → beam → top-k
- 凡进 ONNX 的必须是纯张量运算，为将来 NAR/手机端留余地
