"""주차라인: Python 과 Android(Kotlin) 엔진 코어가 같은 구역을 내는지 비교 (합성 도로 사진, 여러 크기).

준비: (cd android/jvm-check && gradle installDist)
실행: python tests/parking_parity.py [실제 CCTV 사진 ...]   # 사진을 주면 그것도 비교 (차량 검출은 Python 결과를 양쪽에 넣음)
"""
import json
import os
import subprocess
import sys
import tempfile

import cv2

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from engine import parking_lines as P  # noqa: E402
from tests.parking_test import road  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
BIN = os.path.join(ROOT, "android", "jvm-check", "build", "install", "plateengine-jvm-check", "bin", "plateengine-jvm-check")


def kotlin(img_path, boxes):
    det = img_path + ".det.txt"
    with open(det, "w") as f:
        f.writelines(f"car 0.9 {x0} {y0} {x1} {y1}\n" for x0, y0, x1, y1 in boxes)
    out = subprocess.run([BIN, os.path.join(ROOT, "models"), img_path, det, "--parking"],
                         capture_output=True, check=True).stdout.decode("utf-8")
    return json.loads(out)


def compare(name, img, boxes):
    tmp = tempfile.mkdtemp(); path = os.path.join(tmp, "img.png"); cv2.imwrite(path, img)
    py = P.detect(img, boxes)
    kt = kotlin(path, boxes)
    py_z = [P.zone_of_box(py, b)["zone"] for b in boxes] if py else None
    kt_by_box = {tuple(v["box"]): (v.get("parking_zone") or {}).get("zone") for v in kt["vehicles"]}
    kt_z = [kt_by_box.get(tuple(b)) for b in boxes] if kt.get("parking") else None
    same = (py and py["zones"]) == (kt.get("parking") or {}).get("zones") and py_z == kt_z
    print(("같음 " if same else "다름 ") + name, py and py["zones"], py_z, "| kotlin", (kt.get("parking") or {}).get("zones"), kt_z)
    return same


def main():
    ok = 0; n = 0
    base_boxes = [(20, 300, 160, 390), (300, 300, 460, 395), (470, 250, 520, 290)]
    for W in (480, 640, 1280, 1920):
        s = W / 640
        img = cv2.resize(road(), (W, round(400 * s)))
        boxes = [tuple(int(v * s) for v in b) for b in base_boxes]
        n += 1; ok += compare(f"합성 {W}px", img, boxes)
    if len(sys.argv) > 1:
        from engine.engine import VehicleEngine
        eng = VehicleEngine()
        for p in sys.argv[1:]:
            img = cv2.imread(p)
            boxes = [tuple(v["box"]) for v in eng.analyze(img)["vehicles"] if v["detector"]["label"]]
            n += 1; ok += compare(os.path.basename(p), img, boxes)
    print(f"{ok}/{n} 같음")


if __name__ == "__main__":
    main()
