"""차량 검출: MediaPipe EfficientDet-Lite0 (COCO, Apache-2.0).

같은 .tflite 파일을 Android / iOS / PC 에서 그대로 쓸 수 있다.
"""
import cv2
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

TILE_MIN_SCORE = 0.4
VEHICLE_LABELS = {"car": "승용", "truck": "트럭", "bus": "버스", "motorcycle": "이륜차"}


class VehicleDetector:
    def __init__(self, model_path, score_threshold=0.3):
        # 파일을 직접 읽어 넘긴다: Windows 에서 MediaPipe 는 한글 등 ASCII 아닌 경로의 모델 파일을 열지 못한다
        with open(model_path, "rb") as f:
            model = f.read()
        opts = vision.ObjectDetectorOptions(
            base_options=mp_python.BaseOptions(model_asset_buffer=model),
            score_threshold=score_threshold, max_results=20,
            category_allowlist=list(VEHICLE_LABELS))
        self.det = vision.ObjectDetector.create_from_options(opts)

    def detect(self, bgr):
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        res = self.det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        out = []
        for d in res.detections:
            b = d.bounding_box
            c = d.categories[0]
            out.append({"label": c.category_name, "score": float(c.score),
                        "box": (b.origin_x, b.origin_y, b.origin_x + b.width, b.origin_y + b.height)})
        return sorted(out, key=lambda d: -(d["box"][2] - d["box"][0]) * (d["box"][3] - d["box"][1]))

    def detect_tiled(self, bgr):
        """넓은 CCTV 화면용: 전체 + 왼쪽/가운데/오른쪽 절반 조각에서도 찾아 합친다.
        전체를 한 번에 줄여 넣으면 가장자리에 잘린 차·멀리 있는 차를 놓치기 쉬워서.
        조각의 잘린 안쪽 경계에 닿은 상자는 버린다 (그 차는 다른 조각/전체에서 온전히 잡힌다)."""
        H, W = bgr.shape[:2]
        dets = self.detect(bgr)
        if W < 800 or W < 1.4 * H:
            return dets
        half = W // 2
        for x0 in (0, W // 4, W - half):   # 왼쪽 절반, 가운데 절반, 오른쪽 절반
            x1 = x0 + half
            for d in self.detect(bgr[:, x0:x1]):
                bx0, by0, bx1, by1 = d["box"]
                if (x0 > 0 and bx0 <= 4) or (x1 < W and bx1 >= half - 4):
                    continue
                if d["score"] < TILE_MIN_SCORE:   # 조각에서만 잡힌 약한 상자는 헛것이 많다
                    continue
                dets.append({**d, "box": (bx0 + x0, by0, bx1 + x0, by1)})
        # 화면 거의 전체를 덮는 상자(건물·벽을 버스로 보는 경우 등)는 CCTV 화면에서 차가 아니다
        dets = [d for d in dets if d["box"][2] - d["box"][0] < 0.85 * W]
        return _merge(dets)


def _merge(dets):
    """점수 높은 순으로, 이미 고른 상자와 많이 겹치는(IoU>0.5 또는 작은 쪽의 85% 이상이 들어간) 상자는 버린다.
    단 큰 상자 안의 훨씬 작은 상자(뒤에 가려진 차)는 남긴다."""
    def area(b):
        return max(0, b[2] - b[0]) * max(0, b[3] - b[1])
    keep = []
    for d in sorted(dets, key=lambda d: -d["score"]):
        b = d["box"]
        dup = False
        for k in keep:
            c = k["box"]
            ix = max(0, min(b[2], c[2]) - max(b[0], c[0])); iy = max(0, min(b[3], c[3]) - max(b[1], c[1]))
            inter = ix * iy
            if inter / max(1, area(b) + area(c) - inter) > 0.5:
                dup = True; break
            if inter / max(1, min(area(b), area(c))) > 0.85:
                # 이미 고른 큰 상자 안에 든 작은 상자: 크기가 절반도 안 되고 점수가 괜찮으면 뒤에 가려진 다른 차다
                # (예: 밤에 나란히 선 SUV 가 옆 세단 상자 안에 들어가 보이는 경우). 아니면 같은 차의 중복.
                if not (area(b) < 0.5 * area(c) and d["score"] >= TILE_MIN_SCORE):
                    dup = True; break
        if not dup:
            keep.append(d)
    return sorted(keep, key=lambda d: -(d["box"][2] - d["box"][0]) * (d["box"][3] - d["box"][1]))
