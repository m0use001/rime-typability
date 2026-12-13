package com.uniability.typability.ui

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Backspace
import androidx.compose.material.icons.filled.KeyboardDoubleArrowRight
import androidx.compose.material.icons.automirrored.filled.KeyboardReturn
import androidx.compose.material.icons.filled.ArrowUpward
import androidx.compose.material.icons.filled.Translate
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * 键盘面板：上层候选区（preedit 与候选分离）+ 下层键区。
 *
 * 对照 Gboard 的结构：
 *   - preedit 独占一行（不再和候选挤在一起），左对齐、带下划线式强调
 *   - 候选独立一行，可横向惯性滑动（LazyRow），首选用药丸 + primary 容器
 *   - 键区无数字行、无飘字角标，功能键用 surfaceContainerHighest
 *   - 每个键按下有缩放 spring + 触感反馈（haptic）
 */
@Composable
fun KeyboardPanel(
    preedit: String,
    candidates: List<String>,
    ascii: Boolean,
    shiftOn: Boolean,
    symbols: Boolean,
    safeBottomPx: Int = 0,
    onKey: (Char, Boolean) -> Unit,
    onSymbol: (String) -> Unit,
    onBackspace: () -> Unit,
    onEnter: () -> Unit,
    onSpace: () -> Unit,
    onToggleAscii: () -> Unit,
    onToggleSymbols: () -> Unit,
    onSelectCandidate: (Int) -> Unit,
    onPageCandidates: (Boolean) -> Unit,
) {
    val haptics = LocalHapticFeedback.current
    Column(
        Modifier
            .fillMaxSize()
            // 底部安全区：避开 ColorOS 叠在 IME 窗口上的「切换输入法」按钮与手势条。
            // 固定值为主，系统 inset 只作补充且要钳上限——OPPO 的 IME 窗口 inset
            // 含整块底部区域，直接用会把内容顶高、底部空出一大片。
            .padding(bottom = maxOf(T.KeySafeBottom, safeBottomPx.toDp().coerceAtMost(T.KeySafeMax)))
            .background(MaterialTheme.colorScheme.surfaceContainer)
    ) {
        // ---------- 候选区：preedit 行 + 候选行（固定紧凑，不吃剩余）----------
        PreeditRow(preedit)
        CandidateRow(
            candidates = candidates,
            onSelect = {
                haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                onSelectCandidate(it)
            },
            onPage = onPageCandidates,
        )
        // ---------- 键区 ----------
        // 键区吃满窗口剩余高度：OPPO 的 IME 窗口高度由系统偏好定（比内容高），
        // 不吃满就会在底部空出一大片。键帽封顶 68dp，行间距自然收敛到 Gboard 比例。
        KeyGrid(
            modifier = Modifier.weight(1f),
            ascii = ascii,
            shiftOn = shiftOn,
            symbols = symbols,
            onKey = { c, shift ->
                haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                onKey(c, shift)
            },
            onSymbol = {
                haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                onSymbol(it)
            },
            onBackspace = {
                haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                onBackspace()
            },
            onEnter = {
                haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                onEnter()
            },
            onSpace = {
                haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                onSpace()
            },
            onToggleAscii = {
                haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                onToggleAscii()
            },
            onToggleSymbols = {
                haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                onToggleSymbols()
            },
        )
    }
}

/** preedit 独占一行：与候选彻底分离，不再挤在一起。 */
@Composable
private fun PreeditRow(preedit: String) {
    Column {
        Box(
            Modifier
                .fillMaxWidth()
                .height(40.dp)
                .padding(horizontal = 16.dp),
            contentAlignment = Alignment.CenterStart,
        ) {
            if (preedit.isNotEmpty()) {
                Text(
                    text = preedit,
                    style = T.TypePreedit.copy(color = MaterialTheme.colorScheme.primary),
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
        // 与候选区之间的细分隔线，给两层一个视觉边界
        Box(
            Modifier
                .fillMaxWidth()
                .height(1.dp)
                .background(MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.18f))
        )
    }
}

/** 候选行：可惯性滑动，首选 = primary 容器药丸。 */
@Composable
private fun CandidateRow(
    candidates: List<String>,
    onSelect: (Int) -> Unit,
    onPage: (Boolean) -> Unit,
) {
    val listState = rememberLazyListState()
    LazyRow(
        state = listState,
        modifier = Modifier
            .fillMaxWidth()
            .height(46.dp),
        contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 10.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        itemsIndexed(candidates) { index, text ->
            val first = index == 0
            val bg by animateColorAsState(
                targetValue = if (first) MaterialTheme.colorScheme.primary
                else MaterialTheme.colorScheme.surfaceContainerLow,
                animationSpec = Motion.standardColor,
                label = "candidateBg",
            )
            val fg by animateColorAsState(
                targetValue = if (first) MaterialTheme.colorScheme.onPrimary
                else MaterialTheme.colorScheme.onSurface,
                animationSpec = Motion.standardColor,
                label = "candidateFg",
            )
            Box(
                Modifier
                    .height(T.CandidateHeight)
                    .clip(T.ShapePill)
                    .background(bg)
                    .clickable { onSelect(index) }
                    .padding(horizontal = if (first) 18.dp else 14.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    text = text,
                    style = if (first) T.TypeCandidateFirst else T.TypeCandidate,
                    color = fg,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
        }
        // 滑动到末尾/开头可翻页（librime 候选分页）
        if (candidates.isNotEmpty()) {
            item {
                Box(
                    Modifier
                        .size(width = 36.dp, height = 36.dp)
                        .clip(CircleShape)
                        .background(MaterialTheme.colorScheme.surfaceContainerLow)
                        .clickable { onPage(false) },
                    contentAlignment = Alignment.Center,
                ) {
                    androidx.compose.material3.Icon(
                        imageVector = Icons.Filled.KeyboardDoubleArrowRight,
                        contentDescription = "下一页候选",
                        tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.size(20.dp),
                    )
                }
            }
        }
    }
}

/** 键帽：按下缩放 + 触感反馈。 */
@Composable
private fun KeyCap(
    label: String,
    modifier: Modifier = Modifier,
    background: Color,
    foreground: Color,
    small: Boolean = false,
    icon: androidx.compose.ui.graphics.vector.ImageVector? = null,
    onClick: () -> Unit,
) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val scale by animateFloatAsState(
        targetValue = if (pressed) 0.92f else 1f,
        animationSpec = Motion.emphasized,
        label = "keyScale",
    )
    Box(
        modifier = modifier
            // 键帽吃满行高，但封顶 68dp：窗口高时行间距收敛，键帽不会被拉成细长条
            .fillMaxHeight()
            .heightIn(min = T.KeyHeight, max = T.KeyHeightMax)
            .scale(scale)
            .clip(T.ShapeKey)
            .background(background)
            .clickable(
                interactionSource = interaction,
                indication = null,
                onClick = onClick,
            )
            .padding(vertical = 0.dp),
        contentAlignment = Alignment.Center,
    ) {
        if (icon != null) {
            androidx.compose.material3.Icon(
                imageVector = icon,
                contentDescription = label,
                tint = foreground,
                modifier = Modifier.size(if (small) 18.dp else 24.dp),
            )
        } else {
            Text(
                text = label,
                style = if (small) T.TypeKeySmall else T.TypeKey,
                color = foreground,
                textAlign = TextAlign.Center,
                maxLines = 1,
            )
        }
    }
}

@Composable
private fun KeyGrid(
    modifier: Modifier = Modifier,
    ascii: Boolean,
    shiftOn: Boolean,
    symbols: Boolean,
    safeBottomPx: Int = 0,
    onKey: (Char, Boolean) -> Unit,
    onSymbol: (String) -> Unit,
    onBackspace: () -> Unit,
    onEnter: () -> Unit,
    onSpace: () -> Unit,
    onToggleAscii: () -> Unit,
    onToggleSymbols: () -> Unit,
) {
    val scheme = MaterialTheme.colorScheme
    val keyBg = scheme.surface
    val funcBg = scheme.surfaceContainerHighest
    val keyFg = scheme.onSurface
    val funcFg = scheme.onSurfaceVariant

    val rows = if (symbols) symbolRows() else letterRows()

    Column(
        modifier
            .fillMaxWidth()
            .padding(horizontal = 4.dp, vertical = 4.dp),
        verticalArrangement = Arrangement.spacedBy(T.KeyGap),
    ) {
        rows.forEach { row ->
            Row(
                Modifier
                    .fillMaxWidth()
                    .weight(1f),
                horizontalArrangement = Arrangement.spacedBy(T.KeyGap),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                row.forEach { key ->
                    when (key) {
                        is KeySpec.Letter -> KeyCap(
                            label = key.ch.toString().uppercase(),
                            modifier = Modifier.weight(key.weight),
                            background = keyBg,
                            foreground = keyFg,
                            small = key.small,
                            onClick = { onKey(key.ch, shiftOn || ascii) },
                        )
                        is KeySpec.Action -> KeyCap(
                            label = if (key.action == KeyAction.Ascii) {
                                if (ascii) "英" else "中"
                            } else key.label,
                            modifier = Modifier.weight(key.weight),
                            background = if (key.accent) scheme.primary else funcBg,
                            foreground = if (key.accent) scheme.onPrimary else funcFg,
                            small = key.small,
                            icon = key.icon,
                            onClick = {
                                when (key.action) {
                                    KeyAction.Backspace -> onBackspace()
                                    KeyAction.Enter -> onEnter()
                                    KeyAction.Space -> onSpace()
                                    KeyAction.Ascii -> onToggleAscii()
                                    KeyAction.Symbols -> onToggleSymbols()
                                    KeyAction.Shift -> Unit
                                }
                            },
                        )
                        is KeySpec.Symbol -> KeyCap(
                            label = key.text,
                            modifier = Modifier.weight(key.weight),
                            background = keyBg,
                            foreground = keyFg,
                            small = key.small,
                            onClick = { onSymbol(key.text) },
                        )
                    }
                }
            }
        }
    }
}

// ---------- 键位模型 ----------

sealed interface KeySpec {
    val weight: Float
    val small: Boolean

    data class Letter(val ch: kotlin.Char, override val weight: Float, override val small: Boolean = false) : KeySpec
    data class Symbol(val text: String, override val weight: Float, override val small: Boolean = false) : KeySpec
    data class Action(
        val label: String,
        val action: KeyAction,
        override val weight: Float,
        val accent: Boolean = false,
        override val small: Boolean = false,
        /** Material 图标（优先于文字标签渲染） */
        val icon: androidx.compose.ui.graphics.vector.ImageVector? = null,
    ) : KeySpec
}

enum class KeyAction { Backspace, Enter, Space, Ascii, Symbols, Shift }

/** 26 键布局：无数字行、无角标；行宽合计 100。 */
private fun letterRows(): List<List<KeySpec>> = listOf(
    "qwertyuiop".map { KeySpec.Letter(it, 1f) },
    "asdfghjkl".map { KeySpec.Letter(it, 1f) },
    listOf(
        KeySpec.Action("Shift", KeyAction.Shift, 1.4f,
            icon = Icons.Filled.ArrowUpward),
        KeySpec.Letter('z', 1f), KeySpec.Letter('x', 1f), KeySpec.Letter('c', 1f),
        KeySpec.Letter('v', 1f), KeySpec.Letter('b', 1f), KeySpec.Letter('n', 1f),
        KeySpec.Letter('m', 1f),
        KeySpec.Action("退格", KeyAction.Backspace, 1.4f,
            icon = Icons.AutoMirrored.Filled.Backspace),
    ),
    listOf(
        KeySpec.Action("123", KeyAction.Symbols, 1.4f),
        KeySpec.Action("中英切换", KeyAction.Ascii, 1.4f,
            icon = Icons.Filled.Translate),
        KeySpec.Action("空格", KeyAction.Space, 5.6f, small = true),
        KeySpec.Letter('，', 1.4f),
        KeySpec.Letter('。', 1.4f),
        KeySpec.Action("回车", KeyAction.Enter, 1.4f, accent = true,
            icon = Icons.AutoMirrored.Filled.KeyboardReturn),
    ),
)

/** 符号页。 */
private fun symbolRows(): List<List<KeySpec>> = listOf(
    listOf(
        KeySpec.Symbol("1", 1f), KeySpec.Symbol("2", 1f), KeySpec.Symbol("3", 1f),
        KeySpec.Symbol("4", 1f), KeySpec.Symbol("5", 1f), KeySpec.Symbol("6", 1f),
        KeySpec.Symbol("7", 1f), KeySpec.Symbol("8", 1f), KeySpec.Symbol("9", 1f),
        KeySpec.Symbol("0", 1f),
    ),
    listOf(
        KeySpec.Symbol("-", 1f), KeySpec.Symbol("/", 1f), KeySpec.Symbol(":", 1f),
        KeySpec.Symbol("_", 1f), KeySpec.Symbol("（", 1f), KeySpec.Symbol("）", 1f),
        KeySpec.Symbol("【", 1f), KeySpec.Symbol("】", 1f), KeySpec.Symbol("、", 1f),
        KeySpec.Symbol("—", 1f),
    ),
    listOf(
        KeySpec.Symbol("。", 1f), KeySpec.Symbol("，", 1f), KeySpec.Symbol("？", 1f),
        KeySpec.Symbol("！", 1f), KeySpec.Symbol("“", 1f), KeySpec.Symbol("”", 1f),
        KeySpec.Symbol("·", 1f), KeySpec.Symbol("…", 1f), KeySpec.Symbol("%", 1f),
        KeySpec.Symbol("#", 1f),
    ),
    listOf(
        KeySpec.Action("ABC", KeyAction.Symbols, 1.6f),
        KeySpec.Action("中英切换", KeyAction.Ascii, 1.4f,
            icon = Icons.Filled.Translate),
        KeySpec.Action("空格", KeyAction.Space, 5.6f, small = true),
        KeySpec.Action("退格", KeyAction.Backspace, 1.4f,
            icon = Icons.AutoMirrored.Filled.Backspace),
        KeySpec.Action("回车", KeyAction.Enter, 1.4f, accent = true,
            icon = Icons.AutoMirrored.Filled.KeyboardReturn),
    ),
)

/** 像素 → dp（底部安全区换算）。 */
@Composable
private fun Int.toDp(): Dp = with(LocalDensity.current) { toFloat().dp }