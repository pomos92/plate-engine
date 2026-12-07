"""카메라별 주차칸: 자동 제안 + 칸별 주차/빈칸 확인 (합성 사진).

python tests/stall_test.py
"""
import os
import sys
import tempfile

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from engine import stall_map as S  # noqa: E402


def lot(W=640, H=400):
    rng = np.random.default_rng(1)
    img = rng.integers(30, 55, (H, W, 3), dtype=np.uint8)
    cv2.line(img, (20, 150), (620, 160), (230, 230, 230), 5)                 # 앞선
    for x in (100, 300, 500):                                                  # 나누는 선 3개 -> 칸 2개
        cv2.line(img, (x, 150 + x // 60), (x - 40, 380), (230, 230, 230), 5)
    cv2.rectangle(img, (390, 200), (430, 215), (40, 200, 40), -1)             # 초록 바닥 LED (선이 아님)
    return img


def main():
    img = lot()
    polys = S.suggest(img)
    assert len(polys) == 2, polys
    cfg = S.make_config("테스트", (640, 400), polys)
    path = os.path.join(tempfile.mkdtemp(), "cam.json"); S.save(path, cfg); cfg = S.load(path)
    car_in_1 = (90, 180, 280, 370)
    car_out = (10, 0, 200, 120)
    stalls, per = S.occupancy(cfg, (640, 400), [car_in_1, car_out])
    assert [s["occupied"] for s in stalls] == [True, False], stalls
    assert per == [1, None], per
    # 사진 크기가 달라도 같은 판정
    stalls2, per2 = S.occupancy(cfg, (1280, 800), [tuple(v * 2 for v in car_in_1)])
    assert per2 == [1], per2
    assert S.suggest(np.full((300, 400, 3), 40, np.uint8)) == []
    print("ok", polys)


if __name__ == "__main__":
    main()
