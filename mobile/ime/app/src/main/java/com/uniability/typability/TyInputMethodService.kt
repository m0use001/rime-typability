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
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import androidx.lifecycle.setViewTreeLifecycleOwner
import androidx.savedstate.SavedStateRegistry
import androidx.savedstate.SavedStateRegistryController
import androidx.savedstate.SavedStateRegistryOwner
import androidx.savedstate.setViewTreeSavedStateRegistryOwner
import com.uniability.typability.ui.KeyboardPanel
import com.uniability.typability.ui.TypabilityKeyboardTheme

/**
 * IME 服务：桥接 librime（native）与 Compose 键盘层。
 * 状态只有四个：preedit / candidates / ascii / symbols。
 *
 * InputMethodService 既不是 LifecycleOwner 也不是 SavedStateRegistryOwner，
 * 但 ComposeView 挂进 inputView 树时需要 ViewTreeLifecycleOwner /
 * ViewTreeSavedStateRegistryOwner，否则直接崩：
 *   IllegalStateException: ViewTreeLifecycleOwner not found
 */
class TyInputMethodService : InputMethodService(),
    LifecycleOwner,
    SavedStateRegistryOwner {

    private val lifecycleRegistry = LifecycleRegistry(this)
    private val savedStateController = SavedStateRegistryController.create(this)

    override val lifecycle: Lifecycle get() = lifecycleRegistry
    override val savedStateRegistry: SavedStateRegistry
        get() = savedStateController.savedStateRegistry

    // Compose 侧状态
    private var preedit by mutableStateOf("")
    private var candidates by mutableStateOf(emptyList<String>())
    private var ascii by mutableStateOf(false)
    private var symbols by mutableStateOf(false)
    /** 系统底部安全区（导航栏/手势条）像素——与固定安全区取大者，避免被系统按钮压住 */
    private var systemBottomInset by mutableStateOf(0)

    override fun onCreate() {
        super.onCreate()
        savedStateController.performAttach()
        savedStateController.performRestore(null)
        lifecycleRegistry.currentState = Lifecycle.State.RESUMED

        TyApplication.ensureRimeData(this)
        Rime.startup(
            TyApplication.sharedDir(this).absolutePath,
            TyApplication.userDir(this).absolutePath,
            "0.1.0",
            fullCheck = !TyApplication.deployedOnce(this),
        )
        TyApplication.markDeployed(this)
    }

    override fun onDestroy() {
        lifecycleRegistry.currentState = Lifecycle.State.DESTROYED
        super.onDestroy()
    }

    override fun onCreateInputView(): View {
        // IME 窗口的 decorView（android:id/parentPanel）上没有 ViewTreeLifecycleOwner /
        // ViewTreeSavedStateRegistryOwner，ComposeView 找不到就会抛
        // IllegalStateException: ViewTreeLifecycleOwner not found。
        // 关键：owner 要挂在 **window decorView** 上（Compose 找不到时正是回头去查它）。
        window?.window?.decorView?.let { decor ->
            decor.setViewTreeLifecycleOwner(this)
            decor.setViewTreeSavedStateRegistryOwner(this)
        }
        val view = ComposeView(this)
        view.setViewCompositionStrategy(
            androidx.compose.ui.platform.ViewCompositionStrategy.DisposeOnDetachedFromWindow
        )
        // 系统底部 inset（手势条/导航栏）：与固定安全区取大者。
        // ColorOS 还会在 IME 窗口右下角叠「切换输入法」按钮，固定安全区负责那部分。
        androidx.core.view.ViewCompat.setOnApplyWindowInsetsListener(view) { v, insets ->
            val bars = insets.getInsets(
                androidx.core.view.WindowInsetsCompat.Type.systemBars() or
                    androidx.core.view.WindowInsetsCompat.Type.systemGestures()
            )
            systemBottomInset = bars.bottom
            insets
        }
        view.setViewCompositionStrategy(
            androidx.compose.ui.platform.ViewCompositionStrategy.DisposeOnDetachedFromWindow
        )
        view.setContent {
            TypabilityKeyboardTheme(dark = isNightMode()) {
                KeyboardPanel(
                    preedit = preedit,
                    candidates = candidates,
                    ascii = ascii,
                    shiftOn = false,
                    symbols = symbols,
                    safeBottomPx = systemBottomInset,
                    onKey = { ch, shift ->
                        apply(Rime.processKey(ch.code, if (shift) 1 else 0))
                    },
                    onSymbol = { s -> apply(Rime.processKey(s.first().code, 0)) },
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
