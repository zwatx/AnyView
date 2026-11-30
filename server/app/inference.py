from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import shutil
import threading
import time
from typing import Callable
from uuid import uuid4

import cv2
import numpy as np

from .config import settings
from .db import dumps, loads, one, rows, tx, utcnow
from .homography import CameraLens
from .identity import OPENING_LINEUP_SECONDS, solve_job
from .match_bounds import (
    DEFAULT_MATCH_DURATION_SECONDS,
    detect_match_bounds as detect_official_match_bounds,
)
from .model_adapter import BumperOnnxModelAdapter, Detection, OnnxModelAdapter
from .reference_tracks import apply_reference_identity, complementary_boxes, load_reference
from .scoreboard import refine_autonomous_start
from .static_bumpers import StaticBumper, find_static_bumpers
from .tag_calibration import calibrate_recording
from .tracking import ByteTrackLayer, SideTrackAssignments, _iou
from .tracking_quality import _intersection_over_min_area
from .tracking_quality import (  # noqa: F401 - compatibility re-exports
    _find_cross_alliance_field_conflicts,
    _find_cross_alliance_overlap_suppressions,
    _find_same_alliance_output_conflicts,
    _project_detection_to_field,
    _repair_transient_field_jumps,
    _suppress_cross_alliance_duplicate_detections_by_track_support,
    _suppress_same_alliance_duplicate_detections,
)


MATCH_BOUND_RETRY_HINT = (
    "Set the start explicitly. Retry with match-bound detection off only if the "
    "video already begins at the official match start."
)


class InferenceCancelled(RuntimeError):
    pass

_MODEL_ADAPTERS: dict[tuple[str, tuple[str, ...], int], OnnxModelAdapter] = {}
_MODEL_ADAPTERS_LOCK = threading.Lock()
DEFAULT_DETECTOR = "onnx-local"
TEAM_2102_DETECTOR = "team2102-bumpers"
OFFPALETTE_DETECTOR = "team2102-offpalette"
BUMPER_DETECTORS = (OFFPALETTE_DETECTOR, TEAM_2102_DETECTOR)
RECORDED_DETECTORS = {
    OFFPALETTE_DETECTOR: ("Team 2102 · Off-palette", "offpalette_model_path"),
    TEAM_2102_DETECTOR: ("Team 2102 · Curie v3", "bumper_model_path"),
    DEFAULT_DETECTOR: ("AnyView robot detector", "model_path"),
}


def detector_path(model_id: str | None) -> Path:
    _, attribute = RECORDED_DETECTORS.get(model_id, RECORDED_DETECTORS[DEFAULT_DETECTOR])
    return getattr(settings, attribute)


def preferred_recorded_detector() -> str:
    return next((model for model in BUMPER_DETECTORS if detector_path(model).is_file()), DEFAULT_DETECTOR)


def get_model_adapter(
    model_path: Path,
    labels: list[str] | None = None,
    *,
    bumper_model: bool = False,
) -> OnnxModelAdapter:
    """Return one shared ONNX session per model/label configuration."""
    resolved_labels = tuple(labels or ["robot"])
    adapter_type = BumperOnnxModelAdapter if bumper_model else OnnxModelAdapter
    key = (str(model_path.expanduser().resolve()), resolved_labels, id(adapter_type))
    with _MODEL_ADAPTERS_LOCK:
        adapter = _MODEL_ADAPTERS.get(key)
        if adapter is None:
            adapter = adapter_type(model_path, labels=list(resolved_labels))
            _MODEL_ADAPTERS[key] = adapter
        return adapter


def _append_job_log(conn, job_id: str, level: str, message: str) -> None:
    sequence = conn.execute(
        "SELECT COALESCE(MAX(sequence), 0) + 1 AS next_seq FROM job_logs WHERE job_id = ?",
        (job_id,),
    ).fetchone()["next_seq"]
    conn.execute(
        "INSERT INTO job_logs (job_id, sequence, level, message, created_at) VALUES (?, ?, ?, ?, ?)",
        (job_id, sequence, level, message, utcnow()),
    )


def append_log(job_id: str, level: str, message: str) -> None:
    """Standalone log append (opens its own transaction)."""
    with tx() as conn:
        _append_job_log(conn, job_id, level, message)


def _finalize_job_artifacts(
    job_id: str, completion_message: str, *, reference: tuple[str, list] | None = None, frames: list | None = None,
    affected_alliances: frozenset[str] = frozenset(), reverse_reference: bool = False, local_offpalette: bool = False,
) -> bool:
    """Build automatic identity artifacts before making a job observable as complete.

    The UI starts fetching tracks, identity clusters, and review crops as soon as
    it sees ``complete``. Keeping the existing ``processing`` state until this
    synchronous pass returns makes that status an atomic readiness boundary.
    Evidence remains best-effort: a failed pass is logged and the usable tracking
    result still completes, but never before the pass has finished attempting.
    """
    evidence_error: Exception | None = None
    try:
        # Imported lazily to avoid an import cycle (evidence imports this module
        # for logging).
        from .evidence import run_evidence_pass

        run_evidence_pass(job_id)
    except Exception as exc:
        evidence_error = exc
    if reference and frames:
        try:
            count = apply_reference_identity(
                job_id, reference[0], frames, reference[1], affected_alliances, reverse=reverse_reference,
            )
            append_log(job_id, "info", f"Alternate run {reference[0]} provided {count} provisional identity votes")
        except Exception as exc:
            append_log(job_id, "warn", f"Alternate detector identity evidence failed: {exc}")
    elif local_offpalette and frames:
        try:
            from .local_tracks import apply_local_identity

            count = apply_local_identity(job_id, frames)
            if count:
                append_log(job_id, "info", f"Video continuity provided {count} provisional identity votes")
        except Exception as exc:
            append_log(job_id, "warn", f"Video continuity evidence failed: {exc}")

    completed = utcnow()
    with tx() as conn:
        if evidence_error is not None:
            _append_job_log(conn, job_id, "warn", f"Evidence pass failed: {evidence_error}")
        conn.execute(
            """
            UPDATE inference_jobs
            SET status = 'complete', progress = 1, completed_at = ?, updated_at = ?
            WHERE job_id = ?
            """,
            (completed, completed, job_id),
        )
        _append_job_log(conn, job_id, "ok", completion_message)
    return evidence_error is None


def load_homography(calibration_id: str | None) -> np.ndarray | None:
    return load_calibration(calibration_id)[0]


def load_calibration(
    calibration_id: str | None,
) -> tuple[np.ndarray | None, tuple[float, float, float, float] | None]:
    homography, section, _ = load_camera_setup(calibration_id)
    return homography, section


def load_camera_setup(
    calibration_id: str | None,
) -> tuple[np.ndarray | None, tuple[float, float, float, float] | None, CameraLens | None]:
    """Read the homography, crop and optional lens from the same row.

    The section (x1, y1, x2, y2, normalized to the frame) marks the main field
    view in a broadcast layout; detections are only searched inside it, which
    drops picture-in-picture panels and cuts inference cost.
    """
    if not calibration_id:
        return None, None, None
    row = one(
        "SELECT homography_json, section_of_interest_json FROM calibrations WHERE calibration_id = ?",
        (calibration_id,),
    )
    return _decode_camera_setup(row)


def _decode_camera_setup(row):
    if not row:
        return None, None, None
    return _camera_setup(loads(row["homography_json"]), loads(row.get("section_of_interest_json")))


def _camera_setup(matrix, raw):
    lens = CameraLens.from_metadata(matrix)
    if isinstance(matrix, dict):  # legacy rows wrap the matrix in metadata
        matrix = matrix.get("matrix")
    H = None
    if matrix:
        try:
            H = np.asarray(matrix, dtype=np.float64)
        except (TypeError, ValueError):
            H = None
        if H is not None and H.shape != (3, 3):
            H = None
    section = None
    if isinstance(raw, dict):
        try:
            x1 = max(0.0, min(1.0, float(raw["x1"])))
            y1 = max(0.0, min(1.0, float(raw["y1"])))
            x2 = max(0.0, min(1.0, float(raw["x2"])))
            y2 = max(0.0, min(1.0, float(raw["y2"])))
        except (KeyError, TypeError, ValueError):
            x1 = y1 = x2 = y2 = 0.0
        if x2 - x1 >= 0.1 and y2 - y1 >= 0.1:  # ignore degenerate crops
            section = (x1, y1, x2, y2)
    return H, section, lens


def saved_camera_role(row: dict | None) -> str:
    metadata = loads(row["homography_json"]) if row else None
    return "side" if isinstance(metadata, dict) and metadata.get("camera_role") == "side" else "main"


def crop_to_section(
    frame: np.ndarray, section: tuple[float, float, float, float] | None, *, minimum_size: int = 64,
) -> tuple[np.ndarray, int, int]:
    """Crop a frame to a normalized section; returns (crop, offset_x, offset_y)."""
    if not section:
        return frame, 0, 0
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = section
    sx1, sy1 = int(x1 * w), int(y1 * h)
    sx2, sy2 = min(w, int(round(x2 * w))), min(h, int(round(y2 * h)))
    if sx2 - sx1 < minimum_size or sy2 - sy1 < minimum_size:  # degenerate crop — use the full frame
        return frame, 0, 0
    return frame[sy1:sy2, sx1:sx2], sx1, sy1


@dataclass(frozen=True)
class SideView:
    calibration_id: str
    homography: np.ndarray
    section: tuple[float, float, float, float]
    lens: CameraLens | None = None
    field_x_range: tuple[float, float] | None = None
    calibration_error: tuple[float, float] | None = None


def _side_calibration_error(metadata: dict) -> tuple[float, float] | None:
    tag_fit = metadata.get("tag_fit")
    size = tag_fit.get("image_size") if isinstance(tag_fit, dict) else None
    error = metadata.get("held_out_tag_error_px")
    if (not isinstance(error, (int, float)) or not math.isfinite(error) or error <= 0
            or not isinstance(size, list) or len(size) != 2
            or not all(isinstance(n, (int, float)) and math.isfinite(n) and n > 0 for n in size)):
        return None
    return error / size[0], error / size[1]


def load_side_views(calibration_id: str | None, side_ids: list[str] | None) -> tuple[SideView, ...]:
    if not side_ids:
        return ()
    if not isinstance(side_ids, list) or len(side_ids) > 2 or any(not isinstance(i, str) or not i for i in side_ids):
        raise ValueError("Choose up to two side-camera calibrations.")
    if len(set(side_ids)) != len(side_ids) or calibration_id in side_ids:
        raise ValueError("Choose a different calibration for each camera view.")
    query = "SELECT event_key, homography_json, section_of_interest_json FROM calibrations WHERE calibration_id = ?"
    main = one(query, (calibration_id,))
    main_matrix, main_section, _ = _decode_camera_setup(main)
    if main_matrix is None or not np.isfinite(main_matrix).all() or main_section is None:
        raise ValueError("Side-camera fusion requires a calibrated main view with a field area.")
    if saved_camera_role(main) != "main":
        raise ValueError("Choose a main-view calibration before adding side cameras.")
    sections = [main_section]
    views = []
    for side_id in side_ids:
        side = one(query, (side_id,))
        matrix, section, lens = _decode_camera_setup(side)
        if matrix is None or not np.isfinite(matrix).all() or section is None:
            raise ValueError(f"Side camera {side_id} needs a saved calibration and field area.")
        if saved_camera_role(side) != "side":
            raise ValueError(f"Save calibration {side_id} as a side view first.")
        if not main or not side or side["event_key"] != main["event_key"]:
            raise ValueError("The side-camera calibrations must belong to the main calibration's event.")
        x1, y1, x2, y2 = section
        if any(
            min(x2, right) - max(x1, left) > 1e-6 and min(y2, bottom) - max(y1, top) > 1e-6
            for left, top, right, bottom in sections
        ):
            raise ValueError("Camera field areas must not overlap on the source video.")
        sections.append(section)
        metadata = loads(side["homography_json"])
        coverage = metadata.get("field_x_range") if isinstance(metadata, dict) else None
        if coverage is not None and (
            not isinstance(coverage, list) or len(coverage) != 2
            or any(not isinstance(edge, (int, float)) for edge in coverage)
            or not 0 <= coverage[0] < coverage[1] <= 1
        ):
            raise ValueError(f"Side camera {side_id} has invalid field coverage.")
        error = _side_calibration_error(metadata) if isinstance(metadata, dict) else None
        views.append(SideView(side_id, matrix, section, lens, tuple(coverage) if coverage else None, error))
    return tuple(views)


@dataclass(frozen=True)
class _BumperGap:
    label: str
    box: np.ndarray
    native: bool
    mirror_position: tuple[float, float] | None
    strong_endpoints: bool
    ambiguous_return: bool
    return_position: tuple[float, float] | None = None
    faint_anchor: np.ndarray | None = None


class DetectionPipeline:
    """Per-frame detect → field-project → track. Shared by video jobs and watch bots.

    Field coordinates are normalized 0..1 across the playing surface (same
    convention as calibrations). A detection projecting well outside the field
    keeps field_x/field_y = None so the tracker falls back to IoU association.
    """

    FIELD_MARGIN = 0.08
    # broadcast layouts often include zoomed picture-in-picture panels whose
    # robots project far outside the field — those detections are dropped
    DROP_MARGIN = 0.20
    # Station order is an opening-lineup property, not a property of whichever
    # detection happened to spawn first.  Eight seconds gives delayed detections
    # time to appear without letting normal match motion redefine the lineup.
    STATION_LINEUP_SECONDS = 8.0
    BUMPER_TILE_COVERAGE = 0.57  # Two views with 14% overlap around midfield.
    BUMPER_TILE_CONFIDENCE = 0.23
    # Approximate FRC field dimensions in metres. Compare across different
    # projections in field space, where x and y use different normalized scales.
    FIELD_LENGTH_METRES = 16.54
    FIELD_WIDTH_METRES = 8.07
    SIDE_DUPLICATE_METRES = 0.55
    SIDE_TRACK_DUPLICATE_METRES = 0.70
    SIDE_MAX_CALIBRATION_ERROR_METRES = 0.15
    SIDE_MAX_ANCHOR_SHIFT_METRES = 1.50

    def __init__(
        self,
        adapter: OnnxModelAdapter,
        confidence: float = 0.35,
        iou_threshold: float = 0.45,
        homography: np.ndarray | None = None,
        fps: float = 30.0,
        section: tuple[float, float, float, float] | None = None,
        camera_lens: CameraLens | None = None,
        side_views: tuple[SideView, ...] = (),
    ) -> None:
        self.adapter = adapter
        self.confidence = confidence
        self.iou_threshold = iou_threshold
        self.homography = homography
        self.camera_lens = camera_lens
        self.section = section
        self.side_views = side_views
        self.uses_bumper_boxes = isinstance(adapter, BumperOnnxModelAdapter)
        self.static_bumpers: tuple[StaticBumper, ...] = ()
        calibrated_bumpers = self.uses_bumper_boxes and homography is not None
        # robots never leave the field mid-match: keep lost tracks alive for
        # the whole video so long occlusions re-link instead of spawning IDs
        self.tracker = ByteTrackLayer(
            high_confidence=max(0.35, confidence),
            fps=fps or 30.0,
            max_lost_seconds=600.0,
            prediction_horizon_seconds=2.0 if homography is not None else None,
            weak_recovery_field_gate=0.20 if calibrated_bumpers else None,
        )
        self.side_assignments = SideTrackAssignments() if side_views else None
        # track_id → accumulated state for persistence
        self.track_data: dict[int, dict] = {}
        self.faint_bumper_candidates: dict[tuple[int, int], dict] = {}
        self.total_detections = 0
        self.bumper_recovery = {"frames": 0, "candidates": 0, "added": 0, "duplicates": 0}
        self.side_fusion = {"frames": 0, "candidates": 0, "added": 0, "duplicates": 0}

    def _field_points(self, points: np.ndarray, side: SideView | None) -> np.ndarray:
        homography = side.homography if side else self.homography
        lens = side.lens if side else self.camera_lens
        if lens is not None:
            points = lens.correct(points)
            if self.uses_bumper_boxes:
                homography = lens.bumper_matrix
        return cv2.perspectiveTransform(points, homography).reshape(-1, 2)

    def _project(
        self, det: Detection, frame_w: int, frame_h: int, side: SideView | None = None,
        *, excluded: tuple[StaticBumper, ...] = (),
    ) -> bool:
        """Reject confirmed background boxes or project a detection to the field."""
        if (side is None and self.homography is None) or not frame_w or not frame_h:
            return True
        if any(det.label == anchor.label and _iou(det.bbox, anchor.bbox) >= 0.55 for anchor in excluded):
            self.bumper_recovery["static_rejected"] = self.bumper_recovery.get("static_rejected", 0) + 1
            return False
        x1, y1, x2, y2 = det.bbox
        # Full-robot boxes land at the carpet. For a tight bumper box use
        # its center, the anchor used for the bumper detector benchmark.
        anchor_y = (y1 + y2) / 2.0 if self.uses_bumper_boxes else y2
        pt = np.array([[[(x1 + x2) / 2.0 / frame_w, anchor_y / frame_h]]], dtype=np.float64)
        (fx, fy), = self._field_points(pt, side)
        if side is not None and side.field_x_range is not None:
            left, right = side.field_x_range
            if not left <= fx <= right:
                return False
        m = 0.0 if side else self.FIELD_MARGIN
        if -m <= fx <= 1 + m and -m <= fy <= 1 + m:
            det.field_x = float(min(1.0, max(0.0, fx)))
            det.field_y = float(min(1.0, max(0.0, fy)))
            return True
        d = self.DROP_MARGIN
        return -d <= fx <= 1 + d and -d <= fy <= 1 + d

    def _detect(
        self,
        view: np.ndarray,
        offset_x: int,
        offset_y: int,
        confidence: float,
        max_width: int | None = None,
    ) -> list[Detection]:
        """Run the detector on one view and translate boxes to source pixels."""
        scale_back = 1.0
        if max_width and view.shape[1] > max_width:
            scale_back = view.shape[1] / max_width
            target_h = max(1, round(view.shape[0] / scale_back))
            view = cv2.resize(view, (max_width, target_h), interpolation=cv2.INTER_AREA)
        detections = self.adapter.predict(view, confidence=confidence, iou_threshold=self.iou_threshold)
        if scale_back != 1.0 or offset_x or offset_y:
            for det in detections:
                x1, y1, x2, y2 = det.bbox
                det.bbox = (
                    x1 * scale_back + offset_x, y1 * scale_back + offset_y,
                    x2 * scale_back + offset_x, y2 * scale_back + offset_y,
                )
        return detections

    def _recover_bumpers(
        self, view: np.ndarray, x: int, y: int, frame_w: int, frame_h: int,
        detections: list[Detection], max_width: int | None,
        *, excluded: tuple[StaticBumper, ...] = (),
    ) -> list[Detection]:
        """Use a closer view to recover bumper detections missing from the field view."""
        height, width = view.shape[:2]
        if width <= height:
            return []
        # Close-ups can also supply observations to the tracker's low-confidence
        # pass. They use the job's high threshold to start or recover lost IDs.
        threshold = self.BUMPER_TILE_CONFIDENCE
        counts = Counter(d.label for d in detections if d.field_x is not None and d.confidence >= threshold)
        if counts["red"] >= 3 and counts["blue"] >= 3:
            return []

        # Each half uses more of the model's input for the field. Translate
        # to camera coordinates before sharing candidates with the tracker.
        tile_width = round(width * self.BUMPER_TILE_COVERAGE)
        right = width - tile_width
        tiles = self._detect(view[:, :tile_width], x, y, threshold, max_width)
        tiles.extend(self._detect(view[:, right:], x + right, y, threshold, max_width))
        self.bumper_recovery["frames"] += 1
        self.bumper_recovery["candidates"] += len(tiles)
        for det in sorted(tiles, key=lambda d: d.confidence, reverse=True):
            if det.label not in ("red", "blue") or counts[det.label] >= 3:
                continue
            if not self._project(det, frame_w, frame_h, excluded=excluded) or det.field_x is None:
                continue
            if any(self._bumper_overlap(det, found) for found in detections):
                continue
            detections.append(det)
            self.bumper_recovery["added"] += 1
            counts[det.label] += 1

        # A tighter crop can reveal a partly obscured bumper near midfield
        # on low-resolution broadcasts. Keep these observations separate so
        # they only recover established tracks after normal association.
        established = Counter(track.detection.label for track in self.tracker.tracks.values())
        missing = {color for color in ("red", "blue") if counts[color] < 3 and established[color] == 3}
        if height >= 256 or not missing:
            return []
        near_width = round(width * 0.42)
        left = (width - near_width) // 2
        top = round(height * 0.4)
        near = self._detect(view[top:, left:left + near_width], x + left, y + top, threshold, max_width)
        self.bumper_recovery["candidates"] += len(near)
        return [
            det for det in near if det.label in missing and self._project(det, frame_w, frame_h, excluded=excluded)
            and det.field_x is not None and not any(self._bumper_overlap(det, found) for found in detections)
        ]

    @staticmethod
    def _bumper_overlap(a: Detection, b: Detection) -> bool:
        if _iou(a.bbox, b.bbox) >= 0.35:
            return True
        if a.label != b.label or None in (a.field_x, a.field_y, b.field_x, b.field_y):
            return False
        # Calibrated proximity also catches different visible faces of one bumper.
        return math.hypot(a.field_x - b.field_x, a.field_y - b.field_y) <= 0.032

    def _distinct_bumpers(self, candidates: list[Detection], *, count: bool = True) -> list[Detection]:
        distinct: list[Detection] = []
        for det in sorted(candidates, key=lambda d: d.confidence, reverse=True):
            # A tight box inside a wide-view box can have very low IoU.
            if any(
                det.label == found.label and (
                    self._bumper_overlap(det, found)
                    or _intersection_over_min_area(det.bbox, found.bbox) >= 0.80
                )
                for found in distinct
            ):
                if count:
                    self.bumper_recovery["duplicates"] += 1
                continue
            distinct.append(det)
        return distinct

    def scan_static_bumpers(
        self, read_frame: Callable[[int], np.ndarray | None], start: int, end: int,
        ensure_active: Callable[[], None], *, max_width: int | None = None,
    ) -> None:
        """Sample a calibrated low-resolution main view before allocating tracks."""
        if not self.uses_bumper_boxes or self.homography is None:
            return
        fps = self.tracker.fps
        if end - start < 60 * fps:
            return
        samples = []
        for frame_index in range(start, end, max(1, round(2 * fps))):
            ensure_active()
            frame = read_frame(frame_index)
            if frame is None:
                continue
            image, x, y = crop_to_section(frame, self.section, minimum_size=16 if self.side_views else 64)
            if image.shape[0] >= 256:
                return
            height, width = frame.shape[:2]
            projected = [
                det for det in self._detect(image, x, y, self.BUMPER_TILE_CONFIDENCE, max_width)
                if self._project(det, width, height) and det.field_x is not None
            ]
            samples.append((frame_index, self._distinct_bumpers(projected, count=False)))
        self.static_bumpers = find_static_bumpers(
            samples, read_frame, fps, max(0.45, self.tracker.high_confidence * 0.9),
        )

    def _visible_static_bumpers(self, frame: np.ndarray) -> tuple[StaticBumper, ...]:
        return tuple(anchor for anchor in self.static_bumpers if anchor.visible(frame))

    def _side_anchor_shifts(
        self, det: Detection, side: SideView, width: int, height: int,
    ) -> np.ndarray:
        # Low-angle views can move the field projection substantially when
        # the visible bumper shifts vertically by a few pixels. Allow that
        # uncertainty along the sightline, with a finite reach.
        x1, y1, x2, y2 = det.bbox
        x = (x1 + x2) / 2 / width
        y = (y1 + y2) / 2 / height
        dy = (y2 - y1) / 3 / height
        points = np.array([[[x, y - dy]], [[x, y + dy]]], dtype=np.float64)
        delta = (self._field_points(points, side) - [det.field_x, det.field_y])
        delta *= [self.FIELD_LENGTH_METRES, self.FIELD_WIDTH_METRES]
        norms = np.linalg.norm(delta, axis=1, keepdims=True)
        return delta / np.maximum(1, norms / self.SIDE_MAX_ANCHOR_SHIFT_METRES)

    def _side_duplicates(
        self,
        candidates: list[Detection],
        main: list[Detection],
        side: SideView,
        width: int,
        height: int,
    ) -> set[int]:
        duplicates = set()
        paired_main = set()
        uncertain_pairs = []
        for index, det in enumerate(candidates):
            x1, _, x2, _ = det.bbox
            left, _, right, _ = side.section
            edge_bumper = self.uses_bumper_boxes and min(
                x1 - left * width, right * width - x2,
            ) <= (x2 - x1) / 4
            nearby = []
            for main_index, anchor in enumerate(main):
                if det.label != anchor.label:
                    continue
                dx = (anchor.field_x - det.field_x) * self.FIELD_LENGTH_METRES
                dy = (anchor.field_y - det.field_y) * self.FIELD_WIDTH_METRES
                distance = math.hypot(dx, dy)
                if distance <= self.SIDE_DUPLICATE_METRES:
                    duplicates.add(index)
                    paired_main.add(main_index)
                elif (edge_bumper and anchor.confidence >= self.tracker.high_confidence
                      and distance <= self.SIDE_DUPLICATE_METRES + self.SIDE_MAX_ANCHOR_SHIFT_METRES):
                    nearby.append((distance, main_index, (dx, dy)))
            if nearby and index not in duplicates:
                shifts = self._side_anchor_shifts(det, side, width, height)
                for distance, main_index, offset in nearby:
                    for shift in shifts:
                        squared = shift @ shift
                        if squared <= 0 or not math.isfinite(squared):
                            continue
                        closest = shift * np.clip((offset @ shift) / squared, 0, 1)
                        if np.linalg.norm(offset - closest) <= self.SIDE_DUPLICATE_METRES:
                            uncertain_pairs.append((distance, index, main_index))
                            break
        # Each main box can explain one uncertain box per side view. A tight
        # mate takes precedence so a real neighbor can still reach the tracker.
        for _, index, main_index in sorted(uncertain_pairs):
            if index not in duplicates and main_index not in paired_main:
                duplicates.add(index)
                paired_main.add(main_index)
        return duplicates

    def _fuse_side_views(self, frame: np.ndarray, detections: list[Detection], max_width: int | None) -> None:
        """Fill open alliance slots with independently projected side detections."""
        height, width = frame.shape[:2]
        minimum = self.tracker.high_confidence
        projected = [d for d in detections if d.field_x is not None and d.field_y is not None]
        counts = Counter(d.label for d in projected if d.confidence >= minimum)
        if counts["red"] >= 3 and counts["blue"] >= 3:
            return
        candidates = []
        for side in self.side_views:
            view, x, y = crop_to_section(frame, side.section, minimum_size=16)
            if view is frame:  # Never run a side calibration on the full frame.
                continue
            side_candidates = []
            for det in self._detect(view, x, y, minimum, max_width):
                if det.label not in ("red", "blue") or det.confidence < minimum:
                    continue
                if self._project(det, width, height, side) and det.field_x is not None and det.field_y is not None:
                    det.view_id = side.calibration_id
                    side_candidates.append(det)
            duplicates = self._side_duplicates(side_candidates, projected, side, width, height)
            self.side_fusion["candidates"] += len(side_candidates)
            self.side_fusion["duplicates"] += len(duplicates)
            candidates.extend(det for index, det in enumerate(side_candidates) if index not in duplicates)
        self.side_fusion["frames"] += 1
        accepted_side = []
        for det in sorted(candidates, key=lambda item: item.confidence, reverse=True):
            if any(
                det.label == found.label and math.hypot(
                    (det.field_x - found.field_x) * self.FIELD_LENGTH_METRES,
                    (det.field_y - found.field_y) * self.FIELD_WIDTH_METRES,
                ) <= self.SIDE_DUPLICATE_METRES
                for found in accepted_side
            ):
                self.side_fusion["duplicates"] += 1
                continue
            if counts[det.label] >= 3:
                continue
            accepted_side.append(det)
            detections.append(det)
            counts[det.label] += 1
            self.side_fusion["added"] += 1

    def _distinct_from_main_tracks(
        self, candidates: list[Detection], main: dict[int, Detection], width: int, height: int,
    ) -> list[Detection]:
        # The first fusion check uses raw boxes. Compare again against
        # observed, smoothed main tracks before claiming an open inset slot.
        projected = [det for det in main.values() if det.field_x is not None and det.field_y is not None]
        distinct = []
        radius = self.SIDE_TRACK_DUPLICATE_METRES
        maximum = self.SIDE_MAX_CALIBRATION_ERROR_METRES
        field_size = np.array([self.FIELD_LENGTH_METRES, self.FIELD_WIDTH_METRES])
        for det in candidates:
            offsets = [((anchor.field_x - det.field_x) * field_size[0],
                        (anchor.field_y - det.field_y) * field_size[1])
                       for anchor in projected if anchor.label == det.label]
            if not offsets:
                distinct.append(det)
                continue
            nearest = min(offsets, key=lambda delta: math.hypot(*delta))
            gap = math.hypot(*nearest)
            if gap <= radius:
                continue
            view = next((side for side in self.side_views if side.calibration_id == det.view_id), None)
            if view and view.calibration_error and gap <= radius + maximum:
                # Convert measured image-space error to metres in the
                # direction of this match. Grazing rays are less precise.
                x1, y1, x2, y2 = det.bbox
                x = (x1 + x2) / (2 * width)
                y = ((y1 + y2) / 2 if self.uses_bumper_boxes else y2) / height
                ex, ey = view.calibration_error
                probes = np.array([[[x + ex, y]], [[x, y + ey]]])
                shifts = (self._field_points(probes, view) - [det.field_x, det.field_y]) * field_size
                error = np.linalg.norm(shifts @ (np.asarray(nearest) / gap))
                if math.isfinite(error) and gap <= radius + min(maximum, error):
                    continue
            distinct.append(det)
        return distinct

    def process(
        self,
        frame: np.ndarray,
        frame_index: int,
        video_ts: float,
        max_width: int | None = None,
        match_ts: float | None = None,
    ) -> list[dict]:
        """Run one frame through the pipeline; returns detection dicts for the frame."""
        view, x, y = crop_to_section(frame, self.section, minimum_size=16 if self.side_views else 64)
        if self.side_views and view is frame:
            raise ValueError("The main camera field area is too small in this recording.")
        # Keep weak detections for ByteTrack's second association stage.
        detections = self._detect(view, x, y, min(self.confidence, self.tracker.low_confidence), max_width)
        frame_h, frame_w = frame.shape[:2]
        excluded = self._visible_static_bumpers(frame)
        detections = [det for det in detections if self._project(det, frame_w, frame_h, excluded=excluded)]
        focused = []
        if self.uses_bumper_boxes and self.homography is not None:
            detections = self._distinct_bumpers(detections)
            focused = self._recover_bumpers(view, x, y, frame_w, frame_h, detections, max_width, excluded=excluded)
        main_count = len(detections)
        if self.side_views:
            self._fuse_side_views(frame, detections, max_width)

        main_detections = detections[:main_count] if self.side_views else detections
        tracks = self.tracker.update(frame_index, main_detections, fallback=focused)
        observations = {t.track_id: t.detection for t in tracks if t.last_frame == frame_index}
        if self.side_assignments is not None:
            side = self._distinct_from_main_tracks(detections[main_count:], observations, frame_w, frame_h)
            removed = len(detections) - main_count - len(side)
            if removed:
                self.side_fusion["duplicates"] += removed
                self.side_fusion["added"] -= removed
            detections = main_detections + side
            observations.update(self.side_assignments.assign(frame_index, self.tracker, side))
        if focused:
            observed = {id(det) for det in observations.values()}
            recovered = [det for det in focused if id(det) in observed]
            detections.extend(recovered)
            self.bumper_recovery["added"] += len(recovered)
        track_by_det: dict[int, int] = {}
        for tid, det in observations.items():
            track_by_det[id(det)] = tid
            data = self.track_data.setdefault(tid, {
                "points": [], "start_frame": frame_index,
                "lost_count": 0, "reacquired_count": 0,
            })
            if tid in self.tracker.tracks:
                data["reacquired_count"] = max(data["reacquired_count"], self.tracker.tracks[tid].reacquired_count)
            data["end_frame"] = frame_index
            data["points"].append({
                "frame_index": frame_index,
                "video_ts": round(video_ts, 4),
                "match_ts": round(match_ts, 4) if match_ts is not None else None,
                "bbox": [round(v, 1) for v in det.bbox],
                "field_x": round(det.field_x, 4) if det.field_x is not None else None,
                "field_y": round(det.field_y, 4) if det.field_y is not None else None,
                "confidence": round(det.confidence, 4),
                "view_id": det.view_id,
            })

        frame_dets = []
        for det in detections:
            track_id = track_by_det.get(id(det))
            if track_id is None and det.confidence < self.confidence:
                continue  # low-conf detections only surface via track association
            frame_dets.append({
                "bbox": [round(v, 1) for v in det.bbox],
                "confidence": round(det.confidence, 4),
                "label": det.label,
                "field_x": round(det.field_x, 4) if det.field_x is not None else None,
                "field_y": round(det.field_y, 4) if det.field_y is not None else None,
                "match_ts": round(match_ts, 4) if match_ts is not None else None,
                "track_id": track_id,
                **({"view_id": det.view_id} if det.view_id else {}),
            })
        self.total_detections += len(frame_dets)
        return frame_dets

    def recover_reference_boxes(self, frames, reference, width, height, read_frame=None, *, use_verified_peer=False):
        """Supplement observed positions without updating the primary tracker."""
        recovered = []
        affected_alliances = {anchor.label for anchor in self.static_bumpers}
        candidates = complementary_boxes(
            frames, reference, 0.3 if read_frame else max(0.65, self.confidence),
            {"red", "blue"} if read_frame else affected_alliances, self.faint_bumper_candidates,
            use_verified_peer=use_verified_peer,
        )
        for row, tid, candidate in candidates:
            if tid not in self.track_data or not (
                self.track_data[tid]["start_frame"] <= row["frame_index"] <= self.track_data[tid]["end_frame"]
            ):
                continue
            label, box = candidate["label"], candidate["bbox"]
            faint = candidate is self.faint_bumper_candidates.get((row["frame_index"], tid))
            verified_peer = use_verified_peer and candidate.get("reference_faint")
            needs_measurement = (use_verified_peer or label not in affected_alliances
                                 or (candidate["confidence"] < max(0.65, self.confidence) and not faint))
            if needs_measurement and not verified_peer:
                if faint or read_frame is None:
                    continue
                image = read_frame(row["frame_index"])
                if image is None:
                    continue
                found = self._corroborate_reference_box(image, candidate)
                if found is None:
                    continue
                candidate = {**candidate, "bbox": [round(v, 1) for v in found.bbox],
                             "confidence": round(found.confidence, 4)}
                box = candidate["bbox"]
            if any(label == anchor.label and _iou(box, anchor.bbox) >= 0.55 for anchor in self.static_bumpers):
                continue
            det = Detection(tuple(box), candidate["confidence"], 0, label=label)
            if not self._project(det, width, height) or det.field_x is None:
                continue
            if any(
                other["track_id"] is not None and (
                    _iou(box, other["bbox"]) >= 0.35
                    or (other["label"] == label and other["field_x"] is not None and self._bumper_overlap(
                        det, Detection(tuple(other["bbox"]), other["confidence"], 0, label=label,
                                       field_x=other["field_x"], field_y=other["field_y"]),
                    ))
                )
                for other in row["detections"]
            ):
                continue
            # Keep at most one box, even if the primary detector saw an
            # unassigned candidate for this robot.
            duplicate = next((other for other in row["detections"] if other["track_id"] is None
                              and not other.get("view_id") and other["label"] == label
                              and _iou(box, other["bbox"]) >= 0.55), None)
            if faint and candidate is not duplicate:
                continue
            if (faint or verified_peer) and any(
                tid in event["track_ids"] and abs(event["frame_start"] - row["frame_index"]) <= self.tracker.fps / 4
                for event in self.tracker.events
            ):
                continue
            point = {
                "bbox": box, "confidence": det.confidence, "label": label,
                "field_x": round(det.field_x, 4), "field_y": round(det.field_y, 4),
                "match_ts": row["match_ts"], "track_id": tid, "reference_detector": True,
                **({"reference_faint": True} if faint else {}),
            }
            if duplicate is None:
                row["detections"].append(point)
            else:
                duplicate.update(point)
            recovered.append((tid, {**point, "frame_index": row["frame_index"], "video_ts": row["video_ts"]}))
        return recovered

    def _corroborate_reference_box(self, frame, candidate):
        """Confirm a peer-only bumper with two fresh readings on the original frame."""
        height, width = frame.shape[:2]
        a, b, c, d = candidate["bbox"]
        cx, cy = (a + c) / 2, (b + d) / 2
        readings = []
        minimum = max(0.5, self.confidence)
        for scale, flipped in ((0.37, False), (0.265, True)):
            x1, x2 = max(0, round(cx - scale * width)), min(width, round(cx + scale * width))
            y1, y2 = max(0, round(cy - scale * height)), min(height, round(cy + scale * height))
            crop = frame[y1:y2, x1:x2]
            if min(crop.shape[:2]) < 16:
                return None
            image = cv2.flip(crop, 1) if flipped else crop
            matching = []
            for det in self._detect(image, 0, 0, minimum):
                if det.label != candidate["label"] or det.confidence < minimum:
                    continue
                x, y, u, v = det.bbox
                det.bbox = (x2 - u, y1 + y, x2 - x, y1 + v) if flipped else (x1 + x, y1 + y, x1 + u, y1 + v)
                if _iou(det.bbox, candidate["bbox"]) >= 0.5:
                    matching.append(det)
            if len(matching) != 1:
                return None
            readings.append(matching[0])
        first, second = readings
        if max(first.confidence, second.confidence) < 0.65 or _iou(first.bbox, second.bbox) < 0.65:
            return None
        return max(readings, key=lambda det: det.confidence)

    def recover_unassigned_runs(self, frames: list[dict]) -> list[tuple[int, dict]]:
        """Link saved main-view detections backwards from a stable track return."""
        if not self.uses_bumper_boxes or self.homography is None:
            return []

        def projected(det):
            return not det.get("view_id") and None not in (det["field_x"], det["field_y"])

        def separation(a, b):
            return math.hypot(a["field_x"] - b["field_x"], a["field_y"] - b["field_y"])

        def continuous(a, b):
            distance = separation(a, b)
            return distance <= 0.085 and (distance <= 0.04 or _iou(a["bbox"], b["bbox"]) >= 0.12)

        ambiguous = defaultdict(list)
        for event in self.tracker.events:
            details = event["components"]
            returns = [details] if event["event_type"] == "recovery" else details.get("recoveries", [])
            for recovery in returns:
                if recovery.get("n_candidates"):
                    ambiguous[recovery["recovered"]].append((event["frame_start"], event["frame_end"]))
        first_frame = {}
        for row in frames:
            for det in row["detections"]:
                if det["track_id"] is not None:
                    first_frame.setdefault(det["track_id"], row["frame_index"])

        minimum = max(0.65, self.tracker.high_confidence)
        runs = []
        for index in range(1, len(frames) - 1):
            row = frames[index]
            continued = {
                det["track_id"]: det for det in frames[index + 1]["detections"]
                if det["track_id"] is not None and projected(det)
                and det["confidence"] >= self.tracker.high_confidence
            }
            if frames[index + 1]["video_ts"] - row["video_ts"] > 0.3:
                continue
            for anchor in row["detections"]:
                tid, color = anchor["track_id"], anchor["label"]
                later = continued.get(tid)
                if (later is None or later["label"] != color or not projected(anchor)
                        or anchor["confidence"] < minimum or not continuous(anchor, later)
                        or any(lo <= row["frame_index"] <= hi for lo, hi in ambiguous[tid])):
                    continue
                peers = {det["track_id"] for det in row["detections"] if det["label"] == color
                         and det["track_id"] is not None and projected(det)}
                if len(peers) != 3:
                    continue
                path = []
                last = anchor
                for prior_index in range(index - 1, -1, -1):
                    prior = frames[prior_index]
                    if (prior["match_ts"] is None or prior["match_ts"] < OPENING_LINEUP_SECONDS
                            or prior["frame_index"] < first_frame[tid]
                            or row["video_ts"] - prior["video_ts"] > 2.5
                            or frames[prior_index + 1]["video_ts"] - prior["video_ts"] > 0.3):
                        break
                    tracked = [det for det in prior["detections"] if det["track_id"] is not None]
                    if any(det["track_id"] == tid for det in tracked):
                        break
                    candidates = [
                        det for det in prior["detections"]
                        if det["track_id"] is None and det["label"] == color
                        and det["confidence"] >= minimum and projected(det) and continuous(det, last)
                        and not any(_iou(det["bbox"], other["bbox"]) >= 0.35 or (
                            other["label"] == color and projected(other) and separation(det, other) <= 0.055
                        ) for other in tracked)
                    ]
                    if len(candidates) != 1:
                        break
                    last, = candidates
                    path.append((prior_index, last))
                if len(path) >= 3 and row["video_ts"] - frames[path[-1][0]]["video_ts"] >= 0.4:
                    runs.append((tid, path))

        # Resolve every claim against the original observations before making
        # any edits. Two possible returns must not claim the same box.
        claims = Counter(id(det) for _, path in runs for _, det in path)
        recovered = []
        for tid, path in runs:
            if any(claims[id(det)] != 1 for _, det in path):
                continue
            for index, det in reversed(path):
                det["track_id"] = tid
                row = frames[index]
                recovered.append((tid, {**det, "frame_index": row["frame_index"], "video_ts": row["video_ts"]}))
        return recovered

    def recover_early_returns(self, frames: list[dict]) -> list[tuple[int, dict]]:
        """Persist an early measured reappearance on the new side of its identity cut."""
        if not self.uses_bumper_boxes or self.homography is None:
            return []
        indices = {row["frame_index"]: index for index, row in enumerate(frames)}
        events = self.tracker.events
        proposals = defaultdict(list)
        for event in events:
            details = event["components"]
            if event["event_type"] != "recovery" or details.get("n_candidates", 0) != 2:
                continue
            return_frame = event["frame_start"]
            index = indices.get(return_frame)
            if index is None or not 2 <= index < len(frames) - 1:
                continue
            previous, current, following = frames[index - 1:index + 2]
            if (previous["match_ts"] is None or previous["match_ts"] < OPENING_LINEUP_SECONDS
                    or current["video_ts"] - previous["video_ts"] > 0.3
                    or following["video_ts"] - current["video_ts"] > 0.3):
                continue
            tid = details["recovered"]
            anchors = [
                next((det for det in row["detections"] if det["track_id"] == tid), None)
                for row in (current, following)
            ]
            if (any(det is None or det.get("view_id") or None in (det["field_x"], det["field_y"])
                    for det in anchors) or anchors[-1]["confidence"] < max(0.55, self.tracker.high_confidence)):
                continue
            color = anchors[0]["label"]
            if anchors[-1]["label"] != color or any(
                det["label"] == color and det["track_id"] is not None
                for row in frames[index - 2:index] for det in row["detections"]
            ):
                continue
            candidates = [
                det for det in previous["detections"]
                if det["label"] == color and det["track_id"] is None and not det.get("view_id")
                and det["confidence"] >= max(0.45, self.tracker.high_confidence * 0.9)
                and None not in (det["field_x"], det["field_y"])
                and all(_iou(det["bbox"], anchor["bbox"]) >= 0.65
                        and math.hypot(det["field_x"] - anchor["field_x"], det["field_y"] - anchor["field_y"]) <= 0.04
                        for anchor in anchors)
                and not any(other["track_id"] is not None and _iou(det["bbox"], other["bbox"]) >= 0.35
                            for other in previous["detections"])
            ]
            if len(candidates) != 1 or any(
                other is not event and other["frame_start"] <= return_frame
                and other["frame_end"] >= previous["frame_index"]
                and set(event["track_ids"]).intersection(other["track_ids"])
                for other in events
            ):
                continue
            proposals[index, color].append((event, candidates[0]))

        recovered = []
        for (index, _), proposals_at_frame in proposals.items():
            if len(proposals_at_frame) != 1:
                continue
            event, det = proposals_at_frame[0]
            previous = frames[index - 1]
            frame_index = previous["frame_index"]
            details = event["components"]
            tid = details["recovered"]
            # Move the boundary as well as the detection. Otherwise the point
            # would inherit the slot's prior identity across a possible swap.
            details["original_return_frame"] = event["frame_start"]
            event["frame_start"] = event["frame_end"] = frame_index
            det["track_id"] = tid
            recovered.append((tid, {**det, "frame_index": frame_index, "video_ts": previous["video_ts"]}))
        return recovered

    def recover_bracketed_bumpers(
        self, frames: list[dict], read_frame: Callable[[int], np.ndarray | None],
        ensure_active: Callable[[], None],
        *, max_width: int | None = None,
    ) -> list[tuple[int, dict]]:
        """Re-detect real bumpers inside short gaps bounded by the same track."""
        if not self.uses_bumper_boxes or self.homography is None:
            return []
        ambiguous_returns = {
            (event["frame_start"], event["components"]["recovered"])
            for event in self.tracker.events
            if event["event_type"] == "recovery" and event["components"].get("n_candidates", 0) > 1
        }
        anchors = {}
        requests = defaultdict(dict)
        for index, frame in enumerate(frames):
            for det in frame["detections"]:
                tid = det["track_id"]
                if tid is None:
                    continue
                previous = anchors.get(tid)
                anchors[tid] = index, det
                if previous is None:
                    continue
                start, before = previous
                elapsed = frame["video_ts"] - frames[start]["video_ts"]
                if (index - start < 2 or not 0 < elapsed <= 2.0
                        or det.get("view_id") or before.get("view_id")
                        or det["label"] != before["label"]):
                    continue
                weakest = min(det["confidence"], before["confidence"])
                strongest = max(det["confidence"], before["confidence"])
                field_before = (before.get("field_x"), before.get("field_y"))
                field_after = (det.get("field_x"), det.get("field_y"))
                projected = None not in (*field_before, *field_after)
                ambiguous = (frame["frame_index"], tid) in ambiguous_returns
                faint = False
                if weakest < self.BUMPER_TILE_CONFIDENCE:
                    if (index - start != 2 or elapsed > 0.5 or not projected or ambiguous
                            or weakest < 0.18 or strongest < self.tracker.high_confidence * 0.9
                            or math.dist(field_before, field_after) > 0.12):
                        continue
                    # Two observed alliance partners rule out a choice of slots
                    # even though one of the surrounding readings was faint.
                    peers = {
                        other["track_id"] for other in frames[start + 1]["detections"]
                        if other["track_id"] is not None and other["label"] == det["label"]
                        and other["confidence"] >= self.tracker.high_confidence and not other.get("view_id")
                        and other.get("field_x") is not None and other.get("field_y") is not None
                    }
                    if len(peers) != 2:
                        continue
                    faint = True
                native = not faint and elapsed <= 1.5 and strongest >= self.tracker.high_confidence
                strong = weakest >= self.tracker.high_confidence
                can_mirror = not faint and round(elapsed, 3) <= 0.8 and projected
                near_return = (elapsed > 1.5 and projected
                               and det["confidence"] >= self.tracker.high_confidence
                               and before["confidence"] >= self.tracker.high_confidence * 0.9
                               and not ambiguous)
                if not (native or can_mirror or near_return or faint):
                    continue
                left = np.asarray(before["bbox"])
                right = np.asarray(det["bbox"])
                for missing in range(start + 1, index):
                    match_ts = frames[missing]["match_ts"]
                    if near_return and frame["video_ts"] - frames[missing]["video_ts"] > 0.25:
                        continue
                    if match_ts is not None and match_ts >= OPENING_LINEUP_SECONDS:
                        fraction = (frames[missing]["video_ts"] - frames[start]["video_ts"]) / elapsed
                        field = (
                            tuple(a + (b - a) * fraction for a, b in zip(field_before, field_after))
                            if can_mirror or near_return or faint else None
                        )
                        requests[missing][tid] = _BumperGap(
                            det["label"], left + (right - left) * fraction, native, field, strong,
                            ambiguous, field_after if near_return else None, left if faint else None,
                        )

        recovered = []
        minimum = max(0.6, self.tracker.high_confidence)
        for index, expected in sorted(requests.items()):
            ensure_active()
            row = frames[index]
            frame = read_frame(row["frame_index"])
            if frame is None:
                continue
            height, width = frame.shape[:2]
            excluded = self._visible_static_bumpers(frame)
            accepted = []
            for tid, gap in expected.items():
                if not gap.native:
                    continue
                x1, y1, x2, y2 = gap.box
                cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
                radius = max(width * .05, 3 * max(x2 - x1, y2 - y1))
                x, y = max(0, round(cx - radius)), max(0, round(cy - radius))
                crop = frame[y:min(height, round(cy + radius)), x:min(width, round(cx + radius))]
                if min(crop.shape[:2]) < 16:
                    continue
                for det in self._detect(crop, x, y, minimum):
                    if det.label != gap.label or det.confidence < minimum:
                        continue
                    if self.section is not None:
                        left, top, right, bottom = self.section
                        px = (det.bbox[0] + det.bbox[2]) / (2 * width)
                        py = (det.bbox[1] + det.bbox[3]) / (2 * height)
                        if not (left <= px <= right and top <= py <= bottom):
                            continue
                    # A match must lie in exactly one of the same-alliance
                    # brackets, and cannot overlap an already observed robot.
                    compatible = [
                        slot for slot, anchor in expected.items()
                        if anchor.native and det.label == anchor.label and _iou(det.bbox, anchor.box) >= 0.25
                    ]
                    if (compatible != [tid] or not self._project(det, width, height, excluded=excluded)
                            or det.field_x is None):
                        continue
                    if any(
                        other["label"] == det.label and _iou(det.bbox, other["bbox"]) >= 0.35
                        for other in row["detections"] if other["track_id"] is not None
                    ):
                        continue
                    accepted.append((tid, det))
            resolved = {slot for slot, _ in accepted}
            if any(gap.mirror_position is not None and gap.faint_anchor is None and tid not in resolved
                   for tid, gap in expected.items()):
                accepted.extend(self._recover_mirrored_bumpers(
                    frame, expected, row["detections"], accepted, max_width, excluded=excluded,
                ))
            for tid, gap in expected.items():
                if gap.faint_anchor is not None:
                    det = self._recover_faint_bumper(frame, gap, row["detections"], max_width, excluded=excluded)
                    if det is not None and not any(self._bumper_overlap(det, other) for _, other in accepted):
                        accepted.append((tid, det))
            counts = Counter(tid for tid, _ in accepted)
            for tid, det in accepted:
                if counts[tid] != 1:
                    continue
                # Corroborating a faint box confirms the bumper, but local
                # continuity cannot verify the slot's existing team assignment.
                gap = expected[tid]
                unassigned = gap.faint_anchor is not None or (tid not in resolved and gap.ambiguous_return)
                track_id = None if unassigned else tid
                result = {
                    "bbox": [round(v, 1) for v in det.bbox],
                    "confidence": round(det.confidence, 4),
                    "label": det.label,
                    "field_x": round(det.field_x, 4),
                    "field_y": round(det.field_y, 4),
                    "match_ts": row["match_ts"],
                    "track_id": track_id,
                }
                row["detections"][:] = [
                    other for other in row["detections"]
                    if other["track_id"] is not None or other["label"] != det.label
                    or _iou(det.bbox, other["bbox"]) < 0.35
                ] + [result]
                if track_id is not None:
                    recovered.append((tid, {**result, "frame_index": row["frame_index"], "video_ts": row["video_ts"]}))
                elif gap.faint_anchor is not None:
                    self.faint_bumper_candidates[row["frame_index"], tid] = result
        return recovered

    def _recover_faint_bumper(
        self, frame: np.ndarray, gap: _BumperGap, observations: list[dict], max_width: int | None,
        *, excluded: tuple[StaticBumper, ...],
    ) -> Detection | None:
        """Try two brightened crops around the last observed bumper."""
        height, width = frame.shape[:2]
        a, b, c, d = gap.faint_anchor
        cx, cy = (a + c) / 2, (b + d) / 2
        radius_x = max(24, 8 * (c - a))
        left, right = max(0, round(cx - radius_x)), min(width, round(cx + radius_x))
        lut = np.round(255 * (np.arange(256) / 255) ** 0.67).astype(np.uint8)
        matches = []
        previous_bounds = None
        for height_factor, confidence in ((2, 0.30), (3, self.BUMPER_TILE_CONFIDENCE)):
            radius_y = max(22, height_factor * (d - b))
            top, bottom = max(0, round(cy - radius_y)), min(height, round(cy + radius_y))
            if (top, bottom) == previous_bounds:
                return None
            previous_bounds = (top, bottom)
            crop = frame[top:bottom, left:right]
            if min(crop.shape[:2]) < 16:
                return None
            found = []
            for det in self._detect(cv2.LUT(crop, lut), left, top, confidence, max_width):
                if det.label != gap.label or det.confidence < confidence or _iou(det.bbox, gap.box) < 0.4:
                    continue
                x1, y1, x2, y2 = det.bbox
                if self.section is not None:
                    x_min, y_min, x_max, y_max = self.section
                    if not (x_min <= (x1 + x2) / (2 * width) <= x_max
                            and y_min <= (y1 + y2) / (2 * height) <= y_max):
                        continue
                if (not self._project(det, width, height, excluded=excluded) or det.field_x is None
                        or math.dist((det.field_x, det.field_y), gap.mirror_position) > 0.04):
                    continue
                if any(other["track_id"] is not None and (
                    _iou(det.bbox, other["bbox"]) >= 0.35
                    or (other["label"] == det.label
                        and None not in (other.get("field_x"), other.get("field_y"))
                        and math.dist((det.field_x, det.field_y), (other["field_x"], other["field_y"])) <= 0.032)
                ) for other in observations):
                    continue
                found.append(det)
            if len(found) != 1:
                return None
            matches.append(found[0])
        primary, support = matches
        return primary if _iou(primary.bbox, support.bbox) >= 0.60 else None

    def _recover_mirrored_bumpers(
        self, frame: np.ndarray, expected: dict[int, _BumperGap], observations: list[dict],
        accepted: list[tuple[int, Detection]], max_width: int | None,
        *, excluded: tuple[StaticBumper, ...],
    ) -> list[tuple[int, Detection]]:
        """Recover projected gaps from a horizontal flip, corroborating weak reads."""
        height, width = frame.shape[:2]
        view, x, y = crop_to_section(frame, self.section)
        view_width = view.shape[1]
        resolved = {tid for tid, _ in accepted}
        active = [other for other in observations if other["track_id"] is not None]
        tiles = {}

        def detect(image, left, top):
            detections = self._detect(cv2.flip(image, 1), 0, 0, self.BUMPER_TILE_CONFIDENCE, max_width)
            right = left + image.shape[1]
            for det in detections:
                a, b, c, d = det.bbox
                det.bbox = (right - c, top + b, right - a, top + d)
            return detections

        def compatible(det, min_overlap, *, late_return=False):
            if (det.confidence < self.BUMPER_TILE_CONFIDENCE
                    or not self._project(det, width, height, excluded=excluded)
                    or det.field_x is None):
                return []
            if any(
                other["label"] == det.label and (
                    _iou(det.bbox, other["bbox"]) >= 0.35
                    or (None not in (other["field_x"], other["field_y"])
                        and math.dist((det.field_x, det.field_y), (other["field_x"], other["field_y"])) <= 0.032)
                ) for other in active
            ):
                return []
            return [
                tid for tid, gap in expected.items()
                if gap.label == det.label and gap.mirror_position is not None and gap.faint_anchor is None
                and (gap.return_position is not None) == late_return
                and math.dist((det.field_x, det.field_y), gap.mirror_position) <= 0.075
                and _iou(det.bbox, gap.box) >= min_overlap
            ]

        tile_width = round(view_width * self.BUMPER_TILE_COVERAGE)

        def tile_at(offset):
            if offset not in tiles:
                tiles[offset] = detect(view[:, offset:offset + tile_width], x + offset, y)
            return tiles[offset]

        def tile_for(center):
            return tile_at(0 if center < x + view_width / 2 else view_width - tile_width)

        recovered = []
        short_gaps = any(
            gap.mirror_position is not None and gap.return_position is None and gap.faint_anchor is None
            and tid not in resolved
            for tid, gap in expected.items()
        )
        for det in detect(view, x, y) if short_gaps else ():
            matches = compatible(det, 0.25)
            if len(matches) != 1:
                continue
            tid, = matches
            gap = expected[tid]
            if tid in resolved:
                continue
            if (gap.strong_endpoints and det.confidence >= self.tracker.high_confidence * 0.9
                    and math.dist((det.field_x, det.field_y), gap.mirror_position) <= 0.035
                    and _iou(det.bbox, gap.box) >= 0.4):
                recovered.append((tid, det))
                continue
            center_x = (det.bbox[0] + det.bbox[2]) / 2
            if any(other.label == det.label and other.confidence >= self.BUMPER_TILE_CONFIDENCE
                   and _iou(det.bbox, other.bbox) >= 0.55 for other in tile_for(center_x)):
                recovered.append((tid, det))

        # A bumper can be too small in the complete view even after mirroring.
        # Use two closer crops only where both ends already anchor the gap.
        resolved.update(tid for tid, _ in recovered)
        for tid, gap in expected.items():
            if (tid in resolved or not gap.strong_endpoints or gap.mirror_position is None
                    or gap.return_position is not None):
                continue
            a, b, c, d = gap.box
            cx, cy = (a + c) / 2, (b + d) / 2
            support = [det for det in tile_for(cx) if compatible(det, 0.18) == [tid]]
            if not support:
                continue
            radius = max(width * 0.05, 4.5 * max(c - a, d - b))
            left, top = max(0, round(cx - radius)), max(0, round(cy - radius))
            crop = frame[top:min(height, round(cy + radius)), left:min(width, round(cx + radius))]
            if min(crop.shape[:2]) < 16:
                continue
            for det in detect(crop, left, top):
                px = (det.bbox[0] + det.bbox[2]) / 2
                py = (det.bbox[1] + det.bbox[3]) / 2
                if (x <= px < x + view_width and y <= py < y + view.shape[0]
                        and compatible(det, 0.25) == [tid]
                        and any(_iou(det.bbox, other.bbox) >= 0.55 for other in support)):
                    recovered.append((tid, det))

        # At the end of a longer occlusion, recover only a bumper seen in two
        # new views that is already close to the next established observation.
        for tid, gap in expected.items():
            if gap.return_position is None:
                continue
            a, b, c, d = gap.box
            cx, cy = (a + c) / 2, (b + d) / 2
            offset = min(
                (0, (view_width - tile_width) // 2, view_width - tile_width),
                key=lambda left: abs(x + left + tile_width / 2 - cx),
            )
            support = [det for det in tile_at(offset) if compatible(det, 0.2, late_return=True) == [tid]]
            if not support:
                continue
            radius = max(width * 0.05, 4 * max(c - a, d - b))
            left, top = max(0, round(cx - radius)), max(0, round(cy - radius))
            crop = frame[top:min(height, round(cy + radius)), left:min(width, round(cx + radius))]
            if min(crop.shape[:2]) < 16:
                continue
            for det in self._detect(crop, left, top, self.BUMPER_TILE_CONFIDENCE, max_width):
                px = (det.bbox[0] + det.bbox[2]) / 2
                py = (det.bbox[1] + det.bbox[3]) / 2
                if (x <= px < x + view_width and y <= py < y + view.shape[0]
                        and compatible(det, 0.35, late_return=True) == [tid]
                        and math.dist((det.field_x, det.field_y), gap.return_position) <= 0.10
                        and not any(self._bumper_overlap(det, other) for _, other in (*accepted, *recovered))
                        and any(_iou(det.bbox, other.bbox) >= 0.4
                                and math.dist((det.field_x, det.field_y), (other.field_x, other.field_y)) <= 0.032
                                for other in support)):
                    recovered.append((tid, det))
        return recovered

    def save_tracks(self, job_id: str, match_key: str | None = None) -> int:
        """Persist accumulated tracks + points; replaces any prior tracks for the job.

        Also replaces the Phase-1 identity artifacts (track_events, track_segments,
        identity_evidence) and re-runs the identity solver. This method is shared
        by live finalize and the refine pass, so it must fully replace those rows.
        """
        stations: dict[tuple[str, int], str] = {}
        if match_key:
            for row in rows(
                "SELECT alliance, station, team_key FROM match_alliances WHERE match_key = ?",
                (match_key,),
            ):
                stations[(row["alliance"], int(row["station"]))] = row["team_key"]
        # flush any conflict episode still open at the last processed frame
        last_frame = max(
            (data.get("end_frame", data["start_frame"]) for data in self.track_data.values()),
            default=0,
        )
        self.tracker.finalize_events(last_frame)
        tid_map, trusted_station_ids = self._station_assignment()
        now = utcnow()
        with tx() as conn:
            manual_pins = self._snapshot_manual_pins(conn, job_id)
            old = [r["track_id"] for r in conn.execute(
                "SELECT track_id FROM tracks WHERE job_id = ?", (job_id,)).fetchall()]
            for tid in old:
                conn.execute("DELETE FROM track_points WHERE track_id = ?", (tid,))
            conn.execute("DELETE FROM tracks WHERE job_id = ?", (job_id,))
            # Phase-1 identity artifacts are fully regenerated on every re-save
            # (segment boundaries move when tracks change, so stale rows — manual
            # evidence included — no longer resolve and are dropped). Clusters
            # must be cleared in the same generation boundary: event ids are
            # deterministic (job_ev0, job_ev1, ...), so retaining an old terminal
            # cluster could otherwise dismiss an unrelated newly-generated event.
            conn.execute("DELETE FROM review_clusters WHERE job_id = ?", (job_id,))
            conn.execute("DELETE FROM track_events WHERE job_id = ?", (job_id,))
            conn.execute("DELETE FROM track_segments WHERE job_id = ?", (job_id,))
            conn.execute("DELETE FROM identity_evidence WHERE job_id = ?", (job_id,))
            conn.execute("DELETE FROM identity_event_evidence WHERE job_id = ?", (job_id,))
            for provisional_tid, data in sorted(self.track_data.items()):
                tid = tid_map[provisional_tid]
                # lost episodes = sampled-frame gaps noticeably larger than the norm
                frames = [p["frame_index"] for p in data["points"]]
                gaps = [b - a for a, b in zip(frames, frames[1:])]
                typical = sorted(gaps)[len(gaps) // 2] if gaps else 1
                data["lost_count"] = sum(1 for g in gaps if g > typical * 3)
                alliance = "red" if tid <= 3 else "blue"
                station = ((tid - 1) % 3) + 1
                full_id = f"{job_id}_{tid}"
                conn.execute(
                    """
                    INSERT INTO tracks
                      (track_id, job_id, match_key, team_key, alliance, station,
                       start_frame, end_frame, lost_count, reacquired_count, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        full_id, job_id, match_key,
                        stations.get((alliance, station)) if tid in trusted_station_ids else None,
                        alliance, station,
                        data["start_frame"], data.get("end_frame", data["start_frame"]),
                        data["lost_count"], data["reacquired_count"], now,
                    ),
                )
                conn.executemany(
                    """
                    INSERT INTO track_points
                      (track_id, frame_index, video_ts, match_ts, bbox_json, field_x, field_y, confidence)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (full_id, p["frame_index"], p["video_ts"], p.get("match_ts"), dumps(p["bbox"]),
                         p["field_x"], p["field_y"], p["confidence"])
                        for p in data["points"]
                    ],
                )
            self._save_identity(
                conn, job_id, stations, now, tid_map=tid_map,
                trusted_station_ids=trusted_station_ids,
            )
            self._restore_manual_pins(conn, job_id, manual_pins, now)

        # Review crops are generation-scoped just like their clusters. Remove
        # the previous generation after the DB replacement commits; the evidence
        # pass will rebuild them, or leave the directory absent when no review is
        # needed, instead of exposing stale images under reused cluster ids.
        shutil.rmtree(settings.output_dir / f"{job_id}_crops", ignore_errors=True)
        try:
            solve_job(job_id)
        except Exception as exc:
            # a solver bug must never break match finalize/refine — tracks are
            # already saved; identity can be re-solved later via the API
            try:
                append_log(job_id, "warn", f"Identity solver failed: {exc}")
            except Exception:
                pass  # logging is best-effort (it needs a DB write itself)
        return len(self.track_data)

    def _station_assignment(self) -> tuple[dict[int, int], set[int]]:
        """Map provisional tracker ids to station-coded ids from the lineup.

        ByteTrack still needs compact alliance-scoped ids while processing, but
        those ids are deliberately provisional.  We jointly rank every robot's
        median vertical position over the opening window before persisting the
        station/team prior.  A prior is trusted only when all three robots were
        observed at least twice in that window.
        """
        mapping = {tid: tid for tid in self.track_data}
        trusted: set[int] = set()
        points_by_track = {
            tid: [p for p in data["points"] if p.get("view_id") is None]
            for tid, data in self.track_data.items()
        }
        first_video_ts = min((float(p["video_ts"]) for ps in points_by_track.values() for p in ps), default=None)
        if first_video_ts is None:
            return mapping, trusted

        for alliance, final_ids, reverse in (
            ("red", [1, 2, 3], False),
            ("blue", [4, 5, 6], True),
        ):
            provisional_ids = sorted(
                tid for tid in self.track_data
                if (tid <= 3) == (alliance == "red")
            )
            observations: dict[int, list[float]] = {}
            for tid in provisional_ids:
                opening = []
                points = points_by_track[tid]
                if not points:
                    continue
                for point in points:
                    relative_ts = point.get("match_ts")
                    if relative_ts is None:
                        relative_ts = float(point["video_ts"]) - first_video_ts
                    if 0 <= float(relative_ts) <= self.STATION_LINEUP_SECONDS:
                        bbox = point["bbox"]
                        opening.append((float(bbox[1]) + float(bbox[3])) / 2.0)
                # A late/brief detection still participates in the joint order,
                # but it does not make the resulting team prior authoritative.
                if not opening:
                    opening = [
                        (float(p["bbox"][1]) + float(p["bbox"][3])) / 2.0
                        for p in points[:3]
                    ]
                observations[tid] = opening

            ordered = sorted(
                observations,
                key=lambda tid: (float(np.median(observations[tid])), tid),
                reverse=reverse,
            )
            side_only = [tid for tid in provisional_ids if tid not in observations]
            for provisional_tid, final_tid in zip(ordered + side_only, final_ids):
                mapping[provisional_tid] = final_tid
            if len(ordered) == 3 and all(len(observations[tid]) >= 2 for tid in ordered):
                trusted.update(final_ids)
        return mapping, trusted

    @staticmethod
    def _snapshot_manual_pins(conn, job_id: str) -> list[dict]:
        return [
            dict(row)
            for row in conn.execute(
                """
                SELECT ie.team_key, ie.weight, ie.details_json, ie.created_at,
                       ts.track_id, ts.start_frame, ts.end_frame
                FROM identity_evidence ie
                JOIN track_segments ts ON ts.segment_id = ie.segment_id
                WHERE ie.job_id = ? AND ie.source = 'manual'
                ORDER BY ie.created_at
                """,
                (job_id,),
            ).fetchall()
        ]

    @staticmethod
    def _restore_manual_pins(conn, job_id: str, pins: list[dict], now: str) -> None:
        """Remap human answers onto the closest regenerated segment."""
        for index, pin in enumerate(pins):
            try:
                tid = int(str(pin["track_id"]).rsplit("_", 1)[1])
            except (TypeError, ValueError, IndexError):
                continue
            candidates = conn.execute(
                """
                SELECT segment_id, start_frame, end_frame
                FROM track_segments WHERE job_id = ? AND track_id = ?
                """,
                (job_id, f"{job_id}_{tid}"),
            ).fetchall()
            if not candidates:
                continue
            old_start = int(pin["start_frame"] or 0)
            old_end = int(pin["end_frame"] if pin["end_frame"] is not None else old_start)

            def rank(segment) -> tuple[int, float]:
                start = int(segment["start_frame"] or 0)
                end = int(segment["end_frame"] if segment["end_frame"] is not None else start)
                overlap = max(0, min(old_end, end) - max(old_start, start) + 1)
                midpoint_distance = abs((old_start + old_end) - (start + end)) / 2.0
                return overlap, -midpoint_distance

            target = max(candidates, key=rank)
            conn.execute(
                """
                INSERT INTO identity_evidence
                  (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)
                VALUES (?, ?, ?, ?, 'manual', ?, ?, ?)
                ON CONFLICT(job_id, segment_id) WHERE source = 'manual'
                DO UPDATE SET team_key = excluded.team_key, weight = excluded.weight,
                              details_json = excluded.details_json, created_at = excluded.created_at
                """,
                (
                    f"{job_id}_manual_restored_{index}_{uuid4().hex[:6]}", job_id,
                    target["segment_id"], pin["team_key"], pin["weight"],
                    pin["details_json"], pin["created_at"] or now,
                ),
            )

    @staticmethod
    def _remap_events(events: list[dict], tid_map: dict[int, int]) -> list[dict]:
        remapped = deepcopy(events)
        for event in remapped:
            event["track_ids"] = sorted(tid_map.get(tid, tid) for tid in event["track_ids"])
            details = event.get("components") or {}
            if isinstance(details.get("recovered"), int):
                details["recovered"] = tid_map.get(details["recovered"], details["recovered"])
            if isinstance(details.get("candidates"), list):
                details["candidates"] = sorted(
                    tid_map.get(tid, tid) for tid in details["candidates"]
                )
            for recovery in details.get("recoveries", []):
                if isinstance(recovery.get("recovered"), int):
                    recovery["recovered"] = tid_map.get(
                        recovery["recovered"], recovery["recovered"]
                    )
                if isinstance(recovery.get("candidates"), list):
                    recovery["candidates"] = sorted(
                        tid_map.get(tid, tid) for tid in recovery["candidates"]
                    )
        return remapped

    def _save_identity(
        self, conn, job_id: str, stations: dict, now: str,
        *, tid_map: dict[int, int], trusted_station_ids: set[int],
    ) -> None:
        """Persist Phase-1 identity artifacts: risk events, per-track segments cut
        at every involving event, and one 'prior' evidence row per first segment."""
        side_events = self.side_assignments.events if self.side_assignments is not None else []
        events = self._remap_events(self.tracker.events + side_events, tid_map)
        # frame_index → video_ts, shared across tracks (sampling is global)
        ts_by_frame: dict[int, float] = {}
        for data in self.track_data.values():
            for p in data["points"]:
                ts_by_frame.setdefault(p["frame_index"], p["video_ts"])

        def ts_for(frame: int) -> float | None:
            if frame in ts_by_frame:
                return ts_by_frame[frame]
            if not ts_by_frame:
                return None
            # nearest recorded frame's ts (events land on processed frames)
            nearest = min(ts_by_frame, key=lambda f: abs(f - frame))
            return ts_by_frame[nearest]

        # persist events; track which local ids each event cuts
        cuts_by_tid: dict[int, set[int]] = {tid_map[tid]: set() for tid in self.track_data}
        for n, ev in enumerate(events):
            event_id = f"{job_id}_ev{n}"
            conn.execute(
                """
                INSERT INTO track_events
                  (event_id, job_id, event_type, frame_start, frame_end,
                   video_ts_start, video_ts_end, track_ids_json, risk, details_json,
                   status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'auto', ?, ?)
                """,
                (
                    event_id, job_id, ev["event_type"], ev["frame_start"], ev["frame_end"],
                    ts_for(ev["frame_start"]), ts_for(ev["frame_end"]),
                    dumps(ev["track_ids"]), ev["risk"], dumps(ev["components"]), now, now,
                ),
            )
            for tid in ev["track_ids"]:
                if tid in cuts_by_tid:
                    cuts_by_tid[tid].add(ev["frame_start"])

        # Cut tracks at involving events and seed the lineup prior on the
        # segment containing the first main-camera observation.
        ev_seq = 0
        for provisional_tid, data in sorted(self.track_data.items(), key=lambda item: tid_map[item[0]]):
            tid = tid_map[provisional_tid]
            full_id = f"{job_id}_{tid}"
            start = data["start_frame"]
            end = data.get("end_frame", start)
            cuts = sorted(f for f in cuts_by_tid[tid] if start < f <= end)
            bounds = [start] + cuts + [end]
            alliance = "red" if tid <= 3 else "blue"
            station = ((tid - 1) % 3) + 1
            prior_team = stations.get((alliance, station))
            first_main = next((p["frame_index"] for p in data["points"] if p.get("view_id") is None), start)
            for s in range(len(bounds) - 1):
                seg_start = bounds[s]
                seg_end = bounds[s + 1] if s + 1 == len(bounds) - 1 else bounds[s + 1] - 1
                segment_id = f"{full_id}_s{s}"
                conn.execute(
                    """
                    INSERT INTO track_segments
                      (segment_id, job_id, track_id, start_frame, end_frame, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (segment_id, job_id, full_id, seg_start, seg_end, now),
                )
                if seg_start <= first_main <= seg_end and prior_team is not None and tid in trusted_station_ids:
                    conn.execute(
                        """
                        INSERT INTO identity_evidence
                          (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)
                        VALUES (?, ?, ?, ?, 'prior', 0.5, ?, ?)
                        """,
                        (f"{job_id}_ev_prior_{ev_seq}", job_id, segment_id, prior_team,
                         dumps({"station": station}), now),
                    )
                    ev_seq += 1


def write_job_outputs(
    job_id: str,
    frames: list[dict],
    video_width: int,
    video_height: int,
    source_fps: float,
    effective_fps: float,
    confidence: float,
    iou_threshold: float,
    total_detections: int,
    source_path: Path | None = None,
    match_start_video_ts: float | None = None,
    match_end_video_ts: float | None = None,
    match_duration_seconds: float | None = None,
    match_bounds_detection: dict[str, object] | None = None,
) -> dict[str, str]:
    """Write detections and a job-owned source-video link into data/outputs."""
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    detections_path = settings.output_dir / f"{job_id}_detections.json"
    detection_data = {
        "job_id": job_id,
        "video_path": str(source_path) if source_path else None,
        "video_width": video_width,
        "video_height": video_height,
        "source_fps": source_fps,
        "effective_fps": effective_fps,
        "frames_processed": len(frames),
        "total_detections": total_detections,
        "confidence_threshold": confidence,
        "iou_threshold": iou_threshold,
        "match_start_video_ts": match_start_video_ts,
        "match_end_video_ts": match_end_video_ts,
        "match_duration_seconds": match_duration_seconds,
        "match_bounds_detection": match_bounds_detection,
        "frames": frames,
    }
    with open(detections_path, "w") as f:
        json.dump(detection_data, f)

    out = {"detections_path": str(detections_path)}
    if source_path and source_path.exists():
        source_copy_path = settings.output_dir / f"{job_id}_source{source_path.suffix or '.mp4'}"
        source_copy_path.unlink(missing_ok=True)
        try:
            os.link(source_path, source_copy_path)
        except OSError:
            # Direct inference may point at another filesystem. Preserve
            # playback there, while normal uploads use a zero-copy hard link.
            shutil.copy2(source_path, source_copy_path)
        out["source_video_path"] = str(source_copy_path)
    return out


def run_video_inference(
    video_path: str,
    model_path: str | None = None,
    event_key: str | None = None,
    match_key: str | None = None,
    job_id: str | None = None,
    request_id: str | None = None,
    calibration_id: str | None = None,
    side_calibration_ids: list[str] | None = None,
    auto_calibrate: bool = False,
    confidence: float = 0.35,
    iou_threshold: float = 0.45,
    frame_stride: int = 1,
    max_fps: float | None = None,
    max_width: int | None = None,
    max_frames: int | None = None,
    detect_match_bounds: bool = False,
    match_duration_seconds: float = DEFAULT_MATCH_DURATION_SECONDS,
    manual_match_start_seconds: float | None = None,
    model_id: str = DEFAULT_DETECTOR,
    cancel_check: Callable[[], bool] | None = None,
    **_kwargs,
) -> dict[str, object]:
    source = Path(video_path).expanduser()
    if not source.exists():
        raise FileNotFoundError(f"video not found: {source}")
    model = Path(model_path).expanduser() if model_path else detector_path(model_id)
    if not model.exists():
        raise FileNotFoundError(f"model not found: {model}")

    job_id = job_id or f"job_{uuid4().hex[:12]}"
    now = utcnow()
    requested_max_fps = float(max_fps) if max_fps not in (None, 0) else None
    requested_max_width = int(max_width) if max_width not in (None, 0) else None
    resolved_match_duration = float(match_duration_seconds or DEFAULT_MATCH_DURATION_SECONDS)
    if not math.isfinite(resolved_match_duration) or resolved_match_duration <= 0:
        raise ValueError("match_duration_seconds must be greater than zero")
    if manual_match_start_seconds is not None and (
        not math.isfinite(manual_match_start_seconds) or manual_match_start_seconds < 0
    ):
        raise ValueError("match start must be a finite, non-negative video timestamp")
    side_views = load_side_views(calibration_id, side_calibration_ids)
    params = {
        "video_path": str(source),
        "model_path": str(model),
        "confidence": confidence,
        "iou_threshold": iou_threshold,
        "frame_stride": frame_stride,
        "max_fps": requested_max_fps,
        "max_width": requested_max_width,
        "max_frames": max_frames,
        "calibration_id": calibration_id,
        "calibration_mode": "existing" if calibration_id else "auto" if auto_calibrate else "none",
        **({"side_calibration_ids": side_calibration_ids} if side_views else {}),
        "detect_match_bounds": bool(detect_match_bounds),
        "manual_match_start_seconds": manual_match_start_seconds,
        "match_duration_seconds": resolved_match_duration,
    }
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO inference_jobs
              (job_id, request_id, event_key, match_key, model_id, status, progress, source_type, source_ref,
               params_json, started_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_id) DO UPDATE SET
              model_id=excluded.model_id,
              status='processing',
              progress=0,
              error=NULL,
              completed_at=NULL,
              started_at=excluded.started_at,
              updated_at=excluded.updated_at
            """,
            (
                job_id,
                request_id,
                event_key,
                match_key,
                model_id,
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

    def ensure_active() -> None:
        if cancel_check is not None and cancel_check():
            raise InferenceCancelled("Inference cancelled")

    ensure_active()

    homography, section, camera_lens = load_camera_setup(calibration_id)
    cap = cv2.VideoCapture(str(source))
    if not cap.isOpened():
        raise RuntimeError(f"could not open video: {source}")

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    target_fps = requested_max_fps if requested_max_fps and requested_max_fps > 0 else None
    sample_interval = max(1.0, fps / target_fps) if target_fps else float(max(1, frame_stride))
    effective_fps = fps / sample_interval if fps else (target_fps or 0)
    match_start_video_ts: float | None = None
    match_end_video_ts: float | None = None
    match_start_frame = 0
    match_end_frame: int | None = None
    bounds_metadata: dict[str, object] | None = None
    match_year = (match_key or event_key or "")[:4]

    with tx() as conn:
        duration = total_frames / fps if fps and total_frames else 0
        params.update({
            "source_fps": fps,
            "effective_fps": effective_fps,
            "total_frames": total_frames,
            "duration_seconds": duration,
        })
        conn.execute(
            "UPDATE inference_jobs SET params_json = ?, updated_at = ? WHERE job_id = ?",
            (dumps(params), utcnow(), job_id),
        )
        _append_job_log(conn, job_id, "ok", f"Video ready: {total_frames:,} frames at {fps:.2f} fps ({duration:.1f}s)")
        if target_fps:
            _append_job_log(conn, job_id, "info", f"FPS cap set to {target_fps:g} fps; sampling about {effective_fps:.2f} fps")
        if requested_max_width:
            _append_job_log(conn, job_id, "info", f"Working resolution cap set to {requested_max_width}px wide")
        if calibration_id:
            if homography is not None:
                _append_job_log(conn, job_id, "ok", f"Calibration {calibration_id} loaded — projecting detections to field coordinates")
            else:
                _append_job_log(conn, job_id, "warn", f"Calibration {calibration_id} has no usable homography — top-down disabled for this job")
            if section is not None:
                _append_job_log(conn, job_id, "info", "Detection limited to the calibration's section of interest")

    if manual_match_start_seconds is not None:
        duration = total_frames / fps if total_frames else 0
        if duration and manual_match_start_seconds >= duration:
            cap.release()
            raise ValueError("match start must be within the source video")
        match_start_frame = math.ceil(manual_match_start_seconds * fps - 1e-9)
        if total_frames and match_start_frame >= total_frames:
            cap.release()
            raise ValueError("no source frame remains at the selected match start")
        match_start_video_ts = match_start_frame / fps
        match_end_video_ts = match_start_video_ts + resolved_match_duration
        if duration:
            match_end_video_ts = min(match_end_video_ts, duration)
        match_end_frame = math.ceil(match_end_video_ts * fps - 1e-9) - 1
        append_log(job_id, "ok", f"Using manual match start at {match_start_video_ts:.3f}s")
    elif detect_match_bounds:
        with tx() as conn:
            _append_job_log(conn, job_id, "info", "Detecting the official match-start icon")
        try:
            bounds = detect_official_match_bounds(
                source,
                fps=fps,
                total_frames=total_frames,
                match_duration_seconds=resolved_match_duration,
            )
        except Exception as exc:
            cap.release()
            error = f"Official match start could not be detected: {exc}. {MATCH_BOUND_RETRY_HINT}"
            params["match_bounds_detection"] = None
            params["match_bounds_detection_error"] = str(exc)
            with tx() as conn:
                conn.execute(
                    """
                    UPDATE inference_jobs
                    SET status = 'failed', error = ?, params_json = ?, updated_at = ?
                    WHERE job_id = ?
                    """,
                    (error, dumps(params), utcnow(), job_id),
                )
                _append_job_log(conn, job_id, "err", error)
            raise RuntimeError(error) from exc

        bounds_metadata = bounds.to_dict()
        match_start_video_ts = float(bounds.start_video_ts)
        match_end_video_ts = float(bounds.end_video_ts) if bounds.end_video_ts is not None else None
        match_start_frame = int(bounds.start_frame)
        match_end_frame = int(bounds.end_frame) if bounds.end_frame is not None else None
        if match_year == "2026":
            try:
                clock_start = refine_autonomous_start(source, match_start_video_ts, ensure_active)
            except InferenceCancelled:
                cap.release()
                raise
            if clock_start is not None:
                match_start_frame = round(clock_start * fps)
                match_start_video_ts = match_start_frame / fps
                match_end_video_ts = match_start_video_ts + resolved_match_duration
                if total_frames:
                    match_end_video_ts = min(total_frames / fps, match_end_video_ts)
                match_end_frame = math.ceil(match_end_video_ts * fps - 1e-9) - 1
                bounds_metadata.update(start_frame=match_start_frame, end_frame=match_end_frame,
                                       start_video_ts=match_start_video_ts, end_video_ts=match_end_video_ts,
                                       start_method="scoreboard_clock", icon_start_video_ts=bounds.start_video_ts)
        params.update({
            "match_start_video_ts": match_start_video_ts,
            "match_end_video_ts": match_end_video_ts,
            "source_video_offset_seconds": match_start_video_ts,
            "match_bounds_detection": bounds_metadata,
        })
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET params_json = ?, updated_at = ? WHERE job_id = ?",
                (dumps(params), utcnow(), job_id),
            )
            _append_job_log(
                conn,
                job_id,
                "ok",
                f"Detected match start at {match_start_video_ts:.2f}s; processing through "
                f"{match_end_video_ts:.2f}s (confidence {bounds.confidence:.2f})",
            )

    if auto_calibrate and not calibration_id:
        append_log(job_id, "info", "Scanning the recording for field AprilTags")
        year = int(match_year) if match_year.isdigit() else 2026
        scan_start = match_start_video_ts or 0.
        scan_end = match_end_video_ts if match_end_video_ts is not None else min(
            total_frames / fps, scan_start + resolved_match_duration,
        )
        try:
            calibration = calibrate_recording(source, year, scan_start, scan_end, ensure_active)
        except InferenceCancelled:
            cap.release()
            raise
        except (RuntimeError, ValueError, cv2.error) as error:
            params["auto_calibration"] = {"reason": str(error)}
            append_log(job_id, "warn", f"Automatic field calibration unavailable. {error} Continuing with video tracks.")
        else:
            main = calibration["main"]
            homography, section, camera_lens = _camera_setup(main["fit"], main["section"])
            views = []
            for side in calibration["sides"]:
                matrix, area, lens = _camera_setup(side["fit"], side["section"])
                coverage = side["fit"].get("field_x_range")
                views.append(SideView(side["id"], matrix, area, lens, tuple(coverage) if coverage else None))
            side_views = tuple(views)
            params["auto_calibration"] = calibration
            append_log(job_id, "ok", f"Field calibrated from {len(main['tags'])} AprilTags with {len(side_views)} side views")
        with tx() as conn:
            conn.execute("UPDATE inference_jobs SET params_json = ?, updated_at = ? WHERE job_id = ?",
                         (dumps(params), utcnow(), job_id))

    # Model classes: 0 = Blue Robots, 1 = Red Robots. Match-bound detection is
    # deliberately completed first so a bad source fails before loading the
    # comparatively expensive ONNX session.
    try:
        adapter = get_model_adapter(model, labels=["blue", "red"], bumper_model=model_id in BUMPER_DETECTORS)
    except Exception:
        cap.release()
        raise
    next_sample_frame = float(match_start_frame)
    with tx() as conn:
        _append_job_log(conn, job_id, "info", f"Loading model {model.name}")
        _append_job_log(conn, job_id, "info", "Inference started")

    # fps drives the tracker's lost-track timeout, which is measured in source
    # frame indices — so it must be the source fps, not the sampled rate.
    pipeline = DetectionPipeline(
        adapter,
        confidence=confidence,
        iou_threshold=iou_threshold,
        homography=homography,
        camera_lens=camera_lens,
        fps=fps,
        section=section,
        side_views=side_views,
    )
    processed = 0
    last_logged_bucket = -1
    last_progress_write = 0.0
    all_frames: list[dict] = []

    try:
        if pipeline.uses_bumper_boxes and homography is not None and match_end_frame is not None:
            from .evidence import _ForwardReader

            scan_end = match_end_frame if max_frames is None else min(
                match_end_frame, math.ceil(match_start_frame + max_frames * sample_interval),
            )
            scan = cv2.VideoCapture(str(source))
            try:
                pipeline.scan_static_bumpers(
                    _ForwardReader(scan, fps).read_at, match_start_frame, scan_end, ensure_active,
                    max_width=requested_max_width,
                )
            finally:
                scan.release()
            if pipeline.static_bumpers:
                append_log(job_id, "info", f"Confirmed {len(pipeline.static_bumpers)} fixed field objects in the main view")
        if match_start_frame > 0:
            cap.set(cv2.CAP_PROP_POS_FRAMES, match_start_frame)
        frame_index = match_start_frame - 1
        progress_end_frame = match_end_frame
        if progress_end_frame is None and total_frames:
            progress_end_frame = total_frames - 1
        progress_span = max(1, (progress_end_frame or match_start_frame) - match_start_frame + 1)
        while True:
            ensure_active()
            if not cap.grab():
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

            # Advance the decoder on every source frame, but only convert the
            # sampled frames to pixels for the detector.
            ok, frame = cap.retrieve()
            if not ok:
                break
            video_ts = frame_index / fps if fps else 0.0
            match_ts = (
                max(0.0, video_ts - match_start_video_ts)
                if match_start_video_ts is not None
                else None
            )
            frame_dets = pipeline.process(
                frame,
                frame_index,
                video_ts,
                max_width=requested_max_width,
                match_ts=match_ts,
            )
            all_frames.append({
                "frame_index": frame_index,
                "video_ts": round(video_ts, 4),
                "match_ts": round(match_ts, 4) if match_ts is not None else None,
                "detections": frame_dets,
            })

            progress = min(0.99, (frame_index - match_start_frame + 1) / progress_span)
            bucket = int(progress * 10)
            progress_clock = time.monotonic()
            should_log = bucket > last_logged_bucket and (bucket > 0 or processed == 0)
            if should_log or progress_clock - last_progress_write >= 1.0:
                last_progress_write = progress_clock
                with tx() as conn:
                    conn.execute(
                        "UPDATE inference_jobs SET progress = ?, updated_at = ? WHERE job_id = ?",
                        (progress, utcnow(), job_id),
                    )
                    if should_log:
                        last_logged_bucket = bucket
                        _append_job_log(
                            conn,
                            job_id,
                            "info",
                            f"Processed frame {frame_index:,} / {total_frames:,}; {pipeline.total_detections:,} detections so far",
                        )
            processed += 1
        if pipeline.uses_bumper_boxes and homography is not None:
            from .evidence import _ForwardReader

            pipeline.tracker.finalize_events(max(
                (data["end_frame"] for data in pipeline.track_data.values()), default=0,
            ))
            recovered = pipeline.recover_bracketed_bumpers(
                all_frames, _ForwardReader(cap, fps).read_at, ensure_active, max_width=requested_max_width,
            )
            recovered_runs = pipeline.recover_unassigned_runs(all_frames)
            early_returns = pipeline.recover_early_returns(all_frames)
            pipeline.bumper_recovery["backward_linked"] = len(recovered_runs)
            pipeline.bumper_recovery["early_returns"] = len(early_returns)
            pipeline.bumper_recovery["bracketed"] = len(recovered)
            recovered.extend(recovered_runs)
            recovered.extend(early_returns)
            for tid, point in recovered:
                pipeline.track_data[tid]["points"].append(point)
            for tid in {tid for tid, _ in recovered}:
                pipeline.track_data[tid]["points"].sort(key=lambda point: point["frame_index"])
            pipeline.total_detections = sum(len(row["detections"]) for row in all_frames)
    except InferenceCancelled:
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET status = 'cancelled', error = NULL, updated_at = ? WHERE job_id = ?",
                (utcnow(), job_id),
            )
            _append_job_log(conn, job_id, "warn", "Inference cancelled")
        raise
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

    ensure_active()
    reference = None
    local_offpalette = False
    # A completed alternate run can locate measured bumpers missing from
    # the primary run and corroborate their local lineup.
    reverse_reference = model_id == OFFPALETTE_DETECTOR
    if model_id in (TEAM_2102_DETECTOR, OFFPALETTE_DETECTOR) and homography is not None and not side_views:
        peer_model = TEAM_2102_DETECTOR if reverse_reference else OFFPALETTE_DETECTOR
        reference = load_reference(match_key, peer_model, source, all_frames)
        local_offpalette = reverse_reference and reference is None
        if reference or local_offpalette:
            from .evidence import _ForwardReader

            peer_cap = cv2.VideoCapture(str(source))
            try:
                reader = _ForwardReader(peer_cap, fps)

                def read_reference_frame(frame_index):
                    ensure_active()
                    return reader.read_at(frame_index)

                if reference:
                    supplemented = pipeline.recover_reference_boxes(
                        all_frames, reference[1], video_width, video_height, read_reference_frame,
                        use_verified_peer=reverse_reference,
                    )
                else:
                    from .local_tracks import recover_fading_boxes, recover_occluded_boxes

                    supplemented = recover_fading_boxes(pipeline, all_frames, read_reference_frame)
                    supplemented.extend(recover_occluded_boxes(pipeline, all_frames, read_reference_frame))
                if reverse_reference and video_height >= 720:
                    from .local_tracks import restore_split_bumpers

                    pipeline.bumper_recovery["restored_extents"] = restore_split_bumpers(
                        pipeline, all_frames, read_reference_frame, video_width, video_height,
                    )
            finally:
                peer_cap.release()
            for tid, point in supplemented:
                pipeline.track_data[tid]["points"].append(point)
            for tid in {tid for tid, _ in supplemented}:
                pipeline.track_data[tid]["points"].sort(key=lambda point: point["frame_index"])
            if reference:
                pipeline.bumper_recovery["reference_boxes"] = len(supplemented)
                params["reference_detector_job_id"] = reference[0]
            else:
                pipeline.bumper_recovery["optical_flow_boxes"] = len(supplemented)
            pipeline.total_detections = sum(len(row["detections"]) for row in all_frames)
    outputs = write_job_outputs(
        job_id,
        frames=all_frames,
        video_width=video_width,
        video_height=video_height,
        source_fps=fps,
        effective_fps=effective_fps,
        confidence=confidence,
        iou_threshold=iou_threshold,
        total_detections=pipeline.total_detections,
        source_path=source,
        match_start_video_ts=match_start_video_ts,
        match_end_video_ts=match_end_video_ts,
        match_duration_seconds=resolved_match_duration if match_start_video_ts is not None else None,
        match_bounds_detection=bounds_metadata,
    )
    track_count = pipeline.save_tracks(job_id, match_key)

    with tx() as conn:
        params["source_fps"] = fps
        params["effective_fps"] = effective_fps
        params["frames_processed"] = processed
        params["total_detections"] = pipeline.total_detections
        if pipeline.uses_bumper_boxes:
            params["bumper_recovery"] = pipeline.bumper_recovery
        if side_views:
            params["side_fusion"] = pipeline.side_fusion
        if match_start_video_ts is not None:
            params["match_start_video_ts"] = match_start_video_ts
            params["match_end_video_ts"] = match_end_video_ts
            params["source_video_offset_seconds"] = match_start_video_ts
            params["match_bounds_detection"] = bounds_metadata
        params.update(outputs)
        conn.execute(
            """
            UPDATE inference_jobs
            SET status = 'processing', progress = 0.99, params_json = ?, completed_at = NULL, updated_at = ?
            WHERE job_id = ?
            """,
            (dumps(params), utcnow(), job_id),
        )
        if track_count:
            _append_job_log(conn, job_id, "ok", f"Built {track_count} robot tracks")
        elif homography is not None:
            _append_job_log(conn, job_id, "warn", "No robot tracks could be built from the detections")
        _append_job_log(conn, job_id, "info", "Inference finished; building identity evidence and review artifacts")

    _finalize_job_artifacts(
        job_id,
        f"Inference complete: {processed:,} frames, {pipeline.total_detections:,} detections",
        reference=reference, frames=all_frames if reference or local_offpalette else None,
        reverse_reference=reverse_reference,
        local_offpalette=local_offpalette,
        affected_alliances=frozenset() if reverse_reference else frozenset(anchor.label for anchor in pipeline.static_bumpers),
    )
    return {
        "ok": True,
        "job_id": job_id,
        "frames_processed": processed,
        "source_fps": fps,
        "effective_fps": effective_fps,
        "total_detections": pipeline.total_detections,
        "tracks": track_count,
        "match_start_video_ts": match_start_video_ts,
        "match_end_video_ts": match_end_video_ts,
    }
