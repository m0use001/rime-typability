package com.uniability.typrobe

import android.os.Bundle
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.app.Activity

/**
 * 真机延迟探针：同一套 int8 三件套在手机 CPU 上的 greedy 解码耗时。
 * 用例覆盖：单音节/双音节/四音节 + 长上文；冷启动（首跑）与热态（重复 5 次取后 3 次均值）。
 * 产物：屏幕文本 + /data/local/tmp/typrobe_result.txt（adb pull）。
 */
class MainActivity : Activity() {
    private lateinit var log: StringBuilder

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val tv = TextView(this)
        val scroll = ScrollView(this).apply { addView(tv) }
        setContentView(scroll)
        log = StringBuilder()
        Thread {
            val report = run()
            runOnUiThread { tv.text = report }
            try {
                java.io.File(getExternalFilesDir(null), "typrobe_result.txt")
                    .writeText(report)
            } catch (_: Exception) {}
        }.start()
    }

    private fun p(s: String) {
        log.append(s).append('\n')
        android.util.Log.i("TyProbe", s)  // adb logcat -s TyProbe 可全量抓
    }

    private fun run(): String {
        val t0 = System.currentTimeMillis()
        try {
            val v = TyDecoder.loadVocab(assets)
            // 优先 nightly 指针模型；缺失回落 _max320_int8
            val pfx = listOf("_max320_nightly_int8", "_max320_int8").firstOrNull { p ->
                try { assets.open("onnx_enc$p.onnx").close(); true } catch (_: Exception) { false }
            } ?: return fail("no model found in assets")
            p("model prefix: $pfx")
            val dec = TyDecoder(assets, pfx)
            p("vocab ${v.char2id.size} chars, load ${System.currentTimeMillis() - t0}ms")

            // 预热一次（JIT/内存分配/频率爬升）
            dec.greedy(v, "", "ni", estSyl = 1)
            p("--- warmup done ---")

            data class Case(val name: String, val ctx: String, val py: String, val est: Int)
            val cases = listOf(
                Case("1syl", "", "ni", 1),
                Case("2syl", "", "beijing", 2),
                Case("4syl", "", "juesiding", 3),
                Case("6syl+ctx64", "我们昨天讨论的那个方案还有一些需要改进的地方需要重新评估一下再决定是否继续推进项目".takeLast(64), "juesiding", 3),
                Case("8syl", "", "jisuanjixitongjiagou", 6),
            )
            for (c in cases) {
                // 冷：第一次
                val (_, cold) = dec.greedy(v, c.ctx, c.py, estSyl = c.est)
                // 热：3 次取均值
                var sum = 0L; var encSum = 0L; var firstSum = 0L; var out = ""
                repeat(3) {
                    val (txt, t) = dec.greedy(v, c.ctx, c.py, estSyl = c.est)
                    sum += t.totalMs; encSum += t.encMs; firstSum += t.firstMs; out = txt
                }
                p(String.format(
                    "%-12s cold=%3dms  hot=%3dms (enc=%d first=%d)  out=%s",
                    c.name, cold.totalMs, sum / 3, encSum / 3, firstSum / 3, out))
            }
            p("=== done in ${System.currentTimeMillis() - t0}ms ===")
        } catch (e: Throwable) {
            p("ERROR: $e")
            e.stackTraceToString().take(1500).split("\n").forEach { p(it) }
        }
        return log.toString()
    }

    private fun fail(msg: String): String { p("FAIL: $msg"); return log.toString() }
}
