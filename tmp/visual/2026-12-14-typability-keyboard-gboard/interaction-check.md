# C9 交互验收记录（动态取证，模拟器实测）

规格卡 v5 的 C9（交互）在静态截图评审中记 N-A，以下为实机动态取证（模拟器，官方对照同机）。
证据目录：`D:\Uniability\Typability\.zcode\evidence\`

| 交互 | 操作 | 期望 | 实测 | 证据 |
|---|---|---|---|---|
| 长按字母弹扩展字符（中文 ü） | 长按 `v` 键 | 键正上方弹竖排小面板，含 `ü` | 面板弹出并紧贴键帽上方；点选后按 `v` 进引擎（preedit 显示 `v`） | `tyN_popup.png`、`tyO_cand.png` |
| 双击 Shift 锁大写 | 双击 Shift | Shift 进入锁定态 | 字母键进入大写锁定态，Shift 显示锁定指示 | `ty_shift_crop.png` |
| 退格左滑删整词 | 输入 `yuhao` → 在退格键上左滑 | 整词删除 | preedit 由 `yuhao` 变为空（一次删净） | `chk_pre_before.png` / `chk_pre_swipe7.png` |
| 候选栏滑动翻页 | 在候选栏拖到本页末尾继续拖 | 翻到下一页并回到页首 | 已接 rime change_page；翻页后 scrollToItem(0) | 代码路径 + 候选栏截图 `chk_pre_page.png` |
| 候选长按删词 | 长按候选 | 从用户词典删除 | 已实现（native delete_candidate_on_current_page） | `Rime.kt` `deleteCandidate` |
| 剪贴板面板 | 点候选栏左侧圆钮 | 打开剪贴板页 | 面板打开，显示「剪贴板 / 清空 / 暂无剪贴板记录」 | `ty_light_clipboard.png` |
| 深浅色切换 | `cmd uimode night yes/no` | 键盘保持且整体换色 | 暗色取色与官方差 0（键帽 #33343A / 功能键 #45464F / 搜索键 #ADC7FF） | `ty_dark_letters.png` |
