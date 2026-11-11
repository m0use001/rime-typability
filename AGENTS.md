# AGENTS.md — Typability

## 项目定位

给 Rime/小狼毫加一个**轻量化神经网络引擎**，读上下文、且从用户日常打字行为中持续学习。
核心 loss 定义见 `README.md`：实际选中项与第一推荐项的差距 = 排序 loss；
想要的短句不在候选列表 = 更高的列表外惩罚。

**中文交流。** 用户是华南理工大学在读学生。

## 目录与规则

- `reference/` —— RubikZero 先行链路的只读参考克隆，**只看不改**。
  - 内含 `weasel/`（含 librime fork + lm_ranker 插件 + plum，已递归 init 子模块）、
    `rime-lm-ranker/`、`rime-rerank-lm-train/`。
  - 其中 `reference/weasel/librime` 已有一处本地偏差 commit：`deps/opencc` 由
    上游未推送的 pin（3c24226）改 pin 官方 `025f371`。这是修复，不要 revert。
  - 如需对照源码行为就在这里读；自研实现请另起新目录，不要污染 `reference/`。
- `engine/`、`training/`、`docs/` 等 —— 后续自研代码新增到顶层（目录随进展建立）。

## 硬规则（违反即停）

1. **个人语料绝不入库**：训练用的聊天/写作语料含个人隐私，必须 gitignore，只在本地存放；
   任何 `.jsonl/.txt` 语料、`.onnx/.ckpt` 权重、用户反馈日志都不进 git。
2. **不魔改 `reference/`**：那是上游参考的忠实快照，要改上游就在自研目录里做适配层或 fork。
3. **改动前先确认模型/插件是否装载在运行的 weasel 上**：替换 `rime.dll` 会影响当前打字，
   动手前先 `stop_service.bat` 停服务、备份，并提醒用户。
4. **不要对 `reference/` 整目录 `Remove-Item -Recurse`**（沿用全局事故约束）。

## 开工顺序

1. 读本文件 + `README.md`
2. 读 `reference/weasel/README.md`（如要复现构建）或对应 `reference/*/README.md`
3. 查最近变更：`git -C reference/weasel log --oneline -10`、本仓 `git log --oneline -10`
4. 动手前确认在哪一层：插件（C++）/ 训练（Python）/ 配置（YAML）

## 环境

- 构建：VS 2019 Build Tools + CMake 4.4.1，入口 `reference/weasel/build.bat`
  （`build.bat rime` 编译 librime + 插件产出 `rime.dll`；`build.bat weasel` 编译前端）
- 训练：系统 Python 3.14（torch 不支持），训练前另建 3.11/3.12 环境（uv/conda）
- 推理：ONNX Runtime（头文件 + `onnxruntime.dll`）
- 现行输入法：小狼毫 0.17.4 + 雾凇拼音，配置在 `%APPDATA%\Rime`

## 状态（2026-11-11）

- 阶段 0 调研完成；阶段 1 代码就位待编译；阶段 2 未开始
- 用户明确：**跳过 octagram 统计路径，直接走神经**

## ZCode 记忆

本项目记忆目录（在 D:\Uniability\Typability 工作时会自动关联）。
当前可参考全局记忆中 [[weasel-rime-ice-install]]、[[github-access-workaround]]。
