package com.uniability.typability.ui

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3ExpressiveApi
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * Typability 键盘主题（M3 Expressive 口径 + Gboard 官方视觉规格）。
 *
 * 色值不是估的：全部来自模拟器自带官方 LatinIME（Gboard 系统版）实机截图的像素采样，
 * 设备 1080×2400 / density 420（2.625 px/dp）。
 *
 * 决策顺序遵循 m3e-craft：先色板与 roles → shape 档位 → type 层级 → motion 档位。
 * 禁止字面量圆角/毫秒：圆角全走 ShapeTokens，动画全走 MotionTokens。
 */
object T {
    // ---- 色板（source → roles）----
    val Primary = Color(0xFF1A73E8)

    // 亮色：官方采样
    val LightKeyboard = Color(0xFFEEEDF4)   // 键盘底（含候选栏）
    val LightKey = Color(0xFFFFFFFF)        // 字母键帽
    val LightAccent = Color(0xFFDDE2F9)     // Shift/退格/逗号/句号：淡蓝紫
    val LightOnSurface = Color(0xFF1A1C1E)
    val LightOnSurfaceVariant = Color(0xFF5F6368)
    val LightSearch = Color(0xFFB2C5FF)     // 搜索/回车键：官方是淡蓝圆底 + 深蓝图标
    val LightSearchFg = Color(0xFF1A3E8F)
    val LightTool = Color(0xFFB2C5FF)       // 候选栏左侧圆形工具钮
    val LightToolFg = Color(0xFF1A3E8F)
    val LightMic = Color(0xFFFFFFFF)        // 右侧圆形钮（白底）
    val LightMicFg = Color(0xFF202124)

    // 暗色：官方采样
    val DarkKeyboard = Color(0xFF1E1F25)
    val DarkKey = Color(0xFF33343A)
    val DarkAccent = Color(0xFF45464F)
    val DarkOnSurface = Color(0xFFE3E3E8)
    val DarkOnSurfaceVariant = Color(0xFF9AA0A6)
    val DarkSearch = Color(0xFFADC7FF)      // 搜索键淡蓝底
    val DarkSearchFg = Color(0xFF062E6F)
    val DarkTool = Color(0xFFADC7FF)
    val DarkToolFg = Color(0xFF062E6F)
    val DarkMic = Color(0xFF45464F)
    val DarkMicFg = Color(0xFFE3E3E8)

    // ---- shape 档位（S1 十档标尺的语义归档）----
    val ShapeKey = RoundedCornerShape(8.dp)         // 键帽：small（官方实测圆角约 8dp）
    val ShapeKeyLarge = RoundedCornerShape(12.dp)   // 空格/回车
    val ShapeCandidate = RoundedCornerShape(16.dp)  // 候选容器（备用）
    val ShapePill = RoundedCornerShape(50)          // 药丸（备用：圆形钮）

    // ---- type 层级（T 档位）----
    // Gboard 口径：候选与键帽同级，首选候选略大加粗；preedit 是编码行不做主角。
    val TypeCandidateFirst = TextStyle(fontSize = 21.sp, fontWeight = FontWeight.SemiBold)
    val TypeCandidate = TextStyle(fontSize = 19.sp, fontWeight = FontWeight.Normal)
    val TypePreedit = TextStyle(fontSize = 20.sp, fontWeight = FontWeight.Normal)
    val TypeKey = TextStyle(fontSize = 21.sp, fontWeight = FontWeight.Normal)
    val TypeKeySmall = TextStyle(fontSize = 13.sp, fontWeight = FontWeight.Normal)
    val TypeHint = TextStyle(fontSize = 10.sp, fontWeight = FontWeight.Normal)

    // ---- 尺寸档位（S 档位，禁字面量）----
    val KeyHeight = 46.dp          // 官方实测键帽高 ≈115px ÷ 2.625 ≈ 44dp，取 46dp
    val KeyGapX = 5.dp             // 官方实测：键帽间横缝 ≈5.33dp（键宽随之收窄到 ≈35.4dp）
    val KeyGapY = 12.dp            // 官方实测行间距 ≈32px ÷ 2.625 ≈ 12dp
    val CandidateHeight = 44.dp   // 候选栏高
    val ToolButtonSize = 32.dp    // 圆钮可见直径（官方口径）
    val TargetSize = 48.dp        // 可点命中区下限（M3E 可点目标），视觉尺寸另计
    val ToolRowHeight = 40.dp     // 圆形工具钮行
    /** 第二行 9 键相对第一行的左偏移（官方实测 ≈0.55 键宽） */
    val Row2Offset = 0.55f
    // 底部安全区：ColorOS 会在 IME 窗口右下角叠「切换输入法」按钮与手势条，
    // 底行若顶到窗口底会被压住——留出安全区把底行抬上去（见 KeySafeBottom）。
    val KeySafeBottom = 28.dp
    /** 系统 inset 的上限：OPPO 的 IME 窗口 inset 含整块底部区域，不钳会顶出大片空白 */
    val KeySafeMax = 48.dp
}

/** 键盘专用扩展 token：Material3 的 colorScheme 没有「键帽/功能键/工具钮」这些角色。 */
@Immutable
data class KeyboardTokens(
    val keyBg: Color,
    val keyFg: Color,
    val accentBg: Color,
    val accentFg: Color,
    val keyboardBg: Color,
    val candidateFg: Color,
    val candidateDivider: Color,
    val searchBg: Color,
    val searchFg: Color,
    val toolBg: Color,
    val toolFg: Color,
    val micBg: Color,
    val micFg: Color,
)

val LocalKeyboardTokens = staticCompositionLocalOf {
    KeyboardTokens(
        keyBg = T.LightKey,
        keyFg = T.LightOnSurface,
        accentBg = T.LightAccent,
        accentFg = T.LightOnSurface,
        keyboardBg = T.LightKeyboard,
        candidateFg = T.LightOnSurface,
        candidateDivider = T.LightOnSurfaceVariant,
        searchBg = T.LightSearch,
        searchFg = T.LightSearchFg,
        toolBg = T.LightTool,
        toolFg = T.LightToolFg,
        micBg = T.LightMic,
        micFg = T.LightMicFg,
    )
}

/** 键盘专用色板：随系统深浅色切换。 */
@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
fun keyboardColorScheme(dark: Boolean) = if (dark) {
    darkColorScheme(
        primary = T.Primary,
        onPrimary = Color(0xFFFFFFFF),
        primaryContainer = Color(0xFF24437F),
        onPrimaryContainer = Color(0xFFD7E3FF),
        surface = T.DarkKey,
        onSurface = T.DarkOnSurface,
        surfaceVariant = T.DarkAccent,
        onSurfaceVariant = T.DarkOnSurfaceVariant,
        surfaceContainer = T.DarkKeyboard,
        surfaceContainerLow = T.DarkKey,
        surfaceContainerHighest = T.DarkAccent,
        background = T.DarkKeyboard,
    )
} else {
    lightColorScheme(
        primary = T.Primary,
        onPrimary = Color(0xFFFFFFFF),
        primaryContainer = Color(0xFFDCE6FF),
        onPrimaryContainer = Color(0xFF0B2A63),
        surface = T.LightKey,
        onSurface = T.LightOnSurface,
        surfaceVariant = T.LightAccent,
        onSurfaceVariant = T.LightOnSurfaceVariant,
        surfaceContainer = T.LightKeyboard,
        surfaceContainerLow = T.LightKey,
        surfaceContainerHighest = T.LightAccent,
        background = T.LightKeyboard,
    )
}

/** 键盘专用 MaterialTheme（不污染宿主 App 主题）。 */
@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
fun TypabilityKeyboardTheme(dark: Boolean, content: @Composable () -> Unit) {
    val tokens = if (dark) {
        KeyboardTokens(
            keyBg = T.DarkKey,
            keyFg = T.DarkOnSurface,
            accentBg = T.DarkAccent,
            accentFg = T.DarkOnSurface,
            keyboardBg = T.DarkKeyboard,
            candidateFg = T.DarkOnSurface,
            candidateDivider = T.DarkOnSurfaceVariant,
            searchBg = T.DarkSearch,
            searchFg = T.DarkSearchFg,
            toolBg = T.DarkTool,
            toolFg = T.DarkToolFg,
            micBg = T.DarkMic,
            micFg = T.DarkMicFg,
        )
    } else {
        KeyboardTokens(
            keyBg = T.LightKey,
            keyFg = T.LightOnSurface,
            accentBg = T.LightAccent,
            accentFg = T.LightOnSurface,
            keyboardBg = T.LightKeyboard,
            candidateFg = T.LightOnSurface,
            candidateDivider = T.LightOnSurfaceVariant,
            searchBg = T.LightSearch,
            searchFg = T.LightSearchFg,
            toolBg = T.LightTool,
            toolFg = T.LightToolFg,
            micBg = T.LightMic,
            micFg = T.LightMicFg,
        )
    }
    androidx.compose.runtime.CompositionLocalProvider(LocalKeyboardTokens provides tokens) {
        MaterialTheme(
            colorScheme = keyboardColorScheme(dark),
            content = content,
        )
    }
}
