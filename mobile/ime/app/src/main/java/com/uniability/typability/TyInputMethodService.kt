package com.uniability.typability

import android.inputmethodservice.InputMethodService
import android.os.Bundle
import android.view.KeyEvent
import android.view.View
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputConnection
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.ComposeView
import com.uniability.typability.ui.KeyboardPanel
import com.uniability.typability.ui.TypabilityKeyboardTheme

/**
 * IME 服务：桥接 librime（native）与 Compose 键盘层。
 * 状态只有四个：preedit / candidates / ascii / symbols。
 */
class TyInputMethodService : InputMethodService() {

    // Compose 侧状态
    private var preedit by mutableStateOf("")
    private var candidates by mutableStateOf(emptyList<String>())
    private var ascii by mutableStateOf(false)
    private var symbols by mutableStateOf(false)
    private var composeView: ComposeView? = null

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
        val view = ComposeView(this).apply {
            setViewCompositionStrategy(
                androidx.compose.ui.platform.ViewCompositionStrategy.DisposeOnDetachedFromWindow
            )
        }
        composeView = view
        view.setContent {
            TypabilityKeyboardTheme(dark = isNightMode()) {
                KeyboardPanel(
                    preedit = preedit,
                    candidates = candidates,
                    ascii = ascii,
                    shiftOn = false,
                    symbols = symbols,
                    onKey = { ch, shift ->
                        val keysym = if (ch in 'a'..'z') ch.code else ch.code
                        apply(Rime.processKey(keysym, if (shift) 1 else 0))
                    },
                    onSymbol = { s ->
                        apply(Rime.processKey(s.first().code, 0))
                    },
                    onBackspace = {
                        val st = Rime.deleteBack()
                        if (!st.consumed) currentInputConnection?.deleteSurroundingText(1, 0)
                        else apply(st)
                    },
                    onEnter = {
                        val st = Rime.processKey(0xFF0D, 0)
                        if (!st.consumed) {
                            currentInputConnection?.let { ic ->
                                ic.sendKeyEvent(
                                    KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_ENTER)
                                )
                                ic.sendKeyEvent(
                                    KeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_ENTER)
                                )
                            }
                        } else apply(st)
                    },
                    onSpace = {
                        val st = Rime.processKey(0x20, 0)
                        if (!st.consumed) {
                            if (st.candidates.isNotEmpty()) apply(Rime.select(0))
                            else currentInputConnection?.commitText(" ", 1)
                        } else apply(st)
                    },
                    onToggleAscii = {
                        ascii = !ascii
                        Rime.setOption("ascii_mode", ascii)
                        apply(Rime.clear())
                    },
                    onToggleSymbols = { symbols = !symbols },
                    onSelectCandidate = { apply(Rime.select(it)) },
                    onPageCandidates = { apply(Rime.changePage(it)) },
                )
            }
        }
        return view
    }

    override fun onStartInput(info: EditorInfo?, restarting: Boolean) {
        super.onStartInput(info, restarting)
        if (!restarting) apply(Rime.clear())
    }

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

    private fun apply(st: Rime.State) {
        st.commit?.let { currentInputConnection?.commitText(it, 1) }
        preedit = st.preedit
        candidates = st.candidates
        ascii = st.ascii
    }

    private fun isNightMode(): Boolean {
        val mode = resources.configuration.uiMode and
            android.content.res.Configuration.UI_MODE_NIGHT_MASK
        return mode == android.content.res.Configuration.UI_MODE_NIGHT_YES
    }
}
