"""카메라별 주차칸: Python 과 Android(Kotlin) 엔진 코어가 같은 칸 제안·같은 판정을 내는지 비교.

준비: (cd android/jvm-check && gradle installDist)
실행: python tests/stall_parity.py [실제 CCTV 사진 ...]
"""
import json
import os
import subprocess
import sys
import tempfile

import cv2
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from engine import stall_map as S  # noqa: E402
from tests.stall_test import lot  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
BIN = os.path.join(ROOT, "android", "jvm-check", "build", "install", "plateengine-jvm-check", "bin", "plateengine-jvm-check")


def compare(name, img, boxes, cars):
    tmp = tempfile.mkdtemp(); path = os.path.join(tmp, "img.png"); cv2.imwrite(path, img)
    def det(name, bxs):
        f = os.path.join(tmp, name)
        with open(f, "w") as fh:
            fh.writelines(f"car 0.9 {x0} {y0} {x1} {y1}\n" for x0, y0, x1, y1 in bxs)
        return f
    # 1) 칸 제안 (차가 없는 사진에서 하는 것이 원칙)
    out_cfg = os.path.join(tmp, "kt.json")
    subprocess.run([BIN, os.path.join(ROOT, "models"), path, det("d1.txt", boxes), "--suggest-stalls", out_cfg],
                   capture_output=True, check=True)
    kt_polys = [sum(st["polygon"], []) for st in S.load(out_cfg)["stalls"]]
    py_polys = [sum(p, []) for p in S.suggest(img, list(boxes))]
    same_polys = len(kt_polys) == len(py_polys) and all(
        np.max(np.abs(np.array(a) - np.array(b))) <= 2.0 for a, b in zip(kt_polys, py_polys))
    # 2) 같은 설정으로 차가 있는 사진 판정
    cfg = S.make_config("x", (img.shape[1], img.shape[0]), [np.array(p).reshape(-1, 2).tolist() for p in py_polys])
    S.save(os.path.join(tmp, "py.json"), cfg)
    kt = json.loads(subprocess.run([BIN, os.path.join(ROOT, "models"), path, det("d2.txt", list(boxes) + list(cars)),
                                    "--stalls", os.path.join(tmp, "py.json")], capture_output=True, check=True).stdout.decode("utf-8"))
    py_st, _ = S.occupancy(cfg, (img.shape[1], img.shape[0]), list(boxes) + list(cars))
    kt_occ = [st["occupied"] for st in kt["stalls"]["stalls"]]
    same_occ = kt_occ == [st["occupied"] for st in py_st] if same_polys else False
    ok = same_polys and same_occ
    print(("같음 " if ok else "다름 ") + name, f"칸 {len(py_polys)} / kotlin {len(kt_polys)}",
          "주차:", [st["occupied"] for st in py_st], "/", kt_occ)
    return ok


def main():
    ok = n = 0
    for W in (480, 640, 1280, 1920):
        s = W / 640
        img = cv2.resize(lot(), (W, round(400 * s)))   # 제안은 빈 사진, 판정은 1번 칸에 차가 있다고 보고
        car = tuple(int(v * s) for v in (90, 180, 280, 370))
        n += 1; ok += compare(f"합성 {W}px", img, [], [car])
    for p in sys.argv[1:]:
        from engine.engine import VehicleEngine
        img = cv2.imread(p)
        boxes = [tuple(v["box"]) for v in VehicleEngine().analyze(img)["vehicles"] if v["detector"]["label"]]
        n += 1; ok += compare(os.path.basename(p), img, boxes, [])
    print(f"{ok}/{n} 같음")


if __name__ == "__main__":
    main()
