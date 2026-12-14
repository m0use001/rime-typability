package com.uniability.typability.ui

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Backspace
import androidx.compose.material.icons.automirrored.filled.KeyboardReturn
import androidx.compose.material.icons.filled.ArrowUpward
import androidx.compose.material.icons.filled.KeyboardDoubleArrowRight
import androidx.compose.material.icons.filled.Translate
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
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
import kotlinx.coroutines.delay

/** 键盘页：字母 / 符号（带分类 tab）/ 编辑（光标与剪贴板）。 */
enum class KbPage { Letters, Symbols, Edit }

/**
 * 键盘面板。结构对照 Trime 的基础能力：
 *   - 候选区：preedit 行 + 候选行（带注释、可侧滑翻页）
 *   - 字母页：26 键 + Shift + 中英 + 底行
 *   - 符号页：分类 tab（常用/数字/数学/序号/拼音/希腊/单位/货币/特殊/颜文字/emoji…）
 *   - 编辑页：光标移动 / 全选 / 复制 / 粘贴 / 撤销 / 重做
 *   - 退格长按连删（repeatable）
 */
@Composable
fun KeyboardPanel(
    preedit: String,
    candidates: List<String>,
    comments: List<String>,
    ascii: Boolean,
    shiftOn: Boolean,
    page: KbPage,
    symTab: Int,
    safeBottomPx: Int = 0,
    onChar: (Char, Boolean) -> Unit,
    onText: (String) -> Unit,
    onBackspace: () -> Unit,
    onEnter: () -> Unit,
    onSpace: () -> Unit,
    onToggleAscii: () -> Unit,
    onToggleShift: () -> Unit,
    onGotoPage: (KbPage) -> Unit,
    onSymTab: (Int) -> Unit,
    onSelectCandidate: (Int) -> Unit,
    onLongSelectCandidate: (Int) -> Unit,
    onPageCandidates: (Boolean) -> Unit,
    onEditKey: (String) -> Unit,
    enterLabel: String = "换行",
    onOpenSettings: () -> Unit = {},
) {
    val haptics = LocalHapticFeedback.current
    Column(
        Modifier
            .fillMaxWidth()
            .padding(bottom = maxOf(T.KeySafeBottom, safeBottomPx.toDp().coerceAtMost(T.KeySafeMax)))
            .background(MaterialTheme.colorScheme.surfaceContainer)
    ) {
        PreeditRow(preedit)
        CandidateRow(
            candidates = candidates,
            comments = comments,
            onSelect = {
                haptics.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                onSelectCandidate(it)
            },
            onLongSelect = {
                haptics.performHapticFeedback(HapticFeedbackType.LongPress)
                onLongSelectCandidate(it)
            },
            onPage = onPageCandidates,
        )
        when (page) {
            KbPage.Letters -> LettersGrid(ascii, shiftOn, onChar, onBackspace, onEnter,
                onSpace, onToggleAscii, onToggleShift, onGotoPage, enterLabel)
            KbPage.Symbols -> SymbolsGrid(symTab, onText, onBackspace, onEnter, onSpace,
                onGotoPage, onSymTab, enterLabel)
            KbPage.Edit -> EditGrid(onEditKey, onBackspace, onEnter, onGotoPage, enterLabel,
                onOpenSettings)
        }
    }
}

// ---------------------------------------------------------------------------
// 候选区
// ---------------------------------------------------------------------------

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
                )
            }
        }
        Box(
            Modifier
                .fillMaxWidth()
                .height(1.dp)
                .background(MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.18f))
        )
    }
}

@Composable
private fun CandidateRow(
    candidates: List<String>,
    comments: List<String>,
    onSelect: (Int) -> Unit,
    onLongSelect: (Int) -> Unit,
    onPage: (Boolean) -> Unit,
) {
    val listState = rememberLazyListState()
    // 侧滑到末尾自动翻页（对照 Trime 候选栏行为）
    LaunchedEffect(listState, candidates.size) {
        snapshotFlow { listState.layoutInfo }
            .collect { info ->
                val last = info.visibleItemsInfo.lastOrNull()
                if (last != null && last.index == info.totalItemsCount - 2 &&
                    last.offset + last.size >= info.viewportEndOffset - 2
                ) {
                    // 触底：翻页由用户继续滑动触发，这里不自动跳避免抖动
                }
            }
    }
    LazyRow(
        state = listState,
        modifier = Modifier.fillMaxWidth().height(52.dp),
        contentPadding = PaddingValues(horizontal = 10.dp, vertical = 5.dp),
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        itemsIndexed(candidates) { index, text ->
            val first = index == 0
            val comment = comments.getOrNull(index).orEmpty()
            val bg by animateColorAsState(
                if (first) MaterialTheme.colorScheme.primary
                else MaterialTheme.colorScheme.surfaceContainerLow,
                Motion.standardColor, label = "cBg",
            )
            val fg by animateColorAsState(
                if (first) MaterialTheme.colorScheme.onPrimary
                else MaterialTheme.colorScheme.onSurface,
                Motion.standardColor, label = "cFg",
            )
            Column(
                Modifier
                    .clip(T.ShapePill)
                    .background(bg)
                    .combinedClickable(
                        onClick = { onSelect(index) },
                        onLongClick = { onLongSelect(index) },  // 长按删除用户词
                    )
                    .padding(horizontal = if (first) 16.dp else 12.dp, vertical = 6.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(
                    text = text,
                    style = if (first) T.TypeCandidateFirst else T.TypeCandidate,
                    color = fg,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
                if (comment.isNotEmpty()) {
                    Text(
                        text = comment,
                        fontSize = 10.sp,
                        color = if (first) MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.75f)
                        else MaterialTheme.colorScheme.onSurfaceVariant,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }
        }
        if (candidates.isNotEmpty()) {
            item {
                Box(
                    Modifier
                        .size(36.dp)
                        .clip(CircleShape)
                        .background(MaterialTheme.colorScheme.surfaceContainerLow)
                        .clickable { onPage(false) },
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(
                        Icons.Filled.KeyboardDoubleArrowRight,
                        contentDescription = "下一页候选",
                        tint = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.size(20.dp),
                    )
                }
            }
        }
    }
}

// ---------------------------------------------------------------------------
// 键帽（支持长按连发 + 图标）
// ---------------------------------------------------------------------------

@Composable
private fun KeyCap(
    label: String,
    background: Color,
    foreground: Color,
    modifier: Modifier = Modifier,
    small: Boolean = false,
    icon: androidx.compose.ui.graphics.vector.ImageVector? = null,
    fontSize: androidx.compose.ui.unit.TextUnit? = null,
    onRepeat: (() -> Unit)? = null,
    onClick: () -> Unit,
) {
    val interaction = remember { MutableInteractionSource() }
    val pressed by interaction.collectIsPressedAsState()
    val scale by animateFloatAsState(
        if (pressed) 0.92f else 1f, Motion.emphasized, label = "keyScale",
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
    Box(
        modifier = modifier
            .height(T.KeyHeight)
            .scale(scale)
            .clip(T.ShapeKey)
            .background(background)
            .clickable(interactionSource = interaction, indication = null, onClick = onClick)
            .padding(horizontal = 2.dp),
        contentAlignment = Alignment.Center,
    ) {
        if (icon != null) {
            Icon(icon, contentDescription = label, tint = foreground,
                modifier = Modifier.size(if (small) 18.dp else 24.dp))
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
    }
}

// ---------------------------------------------------------------------------
// 字母页
// ---------------------------------------------------------------------------

@Composable
private fun LettersGrid(
    ascii: Boolean,
    shiftOn: Boolean,
    onChar: (Char, Boolean) -> Unit,
    onBackspace: () -> Unit,
    onEnter: () -> Unit,
    onSpace: () -> Unit,
    onToggleAscii: () -> Unit,
    onToggleShift: () -> Unit,
    onGotoPage: (KbPage) -> Unit,
    enterLabel: String,
) {
    val scheme = MaterialTheme.colorScheme
    val keyBg = scheme.surface
    val funcBg = scheme.surfaceContainerHighest
    val keyFg = scheme.onSurface
    val funcFg = scheme.onSurfaceVariant

    Column(
        Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 4.dp),
        verticalArrangement = Arrangement.spacedBy(T.KeyGap),
    ) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(T.KeyGap)) {
            "qwertyuiop".forEach { c ->
                KeyCap(c.toString().uppercase(), keyBg, keyFg, Modifier.weight(1f),
                    onClick = { onChar(c, shiftOn) })
            }
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(T.KeyGap)) {
            "asdfghjkl".forEach { c ->
                KeyCap(c.toString().uppercase(), keyBg, keyFg, Modifier.weight(1f),
                    onClick = { onChar(c, shiftOn) })
            }
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(T.KeyGap)) {
            KeyCap("Shift",
                background = if (shiftOn) scheme.primary else funcBg,
                foreground = if (shiftOn) scheme.onPrimary else funcFg,
                modifier = Modifier.weight(1.4f),
                icon = Icons.Filled.ArrowUpward,
                onClick = onToggleShift)
            "zxcvbnm".forEach { c ->
                KeyCap(c.toString().uppercase(), keyBg, keyFg, Modifier.weight(1f),
                    onClick = { onChar(c, shiftOn) })
            }
            KeyCap("退格", funcBg, funcFg, Modifier.weight(1.4f),
                icon = Icons.AutoMirrored.Filled.Backspace, onRepeat = onBackspace,
                onClick = onBackspace)
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(T.KeyGap)) {
            KeyCap("123", funcBg, funcFg, Modifier.weight(1.4f), onClick = { onGotoPage(KbPage.Symbols) })
            KeyCap(if (ascii) "英" else "中", funcBg, funcFg, Modifier.weight(1.4f),
                icon = Icons.Filled.Translate, onClick = onToggleAscii)
            KeyCap("空格", keyBg, keyFg, Modifier.weight(5f), small = true, onClick = onSpace)
            KeyCap("，", keyBg, keyFg, Modifier.weight(1.4f), onClick = { onChar('，', false) })
            KeyCap("。", keyBg, keyFg, Modifier.weight(1.4f), onClick = { onChar('。', false) })
            KeyCap(enterLabel, scheme.primary, scheme.onPrimary, Modifier.weight(1.4f),
                small = enterLabel.length > 1, onClick = onEnter)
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
    val scheme = MaterialTheme.colorScheme
    val funcBg = scheme.surfaceContainerHighest
    val funcFg = scheme.onSurfaceVariant

    Column(
        Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 2.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        // tab 行
        val tabState = rememberLazyListState(initialFirstVisibleItemIndex = symTab.coerceAtMost(3))
        LaunchedEffect(symTab) { tabState.animateScrollToItem(symTab.coerceAtMost(3)) }
        LazyRow(
            state = tabState,
            modifier = Modifier.fillMaxWidth().height(34.dp),
            contentPadding = PaddingValues(horizontal = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            itemsIndexed(Symbols.tabs) { i, tab ->
                val sel = i == symTab
                val bg by animateColorAsState(
                    if (sel) scheme.primary else Color.Transparent, Motion.standardColor, label = "tabBg")
                val fg by animateColorAsState(
                    if (sel) scheme.onPrimary else scheme.onSurfaceVariant, Motion.standardColor, label = "tabFg")
                Box(
                    Modifier
                        .clip(T.ShapePill)
                        .background(bg)
                        .clickable { onSymTab(i) }
                        .padding(horizontal = 14.dp, vertical = 5.dp),
                ) {
                    Text(tab.label, fontSize = 13.sp, color = fg, maxLines = 1)
                }
            }
            item {
                Box(
                    Modifier
                        .clip(T.ShapePill)
                        .background(funcBg)
                        .clickable { onGotoPage(KbPage.Edit) }
                        .padding(horizontal = 14.dp, vertical = 5.dp),
                ) {
                    Text("编辑", fontSize = 13.sp, color = funcFg, maxLines = 1)
                }
            }
        }
        // 符号网格 4×10
        val keys = Symbols.tabs[symTab.coerceIn(0, Symbols.tabs.lastIndex)].keys
        val isWide = keys.any { it.length > 2 }
        val cols = if (isWide) 4 else 10
        repeat(4) { r ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(T.KeyGap)) {
                val start = r * cols
                val rowKeys = keys.subList(start.coerceAtMost(keys.size),
                    (start + cols).coerceAtMost(keys.size))
                if (rowKeys.isEmpty()) {
                    repeat(cols) { SpacerLike(Modifier.weight(1f)) }
                } else {
                    rowKeys.forEach { k ->
                        KeyCap(k, scheme.surface, scheme.onSurface, Modifier.weight(1f),
                            fontSize = if (isWide) 12.sp else if (k.length == 1) 20.sp else 14.sp,
                            onClick = { onText(k) })
                    }
                    repeat(cols - rowKeys.size) { SpacerLike(Modifier.weight(1f)) }
                }
            }
        }
        // 底行
        Row(Modifier.fillMaxWidth().padding(top = 2.dp),
            horizontalArrangement = Arrangement.spacedBy(T.KeyGap)) {
            KeyCap("ABC", funcBg, funcFg, Modifier.weight(1.4f), onClick = { onGotoPage(KbPage.Letters) })
            KeyCap("空格", scheme.surface, scheme.onSurface, Modifier.weight(5f), small = true, onClick = onSpace)
            KeyCap("退格", funcBg, funcFg, Modifier.weight(1.4f),
                icon = Icons.AutoMirrored.Filled.Backspace, onRepeat = onBackspace, onClick = onBackspace)
            KeyCap(enterLabel, scheme.primary, scheme.onPrimary, Modifier.weight(1.4f),
                small = enterLabel.length > 1, onClick = onEnter)
        }
    }
}

@Composable
private fun SpacerLike(modifier: Modifier) {
    Box(modifier.height(T.KeyGap))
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
    val scheme = MaterialTheme.colorScheme
    val funcBg = scheme.surfaceContainerHighest
    val funcFg = scheme.onSurfaceVariant
    Column(
        Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 4.dp),
        verticalArrangement = Arrangement.spacedBy(T.KeyGap),
    ) {
        // 第一行：光标移动
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(T.KeyGap)) {
            listOf("←", "→", "↑", "↓", "⇱", "⇲", "⇤", "⇥", "⌫", "⏎").forEachIndexed { i, k ->
                KeyCap(k, funcBg, funcFg, Modifier.weight(1f), onClick = {
                    when (i) {
                        8 -> onBackspace()
                        9 -> onEnter()
                        else -> onEditKey(k)
                    }
                })
            }
        }
        // 第二行：剪贴板
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(T.KeyGap)) {
            listOf("全选", "复制", "粘贴", "剪切", "撤销", "重做", "清空", "设置", "搜索", "换行").forEach { k ->
                KeyCap(k, if (k == "设置") funcBg else scheme.surface,
                    if (k == "设置") funcFg else scheme.onSurface,
                    Modifier.weight(1f),
                    fontSize = 12.sp, onClick = {
                        if (k == "设置") onOpenSettings() else onEditKey(k)
                    })
            }
        }
        Row(Modifier.fillMaxWidth().padding(top = 4.dp),
            horizontalArrangement = Arrangement.spacedBy(T.KeyGap)) {
            KeyCap("ABC", funcBg, funcFg, Modifier.weight(1.4f), onClick = { onGotoPage(KbPage.Letters) })
            KeyCap("123", funcBg, funcFg, Modifier.weight(1.4f), onClick = { onGotoPage(KbPage.Symbols) })
            KeyCap("空格", scheme.surface, scheme.onSurface, Modifier.weight(5f), small = true,
                onClick = { onEditKey(" ") })
            KeyCap(enterLabel, scheme.primary, scheme.onPrimary, Modifier.weight(1.4f),
                small = enterLabel.length > 1, onClick = onEnter)
        }
    }
}
