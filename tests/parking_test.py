"""주차라인 구역 판정 확인: 합성 도로 사진 (어두운 노면 + 소실점으로 모이는 흰 선 3개).

python tests/parking_test.py
"""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from engine import parking_lines as P  # noqa: E402


def road(W=640, H=400, vp=(420, -60)):
    rng = np.random.default_rng(0)
    img = rng.integers(30, 55, (H, W, 3), dtype=np.uint8)            # 젖은 아스팔트
    for bx in (150, 420, 620):                                          # 사진 아래에서 선이 닿는 x
        k = 0.45                                                        # 위쪽 45% 높이부터 그린다
        top = (int(vp[0] + (bx - vp[0]) * k), int(vp[1] + (H - vp[1]) * k))
        cv2.line(img, top, (bx, H), (225, 225, 225), 4)
    # 화면 글자(OSD) 흉내: 아래쪽 가로줄은 도로 선이 아니다
    cv2.putText(img, "2026-12-05 21:13:17", (5, H - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (240, 240, 240), 2)
    return img


def main():
    img = road()
    pk = P.detect(img, [])
    assert pk is not None, "라인을 못 찾음"
    assert pk["zones"] == [P.LEFT_PARK, P.LANE, P.RIGHT_PARK, P.OTHER], pk["zones"]
    # 첫 선 왼쪽 = 주차구역, 가운데 = 차로, 둘째·셋째 선 사이 = 갓길
    cases = [((20, 300, 160, 390), P.LEFT_PARK), ((300, 300, 460, 395), P.LANE), ((470, 250, 520, 290), P.RIGHT_PARK)]
    for box, want in cases:
        got = P.zone_of_box(pk, box)["zone"]
        assert got == want, (box, got, want)
    assert P.detect(np.full((300, 400, 3), 40, np.uint8), []) is None   # 선이 없으면 None
    print("ok", pk["lines"])


if __name__ == "__main__":
    main()
