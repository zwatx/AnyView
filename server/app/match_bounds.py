from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np


DEFAULT_MATCH_DURATION_SECONDS = 163.0


@dataclass(frozen=True)
class IconMatch:
    frame_index: int
    video_ts: float
    confidence: float
    bbox: tuple[int, int, int, int]


@dataclass(frozen=True)
class MatchBounds:
    start_frame: int
    start_video_ts: float
    end_frame: int | None
    end_video_ts: float | None
    match_duration_seconds: float
    confidence: float
    bbox: tuple[int, int, int, int]
    samples: list[dict[str, Any]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "start_frame": self.start_frame,
            "start_video_ts": round(self.start_video_ts, 4),
            "end_frame": self.end_frame,
            "end_video_ts": round(self.end_video_ts, 4) if self.end_video_ts is not None else None,
            "match_duration_seconds": round(self.match_duration_seconds, 4),
            "confidence": round(self.confidence, 4),
            "bbox": list(self.bbox),
            "samples": self.samples,
        }


def _robot_icon_template(size: int) -> np.ndarray:
    canvas = np.full((size, size), 255, dtype=np.uint8)
    scale = size / 64.0

    def s(value: float) -> int:
        return int(round(value * scale))

    stroke = max(2, s(5))
    cv2.rectangle(canvas, (s(18), s(21)), (s(46), s(49)), 0, stroke, lineType=cv2.LINE_AA)
    cv2.circle(canvas, (s(27), s(34)), s(3.2), 0, -1, lineType=cv2.LINE_AA)
    cv2.circle(canvas, (s(37), s(34)), s(3.2), 0, -1, lineType=cv2.LINE_AA)
    cv2.line(canvas, (s(32), s(13)), (s(32), s(21)), 0, stroke, lineType=cv2.LINE_AA)
    cv2.circle(canvas, (s(32), s(10)), s(3.2), 0, -1, lineType=cv2.LINE_AA)
    cv2.line(canvas, (s(18), s(31)), (s(10), s(31)), 0, stroke, lineType=cv2.LINE_AA)
    cv2.line(canvas, (s(46), s(31)), (s(54), s(31)), 0, stroke, lineType=cv2.LINE_AA)
    cv2.circle(canvas, (s(10), s(31)), s(3.0), 0, -1, lineType=cv2.LINE_AA)
    cv2.circle(canvas, (s(54), s(31)), s(3.0), 0, -1, lineType=cv2.LINE_AA)
    return canvas


def _default_templates() -> list[np.ndarray]:
    return [_robot_icon_template(size) for size in (22, 28, 34, 42, 52, 64)]


def _scoreboard_templates() -> list[np.ndarray]:
    # Low-resolution event streams can render the official icon at only 12–20 px.
    # Restricting these small templates to the scoreboard region avoids the false
    # positives they produce when scanned across field detail and sponsor panels.
    return [_robot_icon_template(size) for size in (12, 16, 18, 22, 28, 34, 42, 52, 64)]


def _prepare_frame(frame: np.ndarray, max_width: int = 960) -> tuple[np.ndarray, float]:
    scale = 1.0
    if frame.shape[1] > max_width:
        scale = frame.shape[1] / max_width
        target_h = max(1, round(frame.shape[0] / scale))
        frame = cv2.resize(frame, (max_width, target_h), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return gray, scale


def find_robot_icon(
    frame: np.ndarray,
    *,
    templates: list[np.ndarray] | None = None,
    threshold: float = 0.74,
    max_width: int = 960,
    search_region: tuple[float, float, float, float] | None = None,
) -> IconMatch | None:
    gray, scale = _prepare_frame(frame, max_width=max_width)
    offset_x = 0
    offset_y = 0
    if search_region is not None:
        x1, y1, x2, y2 = search_region
        h, w = gray.shape[:2]
        offset_x = max(0, min(w - 1, round(w * x1)))
        offset_y = max(0, min(h - 1, round(h * y1)))
        right = max(offset_x + 1, min(w, round(w * x2)))
        bottom = max(offset_y + 1, min(h, round(h * y2)))
        gray = gray[offset_y:bottom, offset_x:right]
    templates = templates or _default_templates()
    best: tuple[float, tuple[int, int], np.ndarray] | None = None
    for template in templates:
        if template.shape[0] >= gray.shape[0] or template.shape[1] >= gray.shape[1]:
            continue
        result = cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(result)
        if best is None or max_val > best[0]:
            best = (float(max_val), max_loc, template)

    if best is None or best[0] < threshold:
        return None
    confidence, (x, y), template = best
    h, w = template.shape[:2]
    x1 = int(round((x + offset_x) * scale))
    y1 = int(round((y + offset_y) * scale))
    x2 = int(round((x + offset_x + w) * scale))
    y2 = int(round((y + offset_y + h) * scale))
    return IconMatch(frame_index=0, video_ts=0.0, confidence=confidence, bbox=(x1, y1, x2, y2))


def find_scoreboard_robot_icon(frame: np.ndarray, *, threshold: float = 0.74) -> IconMatch | None:
    """Find the official start icon where FIRST broadcast scoreboards render it."""
    return find_robot_icon(
        frame,
        templates=_scoreboard_templates(),
        threshold=threshold,
        search_region=(0.40, 0.0, 0.60, 0.20),
    )


def detect_match_bounds(
    video_path: str | Path,
    *,
    fps: float | None = None,
    total_frames: int | None = None,
    sample_fps: float = 2.0,
    threshold: float = 0.74,
    required_hits: int = 2,
    window_samples: int = 3,
    match_duration_seconds: float = DEFAULT_MATCH_DURATION_SECONDS,
    max_scan_seconds: float | None = None,
) -> MatchBounds:
    """Find the stable official-start robot icon and derive the match window."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"could not open video for match-bound detection: {video_path}")
    try:
        fps = float(fps or cap.get(cv2.CAP_PROP_FPS) or 30.0)
        total_frames = int(total_frames or cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        sample_step = max(1, round(fps / max(0.1, sample_fps)))
        max_frame = total_frames - 1 if total_frames else None
        if max_scan_seconds is not None and max_scan_seconds > 0:
            scan_limit = round(max_scan_seconds * fps)
            max_frame = min(max_frame, scan_limit) if max_frame is not None else scan_limit

        recent: list[IconMatch | None] = []
        samples: list[dict[str, Any]] = []
        frame_index = 0
        while max_frame is None or frame_index <= max_frame:
            cap.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
            ok, frame = cap.read()
            if not ok:
                break
            match = find_robot_icon(
                frame,
                templates=_scoreboard_templates(),
                threshold=threshold,
                search_region=(0.40, 0.0, 0.60, 0.20),
            )
            if match:
                match = IconMatch(
                    frame_index=frame_index,
                    video_ts=frame_index / fps if fps else 0.0,
                    confidence=match.confidence,
                    bbox=match.bbox,
                )
            recent.append(match)
            recent = recent[-window_samples:]
            samples.append({
                "frame_index": frame_index,
                "video_ts": round(frame_index / fps if fps else 0.0, 4),
                "hit": bool(match),
                "confidence": round(match.confidence, 4) if match else None,
                "bbox": list(match.bbox) if match else None,
            })
            samples = samples[-24:]

            hits = [item for item in recent if item is not None]
            if len(hits) >= required_hits:
                first = hits[0]
                end_video_ts = first.video_ts + match_duration_seconds
                if total_frames and fps:
                    source_duration = total_frames / fps
                    end_video_ts = min(end_video_ts, source_duration)
                end_frame = round(end_video_ts * fps) if fps else None
                return MatchBounds(
                    start_frame=first.frame_index,
                    start_video_ts=first.video_ts,
                    end_frame=end_frame,
                    end_video_ts=end_video_ts,
                    match_duration_seconds=match_duration_seconds,
                    confidence=max(item.confidence for item in hits),
                    bbox=first.bbox,
                    samples=samples,
                )
            frame_index += sample_step
    finally:
        cap.release()

    raise RuntimeError("official match start icon was not detected in the source video")
