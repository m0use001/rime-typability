# 挂键系统（model-bundle）

个人化微调 = 一个可插拔的挂键。摘掉 = 回到冻结基座；挂上 = 个人模型；导出 = 分享给别人。

## 概念

```
bundles/<name>/            <- 挂键（权威存储，文件名固定，与 prefix 无关）
    onnx_enc.onnx
    onnx_dec_init.onnx
    onnx_dec_step.onnx
    feedback.jsonl         <- 产生这个模型的打字反馈（随包分享）
    manifest.json

training/onnx_*_<name>_int8.onnx   <- 挂载时按名字派生 prefix 部署到引擎目录
engine/model_active.txt            <- 挂载点：引擎启动时读它决定加载哪套 onnx
```

- **基座** `_max320_int8`：冻结不动，摘除挂键后的回落目标。
- **挂载**：部署 bundle 的三张图到 training/（prefix = `_<name>_int8`）+ 改指针。
- **摘除**：指针指回基座 + 写暂停标志（夜间任务不再训练、不再自动挂回）。
- **生效**：指针改动需要引擎重启（`bundle.py restart` 或一键开关自带）。

## 一键操作（双击 `tools\personalization.cmd` 也行）

```cmd
tools\personalization.cmd on      :: 挂上个人挂键
tools\personalization.cmd off     :: 摘除，回基座，夜间任务暂停
tools\personalization.cmd status  :: 看当前挂了什么
tools\personalization.cmd share   :: 导出可分享的 zip
```

## 分享

```cmd
:: 我这边
python tools\bundle.py export personal            -> bundle_personal.zip
:: 对方那边
python tools\bundle.py import bundle_personal.zip --name hisname
python tools\bundle.py mount hisname
python tools\bundle.py restart
```

zip 布局固定（`onnx/onnx_enc.onnx` 等），与原机器的 prefix 无关；导入方用
`--name` 重命名，路径全部由本地校验过的名字派生，zip 内容不参与路径构造。

## 与夜间任务的关系

1. nightly 通过 gate 发布新模型 → 重启引擎 → `bundle.py capture personal`
   （把最新个人模型物化成挂键）。
2. `personalization_paused` 标志存在时，nightly 直接退出：不训练、不发布、
   不重启、不挂载——摘除状态跨天保持，直到用户 `on`/`resume`。

## 硬规则

- bundle 目录、`bundle_*.zip` 含完整个人语料与模型：gitignore，绝不入库。
- 挂载/摘除只改指针与部署副本，绝不覆盖基座 onnx 文件。
