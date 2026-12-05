package com.plateengine.sample.stalls

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import com.plateengine.core.StallConfig
import com.plateengine.core.StallMap
import java.io.File

/**
 * 카메라별 주차칸 설정을 휴대폰 안(filesDir/stalls)에 저장한다.
 * 카메라 하나 = <id>.json (칸 좌표, Python 과 같은 형식) + <id>.jpg (칸을 맞출 때 쓴 사진).
 */
class StallStore(context: Context) {
    data class Camera(val id: String, val config: StallConfig, val photo: File)

    private val dir = File(context.filesDir, "stalls").apply { mkdirs() }
    private val prefs = context.getSharedPreferences("stalls", Context.MODE_PRIVATE)

    fun list(): List<Camera> = dir.listFiles { f -> f.extension == "json" }.orEmpty()
        .sortedBy { it.lastModified() }
        .mapNotNull { f -> runCatching { Camera(f.nameWithoutExtension, StallMap.fromJson(f.readText()), File(dir, f.nameWithoutExtension + ".jpg")) }.getOrNull() }

    fun get(id: String?): Camera? = id?.let { i -> list().firstOrNull { it.id == i } }

    /** 저장하고 id 를 돌려준다. 새 카메라면 id 를 새로 만든다. 사진이 있으면 함께 저장. */
    fun save(id: String?, config: StallConfig, photo: Bitmap?): String {
        val key = id ?: "cam_${System.currentTimeMillis()}"
        File(dir, "$key.json").writeText(config.toJson())
        photo?.let { b -> File(dir, "$key.jpg").outputStream().use { b.compress(Bitmap.CompressFormat.JPEG, 90, it) } }
        if (activeId == null) activeId = key
        return key
    }

    fun delete(id: String) {
        File(dir, "$id.json").delete(); File(dir, "$id.jpg").delete()
        if (activeId == id) activeId = list().firstOrNull()?.id
    }

    fun photo(c: Camera): Bitmap? = if (c.photo.exists()) BitmapFactory.decodeFile(c.photo.path) else null

    /** 분석할 때 쓰는 카메라 */
    var activeId: String?
        get() = prefs.getString("active", null)
        set(v) { prefs.edit().putString("active", v).apply() }

    fun active(): Camera? = get(activeId)
}
