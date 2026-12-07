"""번호판 OCR (ONNX Runtime)."""
import json
import os

import numpy as np
import onnxruntime as ort

from . import plate_rules
from .ocr_prep import prep_plate


class PlateOCR:
    def __init__(self, model_path):
        with open(model_path, "rb") as f:   # 경로 대신 내용으로 (한글 경로 안전)
            self.sess = ort.InferenceSession(f.read(), providers=["CPUExecutionProvider"])
        with open(os.path.splitext(model_path)[0] + "_chars.json", encoding="utf-8") as f:
            meta = json.load(f)
        self.chars, self.blank = meta["chars"], meta["blank"]
        self.idx = idx = {c: i + 1 for i, c in enumerate(self.chars)}  # 모델 출력 번호 (0 = blank)
        self.digit_ids = [idx[c] for c in "0123456789"]
        self.hangul_ids = [idx[c] for c in plate_rules.PLATE_HANGUL if c in idx]

    def read(self, plate_bgr, two_line=None, hangul=None):
        """(문자열, 신뢰도 0~1) 반환.
        hangul: 번호판 색으로 가운데 한글을 좁힐 수 있을 때 그 글자들 (예: 노란 번호판 = 바사아자배).
        이때는 형식에 맞게 한 글자를 더 과감하게 고친다."""
        x = prep_plate(plate_bgr, two_line)[None].astype(np.float32)
        logits = self.sess.run(None, {"image": x})[0][0]  # (C,T)
        e = np.exp(logits - logits.max(0, keepdims=True))
        p = e / e.sum(0, keepdims=True)
        ids, conf = p.argmax(0), p.max(0)
        text, confs, spans, prev = [], [], [], -1
        for t, (i, c) in enumerate(zip(ids, conf)):
            if i != self.blank and i == prev:
                spans[-1].append(t)
            elif i != self.blank:
                text.append(self.chars[i - 1]); confs.append(c); spans.append([t])
            prev = i
        text = "".join(text)
        if hangul is not None:
            parsed = plate_rules.parse(text)
            if parsed and text[-5] in hangul:
                return text, _geo(confs)
            ids = [self.idx[c] for c in hangul if c in self.idx]
            return self._fit_format(p, spans, text, ids, max_fixes=1, min_prob=0.0) or (text, _geo(confs))
        if plate_rules.parse(text) is None:
            fixed = self._fit_format(p, spans, text)
            if fixed is not None:
                return fixed
        return text, _geo(confs)

    def _fit_format(self, p, spans, raw, hangul_ids=None, max_fixes=None, min_prob=None):
        """글자 수는 맞는데 형식이 틀린 경우(예: 한글 자리에 숫자, 숫자 자리에 '울'),
        각 글자 자리에서 규칙상 올 수 있는 글자 중 가장 그럴듯한 것으로 바꿔 읽는다.
        번호판 규칙: 앞 숫자 2~3자리 + 한글 1자(정해진 40자) + 뒤 숫자 4자리."""
        n = len(spans)
        if n not in (7, 8):
            return None
        text, confs = [], []
        for k, frames in enumerate(spans):
            allowed = (hangul_ids or self.hangul_ids) if k == n - 5 else self.digit_ids
            sub = p[np.ix_(allowed, frames)]              # (허용 글자, 프레임)
            best = np.unravel_index(sub.argmax(), sub.shape)
            text.append(self.chars[allowed[best[0]] - 1]); confs.append(sub[best])
        # 엉뚱한 곳을 번호판으로 만들어 버리지 않도록, 두 글자까지만 그리고 바꾼 글자가 어느 정도 확실할 때만 고친다
        fixed = [c for a, b, c in zip(text, raw, confs) if a != b]
        max_fixes = MAX_FIXES if max_fixes is None else max_fixes
        min_prob = MIN_FIX_PROB if min_prob is None else min_prob
        if len(fixed) > max_fixes or any(c < min_prob for c in fixed):
            return None
        return "".join(text), _geo(confs)


MAX_FIXES = 2
MIN_FIX_PROB = 0.2


def _geo(confs):
    return float(np.exp(np.mean(np.log(np.array(confs) + 1e-6)))) if len(confs) else 0.0
