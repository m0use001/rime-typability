# 规格卡 v5 — Typability 自研键盘「严格对齐 Gboard 官方」

## 0. 基准来源
Gboard 官方视觉基准来自 **Android 模拟器自带官方 LatinIME**（com.google.android.inputmethod.latin，
Gboard 的系统前身，UI 与 Gboard 一致），设备 1080×2400 / density 420（2.625 px/dp）。
对照图：
- `D:\Uniability\Typability\.zcode\evidence\gb_light_letters.png`（官方亮色）
- `D:\Uniability\Typability\.zcode\evidence\gb_dark_letters.png`（官方暗色）

被测实现（同一构建 583a4a2，同机同分辨率）：
- `D:\Uniability\Typability\.zcode\evidence\ty_light_letters.png`
- `D:\Uniability\Typability\.zcode\evidence\ty_dark_letters.png`
- `D:\Uniability\Typability\.zcode\evidence\ty_light_symbols.png`
- `D:\Uniability\Typability\.zcode\evidence\ty_light_emoji.png`
- `D:\Uniability\Typability\.zcode\evidence\ty_light_clipboard.png`

## 1. 轨 A 规格卡（v4）
设备口径：模拟器 1080×2400 @420dpi（1dp = 2.625px）；真机 PLK110 1272×2772 @560dpi（1dp = 3.5px，宽 363.4dp）。

- **C1 色板**：键盘底（候选栏同色）亮色 `#EEEDF4` / 暗色 `#1E1F25`；键帽亮色 `#FFFFFF` / 暗色 `#33343A`；
  功能键（Shift/退格/逗号/句号）亮色 `#DDE2F9` / 暗色 `#45464F`；搜索键亮色 `#B2C5FF` 圆底 + 深蓝图标，
  暗色 `#ADC7FF` 圆底 + 深色图标。容差 ±3/255。
- **C2 键帽几何**（本轮按官方实测修正）：圆角半径 8dp（±2dp）；键帽高 46–47.6dp；
  **键间横缝 ≈5.33dp**（v3 误写为 1–2dp，本轮以官方实测为准），由此键宽 ≈35.4dp；
  行间距 12dp（官方 12.2dp）。判定口径：量第一行键帽白段的**相邻起点周期**，
  两图应同为 107px（±2px），且键帽宽 35.4dp（±1.5dp）。
- **C3 行结构**：字母页 4 行 = 10 键 / 9 键（右移 0.5–0.6 键宽，键宽与第一行等宽）/
  Shift(1.5)+7 字母+退格(1.5) / ?123+逗号+emoji+空格+句号+搜索圆键。
- **C4 底行键色**：`?123` 白底深字；逗号/句号淡蓝紫；emoji 白底；空格白底；搜索为**圆形**淡蓝底。
- **C5 候选栏**：与键盘底同色；候选为**纯文本、无药丸底**；首选加粗且字号 21sp，次选 19sp；
  候选间 1dp 竖分隔线；左端圆形工具钮（淡蓝底）、右端圆形钮（白底/暗底）。
- **C6 命中区（v3 裁定沿用）**：真机 363.4dp 宽下 10 列物理上限 → **横向 ≥36dp、纵向 ≥48dp**。
  模拟器 411dp 宽下实测键宽 ≈35.4dp、键高 46.1dp（键帽+行距合计 58dp）。
  判定口径：横向 ≥36dp 且纵向可点区域 ≥48dp（含间隙），±2dp 容差。
- **C7 hint 数字**：q1 w2 e3 r4 t5 y6 u7 i8 o9 p0，键帽右上角，10–11sp，透明度约 45%。
- **C8 页面树**：字母页 → ?123 数字符号页 → emoji 独立页 → **剪贴板面板页** → 设置页；
  最底行左侧收起键。
- **C9 交互**：长按字母弹扩展字符（中文 ü）、双击 Shift 锁大写、退格左滑删整词、候选长按删词、
  候选滑动翻页。
- **C10 禁止项**：无药丸候选、无角标数字、无自绘图标（必须 Material Icons）、无键帽拉伸变形。

## 2. 轨 B M3E 判分表
按 `references/m3e-checklist.md` 的 B1–B5 逐条判；每条结论必须带截图坐标与像素/尺寸数字。

## 3. 本轮相对 v3 的变化（逐条对应上一轮回执）
1. **C2 横缝**：v3 写「1–2dp」是我未实测的猜测，回执实测官方为 5.33dp；v4 以实测为准，
   实现改为横缝 5dp、键宽 ≈35.4dp，返工后两图键帽起点周期同为 107px。
2. **B4.3 可点目标（新增裁定）**：候选栏圆钮与底行收起钮**可见直径按官方 32dp**，
   但**命中区扩到 48dp**（双层结构：内层 32dp 可见圆 + 外层 48dp 命中区）。
   理由：官方视觉 32dp 与 M3E 可点目标 ≥48dp 直接冲突，沿用 C6 同源裁定——
   **视觉按官方、命中区按 48dp**。本轮请按「命中区 ≥48dp」判 B4.3，
   并单独注明「可见直径 32dp 与官方一致」不算视觉偏差。
3. **C8 页面树**：新增剪贴板面板页（本轮新增功能，见 `ty_light_clipboard.png`）。
4. 附带修复：暗色模式下键帽消失（composition 策略问题），本轮暗色图应正常显示键帽。

## 4. 本轮相对 v4 的变化（对应第四轮回执）
1. **C3 判定口径修正**：v4 写「第二行右移 0.5–0.6 键宽」，但官方实测偏移为 59px/键宽 94px ≈ **0.63 键宽**，
   区间本身写窄了。v5 改为**以官方对照为准**：第二行 9 键整体居中，判定三件事——
   ① 偏移量与官方差 ≤5px；② 左右边距对称（两边差 ≤3px）；③ 键宽与第一行一致（差 ≤2px）。
   实测：偏移 62px（官方 59px）、边距 73/74px（官方 71/72px）、键宽一致。
2. **暗色完整性**：上一轮发现的「暗色下内容丢失」根因是自建 inputView 在窗口重建后丢失，
   已移除自建逻辑（模拟器上真正的根因是硬件键盘设置，修正后系统正常回调 onCreateInputView），
   暗色切换后键帽/功能键/搜索键取色与官方差 0。
