package com.uniability.typability.ui

import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ExperimentalMaterial3ExpressiveApi
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * Typability 键盘主题（M3 Expressive 口径）。
 *
 * 决策顺序遵循 m3e-craft：先色板与 roles → shape 档位 → type 层级 → motion 档位。
 * 禁止字面量圆角/毫秒：圆角全走 ShapeTokens，动画全走 MotionTokens。
 *
 * 视觉对标 Gboard：浅灰键盘底 + 白色键帽 + 低饱和容器 + 单一蓝色强调；
 * M3E 的表达性体现在大圆角容器、按下态 spring、药丸候选。
 */
object T {
    // ---- 色板（source → roles）----
    val Primary = Color(0xFF2D6CDF)
    val OnPrimary = Color(0xFFFFFFFF)
    val PrimaryContainer = Color(0xFFDCE6FF)
    val OnPrimaryContainer = Color(0xFF0B2A63)

    // 浅色：键盘底 surfaceContainer、键帽 surface、候选容器 surfaceContainerLow
    val LightKeyboard = Color(0xFFEDEFF2)
    val LightKey = Color(0xFFFFFFFF)
    val LightKeyFunc = Color(0xFFDDE1E6)
    val LightCandidate = Color(0xFFF7F8FA)
    val LightOnSurface = Color(0xFF1A1C1E)
    val LightOnSurfaceVariant = Color(0xFF5A6070)

    // 暗色：整套走 dark scheme，不做「换黑底」。
    // 键帽要比键盘底明显亮一档，否则糊成一片（Gboard 暗色的做法）
    val DarkKeyboard = Color(0xFF1B1E23)
    val DarkKey = Color(0xFF3A4049)
    val DarkKeyFunc = Color(0xFF272B31)
    val DarkCandidate = Color(0xFF23272D)
    val DarkOnSurface = Color(0xFFE6E8EB)
    val DarkOnSurfaceVariant = Color(0xFF9AA0A8)

    // ---- shape 档位（S1 十档标尺的语义归档）----
    val ShapeKey = RoundedCornerShape(12.dp)        // 键帽：medium（Gboard 观感更饱满）
    val ShapeKeyLarge = RoundedCornerShape(16.dp)   // 空格/回车：large
    val ShapeCandidate = RoundedCornerShape(24.dp)  // 候选容器：large
    val ShapePill = RoundedCornerShape(50)          // 药丸候选：full

    // ---- type 层级（T 档位）----
    // Gboard 口径：首选候选最大、次选候选与键帽同级、preedit 是编码行不做主角。
    // （m3e-accept 首轮评审 B3 FAIL：候选字号曾大于键帽、preedit 垫底）
    val TypeCandidateFirst = TextStyle(fontSize = 21.sp, fontWeight = FontWeight.SemiBold)
    val TypeCandidate = TextStyle(fontSize = 17.sp, fontWeight = FontWeight.Normal)
    val TypePreedit = TextStyle(fontSize = 20.sp, fontWeight = FontWeight.Medium)
    val TypeKey = TextStyle(fontSize = 21.sp, fontWeight = FontWeight.Medium)
    val TypeKeySmall = TextStyle(fontSize = 13.sp, fontWeight = FontWeight.Medium)

    // ---- 尺寸档位（S 档位，禁字面量）----
    val KeyHeight = 52.dp          // 键帽固定高（消除行高漂移）
    val KeyHeightMax = 68.dp      // 键帽高度上限：窗口高时只让行间距变大，键帽不变形
    val CandidateHeight = 42.dp   // 候选药丸固定高（首选/次选同高）
    val KeyGap = 6.dp             // 键间距统一
    // 底部安全区：ColorOS 会在 IME 窗口右下角叠「切换输入法」按钮与手势条，
    // 底行若顶到窗口底会被压住——留出安全区把底行抬上去（见 KeySafeBottom）。
    val KeySafeBottom = 28.dp
    /** 系统 inset 的上限：OPPO 的 IME 窗口 inset 含整块底部区域，不钳会顶出大片空白 */
    val KeySafeMax = 48.dp
}

/** 键盘专用色板：随系统深浅色切换。 */
@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
fun keyboardColorScheme(dark: Boolean) = if (dark) {
    darkColorScheme(
        primary = T.Primary,
        onPrimary = T.OnPrimary,
        primaryContainer = Color(0xFF24437F),
        onPrimaryContainer = Color(0xFFD7E3FF),
        surface = T.DarkKey,
        onSurface = T.DarkOnSurface,
        surfaceVariant = T.DarkKeyFunc,
        onSurfaceVariant = T.DarkOnSurfaceVariant,
        surfaceContainer = T.DarkKeyboard,
        surfaceContainerLow = T.DarkCandidate,
        surfaceContainerHighest = T.DarkKeyFunc,
        background = T.DarkKeyboard,
    )
} else {
    lightColorScheme(
        primary = T.Primary,
        onPrimary = T.OnPrimary,
        primaryContainer = T.PrimaryContainer,
        onPrimaryContainer = T.OnPrimaryContainer,
        surface = T.LightKey,
        onSurface = T.LightOnSurface,
        surfaceVariant = T.LightKeyFunc,
        onSurfaceVariant = T.LightOnSurfaceVariant,
        surfaceContainer = T.LightKeyboard,
        surfaceContainerLow = T.LightCandidate,
        surfaceContainerHighest = T.LightKeyFunc,
        background = T.LightKeyboard,
    )
}

/** 键盘专用 MaterialTheme（不污染宿主 App 主题）。 */
@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
fun TypabilityKeyboardTheme(dark: Boolean, content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = keyboardColorScheme(dark),
        content = content,
    )
}
