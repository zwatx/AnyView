"""Conservative reader for the 2026 FIRST native top-of-video score overlay.

Unknown layouts deliberately produce no order. No detector runs or job data changes.
"""
from __future__ import annotations

import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np


def _ocr(image: np.ndarray, executable: str) -> str:
    ok, encoded = cv2.imencode('.png', cv2.resize(image, None, fx=3, fy=3))
    if not ok:
        return ''
    try:
        result = subprocess.run(
            [executable, 'stdin', 'stdout', '--psm', '6', '-c',
             'tessedit_char_whitelist=0123456789/:'],
            input=encoded.tobytes(), capture_output=True, timeout=3, check=False,
        )
        return result.stdout.decode(errors='replace') if result.returncode == 0 else ''
    except (OSError, subprocess.TimeoutExpired):
        return ''


def _native_overlay(frame: np.ndarray) -> np.ndarray | None:
    frame = cv2.resize(frame, (1920, 1080))
    hsv = cv2.cvtColor(frame[:180], cv2.COLOR_BGR2HSV)
    blue = cv2.inRange(hsv[70:120, 790:890], (90, 100, 70), (130, 255, 255))
    red_hsv = hsv[70:120, 1030:1130]
    red = cv2.inRange(red_hsv, (0, 120, 80), (12, 255, 255)) | cv2.inRange(red_hsv, (170, 120, 80), (179, 255, 255))
    if np.mean(blue > 0) < .35 or np.mean(red > 0) < .35:
        return None
    return frame


def read_frame(frame: np.ndarray, executable: str) -> dict | None:
    # Native overlay uses fixed fractions at all resolutions. Restrict to its
    # white clock and its outside yellow squares, never yellow field objects.
    frame = _native_overlay(frame)
    if frame is None:
        return None
    active = []
    for alliance, x1, x2, direction in [('blue', 280, 370, -1), ('red', 1550, 1640, 1)]:
        crop = frame[55:125, x1:x2]
        mask = cv2.inRange(cv2.cvtColor(crop, cv2.COLOR_BGR2HSV), (20, 140, 140), (40, 255, 255))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if not (32 <= w <= 58 and 32 <= h <= 58 and .85 < w / h < 1.15):
                continue
            square = crop[y:y+h, x:x+w]
            dark = cv2.cvtColor(square, cv2.COLOR_BGR2GRAY) < 90
            # Match the outward arrow, including its head and horizontal shaft.
            template = np.zeros((h, w), np.uint8)
            tail, head = ((.80, .23) if direction < 0 else (.20, .77))
            cv2.arrowedLine(template, (round(w*tail), round(h*.50)),
                           (round(w*head), round(h*.50)), 255,
                           max(2, round(w*.05)), tipLength=.48)
            expected = template > 0
            overlap = max(float(np.mean(dark[np.roll(expected, (dy, dx), axis=(0, 1))]))
                          for dy in range(-3, 4) for dx in range(-3, 4))
            if overlap >= .80 and .06 <= np.mean(dark) <= .35:
                active.append(alliance)
    if len(active) != 1:
        return None
    phase_text = _ocr(frame[128:164, 902:975], executable)
    phase_match = re.fullmatch(r'\s*([2-5])\s*/\s*6\s*', phase_text)
    if not phase_match:
        return None
    phase = int(phase_match[1])
    clock_text = _ocr(frame[65:122, 902:1017], executable).strip()
    clock_match = re.fullmatch(r'(\d):([0-5]\d)', clock_text)
    if not clock_match:
        return None
    remaining = int(clock_match[1]) * 60 + int(clock_match[2])
    # Transition is 140–130; four shifts occupy 130–30. Avoid boundaries.
    upper = 130 - (phase - 2) * 25
    if not upper - 23 <= remaining <= upper - 2:
        return None
    alliance = active[0]
    first = alliance if phase % 2 == 0 else ('red' if alliance == 'blue' else 'blue')
    return {'phase': phase, 'clock': clock_text, 'active': alliance, 'inferred_first_active': first}


def summarize(samples: list[dict]) -> dict:
    orders = {sample['inferred_first_active'] for sample in samples}
    corroborated = len(samples) >= 3 and samples[-1]['video_ts'] - samples[0]['video_ts'] >= 8
    known = len(orders) == 1 and corroborated
    return {'first_active': next(iter(orders)) if known else None,
            'source': 'scoreboard',
            'reason': 'corroborated' if known else 'inconsistent' if len(orders) > 1 else 'insufficient_evidence',
            'corroborating_samples': len(samples) if known else 0, 'samples': samples}


@lru_cache(maxsize=32)
def _read_cached(path: str, size: int, modified_ns: int, start: float, executable: str) -> dict:
    samples = []
    cap = cv2.VideoCapture(path)
    try:
        if cap.isOpened():
            duration = cap.get(cv2.CAP_PROP_FRAME_COUNT) / max(cap.get(cv2.CAP_PROP_FPS), 1)
            for relative in range(40, 133, 8):
                timestamp = start + relative
                if timestamp >= duration:
                    break
                cap.set(cv2.CAP_PROP_POS_MSEC, timestamp * 1000)
                ok, frame = cap.read()
                if ok:
                    sample = read_frame(frame, executable)
                    if sample:
                        samples.append({'video_ts': timestamp, **sample})
    finally:
        cap.release()
    return summarize(samples)


def read_shift_order(path: Path | None, *, year: int | None, start: float = 0) -> dict:
    result = summarize([])
    if year != 2026:
        return {**result, 'reason': 'unsupported_year'}
    if path is None or not path.is_file():
        return {**result, 'reason': 'source_unavailable'}
    executable = shutil.which('tesseract')
    if not executable:
        return {**result, 'reason': 'ocr_unavailable'}
    stat = path.stat()
    return _read_cached(str(path.resolve()), stat.st_size, stat.st_mtime_ns, start, executable)


def refine_autonomous_start(path: Path, icon_ts: float, ensure_active) -> float | None:
    """Use a sustained 20→19→18→17 countdown to distinguish play from preroll."""
    executable = shutil.which('tesseract')
    if not executable:
        return None
    cap = cv2.VideoCapture(str(path))
    state = None
    starts = []
    try:
        if not cap.isOpened():
            return None
        for step in range(29):
            ensure_active()
            timestamp = icon_ts + step * .25
            cap.set(cv2.CAP_PROP_POS_MSEC, timestamp * 1000)
            ok, frame = cap.read()
            overlay = _native_overlay(frame) if ok else None
            if overlay is None:
                continue
            value = re.fullmatch(r'0:(1[789]|20)', _ocr(overlay[65:122, 902:1017], executable).strip())
            if not value:
                continue
            clock = int(value[1])
            if clock == 20:
                starts.clear()
                state = (clock, timestamp)
            elif state is not None and clock == state[0]:
                state = (clock, timestamp)
            elif state is not None and clock == state[0] - 1 and timestamp - state[1] <= .55:
                starts.append((timestamp + state[1]) / 2 + clock - 20)
                state = (clock, timestamp)
                if len(starts) == 3:
                    estimate = float(np.median(starts))
                    if max(starts) - min(starts) <= .35 and icon_ts + .5 <= estimate <= icon_ts + 5:
                        return estimate
            else:
                starts.clear()
                state = None
    finally:
        cap.release()
    return None
