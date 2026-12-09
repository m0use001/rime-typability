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
class TyDecoder(
    private val assets: android.content.res.AssetManager,
    prefix: String,
    threads: Int = 1,
    useNnapi: Boolean = false,
    private val noXnnpack: Boolean = false,
) {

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

    // 构造参数存成属性：session() 是成员函数，需要在初始化顺序上先赋值
    private val threads: Int = threads
    private val useNnapi: Boolean = useNnapi

    private fun session(name: String): OrtSession {
        val opts = OrtSession.SessionOptions().apply {
            setIntraOpNumThreads(this@TyDecoder.threads)
            setInterOpNumThreads(1)
            if (this@TyDecoder.useNnapi) {
                // Android NNAPI：走系统 NPU/DSP 加速（需设备支持，失败会自动回落 CPU）
                try { addNnapi() } catch (e: Throwable) { /* 回落 */ }
            }
            // XNNPACK：ORT Android 默认启用 CPU EP。XNNPACK 的 packed weight 对
            // batch 维有静态假设，batch=2 可能 fallback 到慢速 kernel——
            // 用 noXnnpack 组对照验证。
            if (!this@TyDecoder.noXnnpack) {
                try { addXnnpack(mapOf()) } catch (e: Throwable) { /* 旧版本无此 API */ }
            } else {
                try { addConfigEntry("session.xnnpack.enabled", "0") } catch (e: Throwable) {}
            }
            setSessionLogVerbosityLevel(1)
        }
        return env.createSession(assets.open(name).readBytes(), opts)
    }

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

    // ---------- beam search（照抄 infer_cpu.py DecoderV2.beam，线上口径）----------

    /** KV 张量：真实形状 [L, B, H, T, dk]——T 是已累积的时间步（每步 +1），**不能假设为 1**。
     *  （桌面 debug 实测 max320: (6,2,8,2,40)→(6,2,8,7,40)；假设 T=1 会导致
     *  gather/repeat 少拷数据 + toTensor 声明错形状，第二步起解码全错。） */
    private class Kv(val data: FloatArray, val shape: LongArray) {
        private val l = shape[0].toInt()
        private val b = shape[1].toInt()
        private val h = shape[2].toInt()
        private val t = shape[3].toInt()
        private val dk = shape[4].toInt()
        private val inner = h * t * dk   // 每 (L,B) 单元的连续块大小，含 T 维

        /** 按 batch 维索引 gather（parent beam -> 子 beam）。 */
        fun gather(pidx: IntArray): Kv {
            val out = FloatArray(l * pidx.size * inner)
            for (li in 0 until l) {
                for (bi in pidx.indices) {
                    val src = li * b * inner + pidx[bi] * inner
                    System.arraycopy(data, src, out, li * pidx.size * inner + bi * inner, inner)
                }
            }
            return Kv(out, longArrayOf(l.toLong(), pidx.size.toLong(), h.toLong(), t.toLong(), dk.toLong()))
        }

        fun repeatBatch(times: Int): Kv {
            val out = FloatArray(l * b * times * inner)
            for (li in 0 until l) {
                for (bi in 0 until b) {
                    for (k in 0 until times) {
                        val src = li * b * inner + bi * inner
                        val dst = li * b * times * inner + (bi * times + k) * inner
                        System.arraycopy(data, src, out, dst, inner)
                    }
                }
            }
            return Kv(out, longArrayOf(l.toLong(), (b * times).toLong(), h.toLong(), t.toLong(), dk.toLong()))
        }

        fun toTensor(env: OrtEnvironment): OnnxTensor =
            OnnxTensor.createTensor(env, java.nio.FloatBuffer.wrap(data), shape)
    }

    private fun readKv(t: OnnxTensor): Kv {
        val f = t.floatBuffer
        val arr = FloatArray(f.remaining()).also { f.get(it) }
        return Kv(arr, t.info.shape)
    }

    private fun logSoftmax(row: FloatArray): DoubleArray {
        var mx = Float.NEGATIVE_INFINITY
        for (x in row) if (x > mx) mx = x
        var sum = 0.0
        for (x in row) sum += Math.exp((x - mx).toDouble())
        val lse = Math.log(sum) + mx
        return DoubleArray(row.size) { row[it].toDouble() - lse }
    }

    /** top-k 索引（O(V log k) 小顶堆）。
     *  **不要用 indices.sortedByDescending**——那是 O(V log V) 且装箱 8001 个
     *  Integer，每步每个 beam 各一次，在手机上就是几十 ms（Python 侧对应的是
     *  np.argpartition，O(V) 选择算法，不排序）。 */
    private fun topK(lp: DoubleArray, k: Int): IntArray {
        val n = lp.size
        val kk = minOf(k, n)
        val pq = java.util.PriorityQueue<Int>(kk) { a, b -> java.lang.Double.compare(lp[a], lp[b]) }
        for (i in 0 until n) {
            if (pq.size < kk) pq.add(i)
            else {
                val cur = pq.peek()
                if (cur != null && lp[i] > lp[cur]) { pq.poll(); pq.add(i) }
            }
        }
        val out = IntArray(pq.size)
        var i = 0
        while (pq.isNotEmpty()) out[i++] = pq.poll()
        return out
    }

    private data class Beam(val toks: MutableList<Int>, var score: Double, var pidx: Int)

    /** beam search（对齐 infer_cpu.py 的 DecoderV2.beam：beam=2、length_penalty=0.6、early_stop margin=3.0）。 */
    fun beam(
        v: Vocab2, ctx: String, py: String, ca: String = "",
        estSyl: Int, beamSize: Int = 2, lengthPenalty: Double = 0.6,
        rep: Double = 1.2, margin: Double = 3.0, maxLen: Int? = null,
        debug: Boolean = false,
    ): Pair<List<String>, Timings> {
        val t0 = System.nanoTime()
        val cap = maxLen ?: (if (estSyl <= 1) 1 else max(2, (1.2 * estSyl).roundToInt()))
        val (mem, memMask) = encode(v, ctx, py, ca)
        val tEnc = System.nanoTime()

        // init：首 token + cross-KV
        var sk: Kv; var sv: Kv; val ck: OnnxTensor; val cv: OnnxTensor
        var logits: FloatArray
        initS.run(mapOf<String, OnnxTensor>(
            "tok" to tensor(longArrayOf(1, 1), longArrayOf(v.bos.toLong())),
            "memory" to mem, "mem_mask" to memMask,
        )).use { iOut ->
            logits = (iOut[0] as OnnxTensor).floatBuffer.let { f ->
                FloatArray(f.remaining()).also { f.get(it) }
            }
            sk = readKv(iOut[1] as OnnxTensor)
            sv = readKv(iOut[2] as OnnxTensor)
            ck = copyTensor(iOut[3] as OnnxTensor)
            cv = copyTensor(iOut[4] as OnnxTensor)
        }
        val tFirst = System.nanoTime()

        // 初始 beam：首 token 的 top-k
        val lp0 = logSoftmax(penalize(logits.copyOf(), listOf(v.bos), rep, false))
        val order0 = topK(lp0, beamSize)
        var beams = order0.mapIndexed { i, tok ->
            Beam(mutableListOf(v.bos, tok), lp0[tok], i)
        }.toMutableList()
        sk = sk.repeatBatch(beamSize)
        sv = sv.repeatBatch(beamSize)
        var finished = mutableListOf<Pair<MutableList<Int>, Double>>()
        var pos = 1L

        // mem_mask 数据只读一次（longBuffer.get 会耗尽 position，
        // 循环内反复读会从第二步起变成全零 → 注意力掩码错乱，beam 候选就错了）
        val mmLen = memMask.info.shape[1].toInt()
        val mmRow = LongArray(mmLen).also { dst ->
            val b = memMask.longBuffer
            b.get(dst)
            b.rewind()
        }

        while (beams.isNotEmpty() && pos < cap) {
            val activeIdx = beams.indices.filter { beams[it].toks.last() != v.eos }
            if (activeIdx.isEmpty()) break
            val pidx = activeIdx.map { beams[it].pidx }.toIntArray()
            val subSk = sk.gather(pidx)
            val subSv = sv.gather(pidx)
            val tokArr = LongArray(activeIdx.size) { beams[activeIdx[it]].toks.last().toLong() }
            // mem_mask 广播到 active batch（从缓存行复制）
            val mmData = LongArray(activeIdx.size * mmLen)
            for (r in 0 until activeIdx.size) System.arraycopy(mmRow, 0, mmData, r * mmLen, mmLen)

            var newLogits: FloatArray; var skA: Kv; var svA: Kv
            stepS.run(mapOf<String, OnnxTensor>(
                "tok" to tensor(longArrayOf(activeIdx.size.toLong(), 1), tokArr),
                "pos" to tensor(longArrayOf(1), longArrayOf(pos)),
                "sk" to subSk.toTensor(env), "sv" to subSv.toTensor(env),
                "ck" to ck, "cv" to cv,
                "mem_mask" to OnnxTensor.createTensor(env, java.nio.LongBuffer.wrap(mmData),
                    longArrayOf(activeIdx.size.toLong(), mmLen.toLong())),
            )).use { out ->
                newLogits = (out[0] as OnnxTensor).floatBuffer.let { f ->
                    FloatArray(f.remaining()).also { f.get(it) }
                }
                skA = readKv(out[1] as OnnxTensor)
                svA = readKv(out[2] as OnnxTensor)
            }

            // 候选扩展
            data class Cand(val toks: MutableList<Int>, val score: Double, val parent: Int)
            val cands = mutableListOf<Cand>()
            activeIdx.forEachIndexed { j, origIdx ->
                val b = beams[origIdx]
                val row = penalize(newLogits.copyOfRange(j * newLogits.size / activeIdx.size,
                    (j + 1) * newLogits.size / activeIdx.size), b.toks, rep, estSyl <= 1)
                val lp = logSoftmax(row)
                val top = topK(lp, beamSize)
                for (k in top) {
                    cands.add(Cand(b.toks.toMutableList().also { it.add(k) }, b.score + lp[k], j))
                }
            }
            for (f in finished) cands.add(Cand(f.first.toMutableList(), f.second, -1))
            // 长度惩罚排序
            cands.sortByDescending { it.score / Math.pow(it.toks.size.toDouble(), lengthPenalty) }
            val kept = cands.take(beamSize)
            val newBeams = mutableListOf<Beam>()
            val newFinished = mutableListOf<Pair<MutableList<Int>, Double>>()
            for (c in kept) {
                if (c.toks.last() == v.eos) newFinished.add(c.toks to c.score)
                else newBeams.add(Beam(c.toks, c.score, c.parent))
            }
            // early stop（与 python 一致：全部完成且领先幅度足够）
            if (newFinished.isNotEmpty() && newBeams.isNotEmpty() &&
                newFinished.all { it.first.last() == v.eos }) {
                val topF = newFinished.maxOf { it.second }
                val topA = newBeams.maxOf { it.score }
                val ln = max(1, newFinished[0].first.size - 1)
                if ((topF - topA) / ln > margin) {
                    beams = mutableListOf()
                    finished = newFinished.toMutableList()
                    break
                }
            }
            if (newBeams.isNotEmpty()) {
                val pidxNew = newBeams.map { it.pidx }.toIntArray()
                sk = skA.gather(pidxNew)
                sv = svA.gather(pidxNew)
                beams = newBeams.mapIndexed { i, b -> Beam(b.toks, b.score, i) }.toMutableList()
            } else {
                beams = mutableListOf()
            }
            finished = newFinished.toMutableList()
            pos += 1
            if (debug) {
                android.util.Log.i("TyProbe", "step $pos: beams=" +
                    beams.joinToString { "[${v.decChars(it.toks.drop(1))}]=%.3f/p${it.pidx}".format(it.score) } +
                    " fin=" + finished.joinToString { "[${v.decChars(it.first.drop(1))}]=%.3f".format(it.second) })
            }
        }

        val all = (beams.map { it.toks to it.score } + finished)
            .sortedByDescending { it.second / Math.pow(it.first.size.toDouble(), lengthPenalty) }
        val texts = all.map { v.decChars(it.first.drop(1)) }
        return texts to Timings(
            encMs = (tEnc - t0) / 1_000_000,
            firstMs = (tFirst - tEnc) / 1_000_000,
            totalMs = (System.nanoTime() - t0) / 1_000_000,
        )
    }
}
