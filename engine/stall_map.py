"""카메라별 주차칸 지정 (고정 CCTV 용).

고정 CCTV 는 칸 위치가 바뀌지 않으므로, 카메라마다 한 번만 칸을 정해 두고 사진마다 칸별 주차/빈칸만 판정한다.
  1) suggest(): 첫 사진에서 칸을 자동 제안 (긴 흰 앞선 + 거기서 뻗은 나누는 선 -> 이웃한 나누는 선 사이가 한 칸)
  2) 사람이 꼭짓점을 맞춰 저장 (앱의 "주차칸 설정" 화면, 또는 JSON 을 직접 수정)
  3) occupancy(): 사진마다 차량 박스와 칸을 비교해 칸별 주차/빈칸

설정 파일 (JSON):
  {"camera": "정문 CCTV", "image_size": [1587, 876],
   "stalls": [{"id": 1, "polygon": [[x, y], [x, y], [x, y], [x, y]]}, ...]}
좌표는 image_size 기준. 다른 크기 사진이 오면 비율대로 맞춘다.

Kotlin 버전: android/plateengine/.../core/StallMap.kt (같은 순서·같은 값)
"""
import json

import cv2
import numpy as np

from .parking_lines import WORK_W, TOPHAT_T, SAT_MAX, HOUGH_T, HOUGH_MIN_LEN, HOUGH_GAP, _merge, _normal

# 자동 제안 (parking_lines 와 같은 선 찾기에, 가까운 굵은 선용 크기를 더하고 색 있는 빛·페인트를 뺀다)
SCALES = ((9, 4), (15, 6))            # (top-hat 크기, 선 양옆을 볼 거리)
SIDE_DARK, SIDE_DIM, SIDE_CONTRAST, SIDE_FRAC = 110, 170, 25, 0.6
COLOR_SAT, COLOR_L, COLOR_GROW = 120, 60, 7
MIN_FILL = 0.5
DIV_SPAN = 25          # 나누는 선 최소 길이 (작업 크기 기준)
BASE_SPAN = 0.45       # 앞선: 사진 가로의 이 비율 이상
DIV_ANG = 25.0         # 나누는 선은 앞선과 이 각도 이상 달라야
DIV_TOUCH = 8.0        # 나누는 선 끝이 앞선에서 이 거리 안
SAME_DIV = 15.0        # 앞선을 따라 이만큼 가까운 나누는 선은 같은 선

# 판정
FOOT = 1 / 3           # 차 박스 아래쪽 이 비율을 바닥 자리로 본다
OCCUPY = 0.4           # 바닥 자리의 이 비율 이상이 칸 안이면 그 칸에 주차
OCCUPY_SPAN = 0.35     # 한 상자가 옆 칸 바닥도 이만큼 덮으면 그 칸도 주차로 본다 (밤에 붙어 선 두 대가 한 상자로 잡히는 경우)


def _mask(img, boxes, k):
    hls = cv2.cvtColor(img, cv2.COLOR_BGR2HLS)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    th = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (k, k)))
    m = ((th > TOPHAT_T) & (hls[:, :, 2] < SAT_MAX)).astype(np.uint8) * 255
    colored = ((hls[:, :, 2] > COLOR_SAT) & (hls[:, :, 1] > COLOR_L)).astype(np.uint8)
    m[cv2.dilate(colored, np.ones((COLOR_GROW, COLOR_GROW), np.uint8)) > 0] = 0
    for x0, y0, x1, y1 in boxes:
        m[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = 0
    return m


def _painted(gray, seg, off):
    """선분이 노면 위 페인트 같은지: 양옆이 어둡거나, 젖은 노면처럼 조금 밝아도 선보다는 확실히 어둡다."""
    x1, y1, x2, y2 = seg
    n = int(max(2, np.hypot(x2 - x1, y2 - y1)))
    d = np.array([x2 - x1, y2 - y1], float); d /= np.linalg.norm(d)
    nv = np.array([-d[1], d[0]])
    H, W = gray.shape
    ok = 0
    for i in range(n):
        t = i / (n - 1)
        p = np.array([x1 + (x2 - x1) * t, y1 + (y2 - y1) * t])
        a = np.round(p + nv * off).astype(int); b = np.round(p - nv * off).astype(int); c = np.round(p).astype(int)
        if all(0 <= q[0] < W and 0 <= q[1] < H for q in (a, b, c)):
            side = max(int(gray[a[1], a[0]]), int(gray[b[1], b[0]]))
            if side < SIDE_DARK or (side < SIDE_DIM and int(gray[c[1], c[0]]) - side >= SIDE_CONTRAST):
                ok += 1
    return ok / n >= SIDE_FRAC


def suggest(bgr, vehicle_boxes=()):
    """첫 사진에서 칸을 제안한다. -> [[[x,y]*4], ...] (원본 좌표, 앞선을 따라 순서대로). 못 찾으면 []."""
    H0, W0 = bgr.shape[:2]
    s = WORK_W / W0
    img = cv2.resize(bgr, (WORK_W, max(1, round(H0 * s))), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    boxes = [tuple(int(round(v * s)) for v in b) for b in vehicle_boxes]
    gray = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (3, 3), 0)
    segs = []
    for k, off in SCALES:
        cv2.setRNGSeed(0)
        raw = cv2.HoughLinesP(_mask(img, boxes, k), 1, np.pi / 180, HOUGH_T, minLineLength=HOUGH_MIN_LEN, maxLineGap=HOUGH_GAP)
        if raw is not None:
            segs += [tuple(int(v) for v in sg) for sg in raw.reshape(-1, 4) if _painted(gray, sg, off)]
    lines = [l for l in _merge(segs) if l["span"] >= DIV_SPAN and l["support"] >= MIN_FILL * l["span"]]
    if not lines:
        return []
    base = max(lines, key=lambda l: l["span"])
    if base["span"] < BASE_SPAN * WORK_W:
        return []
    u = (base["b"] - base["a"]) / np.linalg.norm(base["b"] - base["a"]); n = _normal(base)
    divs = []
    for l in lines:
        if l is base:
            continue
        d = (l["b"] - l["a"]) / np.linalg.norm(l["b"] - l["a"])
        if np.degrees(np.arccos(min(1.0, abs(float(d @ u))))) < DIV_ANG:
            continue
        da, db = abs((l["a"] - base["a"]) @ n), abs((l["b"] - base["a"]) @ n)
        near, far = (l["a"], l["b"]) if da < db else (l["b"], l["a"])
        if min(da, db) > DIV_TOUCH:
            continue
        t = float((near - base["a"]) @ u)
        if t < -DIV_TOUCH or t > base["span"] + DIV_TOUCH:
            continue
        divs.append({"t": t, "near": base["a"] + u * t, "far": far, "support": l["support"]})
    divs.sort(key=lambda d: d["t"])
    kept = []
    for d in divs:
        if kept and d["t"] - kept[-1]["t"] < SAME_DIV:
            if d["support"] > kept[-1]["support"]:
                kept[-1] = d
        else:
            kept.append(d)
    if len(kept) < 2:
        return []
    side = np.sign(sum((d["far"] - base["a"]) @ n for d in kept))   # 칸이 앞선의 어느 쪽에 있는지
    kept = [d for d in kept if np.sign((d["far"] - base["a"]) @ n) == side]
    inv = 1 / s
    def P(p):
        return [round(float(p[0] * inv), 1), round(float(p[1] * inv), 1)]
    return [[P(d0["near"]), P(d1["near"]), P(d1["far"]), P(d0["far"])] for d0, d1 in zip(kept, kept[1:])]


# ---- 설정 파일 ----
def make_config(camera, image_size, polygons):
    return {"camera": camera, "image_size": list(image_size),
            "stalls": [{"id": i + 1, "polygon": [list(map(float, p)) for p in poly]} for i, poly in enumerate(polygons)]}


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, cfg):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)


def scaled(cfg, image_size):
    """사진 크기에 맞춘 칸 [(id, [[x,y]*4])]."""
    W, H = image_size; cw, ch = cfg["image_size"]
    sx, sy = W / cw, H / ch
    return [(st["id"], [[x * sx, y * sy] for x, y in st["polygon"]]) for st in cfg["stalls"]]


# ---- 판정 ----
def _foot_overlap(poly, box, W, H):
    """차 박스 아래쪽(바닥 자리) 중 칸 안에 드는 비율."""
    x0, y0, x1, y1 = [int(round(v)) for v in box]
    fy0 = int(round(y1 - (y1 - y0) * FOOT))
    x0, x1 = max(0, x0), min(W, x1); fy0, y1 = max(0, fy0), min(H, y1)
    if x1 <= x0 or y1 <= fy0:
        return 0.0
    m = np.zeros((y1 - fy0, x1 - x0), np.uint8)
    pts = np.round(np.array(poly) - [x0, fy0]).astype(np.int32)
    cv2.fillPoly(m, [pts], 1)
    return float(m.mean())


def occupancy(cfg, image_size, vehicle_boxes):
    """칸마다 주차/빈칸, 차마다 칸 번호.
    -> (stalls: [{"stall", "polygon", "occupied", "vehicle"}], vehicle_stall: [칸 번호 또는 None])"""
    W, H = image_size
    polys = scaled(cfg, image_size)
    vehicle_stall = [None] * len(vehicle_boxes)
    best = {}
    for vi, box in enumerate(vehicle_boxes):
        scores = [(_foot_overlap(poly, box, W, H), sid) for sid, poly in polys]
        if not scores:
            continue
        ov, sid = max(scores, key=lambda t: t[0])
        if ov >= OCCUPY:
            vehicle_stall[vi] = sid
            if sid not in best or ov > best[sid][0]:
                best[sid] = (ov, vi)
    # 2) 아무 차도 차지하지 않은 칸을 한 상자가 넉넉히 덮고 있으면 그 칸도 주차.
    #    어두운 차 두 대가 겹쳐 서 있으면 검출기가 한 상자로 묶는데, 그 상자는 두 칸에 걸친다.
    span = {}
    for vi, box in enumerate(vehicle_boxes):
        for sid, poly in polys:
            if sid in best or sid == vehicle_stall[vi]:
                continue
            ov = _foot_overlap(poly, box, W, H)
            if ov >= OCCUPY_SPAN and (sid not in span or ov > span[sid][0]):
                span[sid] = (ov, vi)
    stalls = []
    for sid, poly in polys:
        hit = best.get(sid) or span.get(sid)
        stalls.append({"stall": sid, "polygon": [[round(x, 1), round(y, 1)] for x, y in poly],
                       "occupied": hit is not None, "vehicle": hit[1] if hit else None})
    return stalls, vehicle_stall
