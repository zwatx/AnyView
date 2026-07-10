from __future__ import annotations

from typing import Any

import numpy as np

from .db import loads, one
from .model_adapter import Detection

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


