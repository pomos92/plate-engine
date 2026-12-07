"""차량 정보 인식 엔진: 사진 -> 차량별 (번호판, 차종, 색상, 전기차 여부)."""
import os

import cv2

from . import plate_rules
import numpy as np

from .plate_locator import char_group_candidates, deskew, find_plate_candidates
from . import parking_lines, stall_map
from .plate_ocr import PlateOCR
from .vehicle_color import classify_color, classify_plate_color
from .vehicle_detector import VehicleDetector, VEHICLE_LABELS

MODELS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "models"))

PLATE_COLOR_KO = {"white": "흰색", "ev": "파란색(전기차)", "yellow": "노란색(영업용)",
                  "green": "녹색(구형)", "unknown": "알 수 없음"}


class VehicleEngine:
    # (가로 확장 비율, 세로 확장 비율, 가로 이동 비율)
    VARIANTS = [(0, 0, 0), (0.12, 0.15, 0), (-0.06, -0.08, 0), (0.25, 0.3, 0), (0.05, 0.05, -0.08), (0.05, 0.05, 0.08)]

    def __init__(self, models_dir=MODELS):
        self.detector = VehicleDetector(os.path.join(models_dir, "efficientdet_lite2_int8.tflite"))
        self.ocr = PlateOCR(os.path.join(models_dir, "plate_ocr.onnx"))

    # ---- 번호판 ----
    def _try(self, crop, box, best, modes=None, partials=None):
        """조각 하나를 읽어 지금까지 최고 결과와 비교. partials 에는 뒷자리 4자리 후보를 모은다."""
        h, w = crop.shape[:2]
        if crop.size == 0 or w < 10 or h < 5:
            return best
        ar = w / max(h, 1)
        if modes is None:
            modes = [None] if not (2.0 <= ar <= 3.6) else [False, True]  # 애매한 비율은 1줄/2줄 둘 다
        for two in modes:
            text, conf = self.ocr.read(crop, two)
            parsed = plate_rules.parse(text)
            # 형식이 맞으면 가산점, 글자가 잘려 짧아진 결과보다 온전한 결과를 우선
            score = conf + (1.0 + 0.03 * len(text) if parsed else 0.0)
            if partials is not None and not parsed:
                tail = plate_rules.tail4(text)
                if tail:
                    partials.append((tail, conf, box, crop, two))
            if best is None or score > best["score"]:
                best = {"text": text, "confidence": round(conf, 3), "valid_format": parsed is not None,
                        "parsed": parsed, "box": box, "score": score, "crop": crop, "two": two}
        return best

    @staticmethod
    def _rect_crop(img, cx, cy, w, h, angle):
        """(cx,cy) 중심, angle(도)만큼 기운 w×h 영역을 똑바로 펴서 잘라낸다."""
        M = cv2.getRotationMatrix2D((cx, cy), angle, 1.0)
        M[0, 2] += w / 2 - cx; M[1, 2] += h / 2 - cy
        return cv2.warpAffine(img, M, (int(w), int(h)), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    def read_plate(self, bgr, region_box=None):
        """이미지(또는 차량 영역)에서 번호판을 찾아 읽는다. 좌표는 원본 기준."""
        ox, oy = 0, 0
        img = bgr
        if region_box is not None:
            x0, y0, x1, y1 = [int(v) for v in region_box]
            img = bgr[max(0, y0):y1, max(0, x0):x1]
            ox, oy = max(0, x0), max(0, y0)
        best = None
        partials = []
        ih, iw = img.shape[:2]
        # (1) 글자 모양으로 찾은 후보: 기울기를 바로잡아 똑바로 편 조각을 읽는다
        for (gx0, gy0, gx1, gy1, ang, hm) in char_group_candidates(img):
            cx, cy = (gx0 + gx1) / 2, (gy0 + gy1) / 2
            span = (gx1 - gx0) / max(np.cos(np.radians(ang)), 0.5)
            box = (gx0 + ox, gy0 + oy, gx1 + ox, gy1 + oy)
            # 1줄, 여유, 위로 넉넉히(2줄 번호판의 윗줄 포함). 글자 줄을 기준으로 잘랐으니 1줄로 읽고, 마지막만 2줄로도 읽는다
            for wmul, hmul, up, modes in ((1.0, 1.9, 0.0, [False]), (1.12, 2.4, 0.0, [False]), (1.05, 3.3, 0.55, [False, True])):
                w = span * wmul; h = hm * hmul
                ccx = cx - up * hm * np.sin(np.radians(ang)); ccy = cy - up * hm * np.cos(np.radians(ang))
                crop = self._rect_crop(img, ccx, ccy, w, h, ang)
                best = self._try(crop, box, best, modes, partials)
        # (2) 경계·색으로 찾은 후보: 상자 오차를 감안해 크기/위치를 조금씩 바꿔 읽고, 기울어져 있으면 바로잡아서도 읽는다
        for (cx0, cy0, cx1, cy1) in find_plate_candidates(img):
            bw, bh = cx1 - cx0, cy1 - cy0
            for k, (ex, ey, dx) in enumerate(self.VARIANTS):
                x0 = int(max(0, cx0 - ex * bw + dx * bw)); x1 = int(min(iw, cx1 + ex * bw + dx * bw))
                y0 = int(max(0, cy0 - ey * bh)); y1 = int(min(ih, cy1 + ey * bh))
                crop = img[y0:y1, x0:x1]
                if crop.size == 0:
                    continue
                box = (x0 + ox, y0 + oy, x1 + ox, y1 + oy)
                best = self._try(crop, box, best, partials=partials)
                if k < 2:
                    d = deskew(crop)
                    if d is not crop:
                        best = self._try(d, box, best, partials=partials)
        # 번호판 규칙(앞 숫자 2~3자리 + 정해진 한글 40자 중 1자 + 숫자 4자리)에 맞지 않으면 번호를 내지 않는다
        # (Dustin 2026-12-07: 규칙에 안 맞는 번호는 '못 읽음'으로)
        if best and not best["valid_format"]:
            return self._partial(partials, ox, oy)
        return best

    PARTIAL_MIN_CONF = 0.7   # 뒷자리 4자리만 낼 때 필요한 신뢰도 (그 후보들의 평균)

    def _partial(self, partials, ox, oy):
        """전체 번호가 규칙에 안 맞을 때: 여러 조각에서 같은 뒷자리 4자리가 확실하게 읽혔으면
        'XXO1234' (앞 숫자·한글 모름) 로 낸다. 뒷자리 4자리만 알아도 차를 가려낼 수 있어서 (Dustin 2026-12-07).
        뒷자리별로 신뢰도를 더해 가장 많이 지지받은 것을 고른다."""
        if not partials:
            return None
        votes = {}
        for tail, conf, *_ in partials:
            votes[tail] = votes.get(tail, 0.0) + conf
        tail = max(votes, key=votes.get)
        mine = [p for p in partials if p[0] == tail]
        conf = sum(p[1] for p in mine) / len(mine)
        if conf < self.PARTIAL_MIN_CONF:
            return None
        _, c, box, crop, two = max(mine, key=lambda p: p[1])
        return {"text": plate_rules.PARTIAL_PREFIX + tail, "confidence": round(conf, 3), "valid_format": False,
                "partial": True, "parsed": None, "box": box, "score": conf, "crop": crop, "two": two}

    SMALL_CAR_W = 420   # 차 상자가 이보다 좁으면 번호판 글자가 10px 안팎이라 확대해서도 읽어 본다
    SMALL_PLATE_W = 110  # 찾은 번호판이 이보다 좁아도 확대해서 다시 읽어 본다 (차는 크게 잡혔지만 번호판이 작은 CCTV)

    def read_plate_any_size(self, bgr, box):
        """작게 찍힌 차(CCTV·블랙박스 저해상도)는 차 영역을 2배로 키워서도 읽고, 더 그럴듯한 쪽을 쓴다."""
        plate = self.read_plate(bgr, box)
        x0, y0, x1, y1 = box
        small_plate = plate is not None and plate["box"][2] - plate["box"][0] < self.SMALL_PLATE_W
        if (x1 - x0 >= self.SMALL_CAR_W and not small_plate) or x1 <= x0 or y1 <= y0:
            return plate
        k = 2.0
        big = cv2.resize(bgr[y0:y1, x0:x1], None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC)
        p2 = self.read_plate(big)
        if p2 is None or (plate is not None and plate["score"] >= p2["score"]):
            return plate
        bx0, by0, bx1, by1 = p2["box"]
        p2["box"] = (int(x0 + bx0 / k), int(y0 + by0 / k), int(x0 + bx1 / k), int(y0 + by1 / k))
        return p2

    def _reread_commercial(self, plate):
        """노란 번호판은 영업용(택시·버스·화물)이라 가운데 한글이 바·사·아·자·배 중 하나다.
        그 글자들 안에서 다시 골라 읽는다 (예: '아'를 '0'으로 잘못 읽은 경우)."""
        text, conf = self.ocr.read(plate["crop"], plate.get("two"), hangul=plate_rules.COMMERCIAL_HANGUL)
        parsed = plate_rules.parse(text)
        if parsed is None or text == plate["text"]:
            return plate
        return {**plate, "text": text, "confidence": round(conf, 3), "valid_format": True, "partial": False, "parsed": parsed}

    # ---- 전체 ----
    def analyze(self, bgr, parking=False, stalls=None):
        """parking=True: CCTV 사진용. 바닥의 흰 주차라인으로 구역을 나누고 차량마다 구역을 붙인다.
        stalls: 카메라별 주차칸 설정(stall_map 설정 dict). 주면 칸마다 주차/빈칸, 차마다 칸 번호를 붙인다."""
        H, W = bgr.shape[:2]
        # CCTV 화면(넓은 사진)은 조각으로 나눠서도 찾는다 (가장자리·멀리 있는 차)
        vehicles = self.detector.detect_tiled(bgr) if parking or stalls is not None else self.detector.detect(bgr)
        if not vehicles:  # 번호판만 크게 찍은 사진 등: 전체를 하나의 차량 영역으로
            vehicles = [{"label": None, "score": 0.0, "box": (0, 0, W, H)}]
        items = []
        for v in vehicles:
            x0, y0, x1, y1 = [int(c) for c in v["box"]]
            x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
            items.append({"v": v, "box": (x0, y0, x1, y1), "plate": self.read_plate_any_size(bgr, (x0, y0, x1, y1))})
        self._dedupe_plates(items)
        results = []
        for it in items:
            v, plate = it["v"], it["plate"]
            x0, y0, x1, y1 = it["box"]
            crop = bgr[y0:y1, x0:x1]
            plate_box_local = None
            if plate:
                px0, py0, px1, py1 = plate["box"]
                plate_box_local = (px0 - x0, py0 - y0, px1 - x0, py1 - y0)
            color, color_conf, color_top = classify_color(crop, plate_box_local, bgr)
            plate_color = classify_plate_color(plate["crop"], bgr) if plate else "unknown"
            if plate and plate_color == "yellow":
                plate = self._reread_commercial(plate)
            results.append(self._compose(v, (x0, y0, x1, y1), plate, plate_color, color, color_conf, color_top))
        out = {"image_size": [W, H], "vehicles": results}
        if parking:
            pk = parking_lines.detect(bgr, [r["box"] for r in results if r["detector"]["label"]])
            out["parking"] = None if pk is None else {k: pk[k] for k in ("vanishing_point", "lines", "zones")}
            for r in results:
                r["parking_zone"] = parking_lines.zone_of_box(pk, r["box"]) if pk else None
        if stalls is not None:
            boxes = [r["box"] if r["detector"]["label"] else (0, 0, 0, 0) for r in results]
            st, per_vehicle = stall_map.occupancy(stalls, (W, H), boxes)
            out["stalls"] = {"camera": stalls.get("camera"), "stalls": st}
            for r, sid in zip(results, per_vehicle):
                r["stall"] = sid
        return out

    @staticmethod
    def _dedupe_plates(items):
        """겹친 차 상자 두 곳에서 같은 번호판을 읽은 경우, 앞에 있는 차(상자 아래 끝이 더 아래 = 카메라에 더 가까움)에만
        남긴다. 겹친 부분에서는 앞차가 뒤차를 가리므로 거기 보이는 번호판은 앞차 것이다."""
        def iou(a, b):
            ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
            inter = ix * iy
            return inter / max(1e-6, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)

        # 1) 번호판을 그 번호판을 품은 차들 중 맨 앞 차(상자 아래 끝이 가장 아래)로 옮긴다.
        #    예: 뒤차 상자 안에서 앞차 번호판을 읽었는데, 앞차 자신은 못 읽은 경우
        for a in items:
            p = a["plate"]
            if not p:
                continue
            pcx = (p["box"][0] + p["box"][2]) / 2; pcy = (p["box"][1] + p["box"][3]) / 2
            owners = [b for b in items if b["box"][0] <= pcx <= b["box"][2] and b["box"][1] <= pcy <= b["box"][3]]
            front = max(owners, key=lambda b: b["box"][3]) if owners else a
            if front is not a and not front["plate"]:
                front["plate"], a["plate"] = p, None
        # 2) 같은 번호판을 두 차가 모두 읽었으면 앞차에만 남긴다
        for i, a in enumerate(items):
            for b in items[i + 1:]:
                if a["plate"] and b["plate"] and iou(a["plate"]["box"], b["plate"]["box"]) > 0.4:
                    loser = b if a["box"][3] >= b["box"][3] else a
                    loser["plate"] = None

    @staticmethod
    def _compose(v, box, plate, plate_color, color, color_conf, color_top):
        parsed = plate["parsed"] if plate and plate["valid_format"] else None
        # 차종: 번호판 규칙(가장 확실) > 검출 모델 라벨
        category = None; source = None
        if parsed:
            category = {"승용": "승용", "승합": "승합", "화물": "트럭", "특수": "특수", "긴급": "긴급"}[
                parsed["category_by_number"]]
            source = "번호판"
        elif v["label"] and v["score"] >= 0.5:  # 검출 점수가 낮으면 car/truck 구분을 믿기 어렵다
            category = VEHICLE_LABELS.get(v["label"], v["label"]); source = "차량 모양"
        is_ev = plate_color == "ev"
        # 경차: 번호판에 표시가 없다. 현재는 차량 박스 비율로 '추정'만 하고, 전용 모델 학습 전까지 낮은 신뢰도로 표시
        w, h = box[2] - box[0], box[3] - box[1]
        compact_guess = bool(category == "승용" and h > 0 and w / h < 1.25)
        return {
            "box": list(box),
            "detector": {"label": v["label"], "score": round(v["score"], 3)},
            "plate": None if not plate else {
                "number": plate["text"], "valid_format": plate["valid_format"],
                "partial": bool(plate.get("partial")),   # True: 뒷자리 4자리만 확실 (XXO1234)
                "confidence": plate["confidence"], "box": list(plate["box"]),
                "plate_color": PLATE_COLOR_KO[plate_color],
                "region": parsed["region"] if parsed else None,
                "usage": parsed["usage"] if parsed else None,
            },
            "vehicle_type": {"category": category, "source": source,
                             "electric": is_ev, "compact_guess": compact_guess},
            "color": {"name": color, "confidence": color_conf, "top3": color_top},
        }
