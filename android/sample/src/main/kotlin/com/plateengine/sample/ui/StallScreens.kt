package com.plateengine.sample.ui

import android.graphics.Bitmap
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.AddAPhoto
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Delete
import androidx.compose.material.icons.rounded.Edit
import androidx.compose.material.icons.rounded.RadioButtonUnchecked
import androidx.compose.material.icons.rounded.Save
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.plateengine.core.StallConfig
import com.plateengine.core.StallMap

/** 등록된 카메라 하나 (목록 화면용) */
data class StallCameraUi(val id: String, val name: String, val stallCount: Int, val thumb: Bitmap?)

private val StallGreen = Color(0xFF22C55E)
private val StallPink = Color(0xFFFF2EC8)

@Composable
private fun TopBar(title: String, onBack: () -> Unit) {
    Box(
        Modifier.fillMaxWidth().background(AppColors.NavyDeep).statusBarsPadding().height(60.dp),
        contentAlignment = Alignment.Center,
    ) {
        Icon(Icons.AutoMirrored.Rounded.ArrowBack, "뒤로", tint = Color.White,
            modifier = Modifier.align(Alignment.CenterStart).padding(start = 8.dp).size(48.dp).clip(CircleShape)
                .clickable(onClick = onBack).padding(12.dp))
        Text(title, fontFamily = Pretendard, fontWeight = FontWeight.Bold, fontSize = 21.sp, color = Color.White)
    }
}

/**
 * 주차칸 설정: 카메라 목록. 하나를 골라 두면 CCTV 모드로 분석할 때 그 카메라의 칸으로 주차/빈칸을 판정한다.
 */
@Composable
fun StallListScreen(
    cameras: List<StallCameraUi>,
    activeId: String?,
    busy: Boolean,
    onBack: () -> Unit,
    onSelect: (String) -> Unit,
    onEdit: (String) -> Unit,
    onDelete: (String) -> Unit,
    onAdd: () -> Unit,
) {
    Column(Modifier.fillMaxSize().background(AppColors.Bg)) {
        TopBar("주차칸 설정", onBack)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(16.dp)) {
            Text("고정 CCTV는 칸 위치가 바뀌지 않아서, 카메라마다 한 번만 칸을 정해 두면 돼요. 고른 카메라의 칸으로 사진마다 주차/빈칸을 알려 드려요.",
                fontFamily = Pretendard, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, color = AppColors.TextSub)
            Spacer(Modifier.height(16.dp))
            if (cameras.isEmpty()) {
                Text("아직 등록한 카메라가 없어요", fontFamily = Pretendard, fontWeight = FontWeight.Bold, fontSize = 16.sp,
                    color = AppColors.Navy, modifier = Modifier.padding(vertical = 12.dp))
            }
            cameras.forEach { c ->
                val on = c.id == activeId
                Row(
                    Modifier.fillMaxWidth().padding(bottom = 10.dp).clip(RoundedCornerShape(18.dp)).background(Color.White)
                        .border(if (on) 2.dp else 1.dp, if (on) AppColors.Blue else AppColors.Line, RoundedCornerShape(18.dp))
                        .clickable { onSelect(c.id) }.padding(12.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(if (on) Icons.Rounded.CheckCircle else Icons.Rounded.RadioButtonUnchecked, null,
                        tint = if (on) AppColors.Blue else AppColors.TextSub, modifier = Modifier.size(24.dp))
                    Spacer(Modifier.width(10.dp))
                    if (c.thumb != null) {
                        Image(c.thumb.asImageBitmap(), null, contentScale = ContentScale.Crop,
                            modifier = Modifier.size(64.dp, 40.dp).clip(RoundedCornerShape(8.dp)))
                        Spacer(Modifier.width(10.dp))
                    }
                    Column(Modifier.weight(1f)) {
                        Text(c.name, fontFamily = Pretendard, fontWeight = FontWeight.ExtraBold, fontSize = 16.sp, color = AppColors.Navy)
                        Text("칸 ${c.stallCount}개" + if (on) " · 사용 중" else "", fontFamily = Pretendard, fontWeight = FontWeight.SemiBold,
                            fontSize = 13.sp, color = if (on) AppColors.Blue else AppColors.TextSub)
                    }
                    Icon(Icons.Rounded.Edit, "칸 고치기", tint = AppColors.Blue,
                        modifier = Modifier.size(40.dp).clip(CircleShape).clickable { onEdit(c.id) }.padding(8.dp))
                    Icon(Icons.Rounded.Delete, "지우기", tint = AppColors.Warn,
                        modifier = Modifier.size(40.dp).clip(CircleShape).clickable { onDelete(c.id) }.padding(8.dp))
                }
            }
        }
        Row(
            Modifier.fillMaxWidth().navigationBarsPadding().padding(16.dp).clip(RoundedCornerShape(18.dp))
                .background(AppColors.Blue).clickable(enabled = !busy, onClick = onAdd).padding(vertical = 16.dp),
            horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically,
        ) {
            if (busy) CircularProgressIndicator(color = Color.White, strokeWidth = 3.dp, modifier = Modifier.size(22.dp))
            else Icon(Icons.Rounded.AddAPhoto, null, tint = Color.White)
            Spacer(Modifier.width(8.dp))
            Text(if (busy) "칸 찾는 중…" else "새 카메라 등록 (사진 선택)", fontFamily = Pretendard, fontWeight = FontWeight.Bold,
                fontSize = 17.sp, color = Color.White)
        }
    }
}

/**
 * 칸 맞추기: 엔진이 제안한 칸(분홍 테두리)의 꼭짓점을 끌어 맞추고, 칸을 더하거나 지운 뒤 카메라 이름으로 저장.
 * 칸을 누르면 고르고, 칸 안을 끌면 칸 전체가 움직인다.
 */
@Composable
fun StallEditorScreen(
    photo: Bitmap,
    initial: StallConfig,
    onBack: () -> Unit,
    onSave: (StallConfig) -> Unit,
) {
    var name by remember { mutableStateOf(initial.camera) }
    val polys = remember { mutableStateListOf<DoubleArray>().apply { addAll(initial.stalls.map { it.polygon.copyOf() }) } }
    var selected by remember { mutableIntStateOf(if (initial.stalls.isEmpty()) -1 else 0) }
    var version by remember { mutableIntStateOf(0) }   // 꼭짓점이 움직이면 다시 그리기
    val W = initial.imageWidth.toDouble(); val H = initial.imageHeight.toDouble()
    val handleR = with(LocalDensity.current) { 26.dp.toPx() }
    val numberPaint = with(LocalDensity.current) {
        remember { android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply {
            color = android.graphics.Color.WHITE; textSize = 15.sp.toPx(); textAlign = android.graphics.Paint.Align.CENTER
            isFakeBoldText = true } }
    }

    fun inside(p: DoubleArray, x: Double, y: Double): Boolean {
        var c = false; var j = 3
        for (i in 0 until 4) {
            val xi = p[i * 2]; val yi = p[i * 2 + 1]; val xj = p[j * 2]; val yj = p[j * 2 + 1]
            if ((yi > y) != (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c
            j = i
        }
        return c
    }

    Column(Modifier.fillMaxSize().background(AppColors.Bg)) {
        TopBar("칸 맞추기", onBack)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            Text("분홍 점을 끌어 칸 모서리를 바닥 흰 선에 맞춰 주세요. 칸을 누르면 고르고, 칸 안을 끌면 통째로 움직여요.",
                fontFamily = Pretendard, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, color = AppColors.TextSub,
                modifier = Modifier.padding(16.dp))
            Box(Modifier.fillMaxWidth().aspectRatio((W / H).toFloat())) {
                Image(photo.asImageBitmap(), "칸 맞출 사진", contentScale = ContentScale.FillBounds, modifier = Modifier.fillMaxSize())
                Canvas(
                    Modifier.fillMaxSize()
                        .pointerInput(Unit) {
                            detectTapGestures { pos ->
                                val k = size.width / W
                                val x = pos.x / k; val y = pos.y / k
                                selected = polys.indexOfLast { inside(it, x, y) }
                            }
                        }
                        .pointerInput(Unit) {
                            var dragStall = -1; var dragCorner = -1
                            detectDragGestures(
                                onDragStart = { pos ->
                                    val k = size.width / W
                                    dragStall = -1; dragCorner = -1
                                    var best = handleR.toDouble()
                                    polys.forEachIndexed { si, p ->
                                        for (c in 0 until 4) {
                                            val d = Math.hypot(p[c * 2] * k - pos.x, p[c * 2 + 1] * k - pos.y)
                                            if (d < best) { best = d; dragStall = si; dragCorner = c }
                                        }
                                    }
                                    if (dragStall < 0) dragStall = polys.indexOfLast { inside(it, pos.x / k, pos.y / k) }
                                    if (dragStall >= 0) selected = dragStall
                                },
                                onDrag = { change, d ->
                                    if (dragStall < 0) return@detectDragGestures
                                    change.consume()
                                    val k = size.width / W
                                    val p = polys[dragStall].copyOf()
                                    val idx = if (dragCorner >= 0) listOf(dragCorner) else (0 until 4).toList()
                                    for (c in idx) {
                                        p[c * 2] = (p[c * 2] + d.x / k).coerceIn(0.0, W)
                                        p[c * 2 + 1] = (p[c * 2 + 1] + d.y / k).coerceIn(0.0, H)
                                    }
                                    polys[dragStall] = p; version++
                                },
                            )
                        }
                ) {
                    if (version < 0) return@Canvas   // 꼭짓점이 움직이면 다시 그리도록 읽어 둔다
                    val k = (size.width / W).toFloat()
                    polys.forEachIndexed { si, p ->
                        val on = si == selected
                        val path = Path().apply {
                            moveTo((p[0] * k).toFloat(), (p[1] * k).toFloat())
                            for (c in 1 until 4) lineTo((p[c * 2] * k).toFloat(), (p[c * 2 + 1] * k).toFloat())
                            close()
                        }
                        drawPath(path, StallGreen.copy(alpha = if (on) 0.32f else 0.16f))
                        drawPath(path, if (on) StallPink else StallGreen, style = Stroke(width = if (on) 4.dp.toPx() else 2.5.dp.toPx()))
                        if (on) for (c in 0 until 4) {
                            val o = Offset((p[c * 2] * k).toFloat(), (p[c * 2 + 1] * k).toFloat())
                            drawCircle(Color.White, 11.dp.toPx(), o)
                            drawCircle(StallPink, 8.dp.toPx(), o)
                        }
                        // 칸 번호
                        val cx = ((0 until 4).sumOf { p[it * 2] } / 4 * k).toFloat()
                        val cy = ((0 until 4).sumOf { p[it * 2 + 1] } / 4 * k).toFloat()
                        drawCircle(Color(0xCC071C4A), 14.dp.toPx(), Offset(cx, cy))
                        drawContext.canvas.nativeCanvas.drawText("${si + 1}", cx, cy + 5.dp.toPx(), numberPaint)
                    }
                }
            }
            Spacer(Modifier.height(14.dp))
            Column(Modifier.padding(horizontal = 16.dp)) {
                OutlinedTextField(value = name, onValueChange = { name = it }, singleLine = true,
                    label = { Text("카메라 이름", fontFamily = Pretendard) }, modifier = Modifier.fillMaxWidth())
                Spacer(Modifier.height(10.dp))
                Text("칸 ${polys.size}개" + if (selected >= 0) " · ${selected + 1}번 칸 선택됨" else "",
                    fontFamily = Pretendard, fontWeight = FontWeight.Bold, fontSize = 15.sp, color = AppColors.Navy)
                Spacer(Modifier.height(10.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    SmallButton(Icons.Rounded.Add, "칸 추가", AppColors.Blue, Modifier.weight(1f)) {
                        // 선택한 칸 옆에 같은 모양으로, 없으면 사진 가운데에 새 칸
                        val src = polys.getOrNull(selected)
                        val p = if (src != null) {
                            val dx = (src[2] - src[0]); val dy = (src[3] - src[1])
                            DoubleArray(8) { i -> (src[i] + if (i % 2 == 0) dx else dy).coerceIn(0.0, if (i % 2 == 0) W else H) }
                        } else doubleArrayOf(W * .35, H * .45, W * .65, H * .45, W * .7, H * .75, W * .3, H * .75)
                        polys.add(p); selected = polys.size - 1; version++
                    }
                    SmallButton(Icons.Rounded.Delete, "선택 칸 지우기", AppColors.Warn, Modifier.weight(1f), enabled = selected >= 0) {
                        if (selected in polys.indices) { polys.removeAt(selected); selected = polys.size - 1; version++ }
                    }
                }
            }
            Spacer(Modifier.height(16.dp))
        }
        Row(
            Modifier.fillMaxWidth().navigationBarsPadding().padding(16.dp).clip(RoundedCornerShape(18.dp))
                .background(if (name.isNotBlank()) AppColors.Blue else AppColors.Line)
                .clickable(enabled = name.isNotBlank()) {
                    onSave(StallMap.makeConfig(name.trim(), initial.imageWidth, initial.imageHeight, polys.toList()))
                }.padding(vertical = 16.dp),
            horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(Icons.Rounded.Save, null, tint = Color.White)
            Spacer(Modifier.width(8.dp))
            Text("저장", fontFamily = Pretendard, fontWeight = FontWeight.Bold, fontSize = 17.sp, color = Color.White)
        }
    }
}

@Composable
private fun SmallButton(icon: ImageVector, label: String, color: Color, modifier: Modifier, enabled: Boolean = true, onClick: () -> Unit) {
    Row(
        modifier.clip(RoundedCornerShape(14.dp)).background(Color.White)
            .border(1.dp, if (enabled) color else AppColors.Line, RoundedCornerShape(14.dp))
            .clickable(enabled = enabled, onClick = onClick).padding(vertical = 12.dp),
        horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(icon, null, tint = if (enabled) color else AppColors.TextSub, modifier = Modifier.size(20.dp))
        Spacer(Modifier.width(6.dp))
        Text(label, fontFamily = Pretendard, fontWeight = FontWeight.Bold, fontSize = 15.sp, color = if (enabled) color else AppColors.TextSub)
    }
}
