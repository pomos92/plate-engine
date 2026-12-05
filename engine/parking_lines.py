"""CCTV 사진에서 바닥의 흰색 주차라인을 찾아 구역(좌측 주차구역 / 차로 / 우측 갓길)으로 나누고,
차량마다 어느 구역에 서 있는지 판정한다.

방법 (학습 모델 없이 고전 영상처리):
 1. 작업 크기(가로 WORK_W)로 맞춘 뒤, 주변보다 밝고 채도가 낮은 가는 선(흰 페인트)만 남긴다. 차량 영역은 지운다.
 2. 확률적 허프 변환으로 선분을 찾고, 양옆이 어두운 것(=노면 위의 선)만 남긴다. 간판·유리창 선이 빠진다.
 3. 같은 직선 위의 조각을 하나로 합치고, 도로 방향 선들이 모이는 소실점을 찾는다.
    소실점을 지나는 선만 '도로 방향 흰 선'으로 인정한다.
 4. 선들이 사진 아래쪽과 만나는 위치로 구역을 나눈다. 가장 넓은 칸 = 차로, 그 왼쪽 = 좌측 주차구역,
    오른쪽 = 우측 갓길(주차), 그 바깥 = 인도/기타.
 5. 차량 바닥 위치(박스 아래 가장자리, 왼쪽에서 1/4 지점 = 도로 쪽에서 본 앞바퀴 부근)가 어느 구역인지 본다.
    선에서 너무 가까우면 '라인 근처'로 표시한다.

Kotlin 버전: android/plateengine/.../core/ParkingLines.kt (같은 순서·같은 값)
"""
import cv2
import numpy as np

WORK_W = 360           # 이 가로 크기에서 아래 픽셀 값들을 맞췄다
TOPHAT_K = 9
TOPHAT_T = 25
SAT_MAX = 80
HOUGH_T, HOUGH_MIN_LEN, HOUGH_GAP = 20, 15, 6
SIDE_OFF, SIDE_DARK, SIDE_FRAC = 4, 110, 0.6
MERGE_ANG, MERGE_DIST = 7.0, 4.0
MIN_SPAN = 35          # 합친 선의 최소 길이
MIN_FILL = 0.5         # 합친 선 길이 중 실제 선분이 덮는 비율 (멀리 떨어진 조각끼리 우연히 한 줄이 된 것 제외)
VP_ANG = 4.0           # 소실점 맞추기: 선을 연장했을 때 소실점과 이 각도(도) 안으로 어긋나는 선만 쓴다
LINE_ANG = 8.0         # 구역 경계로 인정: 짧고 굵은 선은 방향 오차가 커서 조금 더 넉넉히
SAME_LINE_X = 15.0     # 사진 아래쪽에서 이만큼 가까우면 같은 선
NEAR_LINE = 0.12       # 차량 폭 대비 이 비율보다 선에 가까우면 '라인 근처'

LANE, LEFT_PARK, RIGHT_PARK, OTHER = "차로", "좌측 주차구역", "우측 갓길(주차)", "인도/기타"
PARKING_ZONES = (LEFT_PARK, RIGHT_PARK)


def _white_mask(bgr, boxes):
    hls = cv2.cvtColor(bgr, cv2.COLOR_BGR2HLS)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    th = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, cv2.getStructuringElement(cv2.MORPH_RECT, (TOPHAT_K, TOPHAT_K)))
    m = ((th > TOPHAT_T) & (hls[:, :, 2] < SAT_MAX)).astype(np.uint8) * 255
    for x0, y0, x1, y1 in boxes:
        m[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = 0
    return m


def _dark_sides(gray, seg):
    x1, y1, x2, y2 = seg
    n = int(max(2, np.hypot(x2 - x1, y2 - y1)))
    d = np.array([x2 - x1, y2 - y1], float); d /= np.linalg.norm(d)
    nv = np.array([-d[1], d[0]])
    H, W = gray.shape
    ok = 0
    for i in range(n):
        t = i / (n - 1)
        p = np.array([x1 + (x2 - x1) * t, y1 + (y2 - y1) * t])
        a = np.round(p + nv * SIDE_OFF).astype(int); b = np.round(p - nv * SIDE_OFF).astype(int)
        if 0 <= a[0] < W and 0 <= a[1] < H and 0 <= b[0] < W and 0 <= b[1] < H:
            if max(gray[a[1], a[0]], gray[b[1], b[0]]) < SIDE_DARK:
                ok += 1
    return ok / n >= SIDE_FRAC


def _merge(segs):
    """같은 직선 위의 선분 묶기 -> [{a, b, support, span}] (지지 길이 큰 순)."""
    items = []
    for x1, y1, x2, y2 in segs:
        items.append({"ang": np.degrees(np.arctan2(y2 - y1, x2 - x1)) % 180,
                      "pts": [(x1, y1), (x2, y2)], "len": float(np.hypot(x2 - x1, y2 - y1))})
    items.sort(key=lambda it: -it["len"])
    groups = []
    for it in items:
        for g in groups:
            da = abs((it["ang"] - g["ang"] + 90) % 180 - 90)
            (ax, ay), (bx, by) = g["pts"][0], g["pts"][1]
            nn = np.array([-(by - ay), bx - ax], float); nn /= max(1e-6, np.linalg.norm(nn))
            dist = max(abs((np.array(q, float) - (ax, ay)) @ nn) for q in it["pts"])
            if da < MERGE_ANG and dist < MERGE_DIST:
                g["pts"] += it["pts"]; g["len"] += it["len"]
                break
        else:
            groups.append({"ang": it["ang"], "pts": list(it["pts"]), "len": it["len"]})
    out = []
    for g in groups:
        P = np.array(g["pts"], float); c = P.mean(0)
        cov = (P - c).T @ (P - c)
        # 2x2 공분산의 주축 (Kotlin 과 같은 닫힌 식)
        a, b, d = cov[0, 0], cov[0, 1], cov[1, 1]
        theta = 0.5 * np.arctan2(2 * b, a - d)
        u = np.array([np.cos(theta), np.sin(theta)])
        t = (P - c) @ u
        out.append({"a": c + u * t.min(), "b": c + u * t.max(), "support": g["len"], "span": float(t.max() - t.min())})
    out.sort(key=lambda l: -l["support"])
    return out


def _normal(l):
    d = l["b"] - l["a"]; n = np.array([-d[1], d[0]]); return n / np.linalg.norm(n)


def _vp(lines):
    """가중 최소제곱 교점 (지지 길이로 가중)."""
    A = np.zeros((2, 2)); r = np.zeros(2)
    for l in lines:
        n = _normal(l); w = l["support"]
        A += w * np.outer(n, n); r += w * n * (n @ l["a"])
    if abs(np.linalg.det(A)) < 1e-9:
        return None
    return np.linalg.solve(A, r)


def _off_angle(l, p):
    """선 가운데에서 소실점 쪽을 봤을 때 선 방향과 어긋난 각도(도)."""
    mid = (l["a"] + l["b"]) / 2
    r = np.linalg.norm(p - mid)
    return 90.0 if r < 1e-6 else float(np.degrees(np.arcsin(min(1.0, abs((p - l["a"]) @ _normal(l)) / r))))


def detect(bgr, vehicle_boxes):
    """흰 라인과 구역을 찾는다. 도로 방향 선을 2개 이상 못 찾으면 None.

    vehicle_boxes: 원본 좌표 [(x0,y0,x1,y1)...]
    반환: {"vanishing_point", "lines": [[x0,y0,x1,y1]...] (원본 좌표, 왼쪽부터), "zones": [이름...] (선 사이 칸, 왼쪽부터),
           "bottom_x": [선이 사진 아래와 만나는 x...]}
    """
    H0, W0 = bgr.shape[:2]
    s = WORK_W / W0
    img = cv2.resize(bgr, (WORK_W, max(1, round(H0 * s))), interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_LINEAR)
    H = img.shape[0]
    boxes = [tuple(int(round(v * s)) for v in b) for b in vehicle_boxes]
    gray = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (3, 3), 0)
    m = _white_mask(img, boxes)
    cv2.setRNGSeed(0)  # 확률적 허프 변환을 매번 같은 결과로
    raw = cv2.HoughLinesP(m, 1, np.pi / 180, HOUGH_T, minLineLength=HOUGH_MIN_LEN, maxLineGap=HOUGH_GAP)
    if raw is None:
        return None
    segs = [tuple(int(v) for v in sg) for sg in raw.reshape(-1, 4) if _dark_sides(gray, sg)]
    lines = [l for l in _merge(segs) if l["span"] >= MIN_SPAN and l["support"] >= MIN_FILL * l["span"]]
    if len(lines) < 2:
        return None
    # 소실점: 선 두 개씩 교점을 후보로, 가장 많은(긴) 선이 지나가는 점.
    # 도로 방향 선은 사진 위쪽(또는 위 바깥)에서 모이므로 그런 후보만 본다 (화면 글자의 가로줄 등 제외)
    def inliers(vp, tol=VP_ANG):
        return [l for l in lines if _off_angle(l, vp) < tol and vp[1] < min(l["a"][1], l["b"][1])]

    best = None
    for i in range(len(lines)):
        for j in range(i + 1, len(lines)):
            vp = _vp([lines[i], lines[j]])
            if vp is None or vp[1] > H * 0.4:
                continue
            inl = inliers(vp)
            sc = sum(l["support"] for l in inl)
            if best is None or sc > best[0] + 1e-9:
                best = (sc, vp, inl)
    if best is None or len(best[2]) < 2:
        return None
    vp = _vp(best[2])        # 찾은 선 전체로 소실점을 다시 맞추고, 한 번 더 고른다
    if vp is None or vp[1] > H * 0.4:
        return None
    inl = inliers(vp)
    if len(inl) < 2:
        return None
    vp = _vp(inl)
    if vp is None:
        return None
    best = (0, vp, inliers(vp, LINE_ANG))

    def bottom_x(l):
        p = l["a"] if l["a"][1] > l["b"][1] else l["b"]
        d = p - vp
        return float(vp[0] + d[0] * (H - vp[1]) / d[1]) if abs(d[1]) > 1e-6 else None

    cand = sorted([(bottom_x(l), l) for l in best[2] if bottom_x(l) is not None], key=lambda t: t[0])
    kept = []
    for x, l in cand:  # 같은 선이 두 번 잡히면 긴 쪽만
        if kept and abs(x - kept[-1][0]) < SAME_LINE_X:
            if l["support"] > kept[-1][1]["support"]:
                kept[-1] = (x, l)
        else:
            kept.append((x, l))
    if len(kept) < 2:
        return None
    xs = [x for x, _ in kept]
    widths = [xs[i + 1] - xs[i] for i in range(len(xs) - 1)]
    lane = 1 + int(np.argmax(widths))   # 칸 번호: 0 = 첫 선 왼쪽, len(xs) = 마지막 선 오른쪽
    zones = []
    for i in range(len(xs) + 1):
        zones.append(LANE if i == lane else LEFT_PARK if i == lane - 1 else RIGHT_PARK if i == lane + 1 else OTHER)
    inv = 1 / s
    return {
        "vanishing_point": [round(float(vp[0] * inv), 1), round(float(vp[1] * inv), 1)],
        "lines": [[int(round(v * inv)) for v in (*l["a"], *l["b"])] for _, l in kept],
        "bottom_x": [round(x * inv, 1) for x in xs],
        "zones": zones,
        "image_height": H0,
    }


def zone_of_box(parking, box):
    """차량 박스가 어느 구역인지. -> {"zone", "near_line", "ground_point"}"""
    vp = np.array(parking["vanishing_point"]); H = parking["image_height"]
    xs = parking["bottom_x"]
    x0, y0, x1, y1 = box
    w = x1 - x0
    gx, gy = x0 + 0.25 * w, float(y1)

    def line_x(i, y):
        return vp[0] + (xs[i] - vp[0]) * (y - vp[1]) / (H - vp[1])

    z = next((i for i in range(len(xs)) if gx < line_x(i, gy)), len(xs))
    near = min(abs(gx - line_x(i, gy)) for i in range(len(xs)))
    return {"zone": parking["zones"][z], "near_line": bool(near < NEAR_LINE * w),
            "ground_point": [round(gx, 1), gy]}
