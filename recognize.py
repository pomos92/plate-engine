"""PC용 명령줄 실행기.

사용법:
  python recognize.py 사진.jpg                 # 결과 JSON 출력
  python recognize.py 사진.jpg --draw out.jpg  # 결과를 그린 이미지 저장
  python recognize.py cctv.jpg --parking       # CCTV: 흰 주차라인으로 구역(주차구역/차로/갓길) 판정 추가
  python recognize.py cctv.jpg --suggest-stalls 정문.json --camera 정문   # 카메라별 주차칸 자동 제안 -> 설정 파일
  python recognize.py cctv.jpg --stalls 정문.json --draw out.jpg          # 저장한 칸으로 칸별 주차/빈칸
  python recognize.py --serve --port 8765      # 로컬 HTTP 서버 (같은 PC/사내망 앱 연동용, 인터넷 불필요)
"""
import argparse
import json
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from engine.engine import VehicleEngine


def draw(bgr, result, path):
    img = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(img)
    try:
        import glob, os
        f = glob.glob(os.path.join(os.path.dirname(__file__), "train", "fonts", "*Bold.ttf"))[0]
        import io
        with open(f, "rb") as fh:   # 경로 대신 내용으로 (한글 경로 안전)
            font = ImageFont.truetype(io.BytesIO(fh.read()), max(16, img.width // 50))
    except Exception:
        font = ImageFont.load_default()
    for st in (result.get("stalls") or {}).get("stalls", []):   # 카메라별 주차칸: 빈칸 초록, 주차 빨강
        col = (255, 70, 70) if st["occupied"] else (60, 220, 120)
        d.polygon([tuple(p) for p in st["polygon"]], outline=col, width=max(3, img.width // 300))
        cx = sum(p[0] for p in st["polygon"]) / len(st["polygon"]); cy = sum(p[1] for p in st["polygon"]) / len(st["polygon"])
        t = f'{st["stall"]}번 칸 · {"주차" if st["occupied"] else "빈칸"}'
        bb = d.textbbox((cx, cy), t, font=font, anchor="mm")
        cx += max(0, -bb[0] + 2) - max(0, bb[2] - img.width + 2)   # 사진 밖으로 잘리지 않게 안쪽으로
        bb = d.textbbox((cx, cy), t, font=font, anchor="mm"); d.rectangle(bb, fill=(0, 0, 0))
        d.text((cx, cy), t, font=font, fill=col, anchor="mm")
    pk = result.get("parking")
    if pk:
        vx, vy = pk["vanishing_point"]
        for x0, y0, x1, y1 in pk["lines"]:
            bx, by = (x0, y0) if y0 > y1 else (x1, y1)
            k = (img.height - vy) / max(1e-6, by - vy)   # 선을 사진 아래 끝까지 연장
            d.line([(vx, vy), (vx + (bx - vx) * k, img.height)], fill=(255, 255, 255), width=1)
            d.line([(x0, y0), (x1, y1)], fill=(255, 40, 200), width=max(3, img.width // 200))
    for v in result["vehicles"]:
        d.rectangle(v["box"], outline=(0, 200, 255), width=3)
        if v["plate"]:
            d.rectangle(v["plate"]["box"], outline=(255, 40, 40), width=3)
    # 글씨: 큰(가까운) 차부터 자리를 잡고, 이미 쓴 글씨와 겹치면 아래로 비켜 쓴다 (멀리 붙어 있는 차들 글씨가 서로 덮지 않게)
    placed = []
    def hits(r):
        return any(r[0] < q[2] and q[0] < r[2] and r[1] < q[3] and q[1] < r[3] for q in placed)
    lh = font.size + 4
    for v in sorted(result["vehicles"], key=lambda v: -(v["box"][2] - v["box"][0]) * (v["box"][3] - v["box"][1])):
        lines = []
        if v["plate"]:
            lines.append(f'{v["plate"]["number"]} ({v["plate"]["confidence"]:.2f})')
        vt = v["vehicle_type"]
        lines.append(f'{vt["category"] or "?"}{" · 전기차" if vt["electric"] else ""} · {v["color"]["name"] or "?"}')
        if v.get("stall"):
            lines.append(f'{v["stall"]}번 칸')
        pz = v.get("parking_zone")
        if pz:
            lines.append(pz["zone"] + (" (라인 근처)" if pz["near_line"] else ""))
        tw = max(d.textbbox((0, 0), t, font=font)[2] for t in lines) + 2
        th = len(lines) * lh
        x = min(max(0, v["box"][0]), max(0, img.width - tw))
        y = max(0, v["box"][1] - th - 4)
        for _ in range(40):
            if not hits((x, y, x + tw, y + th)):
                break
            y += lh // 2
        if y + th > img.height:
            y = max(0, img.height - th)
        placed.append((x, y, x + tw, y + th))
        for i, t in enumerate(lines):
            bb = d.textbbox((x, y + i * lh), t, font=font)
            d.rectangle(bb, fill=(0, 0, 0))
            d.text((x, y + i * lh), t, font=font, fill=(255, 255, 0))
    img.save(path)


def serve(port, stalls=None):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    eng = VehicleEngine()

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            path, _, query = self.path.partition("?")
            if path != "/analyze":
                self.send_error(404); return
            data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            bgr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
            if bgr is None:
                self.send_error(400, "image decode failed"); return
            body = json.dumps(eng.analyze(bgr, parking="parking=1" in query, stalls=stalls), ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)

    print(f"POST 이미지 바이트 -> http://127.0.0.1:{port}/analyze  (CCTV 주차라인: /analyze?parking=1)")
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image", nargs="?")
    ap.add_argument("--draw")
    ap.add_argument("--parking", action="store_true", help="CCTV 사진: 흰 주차라인으로 구역 판정")
    ap.add_argument("--stalls", help="카메라별 주차칸 설정 파일(JSON)로 칸별 주차/빈칸 판정")
    ap.add_argument("--suggest-stalls", help="이 사진에서 주차칸을 자동 제안해 설정 파일로 저장")
    ap.add_argument("--camera", default="카메라 1", help="--suggest-stalls 때 카메라 이름")
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    if a.serve:
        from engine import stall_map
        serve(a.port, stall_map.load(a.stalls) if a.stalls else None); return
    if not a.image:
        ap.print_help(); sys.exit(1)
    bgr = cv2.imdecode(np.fromfile(a.image, np.uint8), cv2.IMREAD_COLOR)  # 한글 경로 지원
    from engine import stall_map
    eng = VehicleEngine()
    if a.suggest_stalls:
        boxes = [v["box"] for v in eng.analyze(bgr)["vehicles"] if v["detector"]["label"]]
        polys = stall_map.suggest(bgr, boxes)
        stall_map.save(a.suggest_stalls, stall_map.make_config(a.camera, (bgr.shape[1], bgr.shape[0]), polys))
        print(f"주차칸 {len(polys)}개 제안 -> {a.suggest_stalls} (꼭짓점을 확인·수정한 뒤 --stalls 로 쓰세요)", file=sys.stderr)
    stalls = stall_map.load(a.stalls or a.suggest_stalls) if (a.stalls or a.suggest_stalls) else None
    res = eng.analyze(bgr, parking=a.parking, stalls=stalls)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if a.draw:
        draw(bgr, res, a.draw)


if __name__ == "__main__":
    main()
