"""CCTV 주차 분석 (PC용).

사진을 열면 차량·번호판·색상과 함께
  - 바닥의 흰 주차라인으로 나눈 구역 (좌측 주차구역 / 차로 / 우측 갓길)
  - 카메라별로 정해 둔 주차칸의 칸별 주차/빈칸
을 보여 줍니다. 칸은 카메라마다 한 번만 정합니다: [새 카메라 등록]에서 사진을 고르면 엔진이 칸을 제안하고,
점을 끌어 맞춘 뒤 저장합니다. 인터넷 없이 이 PC 안에서만 동작합니다.

실행:
  python pc/cctv_parking.py                    # 창(GUI)
  python pc/cctv_parking.py --open 사진.jpg     # 사진을 연 채로 시작
  python pc/cctv_parking.py --selftest 사진.jpg 결과.json   # 설치 확인: 칸 제안 + 분석 결과를 파일로
  python pc/cctv_parking.py --watchtest 폴더 사진.jpg 결과.json   # 설치 확인: 폴더 감시

[화면 캡처]: 모니터에서 CCTV 화면이 보이는 영역을 한 번 정해 두면 1분(설정 가능)마다 그 영역을 캡처해
감시 폴더 안 화면캡처 폴더에 넣고, 폴더 감시가 그 사진을 분석합니다.
  python pc/cctv_parking.py --capturetest 폴더 결과.json   # 설치 확인: 화면 캡처 저장

[폴더 감시]: 폴더를 정해 두면 그 폴더(하위 폴더 포함)에 새로 들어오는 사진을 바로 분석해서
화면에 띄우고, 결과 그림과 분석기록.csv 를 그 폴더 안 _분석결과 에 남깁니다.
"""
import argparse
import json
import os
import re
import sys
import threading

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if getattr(sys, "frozen", False):
    ROOT = getattr(sys, "_MEIPASS", ROOT)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

APP_NAME = "CCTV 주차 분석"
IMAGE_TYPES = [("사진", "*.jpg *.jpeg *.png *.bmp *.webp *.tif *.tiff"), ("모든 파일", "*.*")]


# ---------------------------------------------------------------- 저장 위치
def data_dir(*sub):
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    d = os.path.join(base, "PlateWatcher", *sub)
    os.makedirs(d, exist_ok=True)
    return d


def settings_path():
    return os.path.join(data_dir(), "cctv.json")


def load_settings():
    s = {"camera": None, "road_lines": False, "last_dir": "", "watch_dir": "", "watch_on": False, "watch_existing": False,
         "watch_move": True, "cap_region": None, "cap_screen": None, "cap_minutes": 1, "cap_on": False}
    try:
        with open(settings_path(), encoding="utf-8") as f:
            s.update(json.load(f))
    except Exception:
        pass
    return s


def save_settings(s):
    with open(settings_path(), "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=2)


def safe_name(name):
    return re.sub(r'[\\/:*?"<>|]+', "_", name).strip() or "카메라"


# 예전에 같이 넣었던 칸 파일 (사용자가 고치지 않았으면 새 칸으로 바꿔 준다)
OLD_PRESETS = {"공영주차장.json": {"f5a0f21325c4b25ebfda62e5c43d8a301d2b05f8"}}


def _sha1(path):
    import hashlib
    with open(path, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


def install_preset_cameras():
    """프로그램에 같이 넣은 카메라 칸(pc/cameras)을 칸 폴더에 복사한다.
    - 처음이면 넣는다. 지운 카메라는 다시 넣지 않는다.
    - 새 버전에서 칸을 고쳤고, 사용자가 그 카메라를 직접 고치지 않았으면 새 칸으로 바꾼다."""
    import shutil
    src = os.path.join(ROOT, "pc", "cameras")
    if not os.path.isdir(src):
        return []
    s = load_settings()
    new = []
    done = set(s.get("presets_done") or [])
    known = dict(s.get("preset_sha") or {})   # 파일 이름 -> 마지막으로 넣은 칸 파일의 sha1
    d = data_dir("stalls")
    changed = False
    for f in sorted(os.listdir(src)):
        if not f.lower().endswith(".json"):
            continue
        sp, dp = os.path.join(src, f), os.path.join(d, f)
        cur = _sha1(sp)
        if f in done and known.get(f) == cur:
            continue
        if f in done and not os.path.exists(dp):   # 사용자가 지운 카메라
            continue
        installed = _sha1(dp) if os.path.exists(dp) else None
        untouched = installed is None or installed == known.get(f) or installed in OLD_PRESETS.get(f, ())
        if untouched and installed != cur:
            shutil.copy(sp, dp)
            if installed is None:
                new.append(dp)
            jpg = os.path.splitext(f)[0] + ".jpg"
            if os.path.exists(os.path.join(src, jpg)):
                shutil.copy(os.path.join(src, jpg), os.path.join(d, jpg))
        done.add(f); known[f] = cur; changed = True
    if changed:
        cams = [x for x in os.listdir(d) if x.lower().endswith(".json")]
        if new and not s.get("camera") and len(cams) == 1:   # 카메라가 하나뿐이면 그 카메라를 고른다
            s["camera"] = os.path.join(d, cams[0])
        s["presets_done"] = sorted(done); s["preset_sha"] = known; save_settings(s)
    return new


def list_cameras():
    """[(파일 경로, 설정)]"""
    from engine import stall_map
    out = []
    d = data_dir("stalls")
    for f in sorted(os.listdir(d)):
        if f.lower().endswith(".json"):
            try:
                out.append((os.path.join(d, f), stall_map.load(os.path.join(d, f))))
            except Exception:
                pass
    return out


def read_image(path):
    import cv2
    import numpy as np
    bgr = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)  # 한글 경로 지원
    if bgr is None:
        raise ValueError("사진을 열 수 없어요")
    return bgr


_engine = None
_engine_lock = threading.Lock()


def engine():
    global _engine
    with _engine_lock:
        if _engine is None:
            from engine.engine import VehicleEngine
            _engine = VehicleEngine()
        return _engine


def summary_text(res, camera_name):
    lines = []
    st = (res.get("stalls") or {}).get("stalls")
    if st is not None:
        taken = sum(1 for s in st if s["occupied"])
        lines.append(f"[{camera_name}] 빈칸 {len(st) - taken} · 주차 {taken}")
        for s in st:
            lines.append(f"  {s['stall']}번 칸: {'주차' if s['occupied'] else '빈칸'}")
        lines.append("")
    pk = res.get("parking")
    if "parking" in res:
        lines.append("흰 주차라인: " + (" | ".join(pk["zones"]) if pk and pk.get("zones") else "도로 방향 선을 못 찾음"))
        lines.append("")
    vs = res["vehicles"]
    lines.append(f"차량 {len([v for v in vs if v['detector']['label']])}대")
    for i, v in enumerate(vs, 1):
        if not v["detector"]["label"]:
            continue
        p = v["plate"]
        num = f"{p['number']} ({int(p['confidence'] * 100)}%)" if p else "번호판 못 읽음"
        vt = v["vehicle_type"]
        parts = [f"{i}. {num}", f"{vt['category'] or '?'}{' · 전기차' if vt['electric'] else ''}", v["color"]["name"] or "?"]
        if v.get("stall"):
            parts.append(f"{v['stall']}번 칸")
        elif "stall" in v:
            parts.append("칸 밖")
        pz = v.get("parking_zone")
        if pz and st is None:
            parts.append(pz["zone"] + (" (라인 근처)" if pz["near_line"] else ""))
        lines.append(" · ".join(parts))
    return "\n".join(lines)


def scale_result(res, k):
    """그리기용: 결과 좌표를 k배 (박스, 번호판, 라인, 칸)."""
    if k == 1:
        return res
    import copy
    r = copy.deepcopy(res)
    sc = lambda v: [x * k for x in v]
    for v in r["vehicles"]:
        v["box"] = sc(v["box"])
        if v.get("plate"):
            v["plate"]["box"] = sc(v["plate"]["box"])
    pk = r.get("parking")
    if pk:
        if pk.get("vanishing_point"):
            pk["vanishing_point"] = sc(pk["vanishing_point"])
        pk["lines"] = [sc(l) for l in pk.get("lines", [])]
        pk["stall_lines"] = [sc(l) for l in pk.get("stall_lines", [])]
        for st in pk.get("stalls", []):
            st["polygon"] = [sc(p) for p in st["polygon"]]
    for st in (r.get("stalls") or {}).get("stalls", []):
        st["polygon"] = [sc(p) for p in st["polygon"]]
    return r


# ---------------------------------------------------------------- 분석 (직접 연 사진, 감시 폴더 공통)
_analyze_lock = threading.Lock()   # 직접 연 사진과 감시 폴더가 동시에 엔진을 쓰지 않게


def analyze_and_draw(bgr, cfg, lines):
    """(결과 dict, 결과 그림 PIL.Image)"""
    import cv2
    from PIL import Image
    from recognize import draw
    with _analyze_lock:
        # 카메라 칸을 쓰면 흰 주차라인 구역(도로용)은 쓰지 않는다: 주차장 칸 사진에서는 벽·턱을 라인으로 잡는다
        res = engine().analyze(bgr, parking=bool(lines) and cfg is None, stalls=cfg)
    k = max(1.0, 1280 / bgr.shape[1])   # 작은 사진은 키워서 그려야 글자가 사진을 덮지 않는다
    big = cv2.resize(bgr, None, fx=k, fy=k, interpolation=cv2.INTER_CUBIC) if k > 1 else bgr
    shown = dict(res)
    # CCTV 화면에서는 "차를 못 찾으면 사진 전체를 차 한 대로" 보는 예비 상자를 그리지 않는다
    shown["vehicles"] = [v for v in res["vehicles"] if v["detector"]["label"] or (v.get("plate") and v["plate"]["valid_format"])]
    tmp = os.path.join(data_dir(), f"_draw_{threading.get_ident()}.png")
    draw(big, scale_result(shown, k), tmp)
    img = Image.open(tmp).copy()
    try:
        os.remove(tmp)
    except OSError:
        pass
    return res, img


# ---------------------------------------------------------------- 폴더 감시
RESULT_DIR = "_분석결과"
CAPTURE_DIR = "화면캡처"   # 감시 폴더 안: 화면 캡처 사진을 넣는 곳


# ---------------------------------------------------------------- 화면 캡처
def grab_screen():
    """모니터 전체(여러 대면 전부)를 실제 픽셀 크기로 찍는다. 영역 좌표는 이 그림 기준."""
    from PIL import ImageGrab
    if sys.platform == "win32":
        return ImageGrab.grab(all_screens=True)
    return ImageGrab.grab()


def capture_region(region):
    """정해 둔 영역 (x0, y0, x1, y1) 을 찍는다. 모니터 배치가 바뀌어 영역이 화면 밖이면 ValueError."""
    full = grab_screen()
    x0, y0, x1, y1 = [int(v) for v in region]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(full.width, x1), min(full.height, y1)
    if x1 - x0 < 20 or y1 - y0 < 20:
        raise ValueError("캡처 영역이 화면 밖이에요. 영역을 다시 정해 주세요.")
    return full.crop((x0, y0, x1, y1))


def save_capture(folder, img, when=None):
    """감시 폴더/화면캡처/화면캡처_YYYYMMDD_HHMMSS.jpg 로 저장. 다 쓴 뒤 이름을 바꿔 넣어 반쯤 쓴 파일을 분석하지 않게."""
    import datetime
    when = when or datetime.datetime.now()
    d = os.path.join(folder, CAPTURE_DIR)
    os.makedirs(d, exist_ok=True)
    base = "화면캡처_" + when.strftime("%Y%m%d_%H%M%S")
    path = os.path.join(d, base + ".jpg"); n = 2
    while os.path.exists(path):
        path = os.path.join(d, f"{base}_{n}.jpg"); n += 1
    tmp = path + ".part"
    img.convert("RGB").save(tmp, format="JPEG", quality=95)
    os.replace(tmp, path)
    return path


def capturetest(folder, out_path):
    """설치 확인용: 화면 가운데 영역을 캡처해 저장하고, 그 사진을 폴더 감시처럼 분석한 결과를 파일로."""
    out = {}
    try:
        full = grab_screen()
        w, h = full.size
        region = (w // 4, h // 4, w * 3 // 4, h * 3 // 4)
        path = save_capture(folder, capture_region(region))
        out = {"screen": [w, h], "region": list(region), "saved": os.path.relpath(path, folder),
               "size": list(read_image(path).shape[:2][::-1])}
        res, _ = analyze_and_draw(read_image(path), None, False)
        out["vehicles"] = len(res["vehicles"])
    except Exception as e:   # 창 모드 exe: 오류 창 대신 파일로
        import traceback
        out["error"] = f"{e}\n{traceback.format_exc()}"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff")
CSV_HEAD = ["분석시각", "사진", "카메라", "빈칸", "주차", "칸별", "번호판", "결과그림", "옮긴위치"]


def csv_row(res, rel, camera, img_rel, moved_rel=""):
    import time
    st = (res.get("stalls") or {}).get("stalls")
    plates = [v["plate"]["number"] for v in res["vehicles"]
              if v.get("plate") and (v["detector"]["label"] or v["plate"]["valid_format"])]
    return [time.strftime("%Y-%m-%d %H:%M:%S"), rel, camera or "",
            "" if st is None else sum(1 for x in st if not x["occupied"]),
            "" if st is None else sum(1 for x in st if x["occupied"]),
            "" if st is None else " ".join(f"{x['stall']}:{'주차' if x['occupied'] else '빈칸'}" for x in st),
            " ".join(plates), img_rel, moved_rel]


class FolderWatcher:
    """감시 폴더(하위 폴더 포함)에 새로 들어온 사진을 분석한다.

    - 시작할 때 이미 있던 사진은 건너뛴다 (새로 들어온 것만).
    - 파일 크기가 두 번 연속 같을 때(복사가 끝났을 때) 분석한다.
    - 결과 그림과 기록(분석기록.csv)은 감시 폴더 안 _분석결과 폴더에 둔다. 이 폴더는 감시하지 않는다.
    settings(path): (카메라 설정 또는 None, 흰 주차라인 여부) 를 돌려주는 함수. 사진마다 그때의 선택을 쓴다.
    on_result(path, res, img, cfg) / on_error(path, err): 분석이 끝날 때마다 (감시 스레드에서) 부른다.
    """

    def __init__(self, folder, settings, on_result=None, on_error=None, interval=2.0, include_existing=False,
                 move_done=False):
        self.folder = os.path.abspath(folder)
        self.include_existing = include_existing
        self.move_done = move_done   # 분석한 사진을 _분석결과 의 같은 하위 폴더로 옮기고, 비게 된 폴더는 지운다
        self.settings, self.on_result, self.on_error = settings, on_result, on_error
        self.interval = interval
        self.stop_ev = threading.Event()
        self.count = 0
        self.thread = None

    def scan(self):
        out = {}
        for d, dirs, files in os.walk(self.folder):
            dirs[:] = [x for x in dirs if x != RESULT_DIR and not x.startswith(".")]
            for f in files:
                if f.lower().endswith(IMAGE_EXT):
                    p = os.path.join(d, f)
                    try:
                        out[p] = os.path.getsize(p)
                    except OSError:
                        pass
        return out

    def done_before(self):
        """분석기록.csv 에 이미 있는 사진 (다시 켰을 때 같은 사진을 또 분석하지 않도록)"""
        import csv
        log = os.path.join(self.folder, RESULT_DIR, "분석기록.csv")
        out = set()
        try:
            with open(log, encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    if row.get("사진"):
                        out.add(os.path.normcase(os.path.join(self.folder, row["사진"])))
        except OSError:
            pass
        return out

    def start(self):
        now = self.scan()
        if self.include_existing:   # 이미 있던 사진도 분석 (단, 전에 분석한 사진은 빼고)
            done = self.done_before()
            self.seen = {p for p in now if os.path.normcase(p) in done}
        else:
            self.seen = set(now)
        self.pending = {}
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_ev.set()

    def run(self):
        while not self.stop_ev.wait(self.interval):
            try:
                self.tick()
            except Exception as e:   # 폴더가 잠깐 안 보이는 경우 등: 다음 번에 다시
                if self.on_error:
                    self.on_error(self.folder, e)

    def tick(self):
        now = self.scan()
        for p, size in now.items():
            if p in self.seen:
                continue
            if self.pending.get(p) == size and size > 0:
                self.seen.add(p); self.pending.pop(p, None)
                self.process(p)
                if self.stop_ev.is_set():
                    return
            else:
                self.pending[p] = size
        self.seen &= set(now)   # 지워진 파일은 잊는다 (같은 이름으로 다시 들어오면 다시 분석)

    def process(self, path):
        import csv
        try:
            cfg, lines = self.settings(path)
            res, img = analyze_and_draw(read_image(path), cfg, lines)
            rel = os.path.relpath(path, self.folder)
            out_dir = os.path.join(self.folder, RESULT_DIR, os.path.dirname(rel))
            os.makedirs(out_dir, exist_ok=True)
            img_path = os.path.join(out_dir, os.path.splitext(os.path.basename(rel))[0] + "_분석.jpg")
            img.convert("RGB").save(img_path, quality=90)
            moved_rel, shown = "", path
            if self.move_done:
                dest = self.move_original(path, out_dir)
                moved_rel, shown = os.path.relpath(dest, os.path.join(self.folder, RESULT_DIR)), dest
            log = os.path.join(self.folder, RESULT_DIR, "분석기록.csv")
            new = not os.path.exists(log)
            with open(log, "a", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(CSV_HEAD)
                w.writerow(csv_row(res, rel, cfg["camera"] if cfg else "",
                                   os.path.relpath(img_path, os.path.join(self.folder, RESULT_DIR)), moved_rel))
            self.count += 1
            if self.on_result:
                self.on_result(shown, res, img, cfg)
        except Exception as e:
            if self.on_error:
                self.on_error(path, e)


    def move_original(self, path, out_dir):
        """원본 사진을 out_dir 로 옮긴다 (같은 이름이 있으면 _2, _3 ...). 그 뒤 비게 된 하위 폴더를 지운다.
        감시 폴더 자체와, 파일이 남아 있는 폴더는 지우지 않는다."""
        import shutil
        base, ext = os.path.splitext(os.path.basename(path))
        dest = os.path.join(out_dir, base + ext); n = 2
        while os.path.exists(dest):
            dest = os.path.join(out_dir, f"{base}_{n}{ext}"); n += 1
        shutil.move(path, dest)
        d = os.path.dirname(path)
        root = os.path.normcase(self.folder)
        while os.path.normcase(d).startswith(root + os.sep) and os.path.normcase(d) != root:
            try:
                os.rmdir(d)          # 비어 있을 때만 지워진다
            except OSError:
                break
            d = os.path.dirname(d)
        return dest


def watchtest(folder, image, out_path):
    """설치 확인(폴더 감시): 감시를 켠 뒤 사진을 하위 폴더에 넣고, 분석 결과가 _분석결과 에 생기는지 본다."""
    import shutil
    import time
    import traceback
    r = {"ok": False}
    try:
        from engine import stall_map
        bgr = read_image(image)
        cfg = stall_map.make_config("테스트", (bgr.shape[1], bgr.shape[0]), stall_map.suggest(bgr))
        engine()
        os.makedirs(folder, exist_ok=True)
        got = []
        w = FolderWatcher(folder, lambda p: (cfg, True), on_result=lambda p, res, img, c: got.append(res),
                          on_error=lambda p, e: r.setdefault("errors", []).append(f"{p}: {e!r}"), interval=0.5)
        w.start()
        time.sleep(1)
        os.makedirs(os.path.join(folder, "1층"), exist_ok=True)
        shutil.copy(image, os.path.join(folder, "1층", "새사진.png"))
        t = time.time()
        while not got and time.time() - t < 120:
            time.sleep(0.5)
        w.stop()
        log = os.path.join(folder, RESULT_DIR, "분석기록.csv")
        r.update(ok=bool(got) and os.path.exists(log), analyzed=len(got),
                 result_image=os.path.exists(os.path.join(folder, RESULT_DIR, "1층", "새사진_분석.jpg")),
                 csv=open(log, encoding="utf-8-sig").read() if os.path.exists(log) else None)
        if got:
            r["summary"] = summary_text(got[0], "테스트")
    except Exception as e:
        r.update(error=repr(e), trace=traceback.format_exc())
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- 설치 확인
def selftest(image, out_path):
    # --windowed exe: sys.stdout is None and any uncaught error opens a blocking
    # dialog, so always write the result file and never raise.
    import traceback
    try:
        _selftest(image, out_path)
    except Exception as e:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump({"ok": False, "error": repr(e), "trace": traceback.format_exc()},
                      f, ensure_ascii=False, indent=1)


def _selftest(image, out_path):
    from engine import stall_map
    bgr = read_image(image)
    eng = engine()
    boxes = [v["box"] for v in eng.analyze(bgr)["vehicles"] if v["detector"]["label"]]
    cfg = stall_map.make_config("테스트", (bgr.shape[1], bgr.shape[0]), stall_map.suggest(bgr, boxes))
    res = eng.analyze(bgr, parking=True, stalls=cfg)
    res["ok"] = True
    res["suggested_stalls"] = len(cfg["stalls"])
    res["summary"] = summary_text(res, "테스트")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    try:  # console may be missing or non-UTF-8; the result file is what counts
        print(res["summary"])
    except Exception:
        pass


# ---------------------------------------------------------------- 화면
def run_gui(open_path=None, open_editor=False, open_region=False):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    from PIL import Image, ImageTk

    FONT = ("Malgun Gothic", 10) if sys.platform == "win32" else ("TkDefaultFont", 10)
    BOLD = (FONT[0], 11, "bold")
    PINK, GREEN = "#ff2ec8", "#22c55e"

    class StallEditor(tk.Toplevel):
        """칸 맞추기: 분홍 점을 끌어 칸 모서리를 흰 선에 맞춘다. 칸을 누르면 고르고, 칸 안을 끌면 통째로 움직인다."""

        def __init__(self, master, photo_bgr, cfg, path, on_saved):
            super().__init__(master)
            self.title("칸 맞추기")
            self.on_saved, self.path, self.photo_bgr = on_saved, path, photo_bgr
            self.W, self.H = cfg["image_size"]
            self.polys = [[list(p) for p in st["polygon"]] for st in cfg["stalls"]]
            self.sel = 0 if self.polys else -1
            self.drag = None
            rgb = Image.fromarray(photo_bgr[:, :, ::-1])
            sw, sh = self.winfo_screenwidth() - 120, self.winfo_screenheight() - 260
            self.k = min(sw / self.W, sh / self.H, 1.6)
            self.img = ImageTk.PhotoImage(rgb.resize((int(self.W * self.k), int(self.H * self.k))))
            tk.Label(self, text="분홍 점을 끌어 칸 모서리를 바닥 흰 선에 맞춰 주세요. 칸을 누르면 고르고, 칸 안을 끌면 통째로 움직여요.",
                     font=FONT, anchor="w").pack(fill="x", padx=10, pady=(8, 4))
            self.cv = tk.Canvas(self, width=self.img.width(), height=self.img.height(), highlightthickness=0, cursor="hand2")
            self.cv.pack(padx=10)
            bar = tk.Frame(self); bar.pack(fill="x", padx=10, pady=8)
            tk.Label(bar, text="카메라 이름", font=FONT).pack(side="left")
            self.name = tk.StringVar(value=cfg.get("camera") or "카메라")
            tk.Entry(bar, textvariable=self.name, font=FONT, width=22).pack(side="left", padx=6)
            self.info = tk.Label(bar, font=BOLD, fg="#0b2a6b"); self.info.pack(side="left", padx=10)
            tk.Button(bar, text="저장", font=BOLD, bg="#1e63e9", fg="white", width=10, command=self.save).pack(side="right")
            tk.Button(bar, text="선택 칸 지우기", font=FONT, command=self.delete).pack(side="right", padx=6)
            tk.Button(bar, text="+ 칸 추가", font=FONT, command=self.add).pack(side="right")
            self.cv.bind("<ButtonPress-1>", self.press)
            self.cv.bind("<B1-Motion>", self.move)
            self.cv.bind("<ButtonRelease-1>", lambda e: setattr(self, "drag", None))
            self.bind("<Delete>", lambda e: self.delete())
            self.redraw()
            self.grab_set()

        def inside(self, poly, x, y):
            c, j = False, len(poly) - 1
            for i in range(len(poly)):
                xi, yi = poly[i]; xj, yj = poly[j]
                if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                    c = not c
                j = i
            return c

        def press(self, e):
            x, y = e.x / self.k, e.y / self.k
            best, self.drag = 14 / self.k, None
            for si, p in enumerate(self.polys):          # 가까운 꼭짓점 (고른 칸 먼저)
                for ci, (px, py) in enumerate(p):
                    d = ((px - x) ** 2 + (py - y) ** 2) ** 0.5
                    if d < best or (d < 14 / self.k and si == self.sel):
                        best, self.drag = d, (si, ci, x, y)
            if self.drag is None:
                hit = [i for i, p in enumerate(self.polys) if self.inside(p, x, y)]
                if hit:
                    self.drag = (hit[-1], None, x, y)
                self.sel = hit[-1] if hit else -1
            else:
                self.sel = self.drag[0]
            self.redraw()

        def move(self, e):
            if not self.drag:
                return
            si, ci, lx, ly = self.drag
            x = min(max(e.x / self.k, 0), self.W); y = min(max(e.y / self.k, 0), self.H)
            dx, dy = x - lx, y - ly
            for i in ([ci] if ci is not None else range(len(self.polys[si]))):
                p = self.polys[si][i]
                p[0] = min(max(p[0] + dx, 0), self.W); p[1] = min(max(p[1] + dy, 0), self.H)
            self.drag = (si, ci, x, y)
            self.redraw()

        def add(self):
            if 0 <= self.sel < len(self.polys):   # 고른 칸 옆에 같은 모양
                src = self.polys[self.sel]
                dx, dy = src[1][0] - src[0][0], src[1][1] - src[0][1]
                p = [[min(max(x + dx, 0), self.W), min(max(y + dy, 0), self.H)] for x, y in src]
            else:
                W, H = self.W, self.H
                p = [[W * .35, H * .45], [W * .65, H * .45], [W * .7, H * .75], [W * .3, H * .75]]
            self.polys.append(p); self.sel = len(self.polys) - 1; self.redraw()

        def delete(self):
            if 0 <= self.sel < len(self.polys):
                self.polys.pop(self.sel); self.sel = len(self.polys) - 1; self.redraw()

        def redraw(self):
            cv, k = self.cv, self.k
            cv.delete("all")
            cv.create_image(0, 0, image=self.img, anchor="nw")
            for si, p in enumerate(self.polys):
                on = si == self.sel
                pts = [v * k for xy in p for v in xy]
                cv.create_polygon(pts, fill=GREEN, stipple="gray25", outline=PINK if on else GREEN, width=4 if on else 2)
                cx = sum(x for x, _ in p) / len(p) * k; cy = sum(y for _, y in p) / len(p) * k
                cv.create_oval(cx - 13, cy - 13, cx + 13, cy + 13, fill="#071c4a", outline="")
                cv.create_text(cx, cy, text=str(si + 1), fill="white", font=BOLD)
                if on:
                    for x, y in p:
                        cv.create_oval(x * k - 9, y * k - 9, x * k + 9, y * k + 9, fill=PINK, outline="white", width=2)
            self.info.config(text=f"칸 {len(self.polys)}개" + (f" · {self.sel + 1}번 칸 선택" if self.sel >= 0 else ""))

        def save(self):
            from engine import stall_map
            name = self.name.get().strip()
            if not name:
                messagebox.showwarning(APP_NAME, "카메라 이름을 넣어 주세요", parent=self); return
            cfg = stall_map.make_config(name, (self.W, self.H), self.polys)
            path = self.path or os.path.join(data_dir("stalls"), safe_name(name) + ".json")
            if self.path is None and os.path.exists(path):
                if not messagebox.askyesno(APP_NAME, f"'{name}' 카메라가 이미 있어요. 덮어쓸까요?", parent=self):
                    return
            stall_map.save(path, cfg)
            import cv2
            cv2.imencode(".jpg", self.photo_bgr)[1].tofile(os.path.splitext(path)[0] + ".jpg")
            self.on_saved(path)
            self.destroy()

    class RegionPicker(tk.Toplevel):
        """모니터 전체를 찍은 그림 위에서 CCTV 화면 영역을 끌어서 정한다. 좌표는 찍은 그림(실제 픽셀) 기준."""

        def __init__(self, master, shot, region, on_done):
            super().__init__(master)
            self.title("캡처할 화면 영역 정하기")
            self.shot, self.on_done = shot, on_done
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            self.k = min((sw - 60) / shot.width, (sh - 170) / shot.height, 1.0)
            dw, dh = max(1, int(shot.width * self.k)), max(1, int(shot.height * self.k))
            self.geometry(f"+10+10")
            bar = tk.Frame(self, bg="#071c4a"); bar.pack(fill="x")
            tk.Label(bar, text="CCTV 화면이 보이는 부분을 마우스로 끌어서 네모로 정하세요. 정한 간격(기본 1분)마다 이 부분을 캡처해요.",
                     font=FONT, fg="white", bg="#071c4a").pack(side="left", padx=10, pady=8)
            tk.Button(bar, text="이 영역으로 저장", font=BOLD, bg="#1e63e9", fg="white", command=self.save).pack(side="right", padx=8, pady=6)
            tk.Button(bar, text="취소", font=FONT, command=self.destroy).pack(side="right")
            self.info = tk.Label(self, font=FONT, anchor="w"); self.info.pack(fill="x", padx=10, pady=4)
            self.cv = tk.Canvas(self, width=dw, height=dh, highlightthickness=0, cursor="crosshair")
            self.cv.pack(padx=8, pady=(0, 8))
            self.photo = ImageTk.PhotoImage(shot.resize((dw, dh), Image.BILINEAR))
            self.cv.create_image(0, 0, image=self.photo, anchor="nw")
            self.rect = list(region) if region else None
            self.start = None
            self.cv.bind("<ButtonPress-1>", self.press)
            self.cv.bind("<B1-Motion>", self.drag)
            self.cv.bind("<ButtonRelease-1>", self.drag)
            self.redraw()
            self.transient(master); self.grab_set(); self.focus_force()

        def to_img(self, e):
            return (min(max(e.x / self.k, 0), self.shot.width), min(max(e.y / self.k, 0), self.shot.height))

        def press(self, e):
            self.start = self.to_img(e)

        def drag(self, e):
            if not self.start:
                return
            (ax, ay), (bx, by) = self.start, self.to_img(e)
            self.rect = [int(min(ax, bx)), int(min(ay, by)), int(max(ax, bx)), int(max(ay, by))]
            self.redraw()

        def redraw(self):
            self.cv.delete("r")
            if not self.rect:
                self.info.config(text="아직 정한 영역이 없어요"); return
            x0, y0, x1, y1 = [v * self.k for v in self.rect]
            self.cv.create_rectangle(x0, y0, x1, y1, outline=PINK, width=3, tags="r")
            self.cv.create_rectangle(x0, y0, x1, y1, outline="white", width=1, dash=(4, 4), tags="r")
            self.info.config(text=f"영역: {self.rect[2] - self.rect[0]} x {self.rect[3] - self.rect[1]} 픽셀 "
                                  f"(왼쪽 위 {self.rect[0]}, {self.rect[1]})")

        def save(self):
            r = self.rect
            if not r or r[2] - r[0] < 40 or r[3] - r[1] < 40:
                messagebox.showwarning(APP_NAME, "영역이 너무 작아요. CCTV 화면 전체를 끌어서 정해 주세요.", parent=self); return
            self.on_done(r, [self.shot.width, self.shot.height])
            self.destroy()

    class App(tk.Tk):
        def __init__(self):
            super().__init__()
            self.title(APP_NAME)
            # 작은 화면에서는 작업 표시줄에 아래쪽이 가리지 않도록 화면 크기에 맞춘다
            w = min(1280, self.winfo_screenwidth() - 20)
            h = min(800, self.winfo_screenheight() - 90)
            self.geometry(f"{w}x{h}+0+0")
            try:
                install_preset_cameras()
            except Exception:
                pass
            self.settings = load_settings()
            self.cur_path, self.cur_bgr, self.view = None, None, None
            top = tk.Frame(self, bg="#071c4a"); top.pack(fill="x")
            tk.Label(top, text="CCTV 주차 분석", font=(FONT[0], 15, "bold"), fg="white", bg="#071c4a").pack(side="left", padx=14, pady=10)
            tk.Button(top, text="사진 열기", font=BOLD, command=self.open_photo, width=10).pack(side="left", padx=4)
            tk.Label(top, text="카메라(주차칸)", font=FONT, fg="white", bg="#071c4a").pack(side="left", padx=(18, 4))
            self.cam = ttk.Combobox(top, state="readonly", width=22, font=FONT)
            self.cam.pack(side="left"); self.cam.bind("<<ComboboxSelected>>", lambda e: self.camera_changed())
            tk.Button(top, text="칸 고치기", font=FONT, command=self.edit_camera).pack(side="left", padx=4)
            tk.Button(top, text="새 카메라 등록", font=FONT, command=self.new_camera).pack(side="left", padx=4)
            tk.Button(top, text="카메라 지우기", font=FONT, command=self.delete_camera).pack(side="left", padx=4)
            self.lines_var = tk.BooleanVar(value=self.settings.get("road_lines", False))
            # 둘째 줄: 폴더 감시
            row = tk.Frame(self, bg="#e8eefb"); row.pack(fill="x")
            tk.Label(row, text="폴더 감시", font=BOLD, bg="#e8eefb").pack(side="left", padx=(14, 6), pady=6)
            self.watch_btn = tk.Button(row, text="감시 시작", font=BOLD, width=9, command=self.toggle_watch)
            self.watch_btn.pack(side="left", padx=4)
            tk.Button(row, text="폴더 선택", font=FONT, command=self.pick_watch_dir).pack(side="left", padx=4)
            self.existing_var = tk.BooleanVar(value=self.settings.get("watch_existing", False))
            tk.Checkbutton(row, text="이미 있던 사진도 분석", variable=self.existing_var, font=FONT, bg="#e8eefb",
                           activebackground="#e8eefb", command=self.existing_changed).pack(side="left", padx=6)
            self.move_var = tk.BooleanVar(value=self.settings.get("watch_move", True))
            tk.Checkbutton(row, text="분석한 사진 옮기기", variable=self.move_var, font=FONT, bg="#e8eefb",
                           activebackground="#e8eefb", command=self.existing_changed).pack(side="left", padx=6)
            self.watch_lbl = tk.Label(row, font=FONT, bg="#e8eefb", anchor="w")
            self.watch_lbl.pack(side="left", fill="x", expand=True, padx=8)
            self.watcher = None
            # 셋째 줄: 화면 캡처 (정해 둔 화면 영역을 몇 분마다 찍어 감시 폴더에 넣는다)
            row3 = tk.Frame(self, bg="#eef7ee"); row3.pack(fill="x")
            tk.Label(row3, text="화면 캡처", font=BOLD, bg="#eef7ee").pack(side="left", padx=(14, 6), pady=6)
            self.cap_btn = tk.Button(row3, text="캡처 시작", font=BOLD, width=9, command=self.toggle_capture)
            self.cap_btn.pack(side="left", padx=4)
            tk.Button(row3, text="영역 정하기", font=FONT, command=self.pick_region).pack(side="left", padx=4)
            self.cap_min = tk.StringVar(value=str(self.settings.get("cap_minutes") or 1))
            sp = tk.Spinbox(row3, from_=1, to=60, width=3, textvariable=self.cap_min, font=FONT, command=self.cap_minutes_changed)
            sp.pack(side="left", padx=(8, 2)); sp.bind("<FocusOut>", lambda e: self.cap_minutes_changed())
            tk.Label(row3, text="분마다", font=FONT, bg="#eef7ee").pack(side="left")
            self.cap_lbl = tk.Label(row3, font=FONT, bg="#eef7ee", anchor="w")
            self.cap_lbl.pack(side="left", fill="x", expand=True, padx=8)
            self.cap_job, self.cap_count, self.cap_last = None, 0, ""
            body = tk.Frame(self); body.pack(fill="both", expand=True)
            self.canvas = tk.Canvas(body, bg="#1b2333", highlightthickness=0)
            self.canvas.pack(side="left", fill="both", expand=True)
            self.canvas.bind("<Configure>", lambda e: self.show())
            side = tk.Frame(body, width=340); side.pack(side="right", fill="y"); side.pack_propagate(False)
            tk.Checkbutton(side, text="흰 라인 구역 (도로를 내려다보는 카메라)", variable=self.lines_var, font=FONT, anchor="w",
                           command=self.reanalyze).pack(fill="x", padx=8, pady=(10, 0))
            tk.Label(side, text="분석 결과", font=BOLD, anchor="w").pack(fill="x", padx=12, pady=(8, 4))
            # 작은 화면(1024px)에서도 잘리지 않도록 위 줄이 아니라 결과 칸 아래에 둔다
            tk.Button(side, text="결과 이미지 저장", font=FONT, command=self.save_result).pack(side="bottom", fill="x", padx=12, pady=(0, 12))
            self.text = tk.Text(side, font=FONT, wrap="word", relief="flat", bg="#f1f5fc")
            self.text.pack(fill="both", expand=True, padx=12, pady=(0, 12))
            self.status = tk.Label(self, text="인식 엔진 준비 중…", font=FONT, anchor="w"); self.status.pack(fill="x", padx=10, pady=4)
            self.refresh_cameras()
            self.result_img = None
            self.snapshot = (self.active_camera()[1], bool(self.lines_var.get()))
            self.update_watch_label()
            threading.Thread(target=self._warm, daemon=True).start()
            if self.settings.get("watch_on") and os.path.isdir(self.settings.get("watch_dir") or ""):
                self.after(500, self.start_watch)   # 지난번에 켜 두었으면 다시 켠다
            self.update_cap_label()
            if self.settings.get("cap_on") and self.settings.get("cap_region") and os.path.isdir(self.settings.get("watch_dir") or ""):
                self.after(1500, self.start_capture)

        # ---- 화면 캡처
        def cap_minutes(self):
            try:
                return max(1, min(60, int(float(self.cap_min.get()))))
            except ValueError:
                return 1

        def cap_minutes_changed(self):
            m = self.cap_minutes()
            if m != self.settings.get("cap_minutes"):
                self.settings["cap_minutes"] = m; save_settings(self.settings)
                if self.cap_job:   # 간격을 바로 반영
                    self.after_cancel(self.cap_job); self.cap_job = self.after(m * 60000, self.capture_tick)
            self.update_cap_label()

        def update_cap_label(self):
            r = self.settings.get("cap_region")
            if not r:
                txt = "[영역 정하기]로 CCTV 화면이 보이는 부분을 정하면, 그 부분을 찍어 감시 폴더에 넣고 분석해요."
            elif self.cap_job:
                txt = f"캡처 중: {self.cap_minutes()}분마다 · {self.cap_count}장" + (f" · 마지막 {self.cap_last}" if self.cap_last else "") + \
                      f" · 저장: 감시 폴더\\{CAPTURE_DIR}"
            else:
                txt = f"꺼짐 · 영역 {r[2] - r[0]}x{r[3] - r[1]} · CCTV 화면이 다른 창에 가리지 않게 켜 두세요"
            self.cap_lbl.config(text=txt, fg="#0b5d1e" if self.cap_job else "#334155")
            self.cap_btn.config(text="캡처 멈춤" if self.cap_job else "캡처 시작")

        def pick_region(self):
            """이 창을 잠깐 내리고 모니터 전체를 찍은 뒤, 그 그림 위에서 영역을 끌어서 정한다."""
            self.withdraw()

            def shoot():
                try:
                    shot = grab_screen()
                except Exception as e:
                    self.deiconify(); messagebox.showerror(APP_NAME, f"화면을 찍지 못했어요: {e}"); return
                self.deiconify()
                RegionPicker(self, shot, self.settings.get("cap_region"), self.region_saved)
            self.after(500, shoot)

        def region_saved(self, region, screen):
            self.settings["cap_region"] = region; self.settings["cap_screen"] = screen; save_settings(self.settings)
            self.update_cap_label()
            if not self.cap_job and messagebox.askyesno(APP_NAME, f"이 영역을 {self.cap_minutes()}분마다 캡처해서 분석할까요?"):
                self.start_capture()

        def toggle_capture(self):
            if self.cap_job:
                self.stop_capture()
                self.settings["cap_on"] = False; save_settings(self.settings)
                self.update_cap_label()
            elif not self.settings.get("cap_region"):
                self.pick_region()
            else:
                self.start_capture()

        def start_capture(self):
            """캡처는 감시 폴더에 넣고 폴더 감시가 분석하므로, 감시 폴더가 없으면 먼저 고르고 감시도 켠다."""
            if not os.path.isdir(self.settings.get("watch_dir") or ""):
                messagebox.showinfo(APP_NAME, "캡처한 사진을 넣을 감시 폴더를 먼저 골라 주세요.")
                self.pick_watch_dir()
                if not os.path.isdir(self.settings.get("watch_dir") or ""):
                    return
            if not self.watcher:
                self.start_watch()
            self.stop_capture()
            self.settings["cap_on"] = True; save_settings(self.settings)
            self.cap_job = self.after(200, self.capture_tick)   # 시작하자마자 한 장
            self.update_cap_label()

        def stop_capture(self):
            if self.cap_job:
                self.after_cancel(self.cap_job); self.cap_job = None

        def covers_region(self):
            """이 창이 캡처 영역을 가리고 있는지 (찍을 때 잠깐 투명하게/내려서 뒤의 CCTV 화면을 찍는다)"""
            if self.state() in ("iconic", "withdrawn"):
                return False
            r = self.settings["cap_region"]; cs = self.settings.get("cap_screen")
            # 영역 좌표는 실제 픽셀이라 Windows 배율(125% 등)이 있으면 창 좌표와 다르다: 비율로 맞춘다
            k = (cs[0] / max(1, self.winfo_screenwidth())) if cs else 1.0
            k = 1.0 if k < 1.0 else k
            x0, y0 = self.winfo_rootx() * k, self.winfo_rooty() * k
            x1, y1 = x0 + self.winfo_width() * k, y0 + self.winfo_height() * k
            return x0 < r[2] and r[0] < x1 and y0 < r[3] and r[1] < y1

        def capture_tick(self):
            self.cap_job = self.after(self.cap_minutes() * 60000, self.capture_tick)
            hide = False
            try:
                hide = self.covers_region()
            except Exception:
                hide = True
            if hide:
                if sys.platform == "win32":
                    self.attributes("-alpha", 0.0)
                else:
                    self.withdraw()
                self.update_idletasks()
                self.after(300, lambda: self.capture_now(hide))
            else:
                self.capture_now(False)

        def capture_now(self, hidden):
            import datetime
            try:
                img = capture_region(self.settings["cap_region"])
            except Exception as e:
                img, err = None, e
            if hidden:
                if sys.platform == "win32":
                    self.attributes("-alpha", 1.0)
                else:
                    self.deiconify()
            try:
                if img is None:
                    raise err
                path = save_capture(self.settings["watch_dir"], img)
                self.cap_count += 1
                self.cap_last = datetime.datetime.now().strftime("%H:%M:%S")
                self.status.config(text=f"[화면 캡처] {os.path.basename(path)} 저장 → 폴더 감시가 분석해요")
            except Exception as e:
                self.status.config(text=f"[화면 캡처] 못 찍었어요: {e}")
            self.update_cap_label()

        # ---- 폴더 감시
        def update_watch_label(self):
            d = self.settings.get("watch_dir") or ""
            if self.watcher:
                txt = f"감시 중(하위 폴더 포함): {d}  ·  {self.watcher.count}장 분석  ·  결과는 {RESULT_DIR}"
            else:
                txt = f"꺼짐: {d}" if d else "감시할 폴더를 고르세요. 새로 들어오는 사진을 바로 분석해요."
            self.watch_lbl.config(text=txt, fg="#0b5d1e" if self.watcher else "#334155")
            self.watch_btn.config(text="감시 멈춤" if self.watcher else "감시 시작")

        def pick_watch_dir(self):
            d = filedialog.askdirectory(title="감시할 폴더 (CCTV 사진이 저장되는 곳)",
                                        initialdir=self.settings.get("watch_dir") or self.settings.get("last_dir") or None)
            if not d:
                return
            was_on = self.watcher is not None
            self.stop_watch()
            self.settings["watch_dir"] = d; save_settings(self.settings)
            ask = ("이 폴더 감시를 지금 시작할까요?\n(하위 폴더까지 모두 보고, " +
                   ("이미 있던 사진도 분석해요)" if self.settings.get("watch_existing") else "이미 있던 사진은 건너뛰고 새로 들어오는 사진만 분석해요)"))
            if was_on or messagebox.askyesno(APP_NAME, ask):
                self.start_watch()
            self.update_watch_label()

        def toggle_watch(self):
            if self.watcher:
                self.stop_watch()
                self.settings["watch_on"] = False; save_settings(self.settings)
                if self.cap_job:   # 분석할 감시가 꺼지면 캡처도 멈춘다
                    self.stop_capture(); self.settings["cap_on"] = False; save_settings(self.settings); self.update_cap_label()
            elif not os.path.isdir(self.settings.get("watch_dir") or ""):
                self.pick_watch_dir(); return
            else:
                self.start_watch()
            self.update_watch_label()

        def start_watch(self):
            self.stop_watch()
            self.watcher = FolderWatcher(self.settings["watch_dir"], self.watch_settings,
                                         include_existing=bool(self.settings.get("watch_existing")),
                                         move_done=bool(self.settings.get("watch_move", True)),
                                         on_result=lambda p, res, img, cfg: self.after(0, lambda: self.watch_result(p, res, img, cfg)),
                                         on_error=lambda p, e: self.after(0, lambda: self.status.config(text=f"감시: {os.path.basename(p)} 분석 못 함 ({e})")))
            self.watcher.start()
            self.settings["watch_on"] = True; save_settings(self.settings)
            self.status.config(text="폴더 감시를 시작했어요. 새 사진이 들어오면 바로 분석해요.")
            self.update_watch_label()

        def watch_settings(self, path):
            """하위 폴더 이름이 등록한 카메라 이름과 같으면 그 카메라의 칸을, 아니면 위에서 고른 카메라를 쓴다."""
            cfg, lines = self.snapshot
            rel = os.path.relpath(os.path.dirname(path), self.settings["watch_dir"])
            parts = [x for x in rel.replace("\\", "/").split("/") if x not in ("", ".")]
            for part in reversed(parts):
                for _, c in list(self.cams):
                    if c["camera"].strip() == part.strip():
                        return c, lines
            return cfg, lines

        def existing_changed(self):
            self.settings["watch_existing"] = bool(self.existing_var.get())
            self.settings["watch_move"] = bool(self.move_var.get()); save_settings(self.settings)
            if self.watcher:   # 바로 반영: 감시를 다시 시작
                self.start_watch()

        def stop_watch(self):
            if self.watcher:
                self.watcher.stop(); self.watcher = None

        def watch_result(self, path, res, img, cfg):
            try:
                self.cur_bgr = read_image(path)
            except Exception:
                self.cur_bgr = None
            self.cur_path = path
            self.done(res, img, cfg, None)
            self.status.config(text=f"[폴더 감시] 새 사진 분석: {os.path.relpath(path, self.settings['watch_dir'])}")
            self.update_watch_label()

        def _warm(self):
            try:
                engine(); self.after(0, lambda: self.status.config(text="준비됨. [사진 열기]로 CCTV 사진을 고르세요."))
            except Exception as e:
                self.after(0, lambda: self.status.config(text=f"엔진을 불러오지 못했어요: {e}"))

        # ---- 카메라
        def refresh_cameras(self, select_path=None):
            self.cams = list_cameras()
            names = ["(칸 설정 안 씀)"] + [f"{c['camera']} · 칸 {len(c['stalls'])}개" for _, c in self.cams]
            self.cam["values"] = names
            want = select_path or self.settings.get("camera")
            idx = next((i + 1 for i, (p, _) in enumerate(self.cams) if p == want), 0)
            self.cam.current(idx)

        def active_camera(self):
            i = self.cam.current()
            return self.cams[i - 1] if i > 0 else (None, None)

        def camera_changed(self):
            self.settings["camera"] = self.active_camera()[0]; save_settings(self.settings); self.reanalyze()

        def on_saved(self, path):
            self.refresh_cameras(path); self.camera_changed()

        def new_camera(self):
            path = filedialog.askopenfilename(title="칸을 정할 CCTV 사진 (차가 적은 사진이 좋아요) 또는 받은 칸 파일(.json)",
                                              filetypes=[IMAGE_TYPES[0], ("칸 파일", "*.json"), IMAGE_TYPES[1]],
                                              initialdir=self.settings.get("last_dir") or None)
            if not path:
                return
            if path.lower().endswith(".json"):   # 받은 칸 파일 불러오기
                import shutil
                from engine import stall_map
                try:
                    cfg = stall_map.load(path)
                except Exception as e:
                    messagebox.showerror(APP_NAME, f"칸 파일을 읽지 못했어요: {e}"); return
                dest = os.path.join(data_dir("stalls"), safe_name(cfg["camera"]) + ".json")
                if os.path.exists(dest) and not messagebox.askyesno(APP_NAME, f"'{cfg['camera']}' 카메라가 이미 있어요. 덮어쓸까요?"):
                    return
                shutil.copy(path, dest)
                jpg = os.path.splitext(path)[0] + ".jpg"
                if os.path.exists(jpg):
                    shutil.copy(jpg, os.path.splitext(dest)[0] + ".jpg")
                self.on_saved(dest); return
            self.status.config(text="칸 찾는 중…")
            def work():
                from engine import stall_map
                try:
                    bgr = read_image(path)
                    boxes = [v["box"] for v in engine().analyze(bgr)["vehicles"] if v["detector"]["label"]]
                    polys = stall_map.suggest(bgr, boxes)
                    cfg = stall_map.make_config(f"카메라 {len(self.cams) + 1}", (bgr.shape[1], bgr.shape[0]), polys)
                    def ui():
                        self.status.config(text=f"칸 {len(polys)}개를 제안했어요. 점을 끌어 맞춘 뒤 저장하세요." if polys
                                           else "칸을 자동으로 찾지 못했어요. [+ 칸 추가]로 직접 그려 주세요.")
                        StallEditor(self, bgr, cfg, None, self.on_saved)
                    self.after(0, ui)
                except Exception as e:
                    self.after(0, lambda: messagebox.showerror(APP_NAME, f"사진을 읽지 못했어요: {e}"))
            threading.Thread(target=work, daemon=True).start()

        def edit_camera(self):
            path, cfg = self.active_camera()
            if not path:
                messagebox.showinfo(APP_NAME, "먼저 카메라를 고르거나 [새 카메라 등록]을 하세요."); return
            photo = os.path.splitext(path)[0] + ".jpg"
            bgr = read_image(photo) if os.path.exists(photo) else self.cur_bgr
            if bgr is None:
                messagebox.showinfo(APP_NAME, "이 카메라의 사진이 없어요. 같은 카메라 사진을 먼저 열어 주세요."); return
            import cv2
            if (bgr.shape[1], bgr.shape[0]) != tuple(cfg["image_size"]):
                bgr = cv2.resize(bgr, tuple(cfg["image_size"]))
            StallEditor(self, bgr, cfg, path, self.on_saved)

        def delete_camera(self):
            path, cfg = self.active_camera()
            if path and messagebox.askyesno(APP_NAME, f"'{cfg['camera']}' 카메라의 칸 설정을 지울까요?"):
                for p in (path, os.path.splitext(path)[0] + ".jpg"):
                    if os.path.exists(p):
                        os.remove(p)
                self.settings["camera"] = None; save_settings(self.settings)
                self.refresh_cameras(); self.reanalyze()

        # ---- 분석
        def open_photo(self, path=None):
            path = path or filedialog.askopenfilename(title="CCTV 사진 열기", filetypes=IMAGE_TYPES,
                                                      initialdir=self.settings.get("last_dir") or None)
            if not path:
                return
            self.settings["last_dir"] = os.path.dirname(path); save_settings(self.settings)
            try:
                self.cur_bgr = read_image(path); self.cur_path = path
            except Exception as e:
                messagebox.showerror(APP_NAME, str(e)); return
            self.reanalyze()

        def reanalyze(self):
            self.settings["road_lines"] = bool(self.lines_var.get()); save_settings(self.settings)
            self.snapshot = (self.active_camera()[1], bool(self.lines_var.get()))   # 폴더 감시도 이 선택을 쓴다
            if self.cur_bgr is None:
                return
            bgr, (cam_path, cfg), lines = self.cur_bgr, self.active_camera(), bool(self.lines_var.get())
            self.status.config(text="분석 중…")
            def work():
                import time
                t = time.time()
                try:
                    res, img = analyze_and_draw(bgr, cfg, lines)
                    ms = int((time.time() - t) * 1000)
                    self.after(0, lambda: self.done(res, img, cfg, ms))
                except Exception as e:
                    self.after(0, lambda: self.status.config(text=f"분석하지 못했어요: {e}"))
            threading.Thread(target=work, daemon=True).start()

        def done(self, res, img, cfg, ms):
            self.result_img = img
            self.text.delete("1.0", "end")
            self.text.insert("1.0", summary_text(res, cfg["camera"] if cfg else ""))
            if ms is not None:
                self.status.config(text=f"{os.path.basename(self.cur_path)} · {ms / 1000:.1f}초")
            self.show()

        def show(self):
            if self.result_img is None:
                return
            cw, ch = max(10, self.canvas.winfo_width()), max(10, self.canvas.winfo_height())
            k = min(cw / self.result_img.width, ch / self.result_img.height)
            self.view = ImageTk.PhotoImage(self.result_img.resize((max(1, int(self.result_img.width * k)), max(1, int(self.result_img.height * k)))))
            self.canvas.delete("all")
            self.canvas.create_image(cw // 2, ch // 2, image=self.view)

        def save_result(self):
            if self.result_img is None:
                return
            base = os.path.splitext(os.path.basename(self.cur_path))[0] + "_분석.jpg"
            path = filedialog.asksaveasfilename(defaultextension=".jpg", initialfile=base, filetypes=[("JPG", "*.jpg")])
            if path:
                self.result_img.convert("RGB").save(path, quality=92)

    app = App()
    if open_region:
        app.after(1500, app.pick_region)
    if open_path:
        app.after(300, lambda: app.open_photo(open_path))
    if open_editor and open_path:
        def ed():
            from engine import stall_map
            bgr = read_image(open_path)
            cfg = stall_map.make_config("정문 CCTV", (bgr.shape[1], bgr.shape[0]), stall_map.suggest(bgr))
            StallEditor(app, bgr, cfg, None, app.on_saved)
        app.after(1500, ed)
    app.mainloop()


def main():
    ap = argparse.ArgumentParser(description=APP_NAME)
    ap.add_argument("--open", help="이 사진을 연 채로 시작")
    ap.add_argument("--editor", action="store_true", help="(화면 확인용) 시작하면서 칸 맞추기 창 열기")
    ap.add_argument("--selftest", nargs=2, metavar=("사진", "결과.json"))
    ap.add_argument("--watchtest", nargs=3, metavar=("감시폴더", "사진", "결과.json"))
    ap.add_argument("--capturetest", nargs=2, metavar=("폴더", "결과.json"))
    ap.add_argument("--region", action="store_true", help="(화면 확인용) 시작하면서 캡처 영역 정하기 창 열기")
    a = ap.parse_args()
    if a.capturetest:
        capturetest(*a.capturetest); return
    if a.selftest:
        selftest(*a.selftest); return
    if a.watchtest:
        watchtest(*a.watchtest); return
    run_gui(a.open, a.editor, a.region)


if __name__ == "__main__":
    main()
