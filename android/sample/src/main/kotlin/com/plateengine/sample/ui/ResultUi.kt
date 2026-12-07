package com.plateengine.sample.ui

import android.graphics.Bitmap
import com.plateengine.core.AnalyzeResult
import com.plateengine.core.Box
import com.plateengine.core.ParkingInfo
import com.plateengine.core.StallState
import com.plateengine.core.VehicleResult
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** 결과 화면에 보여줄 한 대의 차량 정보 (엔진 결과에서 화면용으로 정리한 것). */
data class VehicleUi(
    val plateNumber: String?,       // 번호판을 못 읽으면 null
    val plateValid: Boolean,
    val plateKind: PlateKind,
    val category: String?,          // 승용 / 승합 / 트럭 ...
    val electric: Boolean,
    val compactGuess: Boolean,
    val colorName: String?,
    val usage: String?,             // 자가용 / 영업용 / 렌터카
    val confidence: Double?,        // 번호 인식 신뢰도 0~1
    val vehicleBox: Box,
    val plateBox: Box?,
    val userCorrected: Boolean = false,  // 사용자가 직접 고친(확인한) 번호
    val parkingZone: String? = null,     // CCTV 주차라인 모드: 차로 / 좌측 주차구역 / 우측 갓길(주차) / 인도/기타
    val nearLine: Boolean = false,       // 라인에 가까워 판정이 애매함
    val stall: Int? = null,              // 카메라별 주차칸: 서 있는 칸 번호 (칸 밖이면 null)
    val platePartial: Boolean = false,   // 뒷자리 4자리만 확실 ("XXO1234")
)

enum class PlateKind { WHITE, EV, YELLOW, GREEN }

data class ResultUi(
    val image: Bitmap,
    val vehicles: List<VehicleUi>,
    val recognizedAt: String,
    val elapsedMs: Long,
    /** CCTV 주차라인 모드로 분석했는지 */
    val parkingMode: Boolean = false,
    /** 찾은 흰 라인 (모드가 꺼져 있거나 라인을 못 찾으면 null) */
    val parking: ParkingInfo? = null,
    /** 카메라별 주차칸 판정 (카메라를 골라 두지 않았으면 null) */
    val stalls: List<StallState>? = null,
    val stallCamera: String? = null,
)

private fun VehicleResult.toUi() = VehicleUi(
    plateNumber = plate?.number,
    plateValid = plate?.validFormat == true,
    plateKind = when {
        plate?.plateColor?.startsWith("파란") == true -> PlateKind.EV
        plate?.plateColor?.startsWith("노란") == true -> PlateKind.YELLOW
        plate?.plateColor?.startsWith("녹색") == true -> PlateKind.GREEN
        else -> PlateKind.WHITE
    },
    category = type.category,
    electric = type.electric,
    compactGuess = type.compactGuess,
    colorName = color.name,
    usage = plate?.usage,
    confidence = plate?.confidence,
    vehicleBox = box,
    plateBox = plate?.box,
    parkingZone = parkingZone?.zone,
    nearLine = parkingZone?.nearLine == true,
    stall = stall,
    platePartial = plate?.partial == true,
)

/** 번호를 읽은 차를 앞에, 그중 형식이 맞고 신뢰도 높은 순으로. */
fun AnalyzeResult.toUi(image: Bitmap, elapsedMs: Long, now: Date = Date(), parkingMode: Boolean = false): ResultUi {
    val list = vehicles.map { it.toUi() }.sortedWith(
        compareByDescending<VehicleUi> { it.plateNumber != null }
            .thenByDescending { it.plateValid }
            .thenByDescending { it.platePartial }
            .thenByDescending { it.confidence ?: 0.0 }
            .thenByDescending { it.vehicleBox.width.toLong() * it.vehicleBox.height }  // 번호를 못 읽었으면 크게 찍힌 차부터
    )
    val fmt = SimpleDateFormat("yyyy.MM.dd. (E) HH:mm:ss", Locale.KOREA)
    return ResultUi(image, list, fmt.format(now), elapsedMs, parkingMode, parking, stalls, stallCamera)
}

/** 화면에 보일 차종 문구: "승용차", "트럭" 등 */
fun VehicleUi.categoryLabel(): String = when (category) {
    "승용" -> if (compactGuess) "승용차 (경차 추정)" else "승용차"
    "승합" -> "승합차"
    "특수" -> "특수차"
    "긴급" -> "긴급차"
    null -> "확인 불가"
    else -> category
}

/** 사용자가 고친 번호로 화면 정보를 다시 만든다 (차종·용도는 번호 규칙으로 다시 계산). */
fun VehicleUi.corrected(number: String): VehicleUi {
    val p = com.plateengine.core.PlateRules.parse(number)
    val cat = when (p?.categoryByNumber) { null -> category; "화물" -> "트럭"; else -> p.categoryByNumber }
    return copy(plateNumber = p?.number ?: number.replace(" ", ""), plateValid = p != null, platePartial = false,
        category = cat, usage = p?.usage ?: usage, confidence = 1.0, userCorrected = true)
}

/** 주차 위치 문구: "좌측 주차구역", "차로 (라인 근처)" 등. 라인을 못 찾았으면 그렇게 알려 준다. */
fun VehicleUi.parkingLabel(): String = when {
    parkingZone == null -> "흰 라인을 못 찾음"
    nearLine -> "$parkingZone (라인 근처)"
    else -> parkingZone
}

/** "정문 CCTV · 빈칸 3 · 주차 1" */
fun ResultUi.stallSummary(): String? = stalls?.let { st ->
    val taken = st.count { it.occupied }
    (stallCamera?.let { "$it · " } ?: "") + "빈칸 ${st.size - taken} · 주차 $taken"
}
