package com.plateengine.core

import org.opencv.core.Mat
import kotlin.math.max
import kotlin.math.min
import kotlin.math.cos
import kotlin.math.sin

/** 차량 검출 결과 (검출기는 플랫폼별로 따로: Android 는 MediaPipe). label: car/truck/bus/motorcycle 또는 null */
data class Detection(val label: String?, val score: Float, val box: Box)

data class PlateInfo(
    val number: String,
    val validFormat: Boolean,
    val confidence: Double,
    val box: Box,
    /** 흰색 / 파란색(전기차) / 노란색(영업용) / 녹색(구형) / 알 수 없음 */
    val plateColor: String,
    val region: String?,
    /** 자가용 / 영업용 / 렌터카 (형식이 맞을 때만) */
    val usage: String?,
    /** true: 전체 번호는 못 읽고 뒷자리 4자리만 확실 — number 가 "XXO1234" 꼴 */
    val partial: Boolean = false,
)

data class VehicleType(
    /** 승용 / 승합 / 트럭 / 특수 / 긴급 / 버스 / 이륜차 / null */
    val category: String?,
    /** "번호판" (번호 규칙) 또는 "차량 모양" (검출 모델) */
    val source: String?,
    val electric: Boolean,
    /** 경차 추정 (낮은 신뢰도: 번호판에 표시가 없어 차량 박스 비율로만 추정) */
    val compactGuess: Boolean,
)

data class VehicleResult(
    val box: Box,
    val detectorLabel: String?,
    val detectorScore: Float,
    val plate: PlateInfo?,
    val type: VehicleType,
    val color: VehicleColor.ColorResult,
    /** CCTV 주차라인 모드일 때만: 이 차가 서 있는 구역 (라인을 못 찾으면 null) */
    val parkingZone: ParkingZone? = null,
    /** 카메라별 주차칸 설정을 줬을 때만: 이 차가 서 있는 칸 번호 (칸 밖이면 null) */
    val stall: Int? = null,
)

data class AnalyzeResult(
    val width: Int, val height: Int, val vehicles: List<VehicleResult>,
    /** CCTV 주차라인 모드일 때만: 찾은 흰 라인과 구역 (못 찾으면 null) */
    val parking: ParkingInfo? = null,
    /** 카메라별 주차칸 설정을 줬을 때만: 칸마다 주차/빈칸 */
    val stalls: List<StallState>? = null,
    val stallCamera: String? = null,
) {
    fun toJson(): String = Json.result(this)
}

/**
 * 플랫폼 공통 엔진: 차량 검출 결과를 받아 번호판·차종·색상을 판별한다.
 * (Python engine/engine.py 의 VehicleEngine 과 같은 동작)
 */
class VehicleEngineCore(private val ocr: PlateOcr) {

    private class PlateHit(val text: String, val conf: Double, val parsed: PlateRules.Parsed?, val box: Box,
                           val score: Double, val crop: Mat, val two: Boolean? = null, val partial: Boolean = false)

    /** 뒷자리 4자리 후보 (전체가 규칙에 안 맞는 읽기에서) */
    private class Tail(val tail: String, val conf: Double, val box: Box, val crop: Mat, val two: Boolean?)

    /** 조각 하나를 읽어 지금까지 최고 결과와 비교. 애매한 비율은 1줄/2줄 둘 다 읽어 본다. */
    private fun tryCrop(crop: Mat, box: Box, best0: PlateHit?, modes0: List<Boolean?>? = null,
                        partials: MutableList<Tail>? = null): PlateHit? {
        var best = best0
        if (crop.cols() < 10 || crop.rows() < 5) return best
        val ar = crop.cols().toDouble() / max(crop.rows(), 1)
        val modes: List<Boolean?> = modes0 ?: if (ar in 2.0..3.6) listOf(false, true) else listOf(null)
        for (two in modes) {
            val r = ocr.read(crop, two)
            val parsed = PlateRules.parse(r.text)
            // 형식이 맞으면 가산점, 글자가 잘려 짧아진 결과보다 온전한 결과를 우선
            val score = r.confidence + if (parsed != null) 1.0 + 0.03 * r.text.length else 0.0
            if (partials != null && parsed == null) {
                PlateRules.tail4(r.text)?.let { partials.add(Tail(it, r.confidence, box, crop, two)) }
            }
            if (best == null || score > best.score) best = PlateHit(r.text, r.confidence, parsed, box, score, crop, two)
        }
        return best
    }

    /** 작게 찍힌 차는 차 영역을 2배로 키워서도 읽고 더 그럴듯한 쪽을 쓴다. Python read_plate_any_size 와 같음. */
    private fun readPlateAnySize(bgr: Mat, box: Box): PlateHit? {
        val plate = readPlate(bgr, box)
        val smallPlate = plate != null && plate.box.width < SMALL_PLATE_W
        if ((box.width >= SMALL_CAR_W && !smallPlate) || box.width <= 0 || box.height <= 0) return plate
        val k = 2.0
        val region = MatUtil.crop(bgr, box.x0, box.y0, box.x1, box.y1) ?: return plate
        val big = Mat()
        org.opencv.imgproc.Imgproc.resize(region, big, org.opencv.core.Size(), k, k, org.opencv.imgproc.Imgproc.INTER_CUBIC)
        val p2 = readPlate(big, Box(0, 0, big.cols(), big.rows())) ?: return plate
        if (plate != null && plate.score >= p2.score) return plate
        val b = p2.box
        val mapped = Box((box.x0 + b.x0 / k).toInt(), (box.y0 + b.y0 / k).toInt(), (box.x0 + b.x1 / k).toInt(), (box.y0 + b.y1 / k).toInt())
        return PlateHit(p2.text, p2.conf, p2.parsed, mapped, p2.score, p2.crop, p2.two, p2.partial)
    }

    private fun readPlate(bgr: Mat, region: Box): PlateHit? {
        val img = MatUtil.crop(bgr, region.x0, region.y0, region.x1, region.y1) ?: return null
        val ox = max(0, region.x0); val oy = max(0, region.y0)
        val ih = img.rows(); val iw = img.cols()
        var best: PlateHit? = null
        val partials = mutableListOf<Tail>()
        // (1) 글자 모양으로 찾은 후보: 기울기를 바로잡아 똑바로 편 조각을 읽는다
        for (c in CharGroups.candidates(img)) {
            val cx = (c.box.x0 + c.box.x1) / 2.0; val cy = (c.box.y0 + c.box.y1) / 2.0
            val rad = Math.toRadians(c.angle)
            val span = c.box.width / max(cos(rad), 0.5)
            val box = c.box.offset(ox, oy)
            // 글자 줄을 기준으로 잘랐으니 1줄로 읽고, 마지막(윗줄까지 넉넉히)만 2줄로도 읽는다
            for ((i, v) in GROUP_VARIANTS.withIndex()) {
                val (wmul, hmul, up) = v
                val ccx = cx - up * c.charH * sin(rad); val ccy = cy - up * c.charH * cos(rad)
                val modes: List<Boolean?> = if (i == GROUP_VARIANTS.lastIndex) listOf(false, true) else listOf(false)
                best = tryCrop(CharGroups.rectCrop(img, ccx, ccy, span * wmul, c.charH * hmul, c.angle), box, best, modes, partials)
            }
        }
        // (2) 경계·색으로 찾은 후보: 상자 오차를 감안해 크기/위치를 조금씩 바꿔 읽고, 기울어져 있으면 바로잡아서도 읽는다
        for (c in PlateLocator.findCandidates(img)) {
            val bw = c.width; val bh = c.height
            for ((k, v) in VARIANTS.withIndex()) {
                val (ex, ey, dx) = v
                val x0 = max(0.0, c.x0 - ex * bw + dx * bw).toInt()
                val x1 = min(iw.toDouble(), c.x1 + ex * bw + dx * bw).toInt()
                val y0 = max(0.0, c.y0 - ey * bh).toInt()
                val y1 = min(ih.toDouble(), c.y1 + ey * bh).toInt()
                if (x1 - x0 < 10 || y1 - y0 < 5) continue
                val crop = MatUtil.crop(img, x0, y0, x1, y1) ?: continue
                val box = Box(x0 + ox, y0 + oy, x1 + ox, y1 + oy)
                best = tryCrop(crop, box, best, partials = partials)
                if (k < 2) {
                    val d = CharGroups.deskew(crop)
                    if (d != null) best = tryCrop(d, box, best, partials = partials)
                }
            }
        }
        // 형식도 안 맞고 글자 수도 적으면 번호판을 못 찾은 것으로 본다 (가려진/흐린 번호판 등)
        val b = best
        // 번호판 규칙에 안 맞으면 전체 번호는 내지 않고, 뒷자리 4자리가 확실할 때만 "XXO1234" 로 낸다 (Python 과 같음)
        if (b != null && b.parsed == null) return partial(partials)
        return b
    }

    /** 여러 조각에서 읽힌 뒷자리 4자리를 신뢰도 합으로 투표. 고른 뒷자리의 평균 신뢰도가 PARTIAL_MIN_CONF 이상일 때만. Python _partial 과 같음. */
    private fun partial(partials: List<Tail>): PlateHit? {
        if (partials.isEmpty()) return null
        val votes = LinkedHashMap<String, Double>()
        for (p in partials) votes[p.tail] = (votes[p.tail] ?: 0.0) + p.conf
        var tail = ""; var bestV = Double.NEGATIVE_INFINITY
        for ((t, v) in votes) if (v > bestV) { bestV = v; tail = t }   // 동점이면 먼저 나온 것 (Python max 와 같음)
        val mine = partials.filter { it.tail == tail }
        val conf = mine.sumOf { it.conf } / mine.size
        if (conf < PARTIAL_MIN_CONF) return null
        var top = mine[0]
        for (m in mine) if (m.conf > top.conf) top = m
        return PlateHit(PlateRules.PARTIAL_PREFIX + tail, conf, null, top.box, conf, top.crop, top.two, true)
    }

    /** parking=true: CCTV 사진용. 바닥의 흰 주차라인으로 구역을 나누고 차량마다 구역을 붙인다. */
    fun analyze(bgr: Mat, detections: List<Detection>, parking: Boolean = false, stalls: StallConfig? = null): AnalyzeResult {
        val H = bgr.rows(); val W = bgr.cols()
        val vs = detections.ifEmpty { listOf(Detection(null, 0f, Box(0, 0, W, H))) }
            .sortedByDescending { it.box.width.toLong() * it.box.height }
        val boxes = vs.map { v -> Box(max(0, v.box.x0), max(0, v.box.y0), min(W, v.box.x1), min(H, v.box.y1)) }
        val plates = boxes.map { readPlateAnySize(bgr, it) }.toMutableList()
        dedupePlates(boxes, plates)
        val out = vs.mapIndexed { i, v ->
            val box = boxes[i]
            val crop = MatUtil.crop(bgr, box.x0, box.y0, box.x1, box.y1) ?: Mat()
            var plate = plates[i]
            val local = plate?.box?.offset(-box.x0, -box.y0)
            val color = VehicleColor.classify(crop, local, bgr)
            val plateColor = if (plate != null) VehicleColor.plateColor(plate.crop, bgr) else "unknown"
            if (plate != null && plateColor == "yellow") plate = rereadCommercial(plate)
            compose(v, box, plate, plateColor, color)
        }
        var res = AnalyzeResult(W, H, out)
        if (parking) {
            val pk = ParkingLines.detect(bgr, out.filter { it.detectorLabel != null }.map { it.box })
            res = res.copy(vehicles = res.vehicles.map { it.copy(parkingZone = pk?.let { p -> ParkingLines.zoneOf(p, it.box) }) }, parking = pk)
        }
        if (stalls != null) {
            val boxes = res.vehicles.map { if (it.detectorLabel != null) it.box else Box(0, 0, 0, 0) }
            val (st, per) = StallMap.occupancy(stalls, W, H, boxes)
            res = res.copy(vehicles = res.vehicles.mapIndexed { i, v -> v.copy(stall = per[i]) }, stalls = st, stallCamera = stalls.camera)
        }
        return res
    }

    /**
     * 겹친 차 상자 두 곳에서 같은 번호판을 읽은 경우, 앞에 있는 차(상자 아래 끝이 더 아래)에만 남긴다. Python 과 동일.
     */
    private fun dedupePlates(boxes: List<Box>, plates: MutableList<PlateHit?>) {
        fun iou(a: Box, b: Box): Double {
            val ix = max(0, min(a.x1, b.x1) - max(a.x0, b.x0)).toDouble(); val iy = max(0, min(a.y1, b.y1) - max(a.y0, b.y0)).toDouble()
            val inter = ix * iy
            val ua = (a.x1 - a.x0).toDouble() * (a.y1 - a.y0) + (b.x1 - b.x0).toDouble() * (b.y1 - b.y0) - inter
            return inter / maxOf(1e-6, ua)
        }
        // 1) 번호판을 그 번호판을 품은 차들 중 맨 앞 차(상자 아래 끝이 가장 아래)로 옮긴다
        for (i in plates.indices) {
            val p = plates[i] ?: continue
            val pcx = (p.box.x0 + p.box.x1) / 2.0; val pcy = (p.box.y0 + p.box.y1) / 2.0
            val owners = boxes.indices.filter { boxes[it].x0 <= pcx && pcx <= boxes[it].x1 && boxes[it].y0 <= pcy && pcy <= boxes[it].y1 }
            val front = owners.maxByOrNull { boxes[it].y1 } ?: i
            if (front != i && plates[front] == null) { plates[front] = p; plates[i] = null }
        }
        // 2) 같은 번호판을 두 차가 모두 읽었으면 앞차에만 남긴다
        for (i in plates.indices) for (j in i + 1 until plates.size) {
            val a = plates[i]; val b = plates[j]
            if (a != null && b != null && iou(a.box, b.box) > 0.4) {
                if (boxes[i].y1 >= boxes[j].y1) plates[j] = null else plates[i] = null
            }
        }
    }

    /**
     * 노란 번호판은 영업용(택시·버스·화물)이라 가운데 한글이 바·사·아·자·배 중 하나다.
     * 그 글자들 안에서 다시 골라 읽는다 (예: '아'를 '0'으로 잘못 읽은 경우). Python 과 동일.
     */
    private fun rereadCommercial(p: PlateHit): PlateHit {
        val r = ocr.read(p.crop, p.two, PlateRules.COMMERCIAL)
        val parsed = PlateRules.parse(r.text) ?: return p
        if (r.text == p.text) return p
        return PlateHit(r.text, r.confidence, parsed, p.box, p.score, p.crop, p.two)
    }

    private fun compose(v: Detection, box: Box, plate: PlateHit?, plateColor: String,
                        color: VehicleColor.ColorResult): VehicleResult {
        val parsed = plate?.parsed
        var category: String? = null; var source: String? = null
        if (parsed != null) {
            category = if (parsed.categoryByNumber == "화물") "트럭" else parsed.categoryByNumber; source = "번호판"
        } else if (v.label != null && v.score >= 0.5f) {  // 검출 점수가 낮으면 car/truck 구분을 믿기 어렵다
            category = VEHICLE_LABELS[v.label] ?: v.label; source = "차량 모양"
        }
        val compact = category == "승용" && box.height > 0 && box.width.toDouble() / box.height < 1.25
        return VehicleResult(
            box, v.label, v.score,
            plate?.let {
                PlateInfo(it.text, it.parsed != null, Math.round(it.conf * 1000) / 1000.0, it.box,
                    PLATE_COLOR_KO[plateColor] ?: "알 수 없음", parsed?.region, parsed?.usage, it.partial)
            },
            VehicleType(category, source, plateColor == "ev", compact),
            color,
        )
    }

    companion object {
        /** 차 상자가 이보다 좁으면 번호판 글자가 10px 안팎이라 확대해서도 읽어 본다 (Python SMALL_CAR_W) */
        const val SMALL_CAR_W = 420
        /** 찾은 번호판이 이보다 좁아도 확대해서 다시 읽는다 (Python SMALL_PLATE_W) */
        const val SMALL_PLATE_W = 110
        /** 뒷자리 4자리만 낼 때 필요한 평균 신뢰도 (Python PARTIAL_MIN_CONF) */
        const val PARTIAL_MIN_CONF = 0.7
        /** (가로 확장 비율, 세로 확장 비율, 가로 이동 비율) */
        /** 글자 줄 후보 조각: (가로 배율, 세로=글자높이×배율, 위로 이동=글자높이×배율) — 1줄, 여유, 2줄(윗줄 포함) */
        val GROUP_VARIANTS = listOf(Triple(1.0, 1.9, 0.0), Triple(1.12, 2.4, 0.0), Triple(1.05, 3.3, 0.55))
        val VARIANTS = listOf(
            Triple(0.0, 0.0, 0.0), Triple(0.12, 0.15, 0.0), Triple(-0.06, -0.08, 0.0),
            Triple(0.25, 0.3, 0.0), Triple(0.05, 0.05, -0.08), Triple(0.05, 0.05, 0.08),
        )
        val VEHICLE_LABELS = mapOf("car" to "승용", "truck" to "트럭", "bus" to "버스", "motorcycle" to "이륜차")
        val PLATE_COLOR_KO = mapOf("white" to "흰색", "ev" to "파란색(전기차)", "yellow" to "노란색(영업용)",
            "green" to "녹색(구형)", "unknown" to "알 수 없음")
    }
}

/** 의존성 없는 JSON 출력 (Python recognize.py 출력과 같은 구조). */
internal object Json {
    private fun s(v: String?) = if (v == null) "null" else "\"" + v.replace("\\", "\\\\").replace("\"", "\\\"") + "\""
    private fun box(b: Box) = "[${b.x0},${b.y0},${b.x1},${b.y1}]"

    fun result(r: AnalyzeResult): String = buildString {
        append("{\"image_size\":[${r.width},${r.height}],\"vehicles\":[")
        r.vehicles.forEachIndexed { i, v ->
            if (i > 0) append(',')
            append("{\"box\":${box(v.box)},")
            append("\"detector\":{\"label\":${s(v.detectorLabel)},\"score\":${Math.round(v.detectorScore * 1000) / 1000.0}},")
            val p = v.plate
            if (p == null) append("\"plate\":null,") else append(
                "\"plate\":{\"number\":${s(p.number)},\"valid_format\":${p.validFormat},\"partial\":${p.partial},\"confidence\":${p.confidence}," +
                    "\"box\":${box(p.box)},\"plate_color\":${s(p.plateColor)},\"region\":${s(p.region)},\"usage\":${s(p.usage)}},")
            append("\"vehicle_type\":{\"category\":${s(v.type.category)},\"source\":${s(v.type.source)}," +
                "\"electric\":${v.type.electric},\"compact_guess\":${v.type.compactGuess}},")
            append("\"color\":{\"name\":${s(v.color.name)},\"confidence\":${v.color.confidence},\"top3\":[" +
                v.color.top3.joinToString(",") { "[${s(it.first)},${it.second}]" } + "]}")
            if (r.stalls != null) append(",\"stall\":${v.stall ?: "null"}")
            v.parkingZone?.let { z ->
                append(",\"parking_zone\":{\"zone\":${s(z.zone)},\"near_line\":${z.nearLine},\"ground_point\":[${z.groundX},${z.groundY}]}")
            }
            append('}')
        }
        append(']')
        r.parking?.let { p ->
            append(",\"parking\":{\"vanishing_point\":[${p.vanishingPoint.first},${p.vanishingPoint.second}],\"lines\":[")
            append(p.lines.joinToString(",") { "[" + it.joinToString(",") + "]" })
            append("],\"zones\":[" + p.zones.joinToString(",") { s(it) } + "]}")
        }
        r.stalls?.let { st ->
            append(",\"stalls\":{\"camera\":${s(r.stallCamera)},\"stalls\":[")
            append(st.joinToString(",") { x ->
                "{\"stall\":${x.id},\"polygon\":[" + (0 until x.polygon.size / 2).joinToString(",") { "[${x.polygon[it * 2]},${x.polygon[it * 2 + 1]}]" } +
                    "],\"occupied\":${x.occupied},\"vehicle\":${x.vehicle ?: "null"}}"
            })
            append("]}")
        }
        append('}')
    }
}
