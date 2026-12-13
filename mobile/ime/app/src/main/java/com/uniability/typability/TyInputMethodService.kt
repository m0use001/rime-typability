package com.uniability.typability

import android.inputmethodservice.InputMethodService
import android.os.Bundle
import android.view.KeyEvent
import android.view.View
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputConnection
import android.widget.LinearLayout
import java.io.File

class TyInputMethodService : InputMethodService(),
    KeyboardView.Listener, CandidateBar.Listener {

    private lateinit var keyboard: KeyboardView
    private lateinit var bar: CandidateBar
    private var ascii = false

    override fun onCreate() {
        super.onCreate()
        TyApplication.ensureRimeData(this)
        Rime.startup(
            TyApplication.sharedDir(this).absolutePath,
            TyApplication.userDir(this).absolutePath,
            "0.1.0",
            fullCheck = !TyApplication.deployedOnce(this),
        )
        TyApplication.markDeployed(this)
    }

    override fun onCreateInputView(): View {
        val density = resources.displayMetrics.density
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(0xFFF2F3F5.toInt())
        }
        bar = CandidateBar(this, this).apply {
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, (48 * density).toInt()
            )
        }
        keyboard = KeyboardView(this, this).apply {
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, (250 * density).toInt()
            )
        }
        root.addView(bar)
        root.addView(keyboard)
        return root
    }

    override fun onStartInput(info: EditorInfo?, restarting: Boolean) {
        super.onStartInput(info, restarting)
        // 系统可能在 onCreateInputView 之前调 onStartInput——此时 UI 还没建
        if (!this::bar.isInitialized || !this::keyboard.isInitialized) return
        if (!restarting) render(Rime.clear())
    }

    // ---------- KeyboardView.Listener ----------

    override fun onKey(keysym: Int, shift: Boolean) {
        val st = Rime.processKey(keysym, if (shift) 1 else 0)
        apply(st)
    }

    override fun onSpace() {
        val st = Rime.processKey(0x20, 0)
        if (!st.consumed) {
            if (st.candidates.isNotEmpty()) apply(Rime.select(0))
            else currentInputConnection?.commitText(" ", 1)
        } else apply(st)
    }

    override fun onEnter() {
        val st = Rime.processKey(0xFF0D, 0)
        if (!st.consumed) {
            currentInputConnection?.let { ic ->
                // 无组合：执行 App 的动作（搜索/发送/换行）
                ic.sendKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_ENTER))
                ic.sendKeyEvent(KeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_ENTER))
            }
        } else apply(st)
    }

    override fun onBackspace() {
        val st = Rime.deleteBack()
        if (!st.consumed) {
            currentInputConnection?.deleteSurroundingText(1, 0)
        } else apply(st)
    }

    override fun onToggleMode() {
        ascii = !ascii
        Rime.setOption("ascii_mode", ascii)
        keyboard.setAscii(ascii)
        render(Rime.clear())
    }

    override fun onPage(symbols: Boolean) { /* 纯 UI 切页，rime 无感 */ }

    // ---------- CandidateBar.Listener ----------

    override fun onSelect(index: Int) {
        apply(Rime.select(index))
    }

    override fun onCandidatePage(backward: Boolean) {
        apply(Rime.changePage(backward))
    }

    // ---------- 硬件键盘 ----------

    override fun onEvaluateFullscreenMode() = false

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        val ic: InputConnection? = currentInputConnection
        if (ic == null) return super.onKeyDown(keyCode, event)
        val unicode = event.getUnicodeChar()
        val keysym = when {
            unicode in 'a'.code..'z'.code || unicode in 'A'.code..'Z'.code -> unicode
            keyCode == KeyEvent.KEYCODE_SPACE -> 0x20
            keyCode == KeyEvent.KEYCODE_ENTER -> 0xFF0D
            keyCode == KeyEvent.KEYCODE_DEL -> 0xFF08
            else -> 0
        }
        if (keysym == 0) return super.onKeyDown(keyCode, event)
        val st = Rime.processKey(keysym, if (event.isShiftPressed) 1 else 0)
        if (st.consumed) { apply(st); return true }
        return super.onKeyDown(keyCode, event)
    }

    // ---------- 状态渲染 ----------

    private fun apply(st: Rime.State) {
        st.commit?.let { currentInputConnection?.commitText(it, 1) }
        render(st)
    }

    private fun render(st: Rime.State) {
        bar.update(st.preedit, st.candidates)
        ascii = st.ascii
        keyboard.setAscii(ascii)
    }
}
