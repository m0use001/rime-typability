package com.uniability.typrobe

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import java.nio.LongBuffer
import kotlin.math.max
import kotlin.math.roundToInt

/**
 * Typability DecoderV2 的 Kotlin 复刻（对齐 training/infer_cpu.py）：
 * enc(联合编码) -> dec_init(首 token + cross-KV) -> dec_step(单 token, KV 缓存)。
 * 目的：真机延迟探针——同一套 int8 三件套在手机 CPU 上多快。
 */
class TyDecoder(private val assets: android.content.res.AssetManager, prefix: String) {

    class Vocab2 private constructor(
        val char2id: Map<String, Int>,
        val letter2id: Map<String, Int>,
        val id2char: Map<Int, String>,
        val bos: Int, val eos: Int, val pad: Int, val unk: Int, val sep: Int,
    ) {
        fun decChars(ids: List<Int>): String =
            ids.mapNotNull { id2char[it] }
                .filter { it !in SPECIALS }
                .joinToString("")
        companion object {
            val SPECIALS = setOf("<pad>", "<bos>", "<eos>", "<unk>")

            /** 手写解析扁平 JSON 对象（不靠正则：Android ICU 正则对转义挑剔）。
             *  vocab2.json 结构：{"char2id":{...},"letter2id":{...},"meta":...} */
            private fun parseFlat(json: String, key: String): HashMap<String, Int> {
                val out = HashMap<String, Int>(8192)
                var i = json.indexOf("\"$key\"")
                if (i < 0) return out
                i = json.indexOf('{', i + key.length + 2)
                require(i >= 0) { "vocab2.json: malformed $key" }
                i += 1
                while (i < json.length) {
                    while (i < json.length && json[i].isWhitespace()) i++
                    if (i >= json.length || json[i] == '}') break
                    if (json[i] == ',') { i++; continue }
                    if (json[i] != '"') break
                    i++
                    val sb = StringBuilder()
                    while (i < json.length && json[i] != '"') {
                        val c = json[i]
                        if (c == '\\' && i + 1 < json.length) {
                            i++
                            sb.append(when (json[i]) {
                                'n' -> '\n'; 't' -> '\t'; 'r' -> '\r'
                                'u' -> { // \uXXXX（汉字可能被转义）
                                    val hex = json.substring(i + 1, i + 5)
                                    i += 4
                                    hex.toInt(16).toChar()
                                }
                                else -> json[i]
                            })
                        } else sb.append(c)
                        i++
                    }
                    i++
                    while (i < json.length && (json[i].isWhitespace() || json[i] == ':')) i++
                    val numStart = i
                    if (i < json.length && (json[i] == '-' || json[i].isDigit())) {
                        if (json[i] == '-') i++
                        while (i < json.length && json[i].isDigit()) i++
                        out[sb.toString()] = json.substring(numStart, i).toInt()
                    }
                }
                return out
            }

            fun from(json: String): Vocab2 {
                val c2i = parseFlat(json, "char2id")
                val l2i = parseFlat(json, "letter2id")
                require(c2i.isNotEmpty()) { "vocab2.json: empty char2id" }
                require(l2i.isNotEmpty()) { "vocab2.json: empty letter2id" }
                val i2c = HashMap<Int, String>(c2i.size)
                for ((k, idx) in c2i) i2c[idx] = k
                fun need(name: String) = c2i[name] ?: error("vocab missing $name")
                return Vocab2(c2i, l2i, i2c, need("<bos>"), need("<eos>"),
                    need("<pad>"), need("<unk>"), need("<sep>"))
            }
        }
    }

    companion object {
        const val CTX_MAX = 128
        const val PINYIN_MAX = 96
        const val CTX_AFTER_MAX = 48
        const val TOTAL_MAX = 224

        fun loadVocab(assets: android.content.res.AssetManager): Vocab2 =
            Vocab2.from(assets.open("vocab2.json").bufferedReader().readText())
    }

    private val env: OrtEnvironment = OrtEnvironment.getEnvironment()
    private fun session(name: String): OrtSession =
        OrtSession.SessionOptions().apply {
            // 与桌面 infer_cpu.py 对齐：单线程基线（XNNPACK/多线程留后续对比）
            setIntraOpNumThreads(1)
            setInterOpNumThreads(1)
        }.let { env.createSession(assets.open(name).readBytes(), it) }

    private val enc: OrtSession = session("onnx_enc$prefix.onnx")
    private val initS: OrtSession = session("onnx_dec_init$prefix.onnx")
    private val stepS: OrtSession = session("onnx_dec_step$prefix.onnx")
    private val hasEncMask = enc.inputNames.contains("enc_mask")

    private fun tensor(shape: LongArray, data: LongArray): OnnxTensor =
        OnnxTensor.createTensor(env, LongBuffer.wrap(data), shape)

    private fun encChars(ctx: String, v: Vocab2): List<Int> =
        ctx.takeLast(CTX_MAX).map { v.char2id[it.toString()] ?: v.unk }

    private fun encLetters(py: String, v: Vocab2): List<Int> =
        py.lowercase().take(PINYIN_MAX).map { v.letter2id[it.toString()] ?: 0 }

    /** prefix-LM 掩码：1 屏蔽。ctx 区 token 全见；letters/右文因果（+ctx）。
     *  与 python prefix_mask_np 对齐（bias = mask * -1e4）。 */
    private fun prefixMask(nc: Int, total: Int): LongArray {
        val m = LongArray(total * total)
        for (i in 0 until total) {
            for (j in 0 until total) {
                val vis = if (i < nc) true else (j <= i || j < nc)
                m[i * total + j] = if (vis) 0L else 1L
            }
        }
        return m
    }

    private fun encode(v: Vocab2, ctx: String, py: String, ca: String):
            Pair<OnnxTensor, OnnxTensor> {
        val cb = encChars(ctx, v)
        val letters = encLetters(py, v)
        val room = TOTAL_MAX - cb.size - letters.size - 1
        val caIds = if (ca.isNotEmpty())
            encChars(ca, v).take(max(0, minOf(CTX_AFTER_MAX, room))) else emptyList()
        val chars = ArrayList<Long>(cb.size + letters.size + 1 + caIds.size)
        val ltok = ArrayList<Long>(chars.size)
        chars.addAll(cb.map { it.toLong() }); ltok.addAll(List(cb.size) { 0L })
        chars.addAll(List(letters.size) { 0L }); ltok.addAll(letters.map { it.toLong() })
        if (caIds.isNotEmpty() || ca.isNotEmpty()) {
            chars.add(v.sep.toLong()); ltok.add(0L)
            chars.addAll(caIds.map { it.toLong() }); ltok.addAll(List(caIds.size) { 0L })
        }
        val total = chars.size
        val inputs = mutableMapOf<String, OnnxTensor>(
            "char_ids" to tensor(longArrayOf(1, total.toLong()), chars.toLongArray()),
            "syl_tok" to tensor(longArrayOf(1, total.toLong()), ltok.toLongArray()),
        )
        if (hasEncMask) {
            inputs["enc_mask"] = tensor(
                longArrayOf(1, total.toLong(), total.toLong()),
                prefixMask(cb.size, total))
        }
        enc.run(inputs).use { out ->
            val mem = (out[0] as OnnxTensor)
            val mask = (out[1] as OnnxTensor)
            // Result 关闭会连带释放其持有张量——拷贝出所需数据前先取引用，
            // 这里直接把 buffer 拷成独立张量返回（探针规模，拷贝开销可忽略）
            val memCopy = copyTensor(mem)
            val maskCopy = copyTensor(mask)
            return memCopy to maskCopy
        }
    }

    private fun copyTensor(t: OnnxTensor): OnnxTensor =
        when (t.info.type) {   // info.type 是 OnnxJavaType（FLOAT/INT64/...）
            ai.onnxruntime.OnnxJavaType.FLOAT -> {
                val f = t.floatBuffer
                val arr = FloatArray(f.remaining()).also { f.get(it) }
                OnnxTensor.createTensor(env, java.nio.FloatBuffer.wrap(arr), t.info.shape)
            }
            ai.onnxruntime.OnnxJavaType.INT64 -> {
                val l = t.longBuffer
                val arr = LongArray(l.remaining()).also { l.get(it) }
                OnnxTensor.createTensor(env, LongBuffer.wrap(arr), t.info.shape)
            }
            else -> error("unsupported tensor type ${t.info.type}")
        }

    data class Timings(val encMs: Long, val firstMs: Long, val totalMs: Long)

    /** greedy 解码。返回 (文本, 计时)。 */
    fun greedy(
        v: Vocab2, ctx: String, py: String, ca: String = "",
        estSyl: Int, maxLen: Int? = null, rep: Double = 1.2,
    ): Pair<String, Timings> {
        val t0 = System.nanoTime()
        val cap = maxLen ?: (if (estSyl <= 1) 1 else max(2, (1.2 * estSyl).roundToInt()))
        val (mem, memMask) = encode(v, ctx, py, ca)
        val tEnc = System.nanoTime()
        initS.run(mapOf<String, OnnxTensor>(
            "tok" to tensor(longArrayOf(1, 1), longArrayOf(v.bos.toLong())),
            "memory" to mem, "mem_mask" to memMask,
        )).use { iOut ->
            var logits = (iOut[0] as OnnxTensor).floatBuffer.let { f ->
                FloatArray(f.remaining()).also { f.get(it) }
            }
            var sk = copyTensor(iOut[1] as OnnxTensor)
            var sv = copyTensor(iOut[2] as OnnxTensor)
            val ck = copyTensor(iOut[3] as OnnxTensor)
            val cv = copyTensor(iOut[4] as OnnxTensor)
            val tFirst = System.nanoTime()
            val toks = ArrayList<Int>().apply { add(v.bos) }
            var pos = 1L
            var lastStepMs = 0L
            for (s in 0 until cap) {
                val row = penalize(logits.copyOf(), toks, rep, estSyl <= 1)
                var best = -1; var bv = Double.NEGATIVE_INFINITY
                for (i in row.indices) {
                    val x = row[i].toDouble(); if (x > bv) { bv = x; best = i }
                }
                if (best == v.eos || best < 0) break
                toks.add(best)
                val ts = System.nanoTime()
                stepS.run(mapOf<String, OnnxTensor>(
                    "tok" to tensor(longArrayOf(1, 1), longArrayOf(best.toLong())),
                    "pos" to tensor(longArrayOf(1), longArrayOf(pos)),
                    "sk" to sk, "sv" to sv, "ck" to ck, "cv" to cv,
                    "mem_mask" to memMask,
                )).use { out ->
                    logits = (out[0] as OnnxTensor).floatBuffer.let { f ->
                        FloatArray(f.remaining()).also { f.get(it) }
                    }
                    sk = copyTensor(out[1] as OnnxTensor)
                    sv = copyTensor(out[2] as OnnxTensor)
                }
                lastStepMs = (System.nanoTime() - ts) / 1_000_000
                pos += 1
            }
            val text = v.decChars(toks.drop(1))
            return text to Timings(
                encMs = (tEnc - t0) / 1_000_000,
                firstMs = (tFirst - tEnc) / 1_000_000,
                totalMs = (System.nanoTime() - t0) / 1_000_000,
            )
        }
    }

    private fun penalize(row: FloatArray, toks: List<Int>, rep: Double, noRepeat: Boolean): FloatArray {
        if (noRepeat && toks.size > 1) row[toks.last()] = -1e9f
        if (rep <= 1.0 || toks.size <= 1) return row
        for (t in toks.drop(1).toSet()) {
            val vv = row[t]
            row[t] = if (vv > 0) (vv / rep).toFloat() else (vv * rep).toFloat()
        }
        return row
    }
}
