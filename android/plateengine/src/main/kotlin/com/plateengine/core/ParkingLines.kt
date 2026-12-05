package com.plateengine.core

import org.opencv.core.Core
import org.opencv.core.CvType
import org.opencv.core.Mat
import org.opencv.core.Size
import org.opencv.imgproc.Imgproc
import kotlin.math.abs
import kotlin.math.asin
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sin

/** 찾은 흰 라인과 구역. lines 는 왼쪽부터, zones 는 선 사이 칸 (lines.size + 1 개). 좌표는 원본 사진 기준. */
data class ParkingInfo(
    val vanishingPoint: Pair<Double, Double>,
    val lines: List<IntArray>,
    val bottomX: List<Double>,
    val zones: List<String>,
    val imageHeight: Int,
)

/** 차량 한 대의 구역 판정. zone: 차로 / 좌측 주차구역 / 우측 갓길(주차) / 인도/기타 */
data class ParkingZone(val zone: String, val nearLine: Boolean, val groundX: Double, val groundY: Double)

/**
 * CCTV 사진에서 바닥의 흰색 주차라인으로 구역(좌측 주차구역 / 차로 / 우측 갓길)을 나눈다.
 * Python engine/parking_lines.py 와 같은 순서·같은 값.
 */
object ParkingLines {
    const val LANE = "차로"
    const val LEFT_PARK = "좌측 주차구역"
    const val RIGHT_PARK = "우측 갓길(주차)"
    const val OTHER = "인도/기타"

    internal const val WORK_W = 360
    private const val TOPHAT_K = 9.0
    internal const val TOPHAT_T = 25
    internal const val SAT_MAX = 80
    internal const val HOUGH_T = 20
    internal const val HOUGH_MIN_LEN = 15.0
    internal const val HOUGH_GAP = 6.0
    private const val SIDE_OFF = 4.0
    private const val SIDE_DARK = 110
    private const val SIDE_FRAC = 0.6
    private const val MERGE_ANG = 7.0
    private const val MERGE_DIST = 4.0
    private const val MIN_SPAN = 35.0
    private const val MIN_FILL = 0.5
    private const val VP_ANG = 4.0      // 소실점 맞추기용 선
    private const val LINE_ANG = 8.0    // 구역 경계로 인정하는 선 (짧고 굵은 선은 방향 오차가 커서 넉넉히)
    private const val SAME_LINE_X = 15.0
    private const val NEAR_LINE = 0.12

    internal class Line(val ax: Double, val ay: Double, val bx: Double, val by: Double, val support: Double, val span: Double) {
        val nx: Double; val ny: Double
        init {
            val dx = bx - ax; val dy = by - ay; val n = hypot(dx, dy)
            nx = -dy / n; ny = dx / n
        }
        val minY get() = min(ay, by)
    }

    private fun whiteMask(img: Mat, boxes: List<Box>): Mat {
        val hls = Mat(); Imgproc.cvtColor(img, hls, Imgproc.COLOR_BGR2HLS)
        val gray = Mat(); Imgproc.cvtColor(img, gray, Imgproc.COLOR_BGR2GRAY)
        val th = Mat()
        Imgproc.morphologyEx(gray, th, Imgproc.MORPH_TOPHAT,
            Imgproc.getStructuringElement(Imgproc.MORPH_RECT, Size(TOPHAT_K, TOPHAT_K)))
        val W = img.cols(); val H = img.rows()
        val thB = ByteArray(W * H); th.get(0, 0, thB)
        val hlsB = ByteArray(W * H * 3); hls.get(0, 0, hlsB)
        val out = ByteArray(W * H)
        for (i in 0 until W * H) {
            val t = thB[i].toInt() and 0xff; val s = hlsB[i * 3 + 2].toInt() and 0xff
            if (t > TOPHAT_T && s < SAT_MAX) out[i] = 255.toByte()
        }
        for (b in boxes) {
            for (y in max(0, b.y0) until min(H, max(0, b.y1))) for (x in max(0, b.x0) until min(W, max(0, b.x1))) out[y * W + x] = 0
        }
        val m = Mat(H, W, CvType.CV_8UC1); m.put(0, 0, out)
        hls.release(); gray.release(); th.release()
        return m
    }

    private fun darkSides(g: ByteArray, W: Int, H: Int, s: IntArray): Boolean {
        val x1 = s[0].toDouble(); val y1 = s[1].toDouble(); val x2 = s[2].toDouble(); val y2 = s[3].toDouble()
        val n = max(2, hypot(x2 - x1, y2 - y1).toInt())
        val len = hypot(x2 - x1, y2 - y1); val dx = (x2 - x1) / len; val dy = (y2 - y1) / len
        val nvx = -dy; val nvy = dx
        var ok = 0
        for (i in 0 until n) {
            val t = i.toDouble() / (n - 1)
            val px = x1 + (x2 - x1) * t; val py = y1 + (y2 - y1) * t
            val ax = Math.rint(px + nvx * SIDE_OFF).toInt(); val ay = Math.rint(py + nvy * SIDE_OFF).toInt()
            val bx = Math.rint(px - nvx * SIDE_OFF).toInt(); val by = Math.rint(py - nvy * SIDE_OFF).toInt()
            if (ax in 0 until W && ay in 0 until H && bx in 0 until W && by in 0 until H) {
                val va = g[ay * W + ax].toInt() and 0xff; val vb = g[by * W + bx].toInt() and 0xff
                if (max(va, vb) < SIDE_DARK) ok++
            }
        }
        return ok.toDouble() / n >= SIDE_FRAC
    }

    private class Group(val ang: Double, val pts: MutableList<DoubleArray>, var len: Double)

    internal fun merge(segs: List<IntArray>): List<Line> {
        data class Item(val ang: Double, val pts: List<DoubleArray>, val len: Double)
        val items = segs.map { s ->
            val a = Math.toDegrees(atan2((s[3] - s[1]).toDouble(), (s[2] - s[0]).toDouble())).mod(180.0)
            Item(a, listOf(doubleArrayOf(s[0].toDouble(), s[1].toDouble()), doubleArrayOf(s[2].toDouble(), s[3].toDouble())),
                hypot((s[2] - s[0]).toDouble(), (s[3] - s[1]).toDouble()))
        }.sortedByDescending { it.len }
        val groups = mutableListOf<Group>()
        for (it in items) {
            var joined = false
            for (g in groups) {
                val da = abs((it.ang - g.ang + 90).mod(180.0) - 90)
                val (ax, ay) = g.pts[0].let { p -> p[0] to p[1] }
                val (bx, by) = g.pts[1].let { p -> p[0] to p[1] }
                var nx = -(by - ay); var ny = bx - ax
                val nn = max(1e-6, hypot(nx, ny)); nx /= nn; ny /= nn
                val dist = it.pts.maxOf { q -> abs((q[0] - ax) * nx + (q[1] - ay) * ny) }
                if (da < MERGE_ANG && dist < MERGE_DIST) {
                    g.pts.addAll(it.pts); g.len += it.len; joined = true; break
                }
            }
            if (!joined) groups.add(Group(it.ang, it.pts.toMutableList(), it.len))
        }
        return groups.map { g ->
            val cx = g.pts.sumOf { it[0] } / g.pts.size; val cy = g.pts.sumOf { it[1] } / g.pts.size
            var a = 0.0; var b = 0.0; var d = 0.0
            for (p in g.pts) { val x = p[0] - cx; val y = p[1] - cy; a += x * x; b += x * y; d += y * y }
            val theta = 0.5 * atan2(2 * b, a - d)
            val ux = cos(theta); val uy = sin(theta)
            val ts = g.pts.map { (it[0] - cx) * ux + (it[1] - cy) * uy }
            val tmin = ts.min(); val tmax = ts.max()
            Line(cx + ux * tmin, cy + uy * tmin, cx + ux * tmax, cy + uy * tmax, g.len, tmax - tmin)
        }.sortedByDescending { it.support }
    }

    private fun vp(lines: List<Line>): DoubleArray? {
        var a00 = 0.0; var a01 = 0.0; var a11 = 0.0; var r0 = 0.0; var r1 = 0.0
        for (l in lines) {
            val w = l.support; val c = l.nx * l.ax + l.ny * l.ay
            a00 += w * l.nx * l.nx; a01 += w * l.nx * l.ny; a11 += w * l.ny * l.ny
            r0 += w * l.nx * c; r1 += w * l.ny * c
        }
        val det = a00 * a11 - a01 * a01
        if (abs(det) < 1e-9) return null
        return doubleArrayOf((a11 * r0 - a01 * r1) / det, (a00 * r1 - a01 * r0) / det)
    }

    private fun offAngle(l: Line, p: DoubleArray): Double {
        val mx = (l.ax + l.bx) / 2; val my = (l.ay + l.by) / 2
        val r = hypot(p[0] - mx, p[1] - my)
        if (r < 1e-6) return 90.0
        val d = abs((p[0] - l.ax) * l.nx + (p[1] - l.ay) * l.ny)
        return Math.toDegrees(asin(min(1.0, d / r)))
    }

    /** 흰 라인과 구역을 찾는다. 도로 방향 선을 2개 이상 못 찾으면 null. vehicleBoxes 는 원본 좌표. */
    fun detect(bgr: Mat, vehicleBoxes: List<Box>): ParkingInfo? {
        val H0 = bgr.rows(); val W0 = bgr.cols()
        val s = WORK_W.toDouble() / W0
        val img = Mat()
        Imgproc.resize(bgr, img, Size(WORK_W.toDouble(), max(1, (H0 * s).roundToInt()).toDouble()), 0.0, 0.0,
            if (s < 1) Imgproc.INTER_AREA else Imgproc.INTER_LINEAR)
        val W = img.cols(); val H = img.rows()
        val boxes = vehicleBoxes.map { Box((it.x0 * s).roundToInt(), (it.y0 * s).roundToInt(), (it.x1 * s).roundToInt(), (it.y1 * s).roundToInt()) }
        val g0 = Mat(); Imgproc.cvtColor(img, g0, Imgproc.COLOR_BGR2GRAY)
        val g = Mat(); Imgproc.GaussianBlur(g0, g, Size(3.0, 3.0), 0.0)
        val gB = ByteArray(W * H); g.get(0, 0, gB)
        val m = whiteMask(img, boxes)
        val raw = Mat()
        Core.setRNGSeed(0)
        Imgproc.HoughLinesP(m, raw, 1.0, Math.PI / 180, HOUGH_T, HOUGH_MIN_LEN, HOUGH_GAP)
        val segs = ArrayList<IntArray>()
        for (i in 0 until raw.rows()) {
            val v = IntArray(4); raw.get(i, 0, v)
            if (darkSides(gB, W, H, v)) segs.add(v)
        }
        listOf(img, g0, g, m, raw).forEach { it.release() }
        val lines = merge(segs).filter { it.span >= MIN_SPAN && it.support >= MIN_FILL * it.span }
        if (lines.size < 2) return null

        fun inliers(p: DoubleArray, tol: Double = VP_ANG) = lines.filter { offAngle(it, p) < tol && p[1] < it.minY }
        var best: Triple<Double, DoubleArray, List<Line>>? = null
        for (i in lines.indices) for (j in i + 1 until lines.size) {
            val p = vp(listOf(lines[i], lines[j])) ?: continue
            if (p[1] > H * 0.4) continue
            val inl = inliers(p)
            val sc = inl.sumOf { it.support }
            if (best == null || sc > best.first + 1e-9) best = Triple(sc, p, inl)
        }
        if (best == null || best.third.size < 2) return null
        var p = vp(best.third) ?: return null
        if (p[1] > H * 0.4) return null
        val inl = inliers(p)
        if (inl.size < 2) return null
        p = vp(inl) ?: return null
        val boundary = inliers(p, LINE_ANG)

        fun bottomX(l: Line): Double? {
            val (qx, qy) = if (l.ay > l.by) l.ax to l.ay else l.bx to l.by
            val dx = qx - p[0]; val dy = qy - p[1]
            return if (abs(dy) > 1e-6) p[0] + dx * (H - p[1]) / dy else null
        }
        val cand = boundary.mapNotNull { l -> bottomX(l)?.let { it to l } }.sortedBy { it.first }
        val kept = ArrayList<Pair<Double, Line>>()
        for (c in cand) {
            if (kept.isNotEmpty() && abs(c.first - kept.last().first) < SAME_LINE_X) {
                if (c.second.support > kept.last().second.support) kept[kept.size - 1] = c
            } else kept.add(c)
        }
        if (kept.size < 2) return null
        val xs = kept.map { it.first }
        var lane = 1; var widest = -1.0
        for (i in 0 until xs.size - 1) if (xs[i + 1] - xs[i] > widest) { widest = xs[i + 1] - xs[i]; lane = i + 1 }
        val zones = (0..xs.size).map { i ->
            when (i) { lane -> LANE; lane - 1 -> LEFT_PARK; lane + 1 -> RIGHT_PARK; else -> OTHER }
        }
        val inv = 1 / s
        return ParkingInfo(
            Math.round(p[0] * inv * 10) / 10.0 to Math.round(p[1] * inv * 10) / 10.0,
            kept.map { (_, l) -> intArrayOf((l.ax * inv).roundToInt(), (l.ay * inv).roundToInt(), (l.bx * inv).roundToInt(), (l.by * inv).roundToInt()) },
            xs.map { Math.round(it * inv * 10) / 10.0 },
            zones, H0,
        )
    }

    fun zoneOf(pk: ParkingInfo, box: Box): ParkingZone {
        val (vx, vy) = pk.vanishingPoint
        val w = (box.x1 - box.x0).toDouble()
        val gx = box.x0 + 0.25 * w; val gy = box.y1.toDouble()
        fun lineX(i: Int, y: Double) = vx + (pk.bottomX[i] - vx) * (y - vy) / (pk.imageHeight - vy)
        val z = pk.bottomX.indices.firstOrNull { gx < lineX(it, gy) } ?: pk.bottomX.size
        val near = pk.bottomX.indices.minOf { abs(gx - lineX(it, gy)) }
        return ParkingZone(pk.zones[z], near < NEAR_LINE * w, Math.round(gx * 10) / 10.0, gy)
    }

    val PARKING_ZONES = setOf(LEFT_PARK, RIGHT_PARK)
}
