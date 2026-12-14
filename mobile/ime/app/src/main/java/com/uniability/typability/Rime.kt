package com.uniability.typability

import java.util.concurrent.Callable
import java.util.concurrent.Executors

/**
 * librime 的 Kotlin 门面。librime 非线程安全，所有调用串行到一个专用线程；
 * 与 UI 的同步通过返回值/回调完成。JNI 契约见 ty_jni.cc。
 */
object Rime {
    private val executor = Executors.newSingleThreadExecutor { r ->
        Thread(r, "rime-main").apply { isDaemon = true }
    }

    @Volatile
    var started = false
        private set

    init {
        System.loadLibrary("tyrime")
    }

    private external fun nativeStartup(
        sharedDir: String, userDir: String, version: String, fullCheck: Boolean
    )

    private external fun nativeExit()
    private external fun nativeProcessKey(keycode: Int, mask: Int): Boolean
    private external fun nativeGetCommit(): String?
    private external fun nativeGetMenu(): Array<String>
    private external fun nativeSelectCandidate(index: Int, shift: Boolean): Boolean
    private external fun nativeDeleteCandidate(index: Int): Boolean
    private external fun nativeChangePage(backward: Boolean): Boolean
    private external fun nativeDeleteBack(): Boolean
    private external fun nativeClear()
    private external fun nativeSetOption(option: String, value: Boolean)
    private external fun nativeGetOption(option: String): Boolean
    private external fun nativeSync(): Boolean
    private external fun nativeDeploy()
    private external fun nativeDecodeCached(req: String): String?
    private external fun nativeDecodeSubmit(req: String)

    /** 一次按键后的完整状态快照，供 UI 渲染。 */
    data class State(
        val consumed: Boolean,
        val commit: String?,
        val preedit: String,
        val candidates: List<String>,
        val comments: List<String>,
        val ascii: Boolean,
    )

    fun startup(sharedDir: String, userDir: String, version: String, fullCheck: Boolean) {
        executor.execute {
            nativeStartup(sharedDir, userDir, version, fullCheck)
            started = true
        }
    }

    fun exit() = executor.execute { nativeExit() }

    /** 处理一个按键（X keysym），同步返回新状态。 */
    fun processKey(keycode: Int, mask: Int = 0): State = executor.submit(Callable {
        val consumed = nativeProcessKey(keycode, mask)
        readState(consumed)
    }).get()

    fun select(index: Int): State = executor.submit(Callable {
        nativeSelectCandidate(index, false)
        readState(true)
    }).get()

    /** 候选长按：从用户词典删除该词（对照 Trime 长按候选删词）。 */
    fun deleteCandidate(index: Int): State = executor.submit(Callable {
        nativeDeleteCandidate(index)
        readState(true)
    }).get()

    fun deleteBack(): State = executor.submit(Callable {
        val ok = nativeDeleteBack()
        if (!ok) { /* 组合为空：交给 IME 处理退格 */ }
        readState(ok)
    }).get()

    /**
     * 删除整个词（Gboard「退格键左滑」手势）。
     * 组合态：退到词边界；已上屏时退化为删一个字符。
     */
    fun deleteWord(): State = executor.submit(Callable {
        var st = readState(false)
        var guard = 0
        while (guard++ < 64) {
            val pre = st.preedit
            if (pre.isEmpty()) break
            val last = pre.last()
            if (!last.isLetterOrDigit() && last != '\'' && last != '’') {
                // 词尾是分隔符：先删掉分隔符即可
                nativeDeleteBack()
                st = readState(true)
                break
            }
            nativeDeleteBack()
            st = readState(true)
        }
        st
    }).get()

    fun clear(): State = executor.submit(Callable {
        nativeClear()
        readState(true)
    }).get()

    fun changePage(backward: Boolean): State = executor.submit(Callable {
        nativeChangePage(backward)
        readState(true)
    }).get()

    fun setOption(name: String, value: Boolean) =
        executor.execute { nativeSetOption(name, value) }

    fun getOption(name: String): Boolean =
        executor.submit(Callable { nativeGetOption(name) }).get()

    fun sync(): Boolean = executor.submit(Callable { nativeSync() }).get()

    /**
     * 异步推理：查缓存（命中即用），未命中则提交后台计算并立刻返回 false。
     * 手机端 filter 在 rime 主线程同步推理会让 CPU 飙到 86%、按键发涩，
     * 所以神经结果走这条「先原生、后补充」的路径。
     */
    fun decodeAsync(req: String): String? {
        val hit = executor.submit(Callable { nativeDecodeCached(req) }).get()
        if (!hit.isNullOrEmpty()) return hit
        executor.execute { nativeDecodeSubmit(req) }
        return null
    }

    fun deploy() = executor.execute { nativeDeploy() }

    private fun readState(consumed: Boolean): State {
        val commit = nativeGetCommit()
        val menu = nativeGetMenu()
        val preedit = menu.getOrElse(0) { "" }
        val n = (menu.size - 1) / 2
        val cands = ArrayList<String>(n)
        val comments = ArrayList<String>(n)
        for (i in 0 until n) cands.add(menu[1 + i])
        for (i in 0 until n) comments.add(menu[1 + n + i])
        return State(
            consumed = consumed,
            commit = commit?.takeIf { it.isNotEmpty() },
            preedit = preedit,
            candidates = cands,
            comments = comments,
            ascii = nativeGetOption("ascii_mode"),
        )
    }
}
