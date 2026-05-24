from __future__ import annotations

import os
import json
from pathlib import Path
import shutil
import subprocess
from typing import Any
from uuid import uuid4

import cv2
import numpy as np

from .config import settings
from .db import dumps, loads, one, tx, utcnow
from .model_adapter import OnnxModelAdapter, RFDetrModelAdapter
from .model_adapter import Detection
from .boxmot_tracking import BoxMOTLayer
from .match_bounds import DEFAULT_MATCH_DURATION_SECONDS, detect_match_bounds as detect_official_match_bounds
from .tracking import ByteTrackLayer, HybridRobotTracker


ROBOFLOW_RUNTIME_MODEL_ID = "roboflow-local"
RFDETR_SMALL_MODEL_ID = "rfdetr-small-local"
RFDETR_LARGE_MODEL_ID = "rfdetr-large-local"


def _append_job_log(conn, job_id: str, level: str, message: str) -> None:
    sequence = conn.execute(
        "SELECT COALESCE(MAX(sequence), 0) + 1 AS next_seq FROM job_logs WHERE job_id = ?",
        (job_id,),
    ).fetchone()["next_seq"]
    conn.execute(
        "INSERT INTO job_logs (job_id, sequence, level, message, created_at) VALUES (?, ?, ?, ?, ?)",
        (job_id, sequence, level, message, utcnow()),
    )


def _is_roboflow_model(model_id: str | None) -> bool:
    if not model_id:
        return True
    return model_id in {ROBOFLOW_RUNTIME_MODEL_ID, settings.roboflow_model_id} or "/" in model_id


def _is_rfdetr_small_model(model_id: str | None) -> bool:
    return (model_id or "").strip().lower() == RFDETR_SMALL_MODEL_ID


def _is_rfdetr_large_model(model_id: str | None) -> bool:
    return (model_id or "").strip().lower() == RFDETR_LARGE_MODEL_ID


def _rfdetr_variant(model_id: str | None, model_path: str | None) -> str:
    value = f"{model_id or ''} {model_path or ''}".lower()
    return "large" if "large" in value else "small"


def _normalize_detection_label(label: object) -> str:
    value = str(label or "robot").strip().lower()
    if "red" in value:
        return "red"
    if "blue" in value:
        return "blue"
    return value or "robot"


def _alliance(label: object) -> str | None:
    value = str(label or "").strip().lower()
    if "red" in value:
        return "red"
    if "blue" in value:
        return "blue"
    return None


def _iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union else 0.0


def _intersection_over_min_area(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    smallest = min(area_a, area_b)
    return inter / smallest if smallest else 0.0


def _find_cross_alliance_overlap_suppressions(
    detections: list[Detection],
    det_track_ids: dict[int, int],
    protected_detections: list[tuple[Detection, int, str]],
    *,
    iou_threshold: float = 0.5,
    containment_threshold: float = 0.8,
) -> dict[int, dict[str, object]]:
    suppressed: dict[int, dict[str, object]] = {}
    for det in detections:
        if det_track_ids.get(id(det)) is not None:
            continue
        alliance = _alliance(det.label)
        if alliance is None:
            continue
        best_match: dict[str, object] | None = None
        for protected_det, protected_track_id, protected_reason in protected_detections:
            protected_alliance = _alliance(protected_det.label)
            if protected_alliance is None or protected_alliance == alliance:
                continue
            overlap_iou = _iou(det.bbox, protected_det.bbox)
            overlap_containment = _intersection_over_min_area(det.bbox, protected_det.bbox)
            if overlap_iou < iou_threshold and overlap_containment < containment_threshold:
                continue
            candidate = {
                "reason": "suppressed_cross_alliance_overlap",
                "protected_track_id": protected_track_id,
                "protected_source": protected_reason,
                "overlap_iou": round(overlap_iou, 4),
                "overlap_containment": round(overlap_containment, 4),
            }
            if best_match is None or (
                overlap_iou,
                overlap_containment,
            ) > (
                float(best_match["overlap_iou"]),
                float(best_match["overlap_containment"]),
            ):
                best_match = candidate
        if best_match is not None:
            suppressed[id(det)] = best_match
    return suppressed


def _suppress_same_alliance_duplicate_detections(
    detections: list[Detection],
    *,
    iou_threshold: float = 0.42,
    containment_threshold: float = 0.72,
    center_distance_ratio: float = 0.55,
) -> list[Detection]:
    kept: list[tuple[int, Detection]] = []
    for index, det in sorted(enumerate(detections), key=lambda item: item[1].confidence, reverse=True):
        alliance = _alliance(det.label)
        if alliance is None:
            kept.append((index, det))
            continue
        duplicate = False
        x1, y1, x2, y2 = det.bbox
        det_diag = max(1.0, ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5)
        det_cx = (x1 + x2) / 2.0
        det_cy = (y1 + y2) / 2.0
        for _, existing in kept:
            if _alliance(existing.label) != alliance:
                continue
            ex1, ey1, ex2, ey2 = existing.bbox
            existing_diag = max(1.0, ((ex2 - ex1) ** 2 + (ey2 - ey1) ** 2) ** 0.5)
            existing_cx = (ex1 + ex2) / 2.0
            existing_cy = (ey1 + ey2) / 2.0
            center_dist = ((det_cx - existing_cx) ** 2 + (det_cy - existing_cy) ** 2) ** 0.5
            if (
                _iou(det.bbox, existing.bbox) >= iou_threshold
                or _intersection_over_min_area(det.bbox, existing.bbox) >= containment_threshold
                or center_dist <= min(det_diag, existing_diag) * center_distance_ratio
            ):
                duplicate = True
                break
        if not duplicate:
            kept.append((index, det))
    return [det for _, det in sorted(kept, key=lambda item: item[0])]


def _suppress_cross_alliance_duplicate_detections_by_track_support(
    detections: list[Detection],
    protected_detections: list[tuple[Detection, int, str]] | None,
    *,
    iou_threshold: float = 0.45,
    containment_threshold: float = 0.75,
    supported_distance: float = 0.14,
    unsupported_distance: float = 0.24,
    support_margin: float = 0.08,
) -> list[Detection]:
    if not protected_detections:
        return detections

    def support_distance(det: Detection) -> float | None:
        alliance = _alliance(det.label)
        if alliance is None or det.field_x is None or det.field_y is None:
            return None
        best: float | None = None
        for protected, _, _ in protected_detections:
            if _alliance(protected.label) != alliance:
                continue
            if protected.field_x is None or protected.field_y is None:
                continue
            dist = ((protected.field_x - det.field_x) ** 2 + (protected.field_y - det.field_y) ** 2) ** 0.5
            best = dist if best is None else min(best, dist)
        return best

    suppressed: set[int] = set()
    for left_index, left in enumerate(detections):
        if left_index in suppressed:
            continue
        left_alliance = _alliance(left.label)
        if left_alliance is None:
            continue
        for right_index in range(left_index + 1, len(detections)):
            if right_index in suppressed:
                continue
            right = detections[right_index]
            right_alliance = _alliance(right.label)
            if right_alliance is None or right_alliance == left_alliance:
                continue
            overlap_iou = _iou(left.bbox, right.bbox)
            overlap_containment = _intersection_over_min_area(left.bbox, right.bbox)
            if overlap_iou < iou_threshold and overlap_containment < containment_threshold:
                continue

            left_dist = support_distance(left)
            right_dist = support_distance(right)
            left_supported = left_dist is not None and left_dist <= supported_distance
            right_supported = right_dist is not None and right_dist <= supported_distance
            left_unsupported = left_dist is None or left_dist >= unsupported_distance
            right_unsupported = right_dist is None or right_dist >= unsupported_distance

            suppress_index: int | None = None
            if left_supported and right_unsupported:
                suppress_index = right_index
            elif right_supported and left_unsupported:
                suppress_index = left_index
            elif left_dist is not None and right_dist is not None:
                if left_dist + support_margin < right_dist:
                    suppress_index = right_index
                elif right_dist + support_margin < left_dist:
                    suppress_index = left_index

            if suppress_index is not None:
                suppressed.add(suppress_index)
                if suppress_index == left_index:
                    break

    return [det for index, det in enumerate(detections) if index not in suppressed]


def _source_rank(reason: str | None) -> int:
    if reason == "tracked_detection":
        return 2
    if reason == "coasted_motion_prediction":
        return 1
    return 0


def _find_cross_alliance_field_conflicts(
    frame_entries: list[dict[str, object]],
    *,
    distance_threshold: float = 0.015,
) -> dict[int, dict[str, object]]:
    suppressed: dict[int, dict[str, object]] = {}
    for left_index, left in enumerate(frame_entries):
        if suppressed.get(left_index):
            continue
        left_track_id = left.get("track_id")
        left_alliance = _alliance(left.get("label"))
        left_x = left.get("field_x")
        left_y = left.get("field_y")
        if not left_track_id or left_alliance is None or left_x is None or left_y is None:
            continue
        for right_index in range(left_index + 1, len(frame_entries)):
            if suppressed.get(right_index):
                continue
            right = frame_entries[right_index]
            right_track_id = right.get("track_id")
            right_alliance = _alliance(right.get("label"))
            right_x = right.get("field_x")
            right_y = right.get("field_y")
            if not right_track_id or right_alliance is None or right_alliance == left_alliance:
                continue
            if right_x is None or right_y is None:
                continue
            field_distance = ((float(left_x) - float(right_x)) ** 2 + (float(left_y) - float(right_y)) ** 2) ** 0.5
            if field_distance >= distance_threshold:
                continue

            left_reason = ((left.get("tracking_debug") or {}) if isinstance(left.get("tracking_debug"), dict) else {}).get("reason")
            right_reason = ((right.get("tracking_debug") or {}) if isinstance(right.get("tracking_debug"), dict) else {}).get("reason")
            left_priority = (
                _source_rank("tracked_detection" if left_reason is None else str(left_reason)),
                float(left.get("confidence") or 0.0),
            )
            right_priority = (
                _source_rank("tracked_detection" if right_reason is None else str(right_reason)),
                float(right.get("confidence") or 0.0),
            )
            suppress_index = right_index if left_priority >= right_priority else left_index
            keep_index = left_index if suppress_index == right_index else right_index
            keep_entry = frame_entries[keep_index]
            suppressed[suppress_index] = {
                "reason": "suppressed_cross_alliance_field_conflict",
                "protected_track_id": keep_entry.get("robot_id"),
                "protected_source": ((keep_entry.get("tracking_debug") or {}) if isinstance(keep_entry.get("tracking_debug"), dict) else {}).get("reason") or "tracked_detection",
                "field_distance": round(field_distance, 4),
            }
            if suppress_index == left_index:
                break
    return suppressed


def _find_same_alliance_output_conflicts(
    frame_entries: list[dict[str, object]],
    *,
    iou_threshold: float = 0.45,
    containment_threshold: float = 0.7,
    field_distance_threshold: float = 0.06,
) -> dict[int, dict[str, object]]:
    suppressed: dict[int, dict[str, object]] = {}
    for left_index, left in enumerate(frame_entries):
        if suppressed.get(left_index):
            continue
        left_track_id = left.get("track_id")
        left_robot_id = left.get("robot_id")
        left_alliance = _alliance(left.get("label"))
        left_x = left.get("field_x")
        left_y = left.get("field_y")
        if not left_track_id or left_robot_id is None or left_alliance is None or left_x is None or left_y is None:
            continue
        for right_index in range(left_index + 1, len(frame_entries)):
            if suppressed.get(right_index):
                continue
            right = frame_entries[right_index]
            right_track_id = right.get("track_id")
            right_robot_id = right.get("robot_id")
            right_alliance = _alliance(right.get("label"))
            right_x = right.get("field_x")
            right_y = right.get("field_y")
            if not right_track_id or right_robot_id is None or right_alliance != left_alliance:
                continue
            if right_x is None or right_y is None:
                continue
            if right_robot_id == left_robot_id:
                continue

            overlap_iou = _iou(tuple(float(v) for v in left["bbox"]), tuple(float(v) for v in right["bbox"]))  # type: ignore[arg-type]
            overlap_containment = _intersection_over_min_area(
                tuple(float(v) for v in left["bbox"]),  # type: ignore[arg-type]
                tuple(float(v) for v in right["bbox"]),  # type: ignore[arg-type]
            )
            if overlap_iou < iou_threshold and overlap_containment < containment_threshold:
                continue
            field_distance = ((float(left_x) - float(right_x)) ** 2 + (float(left_y) - float(right_y)) ** 2) ** 0.5
            if field_distance > field_distance_threshold:
                continue

            left_reason = ((left.get("tracking_debug") or {}) if isinstance(left.get("tracking_debug"), dict) else {}).get("reason")
            right_reason = ((right.get("tracking_debug") or {}) if isinstance(right.get("tracking_debug"), dict) else {}).get("reason")
            left_priority = (
                _source_rank("tracked_detection" if left_reason is None else str(left_reason)),
                float(left.get("confidence") or 0.0),
            )
            right_priority = (
                _source_rank("tracked_detection" if right_reason is None else str(right_reason)),
                float(right.get("confidence") or 0.0),
            )
            suppress_index = right_index if left_priority >= right_priority else left_index
            keep_index = left_index if suppress_index == right_index else right_index
            keep_entry = frame_entries[keep_index]
            suppressed[suppress_index] = {
                "reason": "suppressed_same_alliance_output_conflict",
                "protected_track_id": keep_entry.get("robot_id"),
                "protected_source": ((keep_entry.get("tracking_debug") or {}) if isinstance(keep_entry.get("tracking_debug"), dict) else {}).get("reason") or "tracked_detection",
                "overlap_iou": round(overlap_iou, 4),
                "overlap_containment": round(overlap_containment, 4),
                "field_distance": round(field_distance, 4),
            }
            if suppress_index == left_index:
                break
    return suppressed


def _repair_transient_field_jumps(
    frames: list[dict[str, object]],
    track_points: list[dict[str, object]] | None = None,
    *,
    max_speed_norm_per_second: float = 0.65,
    jump_slack: float = 0.035,
    return_window_seconds: float = 0.75,
    error_threshold: float = 0.075,
) -> int:
    by_track: dict[str, list[dict[str, object]]] = {}
    for frame_index, frame in enumerate(frames):
        frame_ts = float(frame.get("video_ts") or 0.0)
        for det_index, det in enumerate(frame.get("detections", []) if isinstance(frame.get("detections"), list) else []):
            if not isinstance(det, dict):
                continue
            track_id = det.get("track_id")
            x = det.get("field_x")
            y = det.get("field_y")
            if not track_id or x is None or y is None:
                continue
            by_track.setdefault(str(track_id), []).append({
                "frame_index": frame_index,
                "det_index": det_index,
                "video_ts": frame_ts,
                "field_x": float(x),
                "field_y": float(y),
            })

    track_points_by_key = {
        (str(point.get("track_id")), int(point.get("frame_index"))): point
        for point in (track_points or [])
        if point.get("track_id") is not None and point.get("frame_index") is not None
    }

    repaired = 0
    for track_id, points in by_track.items():
        for index in range(1, len(points) - 1):
            prev = points[index - 1]
            cur = points[index]
            next_point = None
            for candidate in points[index + 1:]:
                if float(candidate["video_ts"]) - float(cur["video_ts"]) > return_window_seconds:
                    break
                next_point = candidate
                prev_next_dt = max(1e-3, float(candidate["video_ts"]) - float(prev["video_ts"]))
                prev_next_dist = (
                    (float(candidate["field_x"]) - float(prev["field_x"])) ** 2
                    + (float(candidate["field_y"]) - float(prev["field_y"])) ** 2
                ) ** 0.5
                if prev_next_dist <= max_speed_norm_per_second * prev_next_dt + jump_slack:
                    break
            if next_point is None:
                continue

            prev_dt = max(1e-3, float(cur["video_ts"]) - float(prev["video_ts"]))
            next_dt = max(1e-3, float(next_point["video_ts"]) - float(cur["video_ts"]))
            prev_jump = ((float(cur["field_x"]) - float(prev["field_x"])) ** 2 + (float(cur["field_y"]) - float(prev["field_y"])) ** 2) ** 0.5
            next_jump = ((float(next_point["field_x"]) - float(cur["field_x"])) ** 2 + (float(next_point["field_y"]) - float(cur["field_y"])) ** 2) ** 0.5
            prev_next_dt = max(1e-3, float(next_point["video_ts"]) - float(prev["video_ts"]))
            prev_next_dist = (
                (float(next_point["field_x"]) - float(prev["field_x"])) ** 2
                + (float(next_point["field_y"]) - float(prev["field_y"])) ** 2
            ) ** 0.5
            snapped_back = (
                prev_jump > max_speed_norm_per_second * prev_dt + jump_slack
                and next_jump > max_speed_norm_per_second * next_dt + jump_slack
                and prev_next_dist <= max_speed_norm_per_second * prev_next_dt + jump_slack
            )
            if not snapped_back:
                continue

            alpha = (float(cur["video_ts"]) - float(prev["video_ts"])) / prev_next_dt
            expected_x = float(prev["field_x"]) + (float(next_point["field_x"]) - float(prev["field_x"])) * alpha
            expected_y = float(prev["field_y"]) + (float(next_point["field_y"]) - float(prev["field_y"])) * alpha
            expected_error = ((float(cur["field_x"]) - expected_x) ** 2 + (float(cur["field_y"]) - expected_y) ** 2) ** 0.5
            if expected_error < error_threshold:
                continue

            det = frames[int(cur["frame_index"])]["detections"][int(cur["det_index"])]  # type: ignore[index]
            det["field_x"] = round(expected_x, 4)
            det["field_y"] = round(expected_y, 4)
            debug = det.get("tracking_debug") if isinstance(det.get("tracking_debug"), dict) else {}
            det["tracking_debug"] = {**debug, "repaired": "transient_field_jump"}
            point_key = (track_id, int(frames[int(cur["frame_index"])]["frame_index"]))  # type: ignore[index]
            point = track_points_by_key.get(point_key)
            if point is not None:
                point["field_x"] = expected_x
                point["field_y"] = expected_y
            cur["field_x"] = expected_x
            cur["field_y"] = expected_y
            repaired += 1
    return repaired


def _prediction_to_detections(prediction: dict[str, Any]) -> list[Detection]:
    detections: list[Detection] = []
    for item in prediction.get("predictions", []) or []:
        try:
            width = float(item.get("width", 0))
            height = float(item.get("height", 0))
            x = float(item.get("x", 0))
            y = float(item.get("y", 0))
            confidence = float(item.get("confidence", 0))
        except (TypeError, ValueError):
            continue
        if width <= 0 or height <= 0:
            continue
        detections.append(Detection(
            bbox=(x - width / 2, y - height / 2, x + width / 2, y + height / 2),
            confidence=confidence,
            class_id=int(item.get("class_id") or 0),
            label=_normalize_detection_label(item.get("class") or item.get("class_name")),
        ))
    return detections


def _frame_index_from_video_frame(video_frame: Any, fps: float, processed: int) -> int:
    frame_id = getattr(video_frame, "frame_id", None)
    if isinstance(frame_id, (int, float)):
        return max(0, int(frame_id) - 1)
    frame_timestamp = getattr(video_frame, "frame_timestamp", None)
    if isinstance(frame_timestamp, (int, float)) and fps:
        return max(0, round(frame_timestamp * fps))
    return processed


def _load_calibration_matrix(calibration_id: str | None) -> np.ndarray | None:
    if not calibration_id:
        return None
    row = one("SELECT homography_json FROM calibrations WHERE calibration_id = ?", (calibration_id,))
    if not row:
        return None
    metadata = loads(row.get("homography_json"), {}) or {}
    matrix = metadata.get("matrix") if isinstance(metadata, dict) else metadata
    if not matrix:
        return None
    h = np.asarray(matrix, dtype=np.float64)
    return h if h.shape == (3, 3) else None


def _project_detection_to_field(
    det: Detection,
    h: np.ndarray | None,
    video_width: float,
    video_height: float,
    *,
    outside_margin: float = 0.025,
) -> None:
    if h is None or video_width <= 0 or video_height <= 0:
        return
    x1, y1, x2, y2 = det.bbox
    # Use the bottom center of the robot box: it is closest to the field contact point.
    px = ((x1 + x2) / 2.0) / video_width
    py = y2 / video_height
    denom = h[2, 0] * px + h[2, 1] * py + h[2, 2]
    if abs(denom) < 1e-9:
        return
    fx = (h[0, 0] * px + h[0, 1] * py + h[0, 2]) / denom
    fy = (h[1, 0] * px + h[1, 1] * py + h[1, 2]) / denom
    if not np.isfinite(fx) or not np.isfinite(fy):
        return
    if fx < -outside_margin or fx > 1.0 + outside_margin or fy < -outside_margin or fy > 1.0 + outside_margin:
        det.field_x = None
        det.field_y = None
        return
    if fx < 0.0 or fx > 1.0 or fy < 0.0 or fy > 1.0:
        det.field_x = None
        det.field_y = None
        return
    det.field_x = float(max(0.0, min(1.0, fx)))
    det.field_y = float(max(0.0, min(1.0, fy)))


def _write_video_clip(
    source: Path,
    destination: Path,
    *,
    start_frame: int,
    end_frame: int | None,
    fps: float,
) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg and fps > 0:
        duration = None
        if end_frame is not None:
            duration = max(0.0, (end_frame - max(0, start_frame) + 1) / fps)
        cmd = [
            ffmpeg,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{max(0, start_frame) / fps:.6f}",
            "-i",
            str(source),
        ]
        if duration is not None:
            cmd.extend(["-t", f"{duration:.6f}"])
        cmd.extend([
            "-map",
            "0:v:0",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "22",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(destination),
        ])
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True)
            if destination.exists() and destination.stat().st_size > 0:
                return True
        except (subprocess.CalledProcessError, OSError):
            pass

    cap = cv2.VideoCapture(str(source))
    if not cap.isOpened():
        return False
    try:
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        if width <= 0 or height <= 0 or fps <= 0:
            return False
        destination.parent.mkdir(parents=True, exist_ok=True)
        writer = cv2.VideoWriter(str(destination), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
        if not writer.isOpened():
            return False
        try:
            cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, start_frame))
            frame_index = max(0, start_frame)
            while True:
                if end_frame is not None and frame_index > end_frame:
                    break
                ok, frame = cap.read()
                if not ok:
                    break
                writer.write(frame)
                frame_index += 1
        finally:
            writer.release()
        return destination.exists() and destination.stat().st_size > 0
    finally:
        cap.release()


def run_video_inference(
    video_path: str,
    model_id: str | None = None,
    model_path: str | None = None,
    event_key: str | None = None,
    match_key: str | None = None,
    job_id: str | None = None,
    request_id: str | None = None,
    calibration_id: str | None = None,
    confidence: float = 0.35,
    iou_threshold: float = 0.45,
    frame_stride: int = 1,
    max_fps: float | None = None,
    max_width: int | None = None,
    max_frames: int | None = None,
    tracker: str | None = None,
    detect_match_bounds: bool = False,
    match_duration_seconds: float = DEFAULT_MATCH_DURATION_SECONDS,
    **_kwargs,
) -> dict[str, object]:
    source = Path(video_path).expanduser()
    if not source.exists():
        raise FileNotFoundError(f"video not found: {source}")
    use_roboflow = _is_roboflow_model(model_id)
    use_rfdetr_small = _is_rfdetr_small_model(model_id)
    use_rfdetr_large = _is_rfdetr_large_model(model_id)
    use_rfdetr = use_rfdetr_small or use_rfdetr_large
    if use_rfdetr:
        use_roboflow = False
    resolved_model_id = model_id if use_roboflow and model_id not in (None, ROBOFLOW_RUNTIME_MODEL_ID) else settings.roboflow_model_id
    if use_rfdetr:
        default_rfdetr_path = settings.rfdetr_large_path if use_rfdetr_large else settings.rfdetr_small_path
        model = Path(model_path).expanduser() if model_path else default_rfdetr_path
    else:
        model = Path(model_path).expanduser() if model_path else settings.model_path
    if not use_roboflow and not model.exists():
        raise FileNotFoundError(f"model not found: {model}")

    job_id = job_id or f"job_{uuid4().hex[:12]}"
    now = utcnow()
    requested_max_fps = float(max_fps) if max_fps not in (None, 0) else None
    requested_max_width = int(max_width) if max_width not in (None, 0) else None
    tracker_name = (tracker or "custom").strip().lower()
    params = {
        "video_path": str(source),
        "model_path": str(model) if not use_roboflow else None,
        "runtime_type": "rfdetr-pytorch" if use_rfdetr else ("roboflow-local" if use_roboflow else "onnxruntime"),
        "roboflow_workspace": settings.roboflow_workspace if use_roboflow else None,
        "roboflow_model_id": resolved_model_id if use_roboflow else None,
        "confidence": confidence,
        "iou_threshold": iou_threshold,
        "frame_stride": frame_stride,
        "max_fps": requested_max_fps,
        "max_width": requested_max_width,
        "max_frames": max_frames,
        "calibration_id": calibration_id,
        "tracker": tracker_name,
        "detect_match_bounds": bool(detect_match_bounds),
        "match_duration_seconds": float(match_duration_seconds or DEFAULT_MATCH_DURATION_SECONDS),
    }
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO inference_jobs
              (job_id, request_id, event_key, match_key, model_id, status, progress, source_type, source_ref,
               params_json, started_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_id) DO UPDATE SET
              status='processing',
              progress=0,
              error=NULL,
              started_at=excluded.started_at,
              updated_at=excluded.updated_at
            """,
            (
                job_id,
                request_id,
                event_key,
                match_key,
                (RFDETR_LARGE_MODEL_ID if use_rfdetr_large else RFDETR_SMALL_MODEL_ID) if use_rfdetr else (ROBOFLOW_RUNTIME_MODEL_ID if use_roboflow else "onnx-local"),
                "processing",
                0,
                "video_path",
                str(source),
                dumps(params),
                now,
                now,
            ),
        )
        _append_job_log(conn, job_id, "info", f"Opened source video {source.name}")
        if use_roboflow:
            _append_job_log(conn, job_id, "info", f"Loading Roboflow model {resolved_model_id} from workspace {settings.roboflow_workspace}")
        elif use_rfdetr:
            _append_job_log(conn, job_id, "info", f"Loading RF-DETR {_rfdetr_variant(model_id, str(model)).title()} checkpoint {model.name}")
        else:
            _append_job_log(conn, job_id, "info", f"Loading model {model.name}")

    if use_roboflow:
        adapter = None
    elif use_rfdetr:
        adapter = RFDetrModelAdapter(model, labels=["red", "blue"], variant=_rfdetr_variant(model_id, str(model)))
        with tx() as conn:
            _append_job_log(conn, job_id, "ok", f"RF-DETR {adapter.variant.title()} ready on {adapter.device}; optimized={adapter.optimized}")
            if adapter.class_labels:
                _append_job_log(conn, job_id, "info", f"RF-DETR class map: {adapter.class_labels}")
            if adapter.optimize_error:
                _append_job_log(conn, job_id, "warn", f"RF-DETR optimize_for_inference skipped: {adapter.optimize_error}")
    else:
        adapter = OnnxModelAdapter(model, labels=["red", "blue"])
    cap = cv2.VideoCapture(str(source))
    if not cap.isOpened():
        raise RuntimeError(f"could not open video: {source}")

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    target_fps = requested_max_fps if requested_max_fps and requested_max_fps > 0 else None
    sample_interval = max(1.0, fps / target_fps) if target_fps else float(max(1, frame_stride))
    effective_fps = fps / sample_interval if fps else (target_fps or 0)
    next_sample_frame = 0.0
    video_width = float(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    video_height = float(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    homography = _load_calibration_matrix(calibration_id)
    match_start_video_ts = 0.0
    match_end_video_ts: float | None = None
    match_start_frame = 0
    match_end_frame: int | None = None
    bounds_metadata: dict[str, object] | None = None

    with tx() as conn:
        duration = total_frames / fps if fps and total_frames else 0
        params["source_fps"] = fps
        params["effective_fps"] = effective_fps
        params["total_frames"] = total_frames
        params["duration_seconds"] = duration
        conn.execute(
            "UPDATE inference_jobs SET params_json = ?, updated_at = ? WHERE job_id = ?",
            (dumps(params), utcnow(), job_id),
        )
        _append_job_log(conn, job_id, "ok", f"Video ready: {total_frames:,} frames at {fps:.2f} fps ({duration:.1f}s)")
        if target_fps:
            _append_job_log(conn, job_id, "info", f"FPS cap set to {target_fps:g} fps; sampling about {effective_fps:.2f} fps")
        if requested_max_width and not use_roboflow:
            _append_job_log(conn, job_id, "info", f"Working resolution cap set to {requested_max_width}px wide")
        if requested_max_width and use_roboflow:
            _append_job_log(conn, job_id, "info", "Roboflow pipeline uses model-native preprocessing; max_width is recorded but not applied")
        if homography is not None:
            _append_job_log(conn, job_id, "ok", f"Loaded calibration {calibration_id}; writing field_x/field_y projections")
        elif calibration_id:
            _append_job_log(conn, job_id, "warn", f"Calibration {calibration_id} has no usable homography; top-down output will be empty")

    if detect_match_bounds:
        with tx() as conn:
            _append_job_log(conn, job_id, "info", "Detecting official match start icon across the full frame")
        try:
            bounds = detect_official_match_bounds(
                source,
                fps=fps,
                total_frames=total_frames,
                match_duration_seconds=float(match_duration_seconds or DEFAULT_MATCH_DURATION_SECONDS),
            )
        except Exception as exc:
            with tx() as conn:
                params["match_bounds_detection_error"] = str(exc)
                params["match_bounds_detection"] = None
                conn.execute(
                    "UPDATE inference_jobs SET params_json = ?, updated_at = ? WHERE job_id = ?",
                    (dumps(params), utcnow(), job_id),
                )
                _append_job_log(conn, job_id, "err", f"Match-bound detection failed: {exc}")
                _append_job_log(conn, job_id, "warn", "Falling back to full-video inference because match start could not be detected")
            detect_match_bounds = False
        if detect_match_bounds:
            bounds_metadata = bounds.to_dict()
            match_start_video_ts = float(bounds.start_video_ts)
            match_end_video_ts = float(bounds.end_video_ts) if bounds.end_video_ts is not None else None
            match_start_frame = int(bounds.start_frame)
            match_end_frame = int(bounds.end_frame) if bounds.end_frame is not None else None
            params["match_start_video_ts"] = match_start_video_ts
            params["match_end_video_ts"] = match_end_video_ts
            params["match_duration_seconds"] = float(match_duration_seconds or DEFAULT_MATCH_DURATION_SECONDS)
            params["match_bounds_detection"] = bounds_metadata
            with tx() as conn:
                conn.execute(
                    "UPDATE inference_jobs SET params_json = ?, updated_at = ? WHERE job_id = ?",
                    (dumps(params), utcnow(), job_id),
                )
                _append_job_log(
                    conn,
                    job_id,
                    "ok",
                    f"Detected match start at {match_start_video_ts:.2f}s; stopping at {match_end_video_ts:.2f}s; icon confidence {bounds.confidence:.2f}",
                )

    with tx() as conn:
        _append_job_log(conn, job_id, "info", "Inference started")
        if not detect_match_bounds:
            _append_job_log(conn, job_id, "info", "Match-bound detection disabled; processing from the first sampled frame")

    processed = 0
    total_detections = 0
    last_logged_bucket = -1
    def create_legacy_tracker() -> ByteTrackLayer:
        return ByteTrackLayer(
            high_confidence=max(confidence, 0.5),
            low_confidence=max(0.05, min(confidence * 0.5, 0.25)),
            iou_threshold=0.38,
            fps=fps or 30.0,
            max_lost_seconds=0.2,
            recovery_field_gate=0.24,
            recovery_iou_threshold=0.46,
        )

    def create_hybrid_tracker() -> HybridRobotTracker:
        return HybridRobotTracker(
            high_confidence=max(confidence, 0.5),
            low_confidence=max(0.05, min(confidence * 0.5, 0.25)),
            iou_threshold=0.32,
            fps=fps or 30.0,
            coast_seconds=0.75,
            reacquire_seconds=4.0,
            long_lost_seconds=30.0,
        )

    if tracker_name.startswith("boxmot-"):
        try:
            tracker = BoxMOTLayer(
                tracker_name=tracker_name,
                confidence=confidence,
                fps=effective_fps or fps or 30.0,
                max_lost_seconds=0.35,
            )
        except RuntimeError as exc:
            tracker = create_hybrid_tracker()
            tracker_name = "frc-anchor-hybrid"
            params["tracker"] = tracker_name
            with tx() as conn:
                conn.execute(
                    "UPDATE inference_jobs SET params_json = ?, updated_at = ? WHERE job_id = ?",
                    (dumps(params), utcnow(), job_id),
                )
                _append_job_log(conn, job_id, "warn", f"{exc} Falling back to FRC anchor hybrid tracker.")
    elif tracker_name in {"custom", "frc-hybrid", "frc-anchor-hybrid"}:
        tracker = create_hybrid_tracker()
        tracker_name = "frc-anchor-hybrid"
        params["tracker"] = tracker_name
    elif tracker_name == "legacy-custom":
        tracker = create_legacy_tracker()
    else:
        tracker = create_hybrid_tracker()
        tracker_name = "frc-anchor-hybrid"
        params["tracker"] = tracker_name

    settings.output_dir.mkdir(parents=True, exist_ok=True)
    detections_path = settings.output_dir / f"{job_id}_detections.json"

    all_frames: list[dict] = []
    track_summaries: dict[int, dict[str, object]] = {}
    track_points: list[dict[str, object]] = []
    track_events: list[dict[str, object]] = []

    with tx() as conn:
        existing_track_ids = [
            row["track_id"]
            for row in conn.execute("SELECT track_id FROM tracks WHERE job_id = ?", (job_id,)).fetchall()
        ]
        for track_id in existing_track_ids:
            conn.execute("DELETE FROM track_points WHERE track_id = ?", (track_id,))
            conn.execute("DELETE FROM track_events WHERE track_id = ?", (track_id,))
        conn.execute("DELETE FROM track_events WHERE track_id = ?", (job_id,))
        conn.execute("DELETE FROM tracks WHERE job_id = ?", (job_id,))

    def handle_detections(frame_index: int, detections: list[Detection], frame: np.ndarray | None = None) -> None:
        nonlocal processed, total_detections, last_logged_bucket

        if max_frames is not None and processed >= max_frames:
            return
        video_ts = frame_index / fps if fps else 0.0
        match_ts = max(0.0, video_ts - match_start_video_ts) if detect_match_bounds else video_ts
        for det in detections:
            _project_detection_to_field(det, homography, video_width, video_height)
        previous_track_predictions: list[tuple[Detection, int, str]] = []
        for track in getattr(tracker, "tracks", {}).values():
            if getattr(track, "state", "active") == "retired":
                continue
            predicted = tracker.predicted_detection(track, frame_index) if hasattr(tracker, "predicted_detection") else track.detection
            previous_track_predictions.append((predicted, track.track_id, "previous_track_prediction"))
        detections = _suppress_cross_alliance_duplicate_detections_by_track_support(detections, previous_track_predictions)
        detections = _suppress_same_alliance_duplicate_detections(detections)
        tracks = tracker.update(frame_index, detections, frame)
        det_track_ids = {id(track.detection): track.track_id for track in tracks}
        current_detection_ids = {id(det) for det in detections}
        coasted_predictions: dict[int, Detection] = {}
        protected_detections: list[tuple[Detection, int, str]] = []
        for track in tracks:
            if id(track.detection) in current_detection_ids:
                protected_detections.append((track.detection, track.track_id, "tracked_detection"))
                continue
            if track.state != "coasting":
                continue
            predicted = tracker.predicted_detection(track, frame_index) if hasattr(tracker, "predicted_detection") else track.detection
            coasted_predictions[track.track_id] = predicted
            protected_detections.append((predicted, track.track_id, "coasted_motion_prediction"))
        suppressed_detections = _find_cross_alliance_overlap_suppressions(
            detections,
            det_track_ids,
            protected_detections,
        )
        tentative_reasons = {
            id(item.detection): item.reason
            for item in getattr(tracker, "tentative_detections", [])
        }
        while len(track_events) < len(getattr(tracker, "events", [])):
            track_events.append(getattr(tracker, "events")[len(track_events)])
        for metadata in suppressed_detections.values():
            track_events.append({
                "event_type": str(metadata["reason"]),
                "track_id": metadata["protected_track_id"],
                "frame_index": frame_index,
                "protected_source": metadata["protected_source"],
                "overlap_iou": metadata["overlap_iou"],
                "overlap_containment": metadata["overlap_containment"],
            })

        frame_entries: list[dict[str, object]] = []
        for det in detections:
            if id(det) in suppressed_detections:
                continue
            robot_id = det_track_ids.get(id(det))
            frame_entries.append({
                "bbox": [round(v, 1) for v in det.bbox],
                "confidence": round(det.confidence, 4),
                "label": det.label,
                "robot_id": robot_id,
                "track_id": f"{job_id}_{robot_id}" if robot_id is not None else None,
                "field_x": round(det.field_x, 4) if det.field_x is not None else None,
                "field_y": round(det.field_y, 4) if det.field_y is not None else None,
                "match_ts": round(match_ts, 4),
                "tracking_debug": {"reason": tentative_reasons[id(det)]} if id(det) in tentative_reasons else None,
                "_track_point": {
                    "track_id": f"{job_id}_{robot_id}",
                    "frame_index": frame_index,
                    "video_ts": video_ts,
                    "match_ts": match_ts,
                    "bbox": [round(v, 1) for v in det.bbox],
                    "field_x": det.field_x,
                    "field_y": det.field_y,
                    "confidence": det.confidence,
                } if robot_id is not None else None,
            })

        for track in tracks:
            if track.state != "coasting" or id(track.detection) in current_detection_ids:
                continue
            predicted = coasted_predictions.get(track.track_id)
            if predicted is None:
                predicted = tracker.predicted_detection(track, frame_index) if hasattr(tracker, "predicted_detection") else track.detection
            full_track_id = f"{job_id}_{track.track_id}"
            frame_entries.append({
                "bbox": [round(v, 1) for v in predicted.bbox],
                "confidence": 0.0,
                "label": predicted.label,
                "robot_id": track.track_id,
                "track_id": full_track_id,
                "field_x": round(predicted.field_x, 4) if predicted.field_x is not None else None,
                "field_y": round(predicted.field_y, 4) if predicted.field_y is not None else None,
                "match_ts": round(match_ts, 4),
                "tracking_debug": {"reason": "coasted_motion_prediction"},
                "_track_point": {
                    "track_id": full_track_id,
                    "frame_index": frame_index,
                    "video_ts": video_ts,
                    "match_ts": match_ts,
                    "bbox": [round(v, 1) for v in predicted.bbox],
                    "field_x": predicted.field_x,
                    "field_y": predicted.field_y,
                    "confidence": 0.0,
                },
            })
        suppressed_field_conflicts = _find_cross_alliance_field_conflicts(frame_entries)
        suppressed_same_alliance_conflicts = _find_same_alliance_output_conflicts(frame_entries)
        for metadata in suppressed_field_conflicts.values():
            track_events.append({
                "event_type": str(metadata["reason"]),
                "track_id": metadata["protected_track_id"],
                "frame_index": frame_index,
                "protected_source": metadata["protected_source"],
                "field_distance": metadata["field_distance"],
            })
        for metadata in suppressed_same_alliance_conflicts.values():
            track_events.append({
                "event_type": str(metadata["reason"]),
                "track_id": metadata["protected_track_id"],
                "frame_index": frame_index,
                "protected_source": metadata["protected_source"],
                "overlap_iou": metadata["overlap_iou"],
                "overlap_containment": metadata["overlap_containment"],
                "field_distance": metadata["field_distance"],
            })

        frame_dets = []
        for entry_index, entry in enumerate(frame_entries):
            if entry_index in suppressed_field_conflicts or entry_index in suppressed_same_alliance_conflicts:
                continue
            robot_id = entry.get("robot_id")
            if robot_id is not None:
                full_track_id = f"{job_id}_{robot_id}"
                summary = track_summaries.setdefault(robot_id, {
                    "track_id": full_track_id,
                    "job_id": job_id,
                    "match_key": match_key,
                    "alliance": str(entry["label"]).lower(),
                    "start_frame": frame_index,
                    "end_frame": frame_index,
                    "lost_count": 0,
                    "reacquired_count": 0,
                })
                summary["end_frame"] = frame_index
                summary["alliance"] = str(entry["label"]).lower()
                if ((entry.get("tracking_debug") or {}) if isinstance(entry.get("tracking_debug"), dict) else {}).get("reason") == "coasted_motion_prediction":
                    summary["lost_count"] = int(summary.get("lost_count", 0)) + 1
                track_point = entry.get("_track_point")
                if isinstance(track_point, dict):
                    track_points.append(track_point)

            frame_dets.append({
                key: value
                for key, value in entry.items()
                if not str(key).startswith("_")
            })

        total_detections += len(frame_dets)

        all_frames.append({
            "frame_index": frame_index,
            "video_ts": round(video_ts, 4),
            "match_ts": round(match_ts, 4),
            "detections": frame_dets,
        })

        progress = min(0.99, frame_index / total_frames) if total_frames else 0
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET progress = ?, updated_at = ? WHERE job_id = ?",
                (progress, utcnow(), job_id),
            )
            bucket = int(progress * 10)
            if bucket > last_logged_bucket and (bucket > 0 or processed == 0):
                last_logged_bucket = bucket
                _append_job_log(
                    conn,
                    job_id,
                    "info",
                    f"Processed frame {frame_index:,} / {total_frames:,}; {total_detections:,} detections so far",
                )
        processed += 1

    try:
        if use_roboflow:
            try:
                from inference import InferencePipeline
            except Exception as exc:
                raise RuntimeError("Roboflow local inference is not installed. Run `pip install -r requirements.txt` and set ROBOFLOW_API_KEY.") from exc
            if not os.getenv("ROBOFLOW_API_KEY"):
                raise RuntimeError("ROBOFLOW_API_KEY is required to load the Roboflow model for local inference.")

            def roboflow_sink(predictions: Any, video_frame: Any) -> None:
                if max_frames is not None and processed >= max_frames:
                    pipeline.terminate()
                    return
                if predictions is None or video_frame is None:
                    return
                frame_index = _frame_index_from_video_frame(video_frame, fps, processed)
                if detect_match_bounds and frame_index < match_start_frame:
                    return
                if match_end_frame is not None and frame_index > match_end_frame:
                    pipeline.terminate()
                    return
                frame_image = getattr(video_frame, "image", None)
                handle_detections(frame_index, _prediction_to_detections(predictions), frame_image)

            pipeline_kwargs = {
                "model_id": resolved_model_id,
                "video_reference": str(source),
                "on_prediction": roboflow_sink,
                "api_key": os.environ["ROBOFLOW_API_KEY"],
                "confidence": confidence,
                "iou_threshold": iou_threshold,
            }
            if target_fps:
                pipeline_kwargs["max_fps"] = target_fps
            pipeline = InferencePipeline.init(**pipeline_kwargs)
            pipeline.start()
            pipeline.join()
        else:
            if detect_match_bounds and match_start_frame > 0:
                cap.set(cv2.CAP_PROP_POS_FRAMES, match_start_frame)
                next_sample_frame = float(match_start_frame)
            frame_index = match_start_frame - 1 if detect_match_bounds else -1
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                frame_index += 1
                if match_end_frame is not None and frame_index > match_end_frame:
                    break
                if frame_index + 1e-9 < next_sample_frame:
                    continue
                while next_sample_frame <= frame_index + 1e-9:
                    next_sample_frame += sample_interval
                if max_frames is not None and processed >= max_frames:
                    break

                inference_frame = frame
                scale_back = 1.0
                if requested_max_width and requested_max_width > 0 and frame.shape[1] > requested_max_width:
                    scale_back = frame.shape[1] / requested_max_width
                    target_h = max(1, round(frame.shape[0] / scale_back))
                    inference_frame = cv2.resize(frame, (requested_max_width, target_h), interpolation=cv2.INTER_AREA)

                assert adapter is not None
                detections = adapter.predict(inference_frame, confidence=confidence, iou_threshold=iou_threshold)
                if scale_back != 1.0:
                    for det in detections:
                        x1, y1, x2, y2 = det.bbox
                        det.bbox = (x1 * scale_back, y1 * scale_back, x2 * scale_back, y2 * scale_back)

                handle_detections(frame_index, detections, frame)
    except Exception as exc:
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET status = 'failed', error = ?, updated_at = ? WHERE job_id = ?",
                (str(exc), utcnow(), job_id),
            )
            _append_job_log(conn, job_id, "err", f"Inference failed: {exc}")
        raise
    finally:
        cap.release()

    probe_cap = cv2.VideoCapture(str(source))
    video_width = 0
    video_height = 0
    if probe_cap.isOpened():
        video_width = int(probe_cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        video_height = int(probe_cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        probe_cap.release()

    repaired_field_jumps = _repair_transient_field_jumps(all_frames, track_points)
    if repaired_field_jumps:
        track_events.append({
            "event_type": "repaired_transient_field_jumps",
            "track_id": None,
            "frame_index": None,
            "count": repaired_field_jumps,
        })

    detection_data = {
        "job_id": job_id,
        "video_path": str(source),
        "video_width": video_width,
        "video_height": video_height,
        "source_fps": fps,
        "effective_fps": effective_fps,
        "frames_processed": processed,
        "total_detections": total_detections,
        "total_tracks": len(track_summaries),
        "repaired_field_jumps": repaired_field_jumps,
        "confidence_threshold": confidence,
        "iou_threshold": iou_threshold,
        "tracker": tracker_name,
        "match_start_video_ts": match_start_video_ts if detect_match_bounds else None,
        "match_end_video_ts": match_end_video_ts,
        "match_duration_seconds": float(match_duration_seconds or DEFAULT_MATCH_DURATION_SECONDS) if detect_match_bounds else None,
        "match_bounds_detection": bounds_metadata,
        "frames": all_frames,
    }

    with open(detections_path, "w") as f:
        json.dump(detection_data, f)

    source_copy_path = settings.output_dir / f"{job_id}_source{source.suffix or '.mp4'}"
    original_source_copy_path = source_copy_path
    if detect_match_bounds:
        clipped_path = settings.output_dir / f"{job_id}_source_trimmed.mp4"
        if _write_video_clip(source, clipped_path, start_frame=match_start_frame, end_frame=match_end_frame, fps=fps):
            source_copy_path = clipped_path
        elif not source_copy_path.exists():
            shutil.copy2(source, source_copy_path)
    elif not source_copy_path.exists():
        shutil.copy2(source, source_copy_path)

    with tx() as conn:
        for track in tracker.tracks.values():
            if track.track_id in track_summaries:
                track_summaries[track.track_id]["lost_count"] = track.lost_frames
                track_summaries[track.track_id]["reacquired_count"] = track.reacquired_count

        for summary in track_summaries.values():
            conn.execute(
                """
                INSERT INTO tracks
                  (track_id, job_id, match_key, alliance, start_frame, end_frame,
                   lost_count, reacquired_count, ignored, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                ON CONFLICT(track_id) DO UPDATE SET
                  match_key=excluded.match_key,
                  alliance=excluded.alliance,
                  start_frame=excluded.start_frame,
                  end_frame=excluded.end_frame,
                  lost_count=excluded.lost_count,
                  reacquired_count=excluded.reacquired_count,
                  updated_at=excluded.updated_at
                """,
                (
                    summary["track_id"],
                    summary["job_id"],
                    summary["match_key"],
                    summary["alliance"],
                    summary["start_frame"],
                    summary["end_frame"],
                    summary["lost_count"],
                    summary["reacquired_count"],
                    utcnow(),
                ),
            )

        for point in track_points:
            conn.execute(
                """
                INSERT INTO track_points
                  (track_id, frame_index, video_ts, match_ts, bbox_json, field_x, field_y, confidence)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    point["track_id"],
                    point["frame_index"],
                    point["video_ts"],
                    point["match_ts"],
                    dumps(point["bbox"]),
                    point["field_x"],
                    point["field_y"],
                    point["confidence"],
                ),
            )

        for event in track_events:
            track_id = event.get("track_id")
            conn.execute(
                """
                INSERT INTO track_events
                  (track_id, event_type, frame_index, video_ts, details_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    f"{job_id}_{track_id}" if track_id is not None else job_id,
                    str(event.get("event_type", "tracking_event")),
                    event.get("frame_index"),
                    (float(event["frame_index"]) / fps) if fps and event.get("frame_index") is not None else None,
                    dumps({k: v for k, v in event.items() if k not in {"event_type", "track_id", "frame_index"}}),
                    utcnow(),
                ),
            )

        params["source_fps"] = fps
        params["effective_fps"] = effective_fps
        params["frames_processed"] = processed
        params["total_detections"] = total_detections
        params["total_tracks"] = len(track_summaries)
        params["repaired_field_jumps"] = repaired_field_jumps
        params["detections_path"] = str(detections_path)
        params["source_video_path"] = str(source_copy_path)
        if detect_match_bounds:
            params["source_video_offset_seconds"] = match_start_video_ts
            params["original_source_video_path"] = str(original_source_copy_path)
        conn.execute(
            """
            UPDATE inference_jobs
            SET status = 'complete', progress = 1, params_json = ?, completed_at = ?, updated_at = ?
            WHERE job_id = ?
            """,
            (dumps(params), utcnow(), utcnow(), job_id),
        )
        _append_job_log(conn, job_id, "ok", f"Inference complete: {processed:,} frames, {total_detections:,} detections written to {detections_path.name}")
    return {
        "ok": True,
        "job_id": job_id,
        "frames_processed": processed,
        "source_fps": fps,
        "effective_fps": effective_fps,
        "total_detections": total_detections,
        "total_tracks": len(track_summaries),
    }
