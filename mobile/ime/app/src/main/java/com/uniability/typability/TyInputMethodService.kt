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
    /** Shift 锁定（Gboard：双击 Shift 锁大写） */
    private var shiftLocked by mutableStateOf(false)
    private var page by mutableStateOf(com.uniability.typability.ui.KbPage.Letters)
    /** 页面栈：任何二级页都能逐级返回（Gboard 的页面树交互） */
    private val pageStack = ArrayDeque<com.uniability.typability.ui.KbPage>()
    private var symTab by mutableStateOf(0)
    private var enterLabel by mutableStateOf("换行")
    /** 系统底部安全区（导航栏/手势条）像素——与固定安全区取大者，避免被系统按钮压住 */
    private var systemBottomInset by mutableStateOf(0)
    /** 深浅色（configChanges 声明后由 onConfigurationChanged 手动同步，Compose 侧据此换色板） */
    private var nightMode by mutableStateOf(false)
    /** 剪贴板历史（本地自建，系统无历史 API） */
    private var clipboardItems by mutableStateOf(emptyList<com.uniability.typability.ui.ClipboardItem>())
    private var clipListener: android.content.ClipboardManager.OnPrimaryClipChangedListener? = null

    override fun onCreate() {
        super.onCreate()
        android.util.Log.i("tyime", "onCreate")
        nightMode = isNightMode()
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

        // 剪贴板历史：只在设备本地记录，不上传（隐私硬规则）
        clipListener = ClipboardHistory.listen(this) { refreshClipboard() }
        refreshClipboard()
    }

    private fun refreshClipboard() {
        clipboardItems = ClipboardHistory.load(this).map {
            com.uniability.typability.ui.ClipboardItem(it.text, it.time)
        }
    }

    override fun onDestroy() {
        clipListener?.let {
            (getSystemService(CLIPBOARD_SERVICE) as android.content.ClipboardManager)
                .removePrimaryClipChangedListener(it)
        }
        lifecycleRegistry.currentState = Lifecycle.State.DESTROYED
        super.onDestroy()
    }

    override fun onCreateInputView(): View {
        android.util.Log.i("tyime", "onCreateInputView decor=${window?.window?.decorView != null}")
        attachOwners()
        val view = ComposeView(this)
        // 深浅色切换等配置变化会让 IME 窗口 detach/attach：
        // 用 DisposeOnDetachedFromWindow 会在 detach 时销毁 composition 且 attach 后不恢复，
        // 结果暗色下键盘只剩窗口背景（键帽全没了）。改为随 ViewTree 生命周期释放。
        view.setViewCompositionStrategy(
            androidx.compose.ui.platform.ViewCompositionStrategy.DisposeOnViewTreeLifecycleDestroyed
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
        view.setContent {
            TypabilityKeyboardTheme(dark = nightMode) {
                KeyboardPanel(
                    preedit = preedit,
                    candidates = candidates,
                    comments = comments,
                    ascii = ascii,
                    shiftOn = shiftOn,
                    shiftLocked = shiftLocked,
                    page = page,
                    symTab = symTab,
                    safeBottomPx = systemBottomInset,
                    onChar = { ch, shift ->
                        if (ascii) {
                            // 英文模式：字符直接上屏，不走引擎
                            // （引擎的 ascii_mode option 切过去后组合会话会哑，改由这一层分流）
                            val s =
                                if (shift && ch in 'a'..'z') ch.uppercaseChar().toString()
                                else ch.toString()
                            currentInputConnection?.commitText(s, 1)
                        } else {
                            val keysym =
                                if (shift && ch in 'a'..'z') ch.uppercaseChar().code else ch.code
                            apply(Rime.processKey(keysym, if (shift) 1 else 0))
                            if (shift && !shiftLocked) shiftOn = false   // Shift 一次后复位（锁定时保持）
                        }
                    },
                    onText = { s ->
                        when {
                            ascii -> currentInputConnection?.commitText(s, 1)
                            // 中文拼音用 v 表示 ü（Gboard：长按 v 弹 ü，点选后按 v 上屏）
                            s == "ü" -> apply(Rime.processKey('v'.code, 0))
                            // ASCII 单字符走引擎
                            s.length == 1 && s[0].code in 0x20..0x7E ->
                                apply(Rime.processKey(s[0].code, 0))
                            // 其余（emoji / 颜文字 / 变音符号）直接上屏
                            else -> currentInputConnection?.commitText(s, 1)
                        }
                    },
                    onBackspace = {
                        val st = Rime.deleteBack()
                        if (!st.consumed) currentInputConnection?.deleteSurroundingText(1, 0)
                        else apply(st)
                    },
                    onBackspaceWord = {
                        // 退格键左滑：删整词（Gboard 手势）
                        val st = Rime.deleteWord()
                        if (st.preedit.isEmpty() && !st.consumed) {
                            currentInputConnection?.deleteSurroundingText(1, 0)
                        } else apply(st)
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
                        if (ascii) {
                            currentInputConnection?.commitText(" ", 1)
                        } else {
                            val st = Rime.processKey(0x20, 0)
                            if (!st.consumed) {
                                if (st.candidates.isNotEmpty()) apply(Rime.select(0))
                                else currentInputConnection?.commitText(" ", 1)
                            } else apply(st)
                        }
                    },
                    onToggleAscii = {
                        // 中英切换完全在这一层做：不再依赖引擎的 ascii_mode option
                        // （切过去后引擎组合会话会哑，字母键全部无响应）
                        android.util.Log.i("tyime", "toggleAscii -> ${!ascii}")
                        ascii = !ascii
                        apply(Rime.clear())
                    },
                    onToggleShift = {
                        if (shiftLocked) {
                            shiftLocked = false
                            shiftOn = false
                        } else shiftOn = !shiftOn
                    },
                    onLockShift = {           // 双击 Shift = 锁定大写（Gboard 手势）
                        shiftLocked = true
                        shiftOn = true
                    },
                    onGotoPage = { gotoPage(it) },
                    onBack = { goBack() },
                    onSymTab = { symTab = it },
                    onSelectCandidate = { apply(Rime.select(it)) },
                    onLongSelectCandidate = { apply(Rime.deleteCandidate(it)) },
                    onPageCandidates = { apply(Rime.changePage(it)) },
                    onEditKey = { handleEditKey(it) },
                    clipboardItems = clipboardItems,
                    onPasteClipboard = { text ->
                        currentInputConnection?.commitText(text, 1)
                        page = com.uniability.typability.ui.KbPage.Letters
                    },
                    onClearClipboard = {
                        ClipboardHistory.clear(this)
                        refreshClipboard()
                    },
                    enterLabel = enterLabel,
                    onOpenSettings = {
                        startActivity(
                            Intent(this@TyInputMethodService, SettingsActivity::class.java)
                                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                        )
                    },
                )
            }
        }
        return view
    }

    /**
     * 页面跳转（压栈）。二级页（符号/emoji/剪贴板/编辑）都能逐级返回，
     * 系统返回键与页面左上角返回箭头都走 [goBack]。
     */
    private fun gotoPage(p: com.uniability.typability.ui.KbPage) {
        if (p == page) return
        pageStack.addLast(page)
        page = p
    }

    /** 返回上一级页面；已在最外层则返回 false（此时交给系统收起键盘）。 */
    private fun goBack(): Boolean {
        if (pageStack.isEmpty()) return false
        page = pageStack.removeLast()
        return true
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

    /**
     * IME 窗口的 decorView（android:id/parentPanel）上没有 ViewTreeLifecycleOwner /
     * ViewTreeSavedStateRegistryOwner，ComposeView 找不到就会抛
     * IllegalStateException: ViewTreeLifecycleOwner not found。
     * 关键：owner 要挂在 **window decorView** 上（Compose 找不到时正是回头去查它）。
     */
    private fun attachOwners() {
        window?.window?.decorView?.let { decor ->
            decor.setViewTreeLifecycleOwner(this)
            decor.setViewTreeSavedStateRegistryOwner(this)
        }
    }

    /**
     * 深浅色切换：configChanges 拦住了窗口重建，这里只同步状态让 Compose 换色板。
     * 注意：若系统仍重建 IME 窗口，视图由系统重新走 onCreateInputView 流程，无需自建。
     */
    override fun onConfigurationChanged(newConfig: android.content.res.Configuration) {
        super.onConfigurationChanged(newConfig)
        nightMode = newConfig.uiMode and android.content.res.Configuration.UI_MODE_NIGHT_MASK ==
            android.content.res.Configuration.UI_MODE_NIGHT_YES
    }

    override fun onStartInput(info: EditorInfo?, restarting: Boolean) {
        super.onStartInput(info, restarting)
        android.util.Log.i("tyime", "onStartInput restarting=$restarting")
        attachOwners()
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
        if (!restarting) {
            // 新会话一律回到字母页：系统 BACK 键是系统直接收走键盘的（IME 拦不到，
            // InputMethodService.onKeyDown 根本收不到 BACK 事件），
            // 如果二级页状态留着，用户收起再唤起会「停在剪贴板页」，看着像回不来。
            page = com.uniability.typability.ui.KbPage.Letters
            pageStack.clear()
            apply(Rime.clear())
        }
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        // 注意：系统 BACK 键不会派发到这里（Android 由 InputMethodManagerService 直接
        // 收起 IME 窗口），所以「从二级页返回」靠页面左上角的返回箭头实现；
        // 键盘被收起后再次唤起时，onStartInput 会把页面重置回字母页。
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
        // 注意：不要再用 st.ascii 覆盖 ascii 状态——中英切换由这一层自己管
        // （引擎的 ascii_mode option 已被弃用，st.ascii 恒为 false，
        //  一旦回写就会把刚切好的「英文模式」立刻打回中文）
    }

    private fun isNightMode(): Boolean {
        val mode = resources.configuration.uiMode and
            android.content.res.Configuration.UI_MODE_NIGHT_MASK
        return mode == android.content.res.Configuration.UI_MODE_NIGHT_YES
    }
}
