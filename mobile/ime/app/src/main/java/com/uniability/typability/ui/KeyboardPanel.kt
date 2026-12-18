package com.uniability.typability.ui

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.Backspace
import androidx.compose.material.icons.automirrored.filled.KeyboardReturn
import androidx.compose.material.icons.filled.ArrowUpward
import androidx.compose.material.icons.filled.ContentPaste
import androidx.compose.material.icons.filled.EmojiEmotions
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.boundsInRoot
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.zIndex
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay

/** 键盘页：字母 / 符号（分类 tab）/ emoji（独立页）/ 剪贴板 / 编辑（光标与剪贴板动作）。 */
enum class KbPage { Letters, Symbols, Emoji, Clipboard, Edit }

/** 剪贴板条目（UI 层用，服务层从 ClipboardHistory 转换而来）。 */
data class ClipboardItem(val text: String, val time: Long)

/** 长按字母弹出的扩展字符（Gboard：长按 u 出 ü，长按 e 出 é…）。 */
private val AccentMap: Map<Char, List<String>> = mapOf(
    'v' to listOf("ü"),
    'u' to listOf("ù", "ú", "û", "ü"),
    'i' to listOf("ì", "í", "î", "ï"),
    'o' to listOf("ò", "ó", "ô", "ö"),
    'e' to listOf("è", "é", "ê", "ë"),
    'a' to listOf("à", "á", "â", "ä"),
    'n' to listOf("ñ"),
    'c' to listOf("ç"),
)

/** 长按扩展弹层的状态：字符 + 候选项 + 锚点（键帽在 root 里的位置）。 */
private data class AccentPopup(
    val items: List<String>,
    val anchor: Rect,
)

/**
 * 键盘面板。视觉严格对齐 Gboard 官方（模拟器 LatinIME 实机采样）：
 *   - 键盘底与候选栏同色，候选是纯文本 + 竖分隔线（官方无药丸底）
 *   - 键帽纯白 / 暗色 #33343A，功能键淡蓝紫 / 暗色 #45464F
 *   - 字母键右上角 hint 数字（q1 w2 …）
 *   - 底行：?123 · 逗号 · emoji · 空格 · 句号 · 圆形搜索键
 *   - 最底行左侧收起键（官方 chevron-down）
 *
 * 交互对齐官方：
 *   - 双击 Shift 锁定大写
 *   - 长按字母弹扩展字符（中文 ü / 英文变音）
 *   - 退格键左滑删整词，长按连续删
 *   - 候选长按删词、候选可滑动翻页
 *   - 页面树：字母页 → 数字符号页 → emoji 独立页 → 剪贴板编辑页 → 设置页
 */
@Composable
fun KeyboardPanel(
    preedit: String,
    candidates: List<String>,
    comments: List<String>,
    ascii: Boolean,
    shiftOn: Boolean,
    shiftLocked: Boolean = false,
    page: KbPage,
    symTab: Int,
    safeBottomPx: Int = 0,
    onChar: (Char, Boolean) -> Unit,
    onText: (String) -> Unit,
    onBackspace: () -> Unit,
    onBackspaceWord: () -> Unit = {},
    onEnter: () -> Unit,
    onSpace: () -> Unit,
    onToggleAscii: () -> Unit,
    onToggleShift: () -> Unit,
    onLockShift: () -> Unit = {},
    onGotoPage: (KbPage) -> Unit,
    onBack: () -> Unit = {},
    onSymTab: (Int) -> Unit,
    onSelectCandidate: (Int) -> Unit,
    onLongSelectCandidate: (Int) -> Unit,
    onPageCandidates: (Boolean) -> Unit,
    onEditKey: (String) -> Unit,
    clipboardItems: List<ClipboardItem> = emptyList(),
    onPasteClipboard: (String) -> Unit = {},
    onClearClipboard: () -> Unit = {},
    enterLabel: String = "换行",
    onOpenSettings: () -> Unit = {},
) {
    val haptics = LocalHapticFeedback.current
    val tokens = LocalKeyboardTokens.current
    var accentPopup by remember { mutableStateOf<AccentPopup?>(null) }

    Box(Modifier.fillMaxWidth()) {
        Column(
            Modifier
                .fillMaxWidth()
                .padding(bottom = maxOf(T.KeySafeBottom, safeBottomPx.toDp().coerceAtMost(T.KeySafeMax)))
                .background(tokens.keyboardBg)
        ) {
            if (preedit.isNotEmpty()) PreeditRow(preedit)
            CandidateRow(
                candidates = candidates,
                onSelect = {
                    haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                    onSelectCandidate(it)
                },
                onLongSelect = {
                    haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                    onLongSelectCandidate(it)
                },
                onPage = onPageCandidates,
                onOpenEdit = { onGotoPage(KbPage.Clipboard) },
                onOpenSettings = onOpenSettings,
            )
            // 二级页统一返回条：← 返回上一级 + 页面标题（官方页面树一致）
            if (page != KbPage.Letters) {
                PageHeader(
                    title = when (page) {
                        KbPage.Symbols -> "符号"
                        KbPage.Emoji -> "Emoji"
                        KbPage.Clipboard -> "剪贴板"
                        KbPage.Edit -> "编辑"
                        else -> ""
                    },
                    onBack = onBack,
                    trailing = if (page == KbPage.Clipboard) {
                        {
                            Text(
                                "清空",
                                fontSize = 13.sp,
                                color = tokens.candidateFg.copy(alpha = 0.7f),
                                modifier = Modifier.clickable { onClearClipboard() },
                            )
                        }
                    } else null,
                )
            }
            when (page) {
                KbPage.Letters -> LettersGrid(
                    ascii = ascii,
                    shiftOn = shiftOn || shiftLocked,
                    shiftLocked = shiftLocked,
                    onChar = onChar,
                    onBackspace = onBackspace,
                    onBackspaceWord = onBackspaceWord,
                    onEnter = onEnter,
                    onSpace = onSpace,
                    onToggleAscii = onToggleAscii,
                    onToggleShift = onToggleShift,
                    onLockShift = onLockShift,
                    onGotoPage = onGotoPage,
                    enterLabel = enterLabel,
                    onAnchor = { c, items, rect ->
                        accentPopup = if (items.isEmpty()) null else AccentPopup(items, rect)
                    },
                    onText = onText,
                )
                KbPage.Symbols -> SymbolsGrid(symTab, onText, onBackspace, onEnter, onSpace,
                    onGotoPage, onSymTab, enterLabel)
                KbPage.Emoji -> EmojiGrid(symTab, onText, onBackspace, onEnter, onSpace,
                    onGotoPage, onSymTab, enterLabel)
                KbPage.Clipboard -> ClipboardGrid(
                    items = clipboardItems,
                    onPaste = onPasteClipboard,
                    onClear = onClearClipboard,
                    onGotoPage = onGotoPage,
                    onSpace = onSpace,
                    onEnter = onEnter,
                    enterLabel = enterLabel,
                )
                KbPage.Edit -> EditGrid(onEditKey, onBackspace, onEnter, onGotoPage, enterLabel,
                    onOpenSettings)
            }
        }
        accentPopup?.let { popup ->
            AccentPopupLayer(
                popup = popup,
                onPick = {
                    onText(it)
                    accentPopup = null
                },
                onDismiss = { accentPopup = null },
            )
        }
    }
}

// ---------------------------------------------------------------------------
// 候选区
// ---------------------------------------------------------------------------

/** 拼音编码行：无分隔线、左对齐、正文色（官方口径：编码不是主角）。 */
@Composable
private fun PreeditRow(preedit: String) {
    val tokens = LocalKeyboardTokens.current
    Box(
        Modifier
            .fillMaxWidth()
            .height(38.dp)
            .padding(horizontal = 16.dp),
        contentAlignment = Alignment.CenterStart,
    ) {
        Text(
            text = preedit,
            style = T.TypePreedit.copy(color = tokens.candidateFg),
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
        )
    }
}

/**
 * 候选栏（官方口径）：
 *   左侧圆形工具钮 + 纯文本候选（首选加粗放大）+ 竖分隔线 + 右侧圆形设置钮。
 *   官方候选没有药丸底色，所以这里也不画底色块。
 */
@Composable
private fun CandidateRow(
    candidates: List<String>,
    onSelect: (Int) -> Unit,
    onLongSelect: (Int) -> Unit,
    onPage: (Boolean) -> Unit,
    onOpenEdit: () -> Unit,
    onOpenSettings: () -> Unit,
) {
    val tokens = LocalKeyboardTokens.current
    val listState = rememberLazyListState()
    // 候选翻页：官方中文版候选栏右端有翻页箭头，滑动也能滚（不劫持 LazyRow 的手势，
    // 否则未达翻页阈值时既不翻页又拦掉原生滚动，候选栏会彻底卡住）。
    LaunchedEffect(candidates) {
        listState.scrollToItem(0)
    }
    Row(
        Modifier
            .fillMaxWidth()
            .height(T.CandidateHeight),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        RoundToolButton(
            icon = Icons.Filled.ContentPaste,
            description = "剪贴板与编辑",
            background = tokens.toolBg,
            foreground = tokens.toolFg,
            onClick = onOpenEdit,
        )
        // 候选区：用普通 Row + horizontalScroll（不用 LazyRow：LazyRow 的 weight 会把右端
        // 的翻页/设置按钮挤出屏幕）。内容不满一屏时靠箭头翻页，满屏时也能横向滚动。
        val scrollState = rememberScrollState()
        Row(
            Modifier
                .weight(1f)
                .horizontalScroll(scrollState),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            candidates.forEachIndexed { index, text ->
                val first = index == 0
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (index > 0) {
                        Box(
                            Modifier
                                .width(1.dp)
                                .height(20.dp)
                                .background(tokens.candidateDivider.copy(alpha = 0.35f))
                        )
                    }
                    Text(
                        text = text,
                        style = if (first) T.TypeCandidateFirst else T.TypeCandidate,
                        color = tokens.candidateFg,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier
                            .pointerInput(Unit) {
                                // 候选滑动翻页（Gboard：横向滑动切候选页）。
                                // 手势挂在候选项自身上：候选常常不满一屏，滚动容器不会滚动，
                                // 挂在容器上会与滚动竞争并把滚动一起卡死。
                                var total = 0f
                                detectHorizontalDragGestures(
                                    onDragStart = { total = 0f },
                                    onHorizontalDrag = { change, amount ->
                                        total += amount
                                        if (total < -40f) {
                                            total = 0f
                                            onPage(false)      // 左滑 → 下一页
                                            change.consume()
                                        } else if (total > 40f) {
                                            total = 0f
                                            onPage(true)       // 右滑 → 上一页
                                            change.consume()
                                        }
                                    },
                                )
                            }
                            .combinedClickable(
                                onClick = { onSelect(index) },
                                onLongClick = { onLongSelect(index) },  // 长按删除用户词
                            )
                            .padding(horizontal = 10.dp, vertical = 6.dp),
                    )
                }
            }
        }
        // 翻页箭头（官方中文版候选栏右端就是这一个「>」）
        PageArrowButton(onClick = { onPage(false) })
        RoundToolButton(
            icon = Icons.Filled.Settings,
            description = "设置",
            background = tokens.micBg,
            foreground = tokens.micFg,
            onClick = onOpenSettings,
        )
    }
}

/**
 * 候选栏两端的圆形按钮。
 * 视觉直径按官方 32dp；命中区扩到 48dp（M3E 可点目标下限），两者用内外两层实现。
 */
@Composable
private fun RoundToolButton(
    icon: ImageVector,
    description: String,
    background: Color,
    foreground: Color,
    onClick: () -> Unit,
) {
    Box(
        Modifier
            .size(T.TargetSize)
            .clip(CircleShape)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Box(
            Modifier
                .size(T.ToolButtonSize)
                .clip(CircleShape)
                .background(background),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                icon,
                contentDescription = description,
                tint = foreground,
                modifier = Modifier.size(18.dp),
            )
        }
    }
}

/** 二级页统一返回条：← 返回上一级 + 标题 + 可选右侧操作。 */
@Composable
private fun PageHeader(
    title: String,
    onBack: () -> Unit,
    trailing: (@Composable () -> Unit)? = null,
) {
    val tokens = LocalKeyboardTokens.current
    Row(
        Modifier
            .fillMaxWidth()
            .height(36.dp)
            .padding(horizontal = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            Modifier
                .size(T.TargetSize)
                .clip(CircleShape)
                .clickable(onClick = onBack),
            contentAlignment = Alignment.Center,
        ) {
            Icon(
                Icons.AutoMirrored.Filled.ArrowBack,
                contentDescription = "返回",
                tint = tokens.candidateFg,
                modifier = Modifier.size(20.dp),
            )
        }
        Text(
            title,
            fontSize = 14.sp,
            color = MaterialTheme.colorScheme.primary,
            fontWeight = androidx.compose.ui.text.font.FontWeight.SemiBold,
        )
        Box(Modifier.weight(1f))
        trailing?.invoke()
    }
}

/** 候选翻页箭头（文字渲染，48dp 命中区）。 */
@Composable
private fun PageArrowButton(onClick: () -> Unit) {
    val tokens = LocalKeyboardTokens.current
    Box(
        Modifier
            .size(T.TargetSize)
            .clip(CircleShape)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = "›",
            fontSize = 26.sp,
            color = tokens.candidateFg.copy(alpha = 0.75f),
        )
    }
}

/** 长按字母弹出的扩展字符层（官方：键帽正上方的竖排小面板）。 */
@Composable
private fun AccentPopupLayer(
    popup: AccentPopup,
    onPick: (String) -> Unit,
    onDismiss: () -> Unit,
) {
    val tokens = LocalKeyboardTokens.current
    val density = LocalDensity.current
    val itemHeight = 34.dp
    val panelHeightPx = with(density) { (itemHeight * popup.items.size + 8.dp).toPx() }
    val below = popup.anchor.top < panelHeightPx
    val yPx = if (below) popup.anchor.bottom else popup.anchor.top - panelHeightPx
    Column(
        Modifier
            .zIndex(2f)
            .offset {
                IntOffset(
                    (popup.anchor.center.x - with(density) { 20.dp.toPx() }).toInt(),
                    yPx.toInt(),
                )
            }
            .clip(T.ShapeKey)
            .background(tokens.keyBg)
            .clickable(
                interactionSource = remember { MutableInteractionSource() },
                indication = null,
                onClick = { onDismiss() },
            )
            .padding(vertical = 4.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        popup.items.forEach { ch ->
            Box(
                Modifier
                    .size(width = 40.dp, height = itemHeight)
                    .clickable { onPick(ch) },
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    ch,
                    fontSize = 18.sp,
                    color = tokens.keyFg,
                    maxLines = 1,
                )
            }
        }
    }
}

// ---------------------------------------------------------------------------
// 键帽（支持长按连发 + 图标 + hint 数字 + 可选圆角）
// ---------------------------------------------------------------------------

@Composable
private fun KeyCap(
    label: String,
    background: Color,
    foreground: Color,
    modifier: Modifier = Modifier,
    small: Boolean = false,
    icon: ImageVector? = null,
    hint: String? = null,
    shape: androidx.compose.ui.graphics.Shape = T.ShapeKey,
    fontSize: androidx.compose.ui.unit.TextUnit? = null,
    onRepeat: (() -> Unit)? = null,
    onLongClick: (() -> Unit)? = null,
    onLongPress: ((Rect) -> Unit)? = null,
    onSwipeLeft: (() -> Unit)? = null,
    onAnchor: ((Rect) -> Unit)? = null,
    onClick: () -> Unit,
) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    var bounds by remember { mutableStateOf(Rect.Zero) }
    // 每次敲键的触感反馈（官方手感：轻震）
    val view = androidx.compose.ui.platform.LocalView.current
    val scale by animateFloatAsState(
        if (pressed) 0.94f else 1f, Motion.emphasized, label = "keyScale",
    )
    // 长按连发（退格等）
    if (onRepeat != null) {
        LaunchedEffect(pressed) {
            if (pressed) {
                delay(400)
                while (pressed) {
                    onRepeat()
                    delay(60)
                }
            }
        }
    }
    var swipeLeft = false
    var suppressClick = false
    Box(
        modifier = modifier
            .height(T.KeyHeight)
            .scale(scale)
            .clip(shape)
            .background(background)
            .then(
                if (onSwipeLeft != null) {
                    Modifier.pointerInput(Unit) {
                        var acc = 0f
                        var fired = false
                        detectDragGestures(
                            onDragStart = { acc = 0f; fired = false },
                            onDrag = { change, amount ->
                                acc += amount.x
                                // 向左滑超过阈值即删整词（Gboard 手势），并吞掉本次点击
                                if (!fired && acc < -30f) {
                                    fired = true
                                    suppressClick = true
                                    onSwipeLeft()
                                }
                                change.consume()
                            },
                        )
                    }
                } else Modifier
            )
            .combinedClickable(
                interactionSource = interaction,
                indication = null,
                onClick = {
                    // 敲键触感：KEYBOARD_TAP（Android 12+ 的键盘触感，与官方一致）
                    view.performHapticFeedback(
                        android.view.HapticFeedbackConstants.KEYBOARD_TAP,
                        android.view.HapticFeedbackConstants.FLAG_IGNORE_GLOBAL_SETTING
                    )
                    if (!suppressClick) onClick()
                },
                onLongClick = {
                    if (onLongPress != null) onLongPress(bounds) else onLongClick?.invoke()
                },
            )
            .then(
                if (onAnchor != null) {
                    Modifier.onGloballyPositioned {
                        bounds = it.boundsInRoot()
                        onAnchor(bounds)
                    }
                } else Modifier.onGloballyPositioned { bounds = it.boundsInRoot() }
            )
            .padding(horizontal = 2.dp),
        contentAlignment = Alignment.Center,
    ) {
        if (icon != null) {
            Icon(icon, contentDescription = label, tint = foreground,
                modifier = Modifier.size(if (small) 18.dp else 22.dp))
        } else {
            Text(
                text = label,
                style = (if (small) T.TypeKeySmall else T.TypeKey).copy(color = foreground),
                fontSize = fontSize ?: (if (small) 13.sp else 21.sp),
                textAlign = TextAlign.Center,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
        // 右上角 hint 数字（官方 q1 w2 …）
        if (hint != null) {
            Text(
                text = hint,
                style = T.TypeHint.copy(color = foreground.copy(alpha = 0.45f)),
                modifier = Modifier
                    .align(Alignment.TopEnd)
                    .padding(top = 3.dp, end = 4.dp),
            )
        }
    }
}

/** Shift 键：单击切换、双击锁定大写（官方手势）。 */
@Composable
private fun ShiftKeyCap(
    shiftOn: Boolean,
    shiftLocked: Boolean,
    background: Color,
    foreground: Color,
    modifier: Modifier = Modifier,
    onToggle: () -> Unit,
    onLock: () -> Unit,
) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val scale by animateFloatAsState(
        if (pressed) 0.94f else 1f, Motion.emphasized, label = "shiftScale",
    )
    val view = androidx.compose.ui.platform.LocalView.current
    Box(
        modifier = modifier
            .height(T.KeyHeight)
            .scale(scale)
            .clip(T.ShapeKey)
            .background(background)
            .pointerInput(Unit) {
                detectTapGestures(
                    onTap = {
                        view.performHapticFeedback(
                            android.view.HapticFeedbackConstants.KEYBOARD_TAP,
                            android.view.HapticFeedbackConstants.FLAG_IGNORE_GLOBAL_SETTING
                        )
                        onToggle()
                    },
                    onDoubleTap = {
                        view.performHapticFeedback(
                            android.view.HapticFeedbackConstants.KEYBOARD_TAP,
                            android.view.HapticFeedbackConstants.FLAG_IGNORE_GLOBAL_SETTING
                        )
                        onLock()
                    },
                )
            }
            .padding(horizontal = 2.dp),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            Icons.Filled.ArrowUpward,
            contentDescription = if (shiftLocked) "大写锁定" else "大写",
            tint = foreground,
            modifier = Modifier.size(22.dp),
        )
        if (shiftLocked) {
            Box(
                Modifier
                    .align(Alignment.BottomCenter)
                    .padding(bottom = 5.dp)
                    .size(5.dp)
                    .clip(CircleShape)
                    .background(foreground)
            )
        }
    }
}

// ---------------------------------------------------------------------------
// 字母页（官方布局：10 / 9(偏移) / Shift+7+退格 / 底行）
// ---------------------------------------------------------------------------

/** 字母键右上角的数字提示（官方 Gboard 行为）。 */
private val LetterHints = mapOf(
    'q' to "1", 'w' to "2", 'e' to "3", 'r' to "4", 't' to "5",
    'y' to "6", 'u' to "7", 'i' to "8", 'o' to "9", 'p' to "0",
)

@Composable
private fun LettersGrid(
    ascii: Boolean,
    shiftOn: Boolean,
    shiftLocked: Boolean,
    onChar: (Char, Boolean) -> Unit,
    onBackspace: () -> Unit,
    onBackspaceWord: () -> Unit,
    onEnter: () -> Unit,
    onSpace: () -> Unit,
    onToggleAscii: () -> Unit,
    onToggleShift: () -> Unit,
    onLockShift: () -> Unit,
    onGotoPage: (KbPage) -> Unit,
    enterLabel: String,
    onAnchor: (Char, List<String>, Rect) -> Unit,
    onText: (String) -> Unit,
) {
    val tokens = LocalKeyboardTokens.current

    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val keyWidth = (maxWidth - 8.dp - T.KeyGapX * 9) / 10
        Column(
            Modifier
                .fillMaxWidth()
                .padding(horizontal = 4.dp, vertical = 4.dp),
            verticalArrangement = Arrangement.spacedBy(T.KeyGapY),
        ) {
            // 第一行：10 键
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(T.KeyGapX),
            ) {
                "qwertyuiop".forEach { c ->
                    KeyCap(
                        label = c.toString().uppercase(),
                        background = tokens.keyBg,
                        foreground = tokens.keyFg,
                        hint = LetterHints[c],
                        modifier = Modifier.weight(1f),
                        onLongPress = { rect -> onAnchor(c, AccentMap[c] ?: emptyList(), rect) },
                        onClick = { onChar(c, shiftOn) },
                    )
                }
            }
            // 第二行：9 键，键宽与第一行一致，整体居中
            // （官方实测：偏移 ≈54px=0.57 键宽，左右边距 66/66 对称）
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(T.KeyGapX, Alignment.CenterHorizontally),
            ) {
                "asdfghjkl".forEach { c ->
                    KeyCap(
                        label = c.toString().uppercase(),
                        background = tokens.keyBg,
                        foreground = tokens.keyFg,
                        modifier = Modifier.width(keyWidth),
                        onLongPress = { rect -> onAnchor(c, AccentMap[c] ?: emptyList(), rect) },
                        onClick = { onChar(c, shiftOn) },
                    )
                }
            }
            // 第三行：Shift + 7 字母 + 退格
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(T.KeyGapX),
            ) {
                ShiftKeyCap(
                    shiftOn = shiftOn,
                    shiftLocked = shiftLocked,
                    background = if (shiftOn) tokens.searchBg else tokens.accentBg,
                    foreground = if (shiftOn) tokens.searchFg else tokens.accentFg,
                    modifier = Modifier.weight(1.5f),
                    onToggle = onToggleShift,
                    onLock = onLockShift,
                )
                "zxcvbnm".forEach { c ->
                    KeyCap(
                        label = c.toString().uppercase(),
                        background = tokens.keyBg,
                        foreground = tokens.keyFg,
                        modifier = Modifier.weight(1f),
                        onLongPress = { rect -> onAnchor(c, AccentMap[c] ?: emptyList(), rect) },
                        onClick = { onChar(c, shiftOn) },
                    )
                }
                KeyCap(
                    label = "退格",
                    background = tokens.accentBg,
                    foreground = tokens.accentFg,
                    modifier = Modifier.weight(1.5f),
                    icon = Icons.AutoMirrored.Filled.Backspace,
                    onRepeat = onBackspace,
                    onSwipeLeft = onBackspaceWord,
                    onClick = onBackspace,
                )
            }
            // 底行：?123 · 逗号 · emoji · 中/英 · 空格 · 句号 · 搜索/回车
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(T.KeyGapX),
            ) {
                KeyCap(
                    label = "?123",
                    background = tokens.keyBg,     // 官方：?123 是白底深字，逗号/句号才是淡蓝
                    foreground = tokens.keyFg,
                    modifier = Modifier.weight(1.3f),
                    small = true,
                    onClick = { onGotoPage(KbPage.Symbols) },
                )
                KeyCap(
                    label = "，",
                    background = tokens.accentBg,
                    foreground = tokens.accentFg,
                    modifier = Modifier.weight(1f),
                    // 送半角逗号进引擎，由 rime 标点处理器转成全角「，」
                    // （直接送全角码位 65292 librime 查不到 keysym，按了没反应）
                    onClick = { onChar(',', false) },
                )
                KeyCap(
                    label = "emoji",
                    background = tokens.keyBg,
                    foreground = tokens.keyFg,
                    modifier = Modifier.weight(1f),
                    icon = Icons.Filled.EmojiEmotions,
                    onClick = { onGotoPage(KbPage.Emoji) },
                )
                KeyCap(
                    label = if (ascii) "英" else "中",
                    background = tokens.accentBg,
                    foreground = tokens.accentFg,
                    modifier = Modifier.weight(1.1f),
                    small = true,
                    onClick = onToggleAscii,       // 中英切换：独立按键，不靠长按空格
                )
                KeyCap(
                    label = "空格",
                    background = tokens.keyBg,
                    foreground = tokens.keyFg,
                    modifier = Modifier.weight(3.4f),
                    small = true,
                    onLongClick = onToggleAscii,   // 长按空格也切中英（官方同款手势位）
                    onClick = onSpace,
                )
                KeyCap(
                    label = "。",
                    background = tokens.accentBg,
                    foreground = tokens.accentFg,
                    modifier = Modifier.weight(1f),
                    // 同逗号：送半角句号，由 rime 转全角「。」
                    onClick = { onChar('.', false) },
                )
                if (enterLabel == "搜索") {
                    KeyCap(
                        label = "搜索",
                        background = tokens.searchBg,
                        foreground = tokens.searchFg,
                        modifier = Modifier.weight(1.4f),
                        icon = Icons.Filled.Search,
                        shape = CircleShape,
                        onClick = onEnter,
                    )
                } else {
                    KeyCap(
                        label = enterLabel,
                        background = MaterialTheme.colorScheme.primary,
                        foreground = MaterialTheme.colorScheme.onPrimary,
                        modifier = Modifier.weight(1.4f),
                        small = enterLabel.length > 1,
                        icon = if (enterLabel.length > 1) null else Icons.AutoMirrored.Filled.KeyboardReturn,
                        onClick = onEnter,
                    )
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------
// 符号页（分类 tab）
// ---------------------------------------------------------------------------

@Composable
private fun SymbolsGrid(
    symTab: Int,
    onText: (String) -> Unit,
    onBackspace: () -> Unit,
    onEnter: () -> Unit,
    onSpace: () -> Unit,
    onGotoPage: (KbPage) -> Unit,
    onSymTab: (Int) -> Unit,
    enterLabel: String,
) {
    val tokens = LocalKeyboardTokens.current

    Column(
        Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 2.dp),
        verticalArrangement = Arrangement.spacedBy(T.KeyGapY),
    ) {
        // tab 行（无药丸底，选中态加粗 + 主色下划线）
        val tabState = rememberLazyListState(initialFirstVisibleItemIndex = symTab.coerceAtMost(3))
        LaunchedEffect(symTab) { tabState.animateScrollToItem(symTab.coerceAtMost(3)) }
        LazyRow(
            state = tabState,
            modifier = Modifier.fillMaxWidth().height(34.dp),
            contentPadding = PaddingValues(horizontal = 6.dp),
            horizontalArrangement = Arrangement.spacedBy(14.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            itemsIndexed(Symbols.tabs) { i, tab ->
                val sel = i == symTab
                val fg by animateColorAsState(
                    if (sel) MaterialTheme.colorScheme.primary else tokens.candidateFg.copy(alpha = 0.7f),
                    Motion.standardColor, label = "tabFg")
                Column(
                    horizontalAlignment = Alignment.CenterHorizontally,
                    modifier = Modifier.clickable { onSymTab(i) },
                ) {
                    Text(
                        tab.label,
                        fontSize = 14.sp,
                        color = fg,
                        fontWeight = if (sel) androidx.compose.ui.text.font.FontWeight.SemiBold
                        else androidx.compose.ui.text.font.FontWeight.Normal,
                        maxLines = 1,
                    )
                    Box(
                        Modifier
                            .padding(top = 2.dp)
                            .width(if (sel) 18.dp else 0.dp)
                            .height(2.dp)
                            .background(MaterialTheme.colorScheme.primary)
                    )
                }
            }
            item {
                Text(
                    "编辑",
                    fontSize = 14.sp,
                    color = tokens.candidateFg.copy(alpha = 0.7f),
                    modifier = Modifier.clickable { onGotoPage(KbPage.Edit) },
                )
            }
        }
        // 符号网格 4×10
        val keys = Symbols.tabs[symTab.coerceIn(0, Symbols.tabs.lastIndex)].keys
        val isWide = keys.any { it.length > 2 }
        val cols = if (isWide) 4 else 10
        repeat(4) { r ->
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(T.KeyGapX),
            ) {
                val start = r * cols
                val rowKeys = keys.subList(start.coerceAtMost(keys.size),
                    (start + cols).coerceAtMost(keys.size))
                if (rowKeys.isEmpty()) {
                    repeat(cols) { SpacerLike(Modifier.weight(1f)) }
                } else {
                    rowKeys.forEach { k ->
                        KeyCap(
                            k,
                            tokens.keyBg,
                            tokens.keyFg,
                            Modifier.weight(1f),
                            fontSize = if (isWide) 12.sp else if (k.length == 1) 20.sp else 14.sp,
                            onClick = { onText(k) },
                        )
                    }
                    repeat(cols - rowKeys.size) { SpacerLike(Modifier.weight(1f)) }
                }
            }
        }
        // 底行（官方数字页底行：ABC · 逗号 · 123 · 空格 · 句号 · 搜索）
        Row(
            Modifier.fillMaxWidth().padding(top = 2.dp),
            horizontalArrangement = Arrangement.spacedBy(T.KeyGapX),
        ) {
            KeyCap(
                "ABC",
                tokens.accentBg,
                tokens.accentFg,
                Modifier.weight(1.4f),
                small = true,
                onClick = { onGotoPage(KbPage.Letters) },
            )
            KeyCap(
                "，",
                tokens.accentBg,
                tokens.accentFg,
                Modifier.weight(1f),
                onClick = { onText("，") },
            )
            KeyCap(
                "123",
                tokens.keyBg,
                tokens.keyFg,
                Modifier.weight(1f),
                small = true,
                onClick = { onGotoPage(KbPage.Letters) },
            )
            KeyCap(
                "空格",
                tokens.keyBg,
                tokens.keyFg,
                Modifier.weight(4.2f),
                small = true,
                onClick = onSpace,
            )
            KeyCap(
                "。",
                tokens.accentBg,
                tokens.accentFg,
                Modifier.weight(1f),
                onClick = { onText("。") },
            )
            if (enterLabel == "搜索") {
                KeyCap(
                    "搜索",
                    tokens.searchBg,
                    tokens.searchFg,
                    Modifier.weight(1.4f),
                    icon = Icons.Filled.Search,
                    shape = CircleShape,
                    onClick = onEnter,
                )
            } else {
                KeyCap(
                    enterLabel,
                    MaterialTheme.colorScheme.primary,
                    MaterialTheme.colorScheme.onPrimary,
                    Modifier.weight(1.4f),
                    small = enterLabel.length > 1,
                    icon = if (enterLabel.length > 1) null else Icons.AutoMirrored.Filled.KeyboardReturn,
                    onClick = onEnter,
                )
            }
        }
    }
}

// ---------------------------------------------------------------------------
// emoji 独立页（官方：底行 emoji 键直接进入独立 emoji 面板）
// ---------------------------------------------------------------------------

/** emoji 类别在 Symbols.tabs 里的下标（常用0 数字1 数学2 序号3 拼音4 希腊5 单位6 货币7 特殊8 颜文字9 emoji10 emoji2 11 手势12）。 */
private val EmojiTabIndices = listOf(10, 11, 12)

@Composable
private fun EmojiGrid(
    symTab: Int,
    onText: (String) -> Unit,
    onBackspace: () -> Unit,
    onEnter: () -> Unit,
    onSpace: () -> Unit,
    onGotoPage: (KbPage) -> Unit,
    onSymTab: (Int) -> Unit,
    enterLabel: String,
) {
    val tokens = LocalKeyboardTokens.current
    val currentIndex = EmojiTabIndices.indexOf(symTab).let { if (it < 0) 0 else it }
    val keys = Symbols.tabs.getOrNull(EmojiTabIndices[currentIndex])
        ?.keys
        .orEmpty()

    Column(
        Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 2.dp),
        verticalArrangement = Arrangement.spacedBy(T.KeyGapY),
    ) {
        // 类别指示（官方 emoji 面板顶部是一排可横滑的类别图标）
        Row(
            Modifier.fillMaxWidth().height(32.dp),
            horizontalArrangement = Arrangement.spacedBy(16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            EmojiTabIndices.forEachIndexed { i, tabIdx ->
                val sel = i == currentIndex
                Text(
                    Symbols.tabs.getOrNull(tabIdx)?.label.orEmpty(),
                    fontSize = 13.sp,
                    color = if (sel) MaterialTheme.colorScheme.primary
                    else tokens.candidateFg.copy(alpha = 0.7f),
                    fontWeight = if (sel) androidx.compose.ui.text.font.FontWeight.SemiBold
                    else androidx.compose.ui.text.font.FontWeight.Normal,
                    modifier = Modifier.clickable { onSymTab(tabIdx) },
                )
            }
        }
        repeat(4) { r ->
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(T.KeyGapX),
            ) {
                val rowKeys = keys.subList(
                    (r * 10).coerceAtMost(keys.size),
                    (r * 10 + 10).coerceAtMost(keys.size)
                )
                if (rowKeys.isEmpty()) {
                    repeat(10) { SpacerLike(Modifier.weight(1f)) }
                } else {
                    rowKeys.forEach { k ->
                        KeyCap(
                            k,
                            tokens.keyBg,
                            tokens.keyFg,
                            Modifier.weight(1f),
                            fontSize = 20.sp,
                            onClick = { onText(k) },
                        )
                    }
                    repeat(10 - rowKeys.size) { SpacerLike(Modifier.weight(1f)) }
                }
            }
        }
        Row(
            Modifier.fillMaxWidth().padding(top = 2.dp),
            horizontalArrangement = Arrangement.spacedBy(T.KeyGapX),
        ) {
            KeyCap(
                "ABC",
                tokens.accentBg,
                tokens.accentFg,
                Modifier.weight(1.4f),
                small = true,
                onClick = { onGotoPage(KbPage.Letters) },
            )
            KeyCap(
                "退格",
                tokens.accentBg,
                tokens.accentFg,
                Modifier.weight(1f),
                icon = Icons.AutoMirrored.Filled.Backspace,
                onRepeat = onBackspace,
                onClick = onBackspace,
            )
            KeyCap(
                "空格",
                tokens.keyBg,
                tokens.keyFg,
                Modifier.weight(4.2f),
                small = true,
                onClick = onSpace,
            )
            if (enterLabel == "搜索") {
                KeyCap(
                    "搜索",
                    tokens.searchBg,
                    tokens.searchFg,
                    Modifier.weight(1.4f),
                    icon = Icons.Filled.Search,
                    shape = CircleShape,
                    onClick = onEnter,
                )
            } else {
                KeyCap(
                    enterLabel,
                    MaterialTheme.colorScheme.primary,
                    MaterialTheme.colorScheme.onPrimary,
                    Modifier.weight(1.4f),
                    small = enterLabel.length > 1,
                    icon = if (enterLabel.length > 1) null else Icons.AutoMirrored.Filled.KeyboardReturn,
                    onClick = onEnter,
                )
            }
        }
    }
}

@Composable
private fun SpacerLike(modifier: Modifier) {
    Box(modifier.height(T.KeyGapX))
}

// ---------------------------------------------------------------------------
// 剪贴板面板（Gboard 有独立剪贴板页；系统无历史 API，本地自建）
// ---------------------------------------------------------------------------

@Composable
private fun ClipboardGrid(
    items: List<ClipboardItem>,
    onPaste: (String) -> Unit,
    onClear: () -> Unit,
    onGotoPage: (KbPage) -> Unit,
    onSpace: () -> Unit,
    onEnter: () -> Unit,
    enterLabel: String,
) {
    val tokens = LocalKeyboardTokens.current
    Column(
        Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 2.dp),
        verticalArrangement = Arrangement.spacedBy(T.KeyGapY),
    ) {
        // 标题行已由统一的 PageHeader 提供（返回箭头 + 标题 + 清空）
        // 历史条目（Gboard：点条目直接粘贴到输入框）
        if (items.isEmpty()) {
            Box(
                Modifier.fillMaxWidth().height(T.KeyHeight * 2),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    "暂无剪贴板记录",
                    fontSize = 14.sp,
                    color = tokens.candidateFg.copy(alpha = 0.5f),
                )
            }
        } else {
            LazyColumn(
                Modifier.fillMaxWidth().height(T.KeyHeight * 2),
                verticalArrangement = Arrangement.spacedBy(T.KeyGapX),
            ) {
                items(items.size) { i ->
                    val item = items[i]
                    Row(
                        Modifier
                            .fillMaxWidth()
                            .clip(T.ShapeKey)
                            .background(tokens.keyBg)
                            .clickable { onPaste(item.text) }
                            .padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            item.text,
                            fontSize = 16.sp,
                            color = tokens.keyFg,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f),
                        )
                    }
                }
            }
        }
        // 底行
        Row(
            Modifier.fillMaxWidth().padding(top = 2.dp),
            horizontalArrangement = Arrangement.spacedBy(T.KeyGapX),
        ) {
            KeyCap(
                "ABC",
                tokens.accentBg,
                tokens.accentFg,
                Modifier.weight(1.4f),
                small = true,
                onClick = { onGotoPage(KbPage.Letters) },
            )
            KeyCap(
                "123",
                tokens.accentBg,
                tokens.accentFg,
                Modifier.weight(1.4f),
                small = true,
                onClick = { onGotoPage(KbPage.Symbols) },
            )
            KeyCap(
                "空格",
                tokens.keyBg,
                tokens.keyFg,
                Modifier.weight(4.2f),
                small = true,
                onClick = onSpace,
            )
            if (enterLabel == "搜索") {
                KeyCap(
                    "搜索",
                    tokens.searchBg,
                    tokens.searchFg,
                    Modifier.weight(1.4f),
                    icon = Icons.Filled.Search,
                    shape = CircleShape,
                    onClick = onEnter,
                )
            } else {
                KeyCap(
                    enterLabel,
                    MaterialTheme.colorScheme.primary,
                    MaterialTheme.colorScheme.onPrimary,
                    Modifier.weight(1.4f),
                    small = enterLabel.length > 1,
                    icon = if (enterLabel.length > 1) null else Icons.AutoMirrored.Filled.KeyboardReturn,
                    onClick = onEnter,
                )
            }
        }
    }
}

/** 像素 → dp（底部安全区换算）。 */
@Composable
private fun Int.toDp(): Dp = with(LocalDensity.current) { toFloat().dp }

// ---------------------------------------------------------------------------
// 编辑页
// ---------------------------------------------------------------------------

@Composable
private fun EditGrid(
    onEditKey: (String) -> Unit,
    onBackspace: () -> Unit,
    onEnter: () -> Unit,
    onGotoPage: (KbPage) -> Unit,
    enterLabel: String,
    onOpenSettings: () -> Unit,
) {
    val tokens = LocalKeyboardTokens.current
    Column(
        Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 4.dp),
        verticalArrangement = Arrangement.spacedBy(T.KeyGapY),
    ) {
        // 第一行：光标移动
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(T.KeyGapX),
        ) {
            listOf("←", "→", "↑", "↓", "⇱", "⇲", "⇤", "⇥", "⌫", "⏎").forEachIndexed { i, k ->
                KeyCap(
                    k,
                    tokens.accentBg,
                    tokens.accentFg,
                    Modifier.weight(1f),
                    onClick = {
                        when (i) {
                            8 -> onBackspace()
                            9 -> onEnter()
                            else -> onEditKey(k)
                        }
                    },
                )
            }
        }
        // 第二行：剪贴板
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(T.KeyGapX),
        ) {
            listOf("全选", "复制", "粘贴", "剪切", "撤销", "重做", "清空", "设置", "搜索", "换行")
                .forEach { k ->
                    KeyCap(
                        k,
                        if (k == "设置") tokens.accentBg else tokens.keyBg,
                        if (k == "设置") tokens.accentFg else tokens.keyFg,
                        Modifier.weight(1f),
                        fontSize = 12.sp,
                        onClick = {
                            if (k == "设置") onOpenSettings() else onEditKey(k)
                        },
                    )
                }
        }
        Row(
            Modifier.fillMaxWidth().padding(top = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(T.KeyGapX),
        ) {
            KeyCap(
                "ABC",
                tokens.accentBg,
                tokens.accentFg,
                Modifier.weight(1.4f),
                small = true,
                onClick = { onGotoPage(KbPage.Letters) },
            )
            KeyCap(
                "123",
                tokens.accentBg,
                tokens.accentFg,
                Modifier.weight(1.4f),
                small = true,
                onClick = { onGotoPage(KbPage.Symbols) },
            )
            KeyCap(
                "空格",
                tokens.keyBg,
                tokens.keyFg,
                Modifier.weight(4.2f),
                small = true,
                onClick = { onEditKey(" ") },
            )
            if (enterLabel == "搜索") {
                KeyCap(
                    "搜索",
                    tokens.searchBg,
                    tokens.searchFg,
                    Modifier.weight(1.4f),
                    icon = Icons.Filled.Search,
                    shape = CircleShape,
                    onClick = onEnter,
                )
            } else {
                KeyCap(
                    enterLabel,
                    MaterialTheme.colorScheme.primary,
                    MaterialTheme.colorScheme.onPrimary,
                    Modifier.weight(1.4f),
                    small = enterLabel.length > 1,
                    icon = if (enterLabel.length > 1) null else Icons.AutoMirrored.Filled.KeyboardReturn,
                    onClick = onEnter,
                )
            }
        }
    }
}
