package com.plateengine.core

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import org.opencv.core.Core
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.Size
import org.opencv.imgproc.Imgproc
import java.nio.FloatBuffer
import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.max

/**
 * 번호판 OCR (ONNX Runtime). 입력 [1,1,40,192] 흑백 0~1, 출력 CTC 로짓 [1,C,T].
 * 전처리는 Python engine/ocr_prep.py 와 똑같이 맞춰야 정확도가 유지된다.
 */
class PlateOcr(modelBytes: ByteArray, charsJson: String) : AutoCloseable {
    private val env = OrtEnvironment.getEnvironment()
    private val session: OrtSession = env.createSession(modelBytes, OrtSession.SessionOptions())
    private val chars: List<String>
    private val blank: Int
    private val digitIds: List<Int>
    private val hangulIds: List<Int>

    init {
        // {"blank": 0, "chars": ["0", ...], "input": [...]} 를 의존성 없이 파싱
        blank = Regex("\"blank\"\\s*:\\s*(\\d+)").find(charsJson)!!.groupValues[1].toInt()
        val arr = Regex("\"chars\"\\s*:\\s*\\[(.*?)]", RegexOption.DOT_MATCHES_ALL).find(charsJson)!!.groupValues[1]
        chars = Regex("\"((?:\\\\.|[^\"\\\\])*)\"").findAll(arr).map { unescape(it.groupValues[1]) }.toList()
        digitIds = "0123456789".map { chars.indexOf(it.toString()) + 1 }
        hangulIds = PlateRules.PLATE_HANGUL.map { chars.indexOf(it.toString()) + 1 }.filter { it > 0 }
    }

    data class Result(val text: String, val confidence: Double)

    /**
     * @param hangul 번호판 색으로 가운데 한글을 좁힐 수 있을 때 그 글자들 (예: 노란 번호판 = 바사아자배).
     *               이때는 형식에 맞게 한 글자를 더 과감하게 고친다.
     */
    fun read(plateBgr: Mat, twoLine: Boolean? = null, hangul: String? = null): Result {
        val input = prep(plateBgr, twoLine)
        OnnxTensor.createTensor(env, FloatBuffer.wrap(input), longArrayOf(1, 1, OCR_H.toLong(), OCR_W.toLong())).use { t ->
            session.run(mapOf("image" to t)).use { out ->
                @Suppress("UNCHECKED_CAST")
                val logits = (out[0].value as Array<Array<FloatArray>>)[0] // [C][T]
                return decode(logits, hangul)
            }
        }
    }

    private fun decode(logits: Array<FloatArray>, hangul: String? = null): Result {
        val C = logits.size; val T = logits[0].size
        // 프레임별 확률 (softmax)
        val p = Array(C) { DoubleArray(T) }
        for (t in 0 until T) {
            var mx = Float.NEGATIVE_INFINITY
            for (c in 0 until C) if (logits[c][t] > mx) mx = logits[c][t]
            var sum = 0.0
            for (c in 0 until C) { val e = exp((logits[c][t] - mx).toDouble()); p[c][t] = e; sum += e }
            for (c in 0 until C) p[c][t] /= sum
        }
        val sb = StringBuilder(); val confs = ArrayList<Double>(); val spans = ArrayList<MutableList<Int>>()
        var prev = -1
        for (t in 0 until T) {
            var arg = 0
            for (c in 1 until C) if (p[c][t] > p[arg][t]) arg = c
            if (arg != blank && arg == prev) spans.last().add(t)
            else if (arg != blank) { sb.append(chars[arg - 1]); confs.add(p[arg][t]); spans.add(mutableListOf(t)) }
            prev = arg
        }
        val text = sb.toString()
        if (hangul != null) {
            if (PlateRules.parse(text) != null && hangul.indexOf(text[text.length - 5]) >= 0) return Result(text, geo(confs))
            val ids = hangul.map { chars.indexOf(it.toString()) + 1 }.filter { it > 0 }
            return fitFormat(p, spans, text, ids, maxFixes = 1, minProb = 0.0) ?: Result(text, geo(confs))
        }
        if (PlateRules.parse(text) == null) fitFormat(p, spans, text)?.let { return it }
        return Result(text, geo(confs))
    }

    /**
     * 글자 수는 맞는데 형식이 틀린 경우(예: 한글 자리에 숫자, 숫자 자리에 '울'),
     * 각 자리에서 규칙상 올 수 있는 글자 중 가장 그럴듯한 것으로 바꿔 읽는다.
     * 번호판 규칙: 앞 숫자 2~3자리 + 한글 1자(정해진 40자) + 뒤 숫자 4자리. (Python plate_ocr.py 와 동일)
     */
    private fun fitFormat(p: Array<DoubleArray>, spans: List<List<Int>>, raw: String, hangul: List<Int> = hangulIds,
                          maxFixes: Int = MAX_FIXES, minProb: Double = MIN_FIX_PROB): Result? {
        val n = spans.size
        if (n != 7 && n != 8) return null
        val sb = StringBuilder(); val confs = ArrayList<Double>()
        for ((k, frames) in spans.withIndex()) {
            val allowed = if (k == n - 5) hangul else digitIds
            var bestId = allowed[0]; var bestP = -1.0
            for (id in allowed) for (t in frames) if (p[id][t] > bestP) { bestP = p[id][t]; bestId = id }
            sb.append(chars[bestId - 1]); confs.add(bestP)
        }
        val text = sb.toString()
        // 엉뚱한 곳을 번호판으로 만들어 버리지 않도록, 두 글자까지만 그리고 바꾼 글자가 어느 정도 확실할 때만 고친다
        val fixed = text.indices.filter { text[it] != raw[it] }
        if (fixed.size > maxFixes || fixed.any { confs[it] < minProb }) return null
        return Result(text, geo(confs))
    }

    private fun geo(confs: List<Double>) = if (confs.isEmpty()) 0.0 else exp(confs.map { ln(it + 1e-6) }.average())

    override fun close() { session.close() }

    companion object {
        const val OCR_H = 40
        const val OCR_W = 192
        const val TWO_LINE_ASPECT = 3.0
        const val MAX_FIXES = 2
        const val MIN_FIX_PROB = 0.2

        private fun unescape(s: String): String =
            Regex("\\\\u([0-9a-fA-F]{4})").replace(s.replace("\\\"", "\"")) { it.groupValues[1].toInt(16).toChar().toString() }

        fun isTwoLine(m: Mat) = m.cols().toDouble() / max(m.rows(), 1) < TWO_LINE_ASPECT

        /** 번호판 BGR 이미지 -> 길이 40*192 float 배열 (Python prep_plate 와 동일). */
        fun prep(plateBgr: Mat, twoLine: Boolean? = null): FloatArray {
            val two = twoLine ?: isTwoLine(plateBgr)
            var g = Mat()
            if (plateBgr.channels() == 3) Imgproc.cvtColor(plateBgr, g, Imgproc.COLOR_BGR2GRAY) else plateBgr.copyTo(g)
            if (two) {
                val h = g.rows()
                val top = g.rowRange(0, (h * 0.45).toInt())
                val bot = g.rowRange((h * 0.38).toInt(), h)
                val th = OCR_H
                val tr = Mat(); val br = Mat()
                Imgproc.resize(top, tr, Size(max(1, (top.cols() * th.toDouble() / max(top.rows(), 1)).toInt()).toDouble(), th.toDouble()))
                Imgproc.resize(bot, br, Size(max(1, (bot.cols() * th.toDouble() / max(bot.rows(), 1)).toInt()).toDouble(), th.toDouble()))
                val cat = Mat(); Core.hconcat(listOf(tr, br), cat); g = cat
            }
            val r = Mat()
            Imgproc.resize(g, r, Size(OCR_W.toDouble(), OCR_H.toDouble()), 0.0, 0.0, Imgproc.INTER_AREA)
            val f = Mat(); r.convertTo(f, CvType.CV_32F, 1.0 / 255.0)
            val data = FloatArray(OCR_H * OCR_W); f.get(0, 0, data)
            val sorted = data.copyOf(); sorted.sort()
            val lo = MatUtil.percentile(sorted, 2.0); val hi = MatUtil.percentile(sorted, 98.0)
            val den = max(hi - lo, 1e-3)
            for (i in data.indices) data[i] = ((data[i] - lo) / den).coerceIn(0.0, 1.0).toFloat()
            return data
        }
    }
}
