from __future__ import annotations

import json
from pathlib import Path
import shutil
from uuid import uuid4

import cv2

from .config import settings
from .db import dumps, tx, utcnow
from .model_adapter import OnnxModelAdapter


def _append_job_log(conn, job_id: str, level: str, message: str) -> None:
    sequence = conn.execute(
        "SELECT COALESCE(MAX(sequence), 0) + 1 AS next_seq FROM job_logs WHERE job_id = ?",
        (job_id,),
    ).fetchone()["next_seq"]
    conn.execute(
        "INSERT INTO job_logs (job_id, sequence, level, message, created_at) VALUES (?, ?, ?, ?, ?)",
        (job_id, sequence, level, message, utcnow()),
    )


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

    adapter = OnnxModelAdapter(model, labels=["robot", "red", "blue"])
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
        _append_job_log(conn, job_id, "info", "Inference started")

    processed = 0
    total_detections = 0
    last_logged_bucket = -1

    settings.output_dir.mkdir(parents=True, exist_ok=True)
    detections_path = settings.output_dir / f"{job_id}_detections.json"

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

            inference_frame = frame
            scale_back = 1.0
            if requested_max_width and requested_max_width > 0 and frame.shape[1] > requested_max_width:
                scale_back = frame.shape[1] / requested_max_width
                target_h = max(1, round(frame.shape[0] / scale_back))
                inference_frame = cv2.resize(frame, (requested_max_width, target_h), interpolation=cv2.INTER_AREA)

            detections = adapter.predict(inference_frame, confidence=confidence, iou_threshold=iou_threshold)
            if scale_back != 1.0:
                for det in detections:
                    x1, y1, x2, y2 = det.bbox
                    det.bbox = (x1 * scale_back, y1 * scale_back, x2 * scale_back, y2 * scale_back)

            video_ts = frame_index / fps if fps else 0.0

            frame_dets = []
            for det in detections:
                frame_dets.append({
                    "bbox": [round(v, 1) for v in det.bbox],
                    "confidence": round(det.confidence, 4),
                    "label": det.label,
                    "field_x": round(det.field_x, 4) if det.field_x is not None else None,
                    "field_y": round(det.field_y, 4) if det.field_y is not None else None,
                })
            total_detections += len(frame_dets)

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
                        f"Processed frame {frame_index:,} / {total_frames:,}; {total_detections:,} detections so far",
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

    detection_data = {
        "job_id": job_id,
        "video_path": str(source),
        "video_width": video_width,
        "video_height": video_height,
        "source_fps": fps,
        "effective_fps": effective_fps,
        "frames_processed": processed,
        "total_detections": total_detections,
        "confidence_threshold": confidence,
        "iou_threshold": iou_threshold,
        "frames": all_frames,
    }

    with open(detections_path, "w") as f:
        json.dump(detection_data, f)

    source_copy_path = settings.output_dir / f"{job_id}_source{source.suffix or '.mp4'}"
    if not source_copy_path.exists():
        shutil.copy2(source, source_copy_path)

    with tx() as conn:
        params["source_fps"] = fps
        params["effective_fps"] = effective_fps
        params["frames_processed"] = processed
        params["total_detections"] = total_detections
        params["detections_path"] = str(detections_path)
        params["source_video_path"] = str(source_copy_path)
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
    }
