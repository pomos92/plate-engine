package com.plateengine.sample

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Shader
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onRoot
import com.github.takahirom.roborazzi.captureRoboImage
import com.plateengine.sample.ui.corrected
import com.plateengine.core.Box
import com.plateengine.core.ParkingInfo
import com.plateengine.core.StallMap
import com.plateengine.core.StallState
import com.plateengine.sample.ui.StallCameraUi
import com.plateengine.sample.ui.StallEditorScreen
import com.plateengine.sample.ui.StallListScreen
import com.plateengine.sample.ui.PlateKind
import com.plateengine.sample.ui.PlateTheme
import com.plateengine.sample.ui.ResultScreen
import com.plateengine.sample.ui.ResultUi
import com.plateengine.sample.ui.UploadScreen
import com.plateengine.sample.ui.VehicleUi
import com.plateengine.sample.ui.WatchScreen
import com.plateengine.sample.watcher.WatchLog
import com.plateengine.sample.watcher.WatchSettings
import com.plateengine.sample.watcher.WatchState
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** 화면 디자인 확인용 캡처: ./gradlew :sample:recordRoborazziDebug -> sample/build/outputs/roborazzi/ */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [34], qualifiers = "w411dp-h891dp-xxhdpi")
class ScreenshotTest {
    @get:Rule val compose = createComposeRule()

    @Test fun upload() {
        compose.setContent { PlateTheme { UploadScreen(ready = true, analyzing = false, message = null, onCamera = {}, onGallery = {}) } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/1_upload.png")
    }

    @Test fun uploadAnalyzing() {
        compose.setContent { PlateTheme { UploadScreen(ready = true, analyzing = true, message = null, onCamera = {}, onGallery = {}) } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/2_upload_analyzing.png")
    }

    @Test fun result() {
        compose.setContent { PlateTheme { ResultScreen(fakeResult(PlateKind.WHITE, "123가4567", false), onBack = {}, onSave = {}) } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/3_result.png")
    }

    @Test fun resultEv() {
        compose.setContent { PlateTheme { ResultScreen(fakeResult(PlateKind.EV, "321허7788", true), onBack = {}, onSave = {}) } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/4_result_ev.png")
    }

    @Test fun resultNotFound() {
        compose.setContent { PlateTheme { ResultScreen(fakeResult(PlateKind.WHITE, null, false), onBack = {}, onSave = {}) } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/5_result_not_found.png")
    }

    @Test fun uploadWithTraining() {
        compose.setContent { PlateTheme { UploadScreen(ready = true, analyzing = false, message = null, onCamera = {}, onGallery = {}, trainingCount = 12) } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/6_upload_training.png")
    }

    @Test fun resultCorrected() {
        val r = fakeResult(PlateKind.WHITE, "123가4561", false)
        val fixed = r.copy(vehicles = listOf(r.vehicles[0].corrected("123가4567")) + r.vehicles.drop(1))
        compose.setContent { PlateTheme { ResultScreen(fixed, onBack = {}, onSave = {}) } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/8_result_corrected.png")
    }

    @Test fun uploadWatching() {
        compose.setContent { PlateTheme { UploadScreen(ready = true, analyzing = false, message = null, onCamera = {}, onGallery = {}, watching = true) } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/9_upload_watching.png")
    }

    @Test fun watchSetup() {
        compose.setContent {
            PlateTheme {
                WatchScreen(
                    settings = WatchSettings(), watchLabel = "", backupLabel = "", running = false, status = "",
                    counts = WatchState.Counts(), logs = emptyList(), error = null,
                    onBack = {}, onPickWatch = {}, onPickBackup = {}, onChange = {}, onStart = {}, onStop = {},
                )
            }
        }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/10_watch_setup.png")
    }

    @Test fun watchRunning() {
        val now = 1_795_900_000_000L
        val logs = listOf(
            WatchLog(now, "1층/A구역/IMG_0012.jpg", "1층/A구역/20261128235101_67너7570.jpg", "67너7570"),
            WatchLog(now - 9000, "1층/A구역/IMG_0011.jpg", "1층/A구역/IMG_0011.jpg", null),
            WatchLog(now - 30000, "2층/IMG_0010.jpg", "2층/20261128234930_123가4567.jpg", "123가4567"),
        )
        compose.setContent {
            PlateTheme {
                WatchScreen(
                    settings = WatchSettings(watchUri = android.net.Uri.parse("content://x/tree/primary%3ADCIM%2FCamera"),
                        backupUri = android.net.Uri.parse("content://x/tree/primary%3APictures%2F백업")),
                    watchLabel = "내장 메모리/DCIM/Camera", backupLabel = "내장 메모리/Pictures/백업", running = true,
                    status = "새 사진을 기다리는 중", counts = WatchState.Counts(read = 2, unread = 1), logs = logs, error = null,
                    onBack = {}, onPickWatch = {}, onPickBackup = {}, onChange = {}, onStart = {}, onStop = {},
                )
            }
        }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/11_watch_running.png")
    }

    @Test fun watchCctvSetup() {
        compose.setContent {
            PlateTheme {
                WatchScreen(
                    settings = WatchSettings(cctv = true, watchUri = android.net.Uri.parse("content://x/tree/primary%3ACCTV")),
                    watchLabel = "내장 메모리/CCTV", backupLabel = "", running = false, status = "",
                    counts = WatchState.Counts(), logs = emptyList(), error = null,
                    onBack = {}, onPickWatch = {}, onPickBackup = {}, onChange = {}, onStart = {}, onStop = {},
                )
            }
        }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/18_watch_cctv_setup.png")
    }

    @Test fun watchCctvRunning() {
        val now = 1_795_900_000_000L
        val u = android.net.Uri.parse("content://x/doc/1")
        val logs = listOf(
            WatchLog(now, "정문 CCTV/20261205_221004.jpg", null, "67너7570", summary = "빈칸 1 · 주차 2 · 차 2대", uri = u),
            WatchLog(now - 60000, "정문 CCTV/20261205_220904.jpg", null, null, summary = "빈칸 2 · 주차 1 · 차 1대", uri = u),
            WatchLog(now - 120000, "후문/20261205_220804.jpg", null, null, summary = "차 0대", uri = u),
        )
        compose.setContent {
            PlateTheme {
                WatchScreen(
                    settings = WatchSettings(cctv = true, watchUri = android.net.Uri.parse("content://x/tree/primary%3ACCTV")),
                    watchLabel = "내장 메모리/CCTV", backupLabel = "", running = true,
                    status = "새 사진을 기다리는 중", counts = WatchState.Counts(read = 3), logs = logs, error = null,
                    onBack = {}, onPickWatch = {}, onPickBackup = {}, onChange = {}, onStart = {}, onStop = {},
                )
            }
        }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/19_watch_cctv_running.png")
    }

    @Test fun uploadParkingMode() {
        compose.setContent { PlateTheme { UploadScreen(ready = true, analyzing = false, message = null, onCamera = {}, onGallery = {}, parkingMode = true) } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/12_upload_parking.png")
    }

    @Test fun resultParking() {
        val base = fakeResult(PlateKind.WHITE, null, false)
        val pk = ParkingInfo(600.0 to -200.0, listOf(intArrayOf(40, 760, 300, 440), intArrayOf(1000, 700, 860, 420)),
            listOf(-20.0, 1060.0), listOf("좌측 주차구역", "차로", "우측 갓길(주차)"), 800)
        val r = base.copy(parkingMode = true, parking = pk,
            vehicles = listOf(base.vehicles[0].copy(parkingZone = "좌측 주차구역"), base.vehicles[0].copy(parkingZone = "차로", nearLine = true)))
        compose.setContent { PlateTheme { ResultScreen(r, onBack = {}, onSave = {}) } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/13_result_parking.png")
    }

    private fun fakeLot(): Bitmap {
        val bmp = Bitmap.createBitmap(1200, 700, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp); val p = Paint(Paint.ANTI_ALIAS_FLAG)
        c.drawColor(0xFF2B2F36.toInt())
        p.color = 0xFFEDEDED.toInt(); p.strokeWidth = 12f
        c.drawLine(40f, 250f, 1160f, 300f, p)
        for (x in listOf(120f, 480f, 840f)) c.drawLine(x, 250f + x / 24, x - 90f, 680f, p)
        p.color = 0xFF3AE07A.toInt(); c.drawRect(RectF(640f, 420f, 690f, 440f), p)
        return bmp
    }

    private val lotStalls = listOf(
        doubleArrayOf(120.0, 255.0, 480.0, 270.0, 390.0, 680.0, 30.0, 680.0),
        doubleArrayOf(480.0, 270.0, 840.0, 285.0, 750.0, 680.0, 390.0, 680.0),
    )

    @Test fun stallList() {
        compose.setContent { PlateTheme { StallListScreen(
            listOf(StallCameraUi("a", "정문 CCTV", 4, fakeLot()), StallCameraUi("b", "후문 주차장", 6, null)),
            activeId = "a", busy = false, onBack = {}, onSelect = {}, onEdit = {}, onDelete = {}, onAdd = {}) } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/14_stall_list.png")
    }

    @Test fun stallEditor() {
        compose.setContent { PlateTheme { StallEditorScreen(fakeLot(), StallMap.makeConfig("정문 CCTV", 1200, 700, lotStalls), onBack = {}, onSave = {}) } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/15_stall_editor.png")
    }

    @Test fun resultStalls() {
        val base = fakeResult(PlateKind.WHITE, "123가4567", false)
        val car = base.vehicles[0].copy(vehicleBox = Box(420, 300, 820, 640), plateBox = null, stall = 2)
        val r = base.copy(image = fakeLot(), parkingMode = true, vehicles = listOf(car), stallCamera = "정문 CCTV",
            stalls = listOf(StallState(1, lotStalls[0], false, null), StallState(2, lotStalls[1], true, 0)))
        compose.setContent { PlateTheme { ResultScreen(r, onBack = {}, onSave = {}) } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/16_result_stalls.png")
    }

    @Test fun uploadStallCamera() {
        compose.setContent { PlateTheme { UploadScreen(ready = true, analyzing = false, message = null, onCamera = {}, onGallery = {},
            parkingMode = true, stallCamera = "정문 CCTV · 칸 4개") } }
        compose.onRoot().captureRoboImage("build/outputs/roborazzi/17_upload_stall_camera.png")
    }

    private fun fakeResult(kind: PlateKind, number: String?, ev: Boolean): ResultUi {
        val bmp = Bitmap.createBitmap(1200, 800, Bitmap.Config.ARGB_8888)
        val c = Canvas(bmp)
        val p = Paint(Paint.ANTI_ALIAS_FLAG)
        p.shader = LinearGradient(0f, 0f, 0f, 800f, 0xFF3A4660.toInt(), 0xFF9AA6BA.toInt(), Shader.TileMode.CLAMP)
        c.drawRect(0f, 0f, 1200f, 800f, p); p.shader = null
        p.color = 0xFFE9EDF3.toInt(); c.drawRoundRect(RectF(330f, 260f, 870f, 640f), 60f, 60f, p)
        p.color = 0xFF1E2636.toInt(); c.drawRoundRect(RectF(400f, 280f, 800f, 420f), 30f, 30f, p)
        p.color = 0xFFFFFFFF.toInt(); c.drawRect(RectF(520f, 540f, 680f, 580f), p)
        val v = VehicleUi(
            plateNumber = number, plateValid = number != null, plateKind = kind,
            category = "승용", electric = ev, compactGuess = false, colorName = if (ev) "흰색" else "은색",
            usage = if (number != null) "자가용" else null, confidence = if (number != null) 0.97 else null,
            vehicleBox = Box(330, 250, 870, 650), plateBox = if (number != null) Box(515, 535, 685, 585) else null,
        )
        val v2 = v.copy(plateNumber = "45나6789", plateKind = PlateKind.WHITE, colorName = "검정", electric = false)
        return ResultUi(bmp, if (number != null) listOf(v, v2) else listOf(v), "2026.11.18. (수) 21:30:12", 210)
    }
}
