package com.uniability.typability

import android.content.Intent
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
    private var comments by mutableStateOf(emptyList<String>())
    private var ascii by mutableStateOf(false)
    private var shiftOn by mutableStateOf(false)
    private var page by mutableStateOf(com.uniability.typability.ui.KbPage.Letters)
    private var symTab by mutableStateOf(0)
    private var enterLabel by mutableStateOf("换行")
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
                    comments = comments,
                    ascii = ascii,
                    shiftOn = shiftOn,
                    page = page,
                    symTab = symTab,
                    safeBottomPx = systemBottomInset,
                    onChar = { ch, shift ->
                        val keysym = if (shift && ch in 'a'..'z') ch.uppercaseChar().code else ch.code
                        apply(Rime.processKey(keysym, if (shift) 1 else 0))
                        if (shift) shiftOn = false   // Shift 一次后复位
                    },
                    onText = { s ->
                        if (s.length == 1) apply(Rime.processKey(s[0].code, 0))
                        else {
                            // 颜文字/emoji 直接上屏（成品，不过 rime）
                            currentInputConnection?.commitText(s, 1)
                        }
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
                                ic.sendKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_ENTER))
                                ic.sendKeyEvent(KeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_ENTER))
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
                    onToggleShift = { shiftOn = !shiftOn },
                    onGotoPage = { page = it },
                    onSymTab = { symTab = it },
                    onSelectCandidate = { apply(Rime.select(it)) },
                    onLongSelectCandidate = { apply(Rime.deleteCandidate(it)) },
                    onPageCandidates = { apply(Rime.changePage(it)) },
                    onEditKey = { handleEditKey(it) },
                    enterLabel = enterLabel,
                    onOpenSettings = {
                        startActivity(
                            Intent(this, SettingsActivity::class.java)
                                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                        )
                    },
                )
            }
        }
        return view
    }

    /** 编辑页动作：光标移动 / Home/End / 全选 / 剪贴板 / 撤销重做 */
    private fun handleEditKey(k: String) {
        val ic = currentInputConnection ?: return
        fun key(code: Int, meta: Int = 0) {
            ic.sendKeyEvent(KeyEvent(0, 0, KeyEvent.ACTION_DOWN, code, 0, meta))
            ic.sendKeyEvent(KeyEvent(0, 0, KeyEvent.ACTION_UP, code, 0, meta))
        }
        when (k) {
            "←" -> key(KeyEvent.KEYCODE_DPAD_LEFT)
            "→" -> key(KeyEvent.KEYCODE_DPAD_RIGHT)
            "↑" -> key(KeyEvent.KEYCODE_DPAD_UP)
            "↓" -> key(KeyEvent.KEYCODE_DPAD_DOWN)
            "⇱" -> { // Home
                val t = ic.getTextBeforeCursor(100000, 0)
                ic.setSelection(t?.length ?: 0, t?.length ?: 0)
            }
            "⇲" -> { // End
                val b = ic.getTextBeforeCursor(100000, 0)?.length ?: 0
                val a = ic.getTextAfterCursor(100000, 0)?.length ?: 0
                ic.setSelection(b + a, b + a)
            }
            "⇤", "全选" -> key(KeyEvent.KEYCODE_A, KeyEvent.META_CTRL_ON)
            "⇥", "选中" -> key(KeyEvent.KEYCODE_A, KeyEvent.META_CTRL_ON)
            "复制" -> key(KeyEvent.KEYCODE_C, KeyEvent.META_CTRL_ON)
            "剪切" -> key(KeyEvent.KEYCODE_X, KeyEvent.META_CTRL_ON)
            "粘贴" -> {
                val cm = getSystemService(CLIPBOARD_SERVICE) as android.content.ClipboardManager
                val txt = cm.primaryClip?.getItemAt(0)?.coerceToText(this)
                if (!txt.isNullOrEmpty()) ic.commitText(txt, 1)
            }
            "撤销" -> key(KeyEvent.KEYCODE_Z, KeyEvent.META_CTRL_ON)
            "重做" -> key(KeyEvent.KEYCODE_Z, KeyEvent.META_CTRL_ON or KeyEvent.META_SHIFT_ON)
            "清空" -> { key(KeyEvent.KEYCODE_A, KeyEvent.META_CTRL_ON); key(KeyEvent.KEYCODE_DEL) }
            "搜索" -> ic.performEditorAction(EditorInfo.IME_ACTION_SEARCH)
            "分享" -> {}
            " " -> ic.commitText(" ", 1)
        }
    }

    override fun onStartInput(info: EditorInfo?, restarting: Boolean) {
        super.onStartInput(info, restarting)
        // 回车键按 App 的动作显示「搜索/发送/完成/换行」（对照 Trime enter_labels）
        enterLabel = when (info?.imeOptions?.and(EditorInfo.IME_MASK_ACTION)) {
            EditorInfo.IME_ACTION_SEARCH -> "搜索"
            EditorInfo.IME_ACTION_SEND -> "发送"
            EditorInfo.IME_ACTION_GO -> "前往"
            EditorInfo.IME_ACTION_DONE -> "完成"
            EditorInfo.IME_ACTION_NEXT -> "下一"
            EditorInfo.IME_ACTION_PREVIOUS -> "上一"
            else -> info?.actionLabel?.toString()?.takeIf { it.isNotBlank() } ?: "换行"
        }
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
        comments = st.comments
        ascii = st.ascii
    }

    private fun isNightMode(): Boolean {
        val mode = resources.configuration.uiMode and
            android.content.res.Configuration.UI_MODE_NIGHT_MASK
        return mode == android.content.res.Configuration.UI_MODE_NIGHT_YES
    }
}
