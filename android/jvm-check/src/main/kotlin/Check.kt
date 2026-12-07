import com.plateengine.core.Box
import com.plateengine.core.Detection
import com.plateengine.core.PlateOcr
import com.plateengine.core.VehicleEngineCore
import nu.pattern.OpenCV
import org.opencv.imgcodecs.Imgcodecs
import java.io.File

/**
 * 사용법: check <models 폴더> <이미지> [검출 파일] [--parking] [--stalls 설정.json] [--suggest-stalls 출력.json]
 * 검출 파일: 한 줄에 "label score x0 y0 x1 y1" (Python MediaPipe 검출 결과를 그대로 넘겨 비교용)
 */
fun main(argv: Array<String>) {
    val parking = "--parking" in argv
    fun opt(name: String) = argv.indexOf(name).takeIf { it >= 0 }?.let { argv[it + 1] }
    val stallsPath = opt("--stalls"); val suggestPath = opt("--suggest-stalls")
    val skip = setOf("--parking", "--stalls", "--suggest-stalls", stallsPath, suggestPath)
    val args = argv.filter { it !in skip }
    OpenCV.loadLocally()
    val models = File(args[0])
    val ocr = PlateOcr(File(models, "plate_ocr.onnx").readBytes(), File(models, "plate_ocr_chars.json").readText())
    val engine = VehicleEngineCore(ocr)
    val img = Imgcodecs.imread(args[1])
    val dets = if (args.size > 2) File(args[2]).readLines().filter { it.isNotBlank() }.map {
        val p = it.trim().split(" ")
        Detection(p[0], p[1].toFloat(), Box(p[2].toInt(), p[3].toInt(), p[4].toInt(), p[5].toInt()))
    } else emptyList()
    val t = System.nanoTime()
    if (suggestPath != null) {
        val cfg = com.plateengine.core.StallMap.makeConfig("카메라 1", img.cols(), img.rows(),
            com.plateengine.core.StallMap.suggest(img, dets.map { it.box }))
        File(suggestPath).writeText(cfg.toJson())
    }
    val stalls = (stallsPath ?: suggestPath)?.let { com.plateengine.core.StallMap.fromJson(File(it).readText()) }
    val r = engine.analyze(img, dets, parking, stalls)
    System.err.println("ms=" + (System.nanoTime() - t) / 1_000_000)
    java.io.PrintStream(java.io.FileOutputStream(java.io.FileDescriptor.out), true, "UTF-8").println(r.toJson())
}
