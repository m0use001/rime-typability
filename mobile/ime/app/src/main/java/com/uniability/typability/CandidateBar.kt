package com.uniability.typability

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.util.TypedValue
import android.view.GestureDetector
import android.view.MotionEvent
import android.view.View

/**
 * 候选栏：preedit（编码）+ 候选列表。首选 = 蓝色药丸（神经重排的第一推荐），
 * 其余白底深字。左右滑动 = 翻页。
 */
class CandidateBar(context: Context, private val listener: Listener) : View(context) {

    interface Listener {
        fun onSelect(index: Int)
        fun onCandidatePage(backward: Boolean)
    }

    private var preedit = ""
    private var candidates: List<String> = emptyList()

    private val bg = 0xFFF2F3F5.toInt()
    private val accent = 0xFF2D6CDF.toInt()
    private val pillBg = 0xFFFFFFFF.toInt()
    private val textMain = 0xFF1F2328.toInt()
    private val textPreedit = 0xFF2D6CDF.toInt()

    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val text = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        textSize = sp(22f)
    }
    private val prePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        textSize = sp(16f); color = textPreedit
    }
    private val rect = RectF()

    private var scrollX = 0f
    private val hitRects = ArrayList<RectF>()

    private val gesture = GestureDetector(context, object : GestureDetector.SimpleOnGestureListener() {
        override fun onDown(e: MotionEvent) = true
        override fun onSingleTapUp(e: MotionEvent): Boolean {
            for (i in hitRects.indices)
                if (hitRects[i].contains(e.x, e.y)) { listener.onSelect(i); return true }
            return false
        }
        override fun onScroll(
            e1: MotionEvent?, e2: MotionEvent, dx: Float, dy: Float
        ): Boolean {
            scrollX = (scrollX - dx).coerceIn(0f, (contentWidth() - width).coerceAtLeast(0f))
            invalidate()
            return true
        }
        override fun onLongPress(e: MotionEvent) { /* 长按候选删词：后续 */ }
    })

    fun update(preedit: String, candidates: List<String>) {
        this.preedit = preedit
        this.candidates = candidates
        scrollX = 0f
        invalidate()
    }

    override fun onDraw(canvas: Canvas) {
        canvas.drawColor(bg)
        hitRects.clear()
        var x = dp(10f) - scrollX
        val cy = height / 2f
        if (preedit.isNotEmpty()) {
            canvas.drawText(preedit, x, cy - (prePaint.descent() + prePaint.ascent()) / 2, prePaint)
            x += prePaint.measureText(preedit) + dp(14f)
        }
        val h = dp(36f)
        for (c in candidates) {
            val tw = text.measureText(c)
            val pw = tw + dp(28f)
            rect.set(x, cy - h / 2, x + pw, cy + h / 2)
            fill.color = if (hitRects.isEmpty()) accent else pillBg
            canvas.drawRoundRect(rect, dp(10f), dp(10f), fill)
            text.color = if (hitRects.isEmpty()) 0xFFFFFFFF.toInt() else textMain
            canvas.drawText(c, x + dp(14f), cy - (text.descent() + text.ascent()) / 2, text)
            // 命中区用未滚动的屏幕坐标
            hitRects.add(RectF(rect))
            x += pw + dp(8f)
        }
    }

    override fun onTouchEvent(event: MotionEvent): Boolean = gesture.onTouchEvent(event)

    private fun contentWidth(): Float =
        dp(20f) + candidates.sumOf { (text.measureText(it) + dp(36f)).toDouble() }.toFloat()

    private fun dp(v: Float) =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v, resources.displayMetrics)

    private fun sp(v: Float) =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, v, resources.displayMetrics)
}
