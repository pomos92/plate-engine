package com.plateengine.core

import org.opencv.core.Core
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.MatOfPoint
import org.opencv.core.Point
import org.opencv.core.Scalar
import org.opencv.core.Size
import org.opencv.imgproc.Imgproc
import kotlin.math.abs
import kotlin.math.acos
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sign

/** 카메라 한 대의 주차칸 설정. 좌표는 imageWidth×imageHeight 기준 (다른 크기 사진이면 비율대로 맞춘다). */
data class StallConfig(
    val camera: String,
    val imageWidth: Int,
    val imageHeight: Int,
    val stalls: List<Stall>,
) {
    /** 칸 하나: 꼭짓점 4개 [x0,y0, x1,y1, x2,y2, x3,y3] */
    data class Stall(val id: Int, val polygon: DoubleArray)

    fun toJson(): String = StallMap.toJson(this)
}

/** 판정 결과: 칸 하나 (polygon 은 분석한 사진 좌표) */
data class StallState(val id: Int, val polygon: DoubleArray, val occupied: Boolean, val vehicle: Int?)

/**
 * 카메라별 주차칸 지정 (고정 CCTV 용). Python engine/stall_map.py 와 같은 순서·같은 값.
 *  1) suggest(): 첫 사진에서 칸 자동 제안  2) 사람이 꼭짓점을 맞춰 저장  3) occupancy(): 사진마다 칸별 주차/빈칸
 */
object StallMap {
    private val SCALES = listOf(9 to 4.0, 15 to 6.0)
    private const val SIDE_DARK = 110
    private const val SIDE_DIM = 170
    private const val SIDE_CONTRAST = 25
    private const val SIDE_FRAC = 0.6
    private const val COLOR_SAT = 120
    private const val COLOR_L = 60
    private const val COLOR_GROW = 7.0
    private const val MIN_FILL = 0.5
    private const val DIV_SPAN = 25.0
    private const val BASE_SPAN = 0.45
    private const val DIV_ANG = 25.0
    private const val DIV_TOUCH = 8.0
    private const val SAME_DIV = 15.0
    private const val FOOT = 1.0 / 3
    private const val OCCUPY = 0.4
    /** 한 상자가 아무도 차지하지 않은 옆 칸 바닥도 이만큼 덮으면 그 칸도 주차 (Python OCCUPY_SPAN) */
    private const val OCCUPY_SPAN = 0.35

    private fun mask(img: Mat, boxes: List<Box>, k: Int): Mat {
        val hls = Mat(); Imgproc.cvtColor(img, hls, Imgproc.COLOR_BGR2HLS)
        val gray = Mat(); Imgproc.cvtColor(img, gray, Imgproc.COLOR_BGR2GRAY)
        val th = Mat()
        Imgproc.morphologyEx(gray, th, Imgproc.MORPH_TOPHAT,
            Imgproc.getStructuringElement(Imgproc.MORPH_RECT, Size(k.toDouble(), k.toDouble())))
        val W = img.cols(); val H = img.rows()
        val thB = ByteArray(W * H); th.get(0, 0, thB)
        val hlsB = ByteArray(W * H * 3); hls.get(0, 0, hlsB)
        val out = ByteArray(W * H)
        val col = ByteArray(W * H)
        for (i in 0 until W * H) {
            val l = hlsB[i * 3 + 1].toInt() and 0xff; val s = hlsB[i * 3 + 2].toInt() and 0xff
            if ((thB[i].toInt() and 0xff) > ParkingLines.TOPHAT_T && s < ParkingLines.SAT_MAX) out[i] = 255.toByte()
            if (s > COLOR_SAT && l > COLOR_L) col[i] = 1
        }
        val colM = Mat(H, W, CvType.CV_8UC1); colM.put(0, 0, col)
        val grown = Mat(); Imgproc.dilate(colM, grown, Mat.ones(COLOR_GROW.toInt(), COLOR_GROW.toInt(), CvType.CV_8UC1))
        val g = ByteArray(W * H); grown.get(0, 0, g)
        for (i in 0 until W * H) if (g[i].toInt() != 0) out[i] = 0
        for (b in boxes) {
            for (y in max(0, b.y0) until min(H, max(0, b.y1))) for (x in max(0, b.x0) until min(W, max(0, b.x1))) out[y * W + x] = 0
        }
        val m = Mat(H, W, CvType.CV_8UC1); m.put(0, 0, out)
        listOf(hls, gray, th, colM, grown).forEach { it.release() }
        return m
    }

    private fun painted(g: ByteArray, W: Int, H: Int, s: IntArray, off: Double): Boolean {
        val x1 = s[0].toDouble(); val y1 = s[1].toDouble(); val x2 = s[2].toDouble(); val y2 = s[3].toDouble()
        val len = hypot(x2 - x1, y2 - y1)
        val n = max(2, len.toInt())
        val nvx = -(y2 - y1) / len; val nvy = (x2 - x1) / len
        var ok = 0
        fun at(x: Int, y: Int) = g[y * W + x].toInt() and 0xff
        for (i in 0 until n) {
            val t = i.toDouble() / (n - 1)
            val px = x1 + (x2 - x1) * t; val py = y1 + (y2 - y1) * t
            val ax = Math.rint(px + nvx * off).toInt(); val ay = Math.rint(py + nvy * off).toInt()
            val bx = Math.rint(px - nvx * off).toInt(); val by = Math.rint(py - nvy * off).toInt()
            val cx = Math.rint(px).toInt(); val cy = Math.rint(py).toInt()
            if (ax in 0 until W && ay in 0 until H && bx in 0 until W && by in 0 until H && cx in 0 until W && cy in 0 until H) {
                val side = max(at(ax, ay), at(bx, by))
                if (side < SIDE_DARK || (side < SIDE_DIM && at(cx, cy) - side >= SIDE_CONTRAST)) ok++
            }
        }
        return ok.toDouble() / n >= SIDE_FRAC
    }

    /** 첫 사진에서 칸 제안. -> 칸마다 [x0,y0,...,x3,y3] (원본 좌표). 못 찾으면 빈 목록. */
    fun suggest(bgr: Mat, vehicleBoxes: List<Box> = emptyList()): List<DoubleArray> {
        val H0 = bgr.rows(); val W0 = bgr.cols()
        val WW = ParkingLines.WORK_W
        val s = WW.toDouble() / W0
        val img = Mat()
        Imgproc.resize(bgr, img, Size(WW.toDouble(), max(1, (H0 * s).roundToInt()).toDouble()), 0.0, 0.0,
            if (s < 1) Imgproc.INTER_AREA else Imgproc.INTER_LINEAR)
        val W = img.cols(); val H = img.rows()
        val boxes = vehicleBoxes.map { Box(Math.rint(it.x0 * s).toInt(), Math.rint(it.y0 * s).toInt(), Math.rint(it.x1 * s).toInt(), Math.rint(it.y1 * s).toInt()) }
        val g0 = Mat(); Imgproc.cvtColor(img, g0, Imgproc.COLOR_BGR2GRAY)
        val g = Mat(); Imgproc.GaussianBlur(g0, g, Size(3.0, 3.0), 0.0)
        val gB = ByteArray(W * H); g.get(0, 0, gB)
        val segs = ArrayList<IntArray>()
        for ((k, off) in SCALES) {
            val m = mask(img, boxes, k)
            val raw = Mat()
            Core.setRNGSeed(0)
            Imgproc.HoughLinesP(m, raw, 1.0, Math.PI / 180, ParkingLines.HOUGH_T, ParkingLines.HOUGH_MIN_LEN, ParkingLines.HOUGH_GAP)
            for (i in 0 until raw.rows()) {
                val v = IntArray(4); raw.get(i, 0, v)
                if (painted(gB, W, H, v, off)) segs.add(v)
            }
            m.release(); raw.release()
        }
        listOf(img, g0, g).forEach { it.release() }
        val lines = ParkingLines.merge(segs).filter { it.span >= DIV_SPAN && it.support >= MIN_FILL * it.span }
        if (lines.isEmpty()) return emptyList()
        val base = lines.maxBy { it.span }
        if (base.span < BASE_SPAN * WW) return emptyList()
        val bl = hypot(base.bx - base.ax, base.by - base.ay)
        val ux = (base.bx - base.ax) / bl; val uy = (base.by - base.ay) / bl
        val nx = base.nx; val ny = base.ny
        class Div(val t: Double, val nearX: Double, val nearY: Double, val farX: Double, val farY: Double, val support: Double)
        val divs = ArrayList<Div>()
        for (l in lines) {
            if (l === base) continue
            val ll = hypot(l.bx - l.ax, l.by - l.ay)
            val dx = (l.bx - l.ax) / ll; val dy = (l.by - l.ay) / ll
            if (Math.toDegrees(acos(min(1.0, abs(dx * ux + dy * uy)))) < DIV_ANG) continue
            val da = abs((l.ax - base.ax) * nx + (l.ay - base.ay) * ny)
            val db = abs((l.bx - base.ax) * nx + (l.by - base.ay) * ny)
            val (nearX, nearY, farX, farY) = if (da < db) listOf(l.ax, l.ay, l.bx, l.by) else listOf(l.bx, l.by, l.ax, l.ay)
            if (min(da, db) > DIV_TOUCH) continue
            val t = (nearX - base.ax) * ux + (nearY - base.ay) * uy
            if (t < -DIV_TOUCH || t > base.span + DIV_TOUCH) continue
            divs.add(Div(t, base.ax + ux * t, base.ay + uy * t, farX, farY, l.support))
        }
        divs.sortBy { it.t }
        var kept = ArrayList<Div>()
        for (d in divs) {
            if (kept.isNotEmpty() && d.t - kept.last().t < SAME_DIV) {
                if (d.support > kept.last().support) kept[kept.size - 1] = d
            } else kept.add(d)
        }
        if (kept.size < 2) return emptyList()
        val side = sign(kept.sumOf { (it.farX - base.ax) * nx + (it.farY - base.ay) * ny })
        kept = ArrayList(kept.filter { sign((it.farX - base.ax) * nx + (it.farY - base.ay) * ny) == side })
        val inv = 1 / s
        fun r(v: Double) = Math.round(v * inv * 10) / 10.0
        return kept.zipWithNext { a, b ->
            doubleArrayOf(r(a.nearX), r(a.nearY), r(b.nearX), r(b.nearY), r(b.farX), r(b.farY), r(a.farX), r(a.farY))
        }
    }

    fun makeConfig(camera: String, width: Int, height: Int, polygons: List<DoubleArray>) =
        StallConfig(camera, width, height, polygons.mapIndexed { i, p -> StallConfig.Stall(i + 1, p) })

    /** 사진 크기에 맞춘 칸 */
    fun scaled(cfg: StallConfig, width: Int, height: Int): List<Pair<Int, DoubleArray>> {
        val sx = width.toDouble() / cfg.imageWidth; val sy = height.toDouble() / cfg.imageHeight
        return cfg.stalls.map { st -> st.id to DoubleArray(st.polygon.size) { i -> st.polygon[i] * if (i % 2 == 0) sx else sy } }
    }

    /** 차 박스 아래쪽(바닥 자리) 중 칸 안에 드는 비율 */
    private fun footOverlap(poly: DoubleArray, box: Box, W: Int, H: Int): Double {
        var x0 = box.x0; var x1 = box.x1; var y1 = box.y1
        var fy0 = Math.rint(box.y1 - (box.y1 - box.y0) * FOOT).toInt()
        x0 = max(0, x0); x1 = min(W, x1); fy0 = max(0, fy0); y1 = min(H, y1)
        if (x1 <= x0 || y1 <= fy0) return 0.0
        val m = Mat.zeros(y1 - fy0, x1 - x0, CvType.CV_8UC1)
        val pts = (0 until poly.size / 2).map { Point(Math.rint(poly[it * 2] - x0), Math.rint(poly[it * 2 + 1] - fy0)) }
        Imgproc.fillPoly(m, listOf(MatOfPoint(*pts.toTypedArray())), Scalar(1.0))
        val r = Core.countNonZero(m).toDouble() / ((y1 - fy0) * (x1 - x0))
        m.release()
        return r
    }

    /** 칸마다 주차/빈칸, 차마다 칸 번호(없으면 null). boxes 는 분석한 사진 좌표. */
    fun occupancy(cfg: StallConfig, width: Int, height: Int, boxes: List<Box>): Pair<List<StallState>, List<Int?>> {
        val polys = scaled(cfg, width, height)
        val perVehicle = MutableList<Int?>(boxes.size) { null }
        val best = HashMap<Int, Pair<Double, Int>>()
        boxes.forEachIndexed { vi, box ->
            if (polys.isEmpty()) return@forEachIndexed
            var bo = -1.0; var bid = -1
            for ((id, p) in polys) { val o = footOverlap(p, box, width, height); if (o > bo) { bo = o; bid = id } }
            if (bo >= OCCUPY) {
                perVehicle[vi] = bid
                val cur = best[bid]
                if (cur == null || bo > cur.first) best[bid] = bo to vi
            }
        }
        // 밤에 붙어 선 두 대가 한 상자로 잡히면 그 상자는 두 칸에 걸친다: 비어 있는 옆 칸도 주차로 본다
        val span = HashMap<Int, Pair<Double, Int>>()
        boxes.forEachIndexed { vi, box ->
            for ((id, p) in polys) {
                if (best.containsKey(id) || id == perVehicle[vi]) continue
                val o = footOverlap(p, box, width, height)
                val cur = span[id]
                if (o >= OCCUPY_SPAN && (cur == null || o > cur.first)) span[id] = o to vi
            }
        }
        val states = polys.map { (id, p) ->
            val hit = best[id] ?: span[id]
            StallState(id, DoubleArray(p.size) { Math.round(p[it] * 10) / 10.0 }, hit != null, hit?.second)
        }
        return states to perVehicle
    }

    // ---- 설정 파일 (JSON, Python 과 같은 모양) ----
    fun toJson(c: StallConfig): String = buildString {
        append("{\"camera\":\"").append(c.camera.replace("\\", "\\\\").replace("\"", "\\\"")).append("\",")
        append("\"image_size\":[${c.imageWidth},${c.imageHeight}],\"stalls\":[")
        c.stalls.forEachIndexed { i, st ->
            if (i > 0) append(',')
            append("{\"id\":${st.id},\"polygon\":[")
            append((0 until st.polygon.size / 2).joinToString(",") { "[${st.polygon[it * 2]},${st.polygon[it * 2 + 1]}]" })
            append("]}")
        }
        append("]}")
    }

    @Suppress("UNCHECKED_CAST")
    fun fromJson(text: String): StallConfig {
        val o = MiniJson(text).value() as Map<String, Any?>
        val size = o["image_size"] as List<Any?>
        val stalls = (o["stalls"] as List<Any?>).map { s ->
            val m = s as Map<String, Any?>
            val poly = (m["polygon"] as List<Any?>).flatMap { p -> (p as List<Any?>).map { (it as Number).toDouble() } }
            StallConfig.Stall((m["id"] as Number).toInt(), poly.toDoubleArray())
        }
        return StallConfig(o["camera"] as? String ?: "", (size[0] as Number).toInt(), (size[1] as Number).toInt(), stalls)
    }

    /** 설정 파일 읽기용 작은 JSON 파서 (객체·배열·문자열·숫자·true/false/null). */
    private class MiniJson(val s: String) {
        var i = 0
        fun ws() { while (i < s.length && s[i].isWhitespace()) i++ }
        fun value(): Any? {
            ws()
            return when (val c = s[i]) {
                '{' -> { i++; val m = LinkedHashMap<String, Any?>(); ws()
                    if (s[i] == '}') { i++; return m }
                    while (true) { ws(); val k = str(); ws(); i++ /* : */; m[k] = value(); ws()
                        if (s[i] == ',') { i++; continue }; i++; return m } }
                '[' -> { i++; val l = ArrayList<Any?>(); ws()
                    if (s[i] == ']') { i++; return l }
                    while (true) { l.add(value()); ws()
                        if (s[i] == ',') { i++; continue }; i++; return l } }
                '"' -> str()
                't' -> { i += 4; true }
                'f' -> { i += 5; false }
                'n' -> { i += 4; null }
                else -> { val st = i; while (i < s.length && (s[i].isDigit() || s[i] in "+-.eE")) i++
                    if (st == i) error("JSON: '$c'"); s.substring(st, i).toDouble() }
            }
        }
        fun str(): String {
            i++; val b = StringBuilder()
            while (s[i] != '"') {
                if (s[i] == '\\') { i++
                    when (s[i]) { 'n' -> b.append('\n'); 't' -> b.append('\t'); 'u' -> { b.append(s.substring(i + 1, i + 5).toInt(16).toChar()); i += 4 }; else -> b.append(s[i]) }
                } else b.append(s[i])
                i++
            }
            i++; return b.toString()
        }
    }
}
