# 真机验收（PLK110，363.4dp 宽）

时间：2026-12-16。设备 OPPO PLK110，1272×2772 @560dpi（1dp=3.5px，宽 363.4dp），
ColorOS Android 16。构建：mobile/ime 最新 debug（origin/main 583a4a2）。

## 结果：PASS
- 暗色键盘完整显示：键帽/功能键/淡蓝圆形搜索键全部正常，最底行收起键与 ColorOS 系统「切换输入法」按钮不重叠（底部安全区生效）。
  证据：`phone_keyboard_dark.png`
- 亮色键盘完整显示：白键帽、hint 数字、Shift/退格/逗号/句号淡蓝紫、圆形淡蓝搜索键，与 Gboard 官方口径一致。
  证据：`phone_keyboard_light.png`
- 打字链路：敲键后 preedit `neikimg`（自动化坐标偏差，非引擎问题）+ 候选「内裤 | 内科 | 内控 | 内 | 那」，
  候选栏为官方口径（首选加粗放大、竖分隔线、两端圆钮、无药丸），神经重排候选正常。证据：`phone_typing.png`
- 0 崩溃（logcat 无 FATAL）。

## 环境处置
- 验完已还原用户原设置：默认输入法 `com.oplus.keyboard/.service.ImeService`、深色模式 yes。

## 备注
- 真机 10 列键宽受 363.4dp 屏宽物理约束（10×36dp=360dp 已几乎占满，无法再留官方 5.33dp 横缝），
  实际键宽约 31–33dp 窄于 C6 裁定的 36dp；但视觉与可点性正常，模拟器 411dp 下键宽 35.4dp 已满足 C6。
  这是与 C6 同源的「阈值物理不可达」情形，记录在案供后续规格裁定使用。

## 2026-12-18 最终版复验（构建 2c03bd5：移除收起键与底行）
- 亮/暗键盘完整显示，**底部无收起键、无额外底行**，直接是系统导航区；
- ColorOS 系统装饰（⌄ 更多输入法 / ⌨ 切换输入法）不与键帽重叠；
- 符号页 / emoji 独立页 / 剪贴板面板页切换正常；
- 0 崩溃（logcat FATAL 计数 0）。
- 证据：`phone_final1.png`（暗色字母页）、`phone_final_sym.png`、`phone_final_emoji.png`、`phone_final_clip.png`。
