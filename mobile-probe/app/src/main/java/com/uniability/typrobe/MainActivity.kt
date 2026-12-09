package com.uniability.typrobe

import android.app.Activity
import android.os.Bundle
import android.widget.ScrollView
import android.widget.TextView
import java.io.File

/**
 * 真机延迟探针：同一套 int8 三件套在手机 CPU 上的 greedy 解码耗时。
 * 用例覆盖：单音节/双音节/四音节 + 长上文；冷启动（首跑）与热态（重复 3 次取均值）。
 * 同时对比三组执行提供方：CPU 单线程 / CPU 多线程 / NNAPI（系统 NPU）。
 * 产物：屏幕文本 + files/typrobe_result.txt（run-as 可拉）。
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
                File(getExternalFilesDir(null), "typrobe_result.txt").writeText(report)
            } catch (_: Exception) {
            }
        }.start()
    }

    private fun p(s: String) {
        log.append(s).append('\n')
        android.util.Log.i("TyProbe", s)   // adb logcat -s TyProbe 可全量抓
    }

    private data class Case(val name: String, val ctx: String, val py: String, val est: Int)

    private val cases = listOf(
        Case("1syl", "", "ni", 1),
        Case("2syl", "", "beijing", 2),
        Case("4syl", "", "juesiding", 3),
        Case("6syl+ctx64",
            "我们昨天讨论的那个方案还有一些需要改进的地方需要重新评估一下再决定是否继续推进项目".takeLast(64),
            "juesiding", 3),
        Case("8syl", "", "jisuanjixitongjiagou", 6),
    )

    private fun run(): String {
        val t0 = System.currentTimeMillis()
        try {
            val v = TyDecoder.loadVocab(assets)
            val pfx = listOf("_max320_nightly_int8", "_max320_int8").firstOrNull { p ->
                try { assets.open("onnx_enc$p.onnx").close(); true } catch (_: Exception) { false }
            } ?: return fail("no model found in assets")
            p("model prefix: $pfx   vocab ${v.char2id.size} chars")

            // 三组 EP：单线程基线 / 多线程 / NNAPI
            val configs = listOf(
                Triple("cpu-1thread", 1, false),
                Triple("cpu-4thread", 4, false),
                Triple("nnapi", 1, true),
            )
            for ((label, threads, nnapi) in configs) {
                p("")
                p("=== $label (threads=$threads nnapi=$nnapi) ===")
                val dec = try {
                    TyDecoder(assets, pfx, threads = threads, useNnapi = nnapi)
                } catch (e: Throwable) {
                    p("  session init failed: $e")
                    continue
                }
                runCatching { dec.greedy(v, "", "ni", estSyl = 1) }  // 预热
                for (c in cases) {
                    val (_, cold) = dec.greedy(v, c.ctx, c.py, estSyl = c.est)
                    var sum = 0L; var encSum = 0L; var firstSum = 0L; var out = ""
                    repeat(3) {
                        val (txt, t) = dec.greedy(v, c.ctx, c.py, estSyl = c.est)
                        sum += t.totalMs; encSum += t.encMs; firstSum += t.firstMs; out = txt
                    }
                    p(String.format(
                        "%-12s greedy cold=%3dms hot=%3dms (enc=%d first=%d) out=%s",
                        c.name, cold.totalMs, sum / 3, encSum / 3, firstSum / 3, out))
                }
            }

            // beam=2（线上口径）——对两个档位 × XNNPACK 开关
            for ((mPrefix, noX) in listOf(
                    "_max320_nightly_int8" to false,
                    "_max320_nightly_int8" to true,
                    "_flash_int8" to true)) {
                p("")
                p("=== beam=2 cpu-1thread model=$mPrefix noXnnpack=$noX ===")
                val dec = try {
                    TyDecoder(assets, mPrefix, threads = 1, useNnapi = false, noXnnpack = noX)
                } catch (e: Throwable) {
                    p("  session init failed: $e")
                    continue
                }
                runCatching { dec.beam(v, "", "ni", estSyl = 1) }
                for (c in cases) {
                    val (_, cold) = dec.beam(v, c.ctx, c.py, estSyl = c.est)
                    var sum = 0L
                    val outs = mutableListOf<String>()
                    repeat(3) {
                        val (texts, t) = dec.beam(v, c.ctx, c.py, estSyl = c.est)
                        sum += t.totalMs; outs.clear(); outs.addAll(texts)
                    }
                    p(String.format("%-12s beam2 cold=%3dms hot=%3dms  out=%s",
                        c.name, cold.totalMs, sum / 3, outs.joinToString(" | ")))
                }
                // 8syl 跑一次带 debug 的，对照定位 beam 分叉
                dec.beam(v, "", "jisuanjixitongjiagou", estSyl = 6, debug = true)
            }
            p("")
            p("=== done in ${System.currentTimeMillis() - t0}ms ===")
        } catch (e: Throwable) {
            p("ERROR: $e")
            e.stackTraceToString().take(1200).split("\n").forEach { p(it) }
        }
        return log.toString()
    }

    private fun fail(msg: String): String {
        p("FAIL: $msg")
        return log.toString()
    }
}
