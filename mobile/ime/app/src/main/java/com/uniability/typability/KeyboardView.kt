package com.uniability.typability

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.util.TypedValue
import android.view.MotionEvent
import android.view.View

/**
 * 极简 26 键键盘（Canvas 自绘，零依赖）。视觉规范 = Typability 主仓
 * trime/app/src/main/assets/shared/typability.trime.yaml 的移植：
 * 浅灰底、白圆键、功能键浅灰、回车蓝色动作键、无数字行、无 hint 角标。
 */
class KeyboardView(context: Context, private val listener: Listener) : View(context) {

    interface Listener {
        fun onKey(keysym: Int, shift: Boolean)
        fun onSpace()
        fun onEnter()
        fun onBackspace()
        fun onToggleMode()          // 中 / 英
        fun onPage(symbols: Boolean) // 123 <-> 字母
    }

    enum class Page { Letters, Symbols }

    var page = Page.Letters
        private set
    var ascii = false
        private set
    var shiftOn = false
        private set

    // 配色（typability.trime default 方案的 ARGB 移植）
    private val bg = 0xFFF2F3F5.toInt()
    private val keyBg = 0xFFFFFFFF.toInt()
    private val funcBg = 0xFFE4E7EB.toInt()
    private val accent = 0xFF2D6CDF.toInt()
    private val textMain = 0xFF1F2328.toInt()
    private val textFunc = 0xFF57606A.toInt()

    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val stroke = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE; strokeWidth = dp(0.5f); color = 0x14000000
    }
    private val text = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        textAlign = Paint.Align.CENTER; textSize = sp(22f)
    }
    private val textFuncPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        textAlign = Paint.Align.CENTER; textSize = sp(16f)
    }
    private val rect = RectF()

    private val gap = dp(3f)
    private val radius = dp(12f)

    private inner class Key(
        val label: String, val keysym: Int, val widthPct: Float,
        val func: Boolean = false, val action: Int = 0,
    )

    // action: 0=普通 1=shift 2=backspace 3=enter 4=space 5=mode 6=page
    private val letterRows: List<List<Key>> = listOf(
        "qwertyuiop".map { Key(it.toString(), it.code, 10f) },
        "asdfghjkl".map { Key(it.toString(), it.code, 100f / 9) },
        listOf(Key("⇧", 0xFFE1, 14f, func = true, action = 1)) +
            "zxcvbnm".map { Key(it.toString(), it.code, 100f / 7 * 0.72f) } +
            listOf(Key("⌫", 0xFF08, 14f, func = true, action = 2)),
        listOf(
            Key("123", 0, 14f, func = true, action = 6),
            Key("中", 0, 14f, func = true, action = 5),
            Key("", 0x20, 30f, action = 4),
            Key("，", '，'.code, 14f),
            Key("。", '。'.code, 14f),
            Key("⏎", 0xFF0D, 14f, func = true, action = 3),
        ),
    )

    private val symbolRows: List<List<Key>> = listOf(
        listOf("1", "2", "3", "4", "5", "6", "7", "8", "9", "0")
            .map { Key(it, it[0].code, 10f) },
        listOf("-", "/", ":", "_", "（", "）", "【", "】", "、", "—")
            .map { Key(it, it[0].code, 10f) },
        listOf("。", "，", "？", "！", "“", "”", "·", "…", "%", "#")
            .map { Key(it, it[0].code, 10f) },
        listOf(
            Key("返回", 0, 14f, func = true, action = 6),
            Key("中文", 0, 14f, func = true, action = 5),
            Key("", 0x20, 30f, action = 4),
            Key("⌫", 0xFF08, 14f, func = true, action = 2),
            Key("⏎", 0xFF0D, 14f, func = true, action = 3),
        ),
    )

    private fun rows() = if (page == Page.Letters) letterRows else symbolRows

    fun setAscii(v: Boolean) {
        ascii = v
        (rows().last().getOrNull(1))?.let { /* label 在 draw 时动态取 */ }
        invalidate()
    }

    override fun onDraw(canvas: Canvas) {
        canvas.drawColor(bg)
        val w = width.toFloat()
        val h = height.toFloat()
        val rows = rows()
        val rowH = (h - gap * (rows.size + 1)) / rows.size
        var y = gap
        for (row in rows) {
            var x = gap
            for (key in row) {
                val kw = w * key.widthPct / 100f - gap
                rect.set(x, y, x + kw, y + rowH)
                fill.color = when {
                    key.action == 3 -> accent
                    key.func -> funcBg
                    else -> keyBg
                }
                canvas.drawRoundRect(rect, radius, radius, fill)
                if (key.action != 3) canvas.drawRoundRect(rect, radius, radius, stroke)
                val label = when (key.action) {
                    5 -> if (ascii) "英" else "中"
                    4 -> null
                    1 -> if (shiftOn) "⇪" else "⇧"
                    else -> key.label
                }
                if (!label.isNullOrEmpty()) {
                    text.color = if (key.action == 3) 0xFFFFFFFF.toInt()
                    else if (key.func) textFunc else textMain
                    val ty = rect.centerY() - (text.descent() + text.ascent()) / 2
                    canvas.drawText(label, rect.centerX(), ty, text)
                }
                x += w * key.widthPct / 100f
            }
            y += rowH + gap
        }
    }

    override fun onTouchEvent(event: MotionEvent): Boolean {
        if (event.action != MotionEvent.ACTION_UP) return true
        val w = width.toFloat()
        val h = height.toFloat()
        val rows = rows()
        val rowH = (h - gap * (rows.size + 1)) / rows.size
        var y = gap
        for (row in rows) {
            if (event.y in y..(y + rowH)) {
                var x = gap
                for (key in row) {
                    val kw = w * key.widthPct / 100f
                    if (event.x in x..(x + kw - gap)) {
                        handle(key)
                        return true
                    }
                    x += kw
                }
            }
            y += rowH + gap
        }
        return true
    }

    private fun handle(key: Key) {
        when (key.action) {
            1 -> { shiftOn = !shiftOn; invalidate() }
            2 -> listener.onBackspace()
            3 -> listener.onEnter()
            4 -> listener.onSpace()
            5 -> { listener.onToggleMode() }
            6 -> {
                page = if (page == Page.Letters) Page.Symbols else Page.Letters
                listener.onPage(page == Page.Symbols)
                invalidate()
            }
            else -> {
                val ks = if (key.keysym in 'a'.code..'z'.code && shiftOn)
                    key.keysym - 32 else key.keysym
                listener.onKey(ks, shiftOn || ascii)
                if (shiftOn && key.keysym in 'a'.code..'z'.code) {
                    shiftOn = false; invalidate()
                }
            }
        }
    }

    private fun dp(v: Float) =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, resources.displayMetrics)

    private fun sp(v: Float) =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, v, resources.displayMetrics)
}
