from __future__ import annotations

from copy import deepcopy
import json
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
from .identity import solve_job
from .match_bounds import (
    DEFAULT_MATCH_DURATION_SECONDS,
    detect_match_bounds as detect_official_match_bounds,
)
from .model_adapter import Detection, OnnxModelAdapter
from .tracking import ByteTrackLayer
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
    "Retry with match-bound detection off only if the video already begins at "
    "the official match start."
)


class InferenceCancelled(RuntimeError):
    pass

_MODEL_ADAPTERS: dict[tuple[str, tuple[str, ...], int], OnnxModelAdapter] = {}
_MODEL_ADAPTERS_LOCK = threading.Lock()


def get_model_adapter(model_path: Path, labels: list[str] | None = None) -> OnnxModelAdapter:
    """Return one shared ONNX session per model/label configuration."""
    resolved_labels = tuple(labels or ["robot"])
    key = (str(model_path.expanduser().resolve()), resolved_labels, id(OnnxModelAdapter))
    with _MODEL_ADAPTERS_LOCK:
        adapter = _MODEL_ADAPTERS.get(key)
        if adapter is None:
            adapter = OnnxModelAdapter(model_path, labels=list(resolved_labels))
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


def _finalize_job_artifacts(job_id: str, completion_message: str) -> bool:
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
    """Load a calibration's homography and section-of-interest crop.

    The section (x1, y1, x2, y2, normalized to the frame) marks the main field
    view in a broadcast layout; detections are only searched inside it, which
    drops picture-in-picture panels and cuts inference cost.
    """
    if not calibration_id:
        return None, None
    row = one(
        "SELECT homography_json, section_of_interest_json FROM calibrations WHERE calibration_id = ?",
        (calibration_id,),
    )
    if not row:
        return None, None
    matrix = loads(row["homography_json"])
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
    raw = loads(row.get("section_of_interest_json"), None)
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
    return H, section


def crop_to_section(
    frame: np.ndarray, section: tuple[float, float, float, float] | None
) -> tuple[np.ndarray, int, int]:
    """Crop a frame to a normalized section; returns (crop, offset_x, offset_y)."""
    if not section:
        return frame, 0, 0
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = section
    sx1, sy1 = int(x1 * w), int(y1 * h)
    sx2, sy2 = min(w, int(round(x2 * w))), min(h, int(round(y2 * h)))
    if sx2 - sx1 < 64 or sy2 - sy1 < 64:  # degenerate crop — use the full frame
        return frame, 0, 0
    return frame[sy1:sy2, sx1:sx2], sx1, sy1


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

    def __init__(
        self,
        adapter: OnnxModelAdapter,
        confidence: float = 0.35,
        iou_threshold: float = 0.45,
        homography: np.ndarray | None = None,
        fps: float = 30.0,
        section: tuple[float, float, float, float] | None = None,
    ) -> None:
        self.adapter = adapter
        self.confidence = confidence
        self.iou_threshold = iou_threshold
        self.homography = homography
        self.section = section
        # robots never leave the field mid-match: keep lost tracks alive for
        # the whole video so long occlusions re-link instead of spawning IDs
        self.tracker = ByteTrackLayer(
            high_confidence=max(0.35, confidence),
            fps=fps or 30.0,
            max_lost_seconds=600.0,
        )
        # track_id → accumulated state for persistence
        self.track_data: dict[int, dict] = {}
        self.total_detections = 0

    def _project(self, det: Detection, frame_w: int, frame_h: int) -> bool:
        """Project to field coords. Returns False when clearly off the field."""
        if self.homography is None or not frame_w or not frame_h:
            return True
        x1, _y1, x2, y2 = det.bbox
        # bbox bottom-center ≈ where the robot touches the carpet
        pt = np.array([[[(x1 + x2) / 2.0 / frame_w, y2 / frame_h]]], dtype=np.float64)
        fx, fy = cv2.perspectiveTransform(pt, self.homography).reshape(2)
        m = self.FIELD_MARGIN
        if -m <= fx <= 1 + m and -m <= fy <= 1 + m:
            det.field_x = float(min(1.0, max(0.0, fx)))
            det.field_y = float(min(1.0, max(0.0, fy)))
            return True
        d = self.DROP_MARGIN
        return -d <= fx <= 1 + d and -d <= fy <= 1 + d

    def process(
        self,
        frame: np.ndarray,
        frame_index: int,
        video_ts: float,
        max_width: int | None = None,
        match_ts: float | None = None,
    ) -> list[dict]:
        """Run one frame through the pipeline; returns detection dicts for the frame."""
        inference_frame, offset_x, offset_y = crop_to_section(frame, self.section)
        scale_back = 1.0
        if max_width and inference_frame.shape[1] > max_width:
            scale_back = inference_frame.shape[1] / max_width
            target_h = max(1, round(inference_frame.shape[0] / scale_back))
            inference_frame = cv2.resize(inference_frame, (max_width, target_h), interpolation=cv2.INTER_AREA)

        # run the detector down at the tracker's low threshold: 0.1-0.35
        # detections are exactly the partially-occluded robots ByteTrack's
        # second association stage exists for. Only matched or >= confidence
        # detections are reported downstream.
        detections = self.adapter.predict(
            inference_frame,
            confidence=min(self.confidence, self.tracker.low_confidence),
            iou_threshold=self.iou_threshold,
            flip_tta=True,
        )
        if scale_back != 1.0 or offset_x or offset_y:
            # back to full-frame pixels so homography projection and downstream
            # consumers are unaffected by the crop/resize
            for det in detections:
                x1, y1, x2, y2 = det.bbox
                det.bbox = (
                    x1 * scale_back + offset_x, y1 * scale_back + offset_y,
                    x2 * scale_back + offset_x, y2 * scale_back + offset_y,
                )

        frame_h, frame_w = frame.shape[:2]
        detections = [det for det in detections if self._project(det, frame_w, frame_h)]

        self.tracker.update(frame_index, detections)
        track_by_det: dict[int, int] = {}
        for tid, track in self.tracker.tracks.items():
            if track.last_frame != frame_index:
                continue
            track_by_det[id(track.detection)] = tid
            data = self.track_data.setdefault(tid, {
                "points": [], "start_frame": frame_index,
                "lost_count": 0, "reacquired_count": 0,
            })
            data["reacquired_count"] = max(data["reacquired_count"], track.reacquired_count)
            data["end_frame"] = frame_index
            data["points"].append({
                "frame_index": frame_index,
                "video_ts": round(video_ts, 4),
                "match_ts": round(match_ts, 4) if match_ts is not None else None,
                "bbox": [round(v, 1) for v in track.detection.bbox],
                "field_x": round(track.detection.field_x, 4) if track.detection.field_x is not None else None,
                "field_y": round(track.detection.field_y, 4) if track.detection.field_y is not None else None,
                "confidence": round(track.detection.confidence, 4),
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
            })
        self.total_detections += len(frame_dets)
        return frame_dets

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
        all_points = [p for data in self.track_data.values() for p in data["points"]]
        if not all_points:
            return mapping, trusted
        first_video_ts = min(float(p["video_ts"]) for p in all_points)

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
                for point in self.track_data[tid]["points"]:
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
                        for p in self.track_data[tid]["points"][:3]
                    ]
                observations[tid] = opening

            ordered = sorted(
                provisional_ids,
                key=lambda tid: (float(np.median(observations[tid])), tid),
                reverse=reverse,
            )
            for provisional_tid, final_tid in zip(ordered, final_ids):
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
        events = self._remap_events(self.tracker.events, tid_map)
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

        # cut each track into segments at its involving events; seed a 'prior'
        # evidence row on the first segment with the station-order team guess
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
                if s == 0 and prior_team is not None and tid in trusted_station_ids:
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
    confidence: float = 0.35,
    iou_threshold: float = 0.45,
    frame_stride: int = 1,
    max_fps: float | None = None,
    max_width: int | None = None,
    max_frames: int | None = None,
    detect_match_bounds: bool = False,
    match_duration_seconds: float = DEFAULT_MATCH_DURATION_SECONDS,
    cancel_check: Callable[[], bool] | None = None,
    **_kwargs,
) -> dict[str, object]:
    source = Path(video_path).expanduser()
    if not source.exists():
        raise FileNotFoundError(f"video not found: {source}")
    model = Path(model_path).expanduser() if model_path else settings.model_path
    if not model.exists():
        raise FileNotFoundError(f"model not found: {model}")

    job_id = job_id or f"job_{uuid4().hex[:12]}"
    now = utcnow()
    requested_max_fps = float(max_fps) if max_fps not in (None, 0) else None
    requested_max_width = int(max_width) if max_width not in (None, 0) else None
    resolved_match_duration = float(match_duration_seconds or DEFAULT_MATCH_DURATION_SECONDS)
    if resolved_match_duration <= 0:
        raise ValueError("match_duration_seconds must be greater than zero")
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
        "detect_match_bounds": bool(detect_match_bounds),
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
                "onnx-local",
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

    homography, section = load_calibration(calibration_id)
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

    if detect_match_bounds:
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

    # Model classes: 0 = Blue Robots, 1 = Red Robots. Match-bound detection is
    # deliberately completed first so a bad source fails before loading the
    # comparatively expensive ONNX session.
    try:
        adapter = get_model_adapter(model, labels=["blue", "red"])
    except Exception:
        cap.release()
        raise
    next_sample_frame = float(match_start_frame) if detect_match_bounds else 0.0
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
        fps=fps,
        section=section,
    )
    processed = 0
    last_logged_bucket = -1
    last_progress_write = 0.0
    all_frames: list[dict] = []

    try:
        if detect_match_bounds and match_start_frame > 0:
            cap.set(cv2.CAP_PROP_POS_FRAMES, match_start_frame)
        frame_index = match_start_frame - 1 if detect_match_bounds else -1
        progress_end_frame = match_end_frame
        if progress_end_frame is None and total_frames:
            progress_end_frame = total_frames - 1
        progress_span = max(1, (progress_end_frame or match_start_frame) - match_start_frame + 1)
        while True:
            ensure_active()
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
        match_duration_seconds=resolved_match_duration if detect_match_bounds else None,
        match_bounds_detection=bounds_metadata,
    )
    track_count = pipeline.save_tracks(job_id, match_key)

    with tx() as conn:
        params["source_fps"] = fps
        params["effective_fps"] = effective_fps
        params["frames_processed"] = processed
        params["total_detections"] = pipeline.total_detections
        if detect_match_bounds:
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
