from __future__ import annotations

import json
from pathlib import Path
import shutil
from uuid import uuid4

import cv2
import numpy as np

from .config import settings
from .db import dumps, loads, one, rows, tx, utcnow
from .model_adapter import Detection, OnnxModelAdapter
from .tracking import ByteTrackLayer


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
                "track_id": track_id,
            })
        self.total_detections += len(frame_dets)
        return frame_dets

    def save_tracks(self, job_id: str, match_key: str | None = None) -> int:
        """Persist accumulated tracks + points; replaces any prior tracks for the job."""
        stations: dict[tuple[str, int], str] = {}
        if match_key:
            for row in rows(
                "SELECT alliance, station, team_key FROM match_alliances WHERE match_key = ?",
                (match_key,),
            ):
                stations[(row["alliance"], int(row["station"]))] = row["team_key"]
        now = utcnow()
        with tx() as conn:
            old = [r["track_id"] for r in conn.execute(
                "SELECT track_id FROM tracks WHERE job_id = ?", (job_id,)).fetchall()]
            for tid in old:
                conn.execute("DELETE FROM track_points WHERE track_id = ?", (tid,))
            conn.execute("DELETE FROM tracks WHERE job_id = ?", (job_id,))
            for tid, data in sorted(self.track_data.items()):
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
                        stations.get((alliance, station)),
                        alliance, station,
                        data["start_frame"], data.get("end_frame", data["start_frame"]),
                        data["lost_count"], data["reacquired_count"], now,
                    ),
                )
                conn.executemany(
                    """
                    INSERT INTO track_points
                      (track_id, frame_index, video_ts, bbox_json, field_x, field_y, confidence)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (full_id, p["frame_index"], p["video_ts"], dumps(p["bbox"]),
                         p["field_x"], p["field_y"], p["confidence"])
                        for p in data["points"]
                    ],
                )
        return len(self.track_data)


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
) -> dict[str, str]:
    """Write the detections JSON (and copy the source video) into data/outputs."""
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
        "frames": frames,
    }
    with open(detections_path, "w") as f:
        json.dump(detection_data, f)

    out = {"detections_path": str(detections_path)}
    if source_path and source_path.exists():
        source_copy_path = settings.output_dir / f"{job_id}_source{source_path.suffix or '.mp4'}"
        if not source_copy_path.exists():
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
        _append_job_log(conn, job_id, "info", f"Loading model {model.name}")

    # model classes: 0 = Blue Robots, 1 = Red Robots
    adapter = OnnxModelAdapter(model, labels=["blue", "red"])
    homography, section = load_calibration(calibration_id)
    cap = cv2.VideoCapture(str(source))
    if not cap.isOpened():
        raise RuntimeError(f"could not open video: {source}")

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    target_fps = requested_max_fps if requested_max_fps and requested_max_fps > 0 else None
    sample_interval = max(1.0, fps / target_fps) if target_fps else float(max(1, frame_stride))
    effective_fps = fps / sample_interval if fps else (target_fps or 0)
    next_sample_frame = 0.0

    with tx() as conn:
        duration = total_frames / fps if fps and total_frames else 0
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
    all_frames: list[dict] = []

    try:
        frame_index = -1
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frame_index += 1
            if frame_index + 1e-9 < next_sample_frame:
                continue
            while next_sample_frame <= frame_index + 1e-9:
                next_sample_frame += sample_interval
            if max_frames is not None and processed >= max_frames:
                break

            video_ts = frame_index / fps if fps else 0.0
            frame_dets = pipeline.process(frame, frame_index, video_ts, max_width=requested_max_width)
            all_frames.append({
                "frame_index": frame_index,
                "video_ts": round(video_ts, 4),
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
                        f"Processed frame {frame_index:,} / {total_frames:,}; {pipeline.total_detections:,} detections so far",
                    )
            processed += 1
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
    )
    track_count = pipeline.save_tracks(job_id, match_key)

    with tx() as conn:
        params["source_fps"] = fps
        params["effective_fps"] = effective_fps
        params["frames_processed"] = processed
        params["total_detections"] = pipeline.total_detections
        params.update(outputs)
        conn.execute(
            """
            UPDATE inference_jobs
            SET status = 'complete', progress = 1, params_json = ?, completed_at = ?, updated_at = ?
            WHERE job_id = ?
            """,
            (dumps(params), utcnow(), utcnow(), job_id),
        )
        if track_count:
            _append_job_log(conn, job_id, "ok", f"Built {track_count} robot tracks")
        elif homography is not None:
            _append_job_log(conn, job_id, "warn", "No robot tracks could be built from the detections")
        _append_job_log(conn, job_id, "ok", f"Inference complete: {processed:,} frames, {pipeline.total_detections:,} detections")
    return {
        "ok": True,
        "job_id": job_id,
        "frames_processed": processed,
        "source_fps": fps,
        "effective_fps": effective_fps,
        "total_detections": pipeline.total_detections,
        "tracks": track_count,
    }
