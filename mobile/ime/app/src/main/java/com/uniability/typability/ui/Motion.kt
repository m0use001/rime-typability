package com.uniability.typability.ui

import androidx.compose.animation.core.AnimationSpec
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring

/**
 * motion 档位（m3e-craft 决策第 4 步：任何调用点不许写毫秒字面量）。
 * 三档弹簧对应 M3 Expressive 的 spatial / effects / default 语义。
 */
object Motion {
    /** quick：按键按下/抬起、候选点击等瞬时反馈（快、几乎不回弹） */
    val quick: AnimationSpec<Float> = spring(
        dampingRatio = 0.9f,
        stiffness = Spring.StiffnessMediumLow,
    )

    /** standard：面板出现/消失、页切换 */
    val standard: AnimationSpec<Float> = spring(
        dampingRatio = 0.9f,
        stiffness = Spring.StiffnessMedium,
    )

    /** emphasized：大幅位移或形变（键帽按下缩放、药丸展开） */
    val emphasized: AnimationSpec<Float> = spring(
        dampingRatio = 0.7f,
        stiffness = Spring.StiffnessMediumLow,
    )

    /** standard 的颜色版本：候选药丸底色/文字色切换 */
    val standardColor: AnimationSpec<androidx.compose.ui.graphics.Color> = spring(
        dampingRatio = 0.9f,
        stiffness = Spring.StiffnessMedium,
    )
}
