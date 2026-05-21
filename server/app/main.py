from __future__ import annotations

import shutil
import subprocess
import threading
import time
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .db import dumps, init_db, loads, one, rows, tx, utcnow
from .inference import run_video_inference
from .models import AppSettingsIn, CalibrationIn, JobRequestIn, LocalVideoInferenceIn, TbaSettingsIn, TbaSyncIn, TbaTestIn, TrackAssignmentIn, WatchBotIn
from .outbox import enqueue_change
from .sync import run_sync, sync_status
from .tba import get_tba_settings, set_setting, sync_tba_event_detail, sync_tba_events, test_tba_connection


app = FastAPI(title=settings.app_name)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:5174", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_OFFLINE_SNAPSHOT_TTL_SECONDS = 1.5
_offline_snapshot_lock = threading.Lock()
_offline_snapshot_cache: dict[str, object] = {"expires_at": 0.0, "value": None}


def _bool_param(value: object, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true", "yes", "on"}:
            return True
        if normalized in {"0", "false", "no", "off", ""}:
            return False
    return bool(value)


def _compute_homography(image_points: list[list[float]], field_points: list[list[float]]) -> dict[str, object]:
    if len(image_points) != len(field_points):
        raise HTTPException(status_code=400, detail="image_points and field_points must have the same length")
    if len(image_points) < 4:
        return {"homography": None, "rms_error": None, "errors": [], "inliers": []}

    src = np.asarray(image_points, dtype=np.float64)
    dst = np.asarray(field_points, dtype=np.float64)
    if src.shape[1] != 2 or dst.shape[1] != 2:
        raise HTTPException(status_code=400, detail="points must be [x, y] pairs")
    if np.linalg.matrix_rank(src[:4] - src[:4].mean(axis=0)) < 2:
        raise HTTPException(status_code=400, detail="image points are degenerate")
    if np.linalg.matrix_rank(dst[:4] - dst[:4].mean(axis=0)) < 2:
        raise HTTPException(status_code=400, detail="field points are degenerate")

    method = 0 if len(src) == 4 else getattr(cv2, "USAC_MAGSAC", cv2.RANSAC)
    h, mask = cv2.findHomography(src, dst, method, ransacReprojThreshold=0.015, maxIters=10000, confidence=0.999)
    if h is None:
        raise HTTPException(status_code=400, detail="could not solve homography from these points")

    projected = cv2.perspectiveTransform(src.reshape(-1, 1, 2), h).reshape(-1, 2)
    errors = np.linalg.norm(projected - dst, axis=1)
    rms_error = float(np.sqrt(np.mean(np.square(errors))))
    inliers = mask.reshape(-1).astype(bool).tolist() if mask is not None else [True] * len(src)
    h = h / h[2, 2]
    return {
        "homography": h.round(12).tolist(),
        "rms_error": rms_error,
        "errors": errors.round(6).tolist(),
        "inliers": inliers,
    }


def _normalize_section_of_interest(section: dict | None) -> dict[str, float] | None:
    if not section:
        return None
    try:
        x1 = float(section.get("x1", 0))
        y1 = float(section.get("y1", 0))
        x2 = float(section.get("x2", 1))
        y2 = float(section.get("y2", 1))
    except (TypeError, ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="section_of_interest must contain numeric x1, y1, x2, y2")
    x1, x2 = sorted((max(0.0, min(1.0, x1)), max(0.0, min(1.0, x2))))
    y1, y2 = sorted((max(0.0, min(1.0, y1)), max(0.0, min(1.0, y2))))
    if x2 - x1 < 0.01 or y2 - y1 < 0.01:
        raise HTTPException(status_code=400, detail="section_of_interest is too small")
    return {"x1": x1, "y1": y1, "x2": x2, "y2": y2}


def _setting(key: str, fallback: object = None) -> object:
    row = one("SELECT value_json FROM app_settings WHERE key = ?", (key,))
    return loads(row["value_json"], fallback) if row else fallback


def _default_inference_settings() -> dict[str, object]:
    return {
        "default_model_id": "roboflow-local",
        "confidence": 0.5,
        "iou_threshold": 0.55,
        "max_width": 960,
        "max_fps": 20,
        "tracker": "frc-anchor-hybrid",
    }


def _storage_targets() -> dict[str, dict[str, object]]:
    return {
        "uploads": {"label": "data/uploads", "path": settings.upload_dir, "mode": "open"},
        "work": {"label": "data/work", "path": settings.work_dir, "mode": "clean"},
        "outputs": {"label": "data/outputs", "path": settings.output_dir, "mode": "open"},
    }


def _build_offline_snapshot() -> dict[str, object]:
    job_list = rows("SELECT * FROM inference_jobs ORDER BY started_at DESC LIMIT 200")
    for job in job_list:
        job["params"] = loads(job.get("params_json", "{}"), {})
    calibration_list = rows("SELECT * FROM calibrations ORDER BY created_at DESC")
    for calibration in calibration_list:
        calibration["image_points"] = loads(calibration.get("image_points_json", "[]"), [])
        calibration["field_points"] = loads(calibration.get("field_points_json", "[]"), [])
        calibration["homography"] = loads(calibration.get("homography_json"), None)

    return {
        "events": rows("SELECT * FROM events ORDER BY start_date DESC"),
        "teams": rows("SELECT * FROM teams ORDER BY team_number LIMIT 500"),
        "matches": rows(
            "SELECT m.*, (SELECT COUNT(*) > 0 FROM match_videos mv WHERE mv.match_key = m.match_key) as has_video FROM matches m ORDER BY m.event_key, m.comp_level, m.match_number"
        ),
        "match_alliances": rows("SELECT * FROM match_alliances ORDER BY match_key, alliance, station"),
        "calibrations": calibration_list,
        "jobs": job_list,
        "watch_bots": rows("SELECT * FROM watch_bots ORDER BY name"),
    }


def _get_offline_snapshot() -> dict[str, object]:
    now = time.monotonic()
    cached_value = _offline_snapshot_cache["value"]
    if cached_value is not None and now < float(_offline_snapshot_cache["expires_at"]):
        return cached_value

    with _offline_snapshot_lock:
        now = time.monotonic()
        cached_value = _offline_snapshot_cache["value"]
        if cached_value is not None and now < float(_offline_snapshot_cache["expires_at"]):
            return cached_value

        snapshot = _build_offline_snapshot()
        _offline_snapshot_cache["value"] = snapshot
        _offline_snapshot_cache["expires_at"] = now + _OFFLINE_SNAPSHOT_TTL_SECONDS
        return snapshot


def _invalidate_offline_snapshot() -> None:
    with _offline_snapshot_lock:
        _offline_snapshot_cache["value"] = None
        _offline_snapshot_cache["expires_at"] = 0.0


@app.on_event("startup")
def on_startup() -> None:
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.work_dir.mkdir(parents=True, exist_ok=True)
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    init_db()


# ─── Health ───────────────────────────────────────────────────

@app.get("/api/health")
def health() -> dict[str, object]:
    return {
        "ok": True,
        "db_path": str(settings.db_path),
        "model_path": str(settings.model_path),
        "model_exists": settings.model_path.exists(),
        "rfdetr_small_path": str(settings.rfdetr_small_path),
        "rfdetr_small_exists": settings.rfdetr_small_path.exists(),
        "rfdetr_large_path": str(settings.rfdetr_large_path),
        "rfdetr_large_exists": settings.rfdetr_large_path.exists(),
        "roboflow_workspace": settings.roboflow_workspace,
        "roboflow_model_id": settings.roboflow_model_id,
        "local_inference_available": True,
    }


@app.get("/api/sync/status")
def get_sync_status() -> dict[str, object]:
    return sync_status()


@app.post("/api/sync/run")
def trigger_sync() -> dict[str, object]:
    return run_sync()


# ─── Settings ─────────────────────────────────────────────────

@app.get("/api/settings")
def get_settings() -> dict[str, object]:
    tba = get_tba_settings()
    tba["tba_key_configured"] = bool(tba.get("auth_key"))
    inf = _setting("inference.defaults", _default_inference_settings())
    storage = {}
    for key, target in _storage_targets().items():
        path = target["path"]
        exists = path.exists() if isinstance(path, Path) else Path(path).exists()
        storage[key] = {**target, "path": str(target["path"]), "exists": exists}
    model = {
        "model_path": str(settings.model_path),
        "model_exists": settings.model_path.exists(),
        "rfdetr_small_path": str(settings.rfdetr_small_path),
        "rfdetr_small_exists": settings.rfdetr_small_path.exists(),
        "rfdetr_large_path": str(settings.rfdetr_large_path),
        "rfdetr_large_exists": settings.rfdetr_large_path.exists(),
        "roboflow_workspace": settings.roboflow_workspace,
        "roboflow_model_id": settings.roboflow_model_id,
        "runtime_type": "roboflow-local",
    }
    return {"tba": tba, "inference": inf, "model": model, "storage": storage}


@app.put("/api/settings")
def update_settings(payload: AppSettingsIn) -> dict[str, object]:
    if payload.tba is not None:
        auth_key = payload.tba.get("auth_key")
        if auth_key:
            set_setting("tba.auth_key", auth_key)
        options = {key: value for key, value in payload.tba.items() if key != "auth_key"}
        if options:
            set_setting("tba.options", options)
    if payload.inference:
        set_setting("inference.defaults", payload.inference)
    return get_settings()


@app.put("/api/settings/tba")
def update_tba_key(payload: TbaSettingsIn) -> dict[str, object]:
    set_setting("tba.auth_key", payload.auth_key)
    result = test_tba_connection(payload.auth_key)
    return result


@app.post("/api/storage/{storage_key}/open")
def open_storage(storage_key: str) -> dict[str, object]:
    targets = _storage_targets()
    if storage_key not in targets:
        raise HTTPException(status_code=404, detail="storage key not found")
    path = Path(targets[storage_key]["path"])
    path.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(["open", str(path)])
    return {"ok": True}


@app.post("/api/storage/{storage_key}/clean")
def clean_storage(storage_key: str) -> dict[str, object]:
    targets = _storage_targets()
    if storage_key not in targets:
        raise HTTPException(status_code=404, detail="storage key not found")
    path = Path(targets[storage_key]["path"])
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)
    return {"ok": True, "path": str(path)}


# ─── TBA ──────────────────────────────────────────────────────

@app.post("/api/tba/test")
def tba_test(payload: TbaTestIn) -> dict[str, object]:
    return test_tba_connection(payload.auth_key)


@app.post("/api/tba/sync")
def tba_sync(payload: TbaSyncIn) -> dict[str, object]:
    result = sync_tba_events(payload.year, payload.include_details, payload.detail_limit)
    _invalidate_offline_snapshot()
    return result


@app.post("/api/tba/events/{event_key}/sync")
def tba_event_sync(event_key: str) -> dict[str, object]:
    result = sync_tba_event_detail(event_key)
    _invalidate_offline_snapshot()
    return result


# ─── Events / Matches / Teams ────────────────────────────────

@app.get("/api/events")
def list_events() -> list[dict]:
    return rows("SELECT * FROM events ORDER BY start_date DESC")


@app.get("/api/events/{event_key}/matches")
def list_matches(event_key: str) -> list[dict]:
    match_list = rows(
        "SELECT * FROM matches WHERE event_key = ? ORDER BY comp_level, match_number",
        (event_key,),
    )
    for m in match_list:
        m["alliances"] = rows(
            "SELECT * FROM match_alliances WHERE match_key = ? ORDER BY alliance, station",
            (m["match_key"],),
        )
        m["has_video"] = bool(
            one("SELECT 1 FROM match_videos WHERE match_key = ?", (m["match_key"],))
        )
    return match_list


# ─── Jobs ─────────────────────────────────────────────────────

@app.get("/api/jobs")
def list_jobs() -> list[dict]:
    job_list = rows("SELECT * FROM inference_jobs ORDER BY started_at DESC LIMIT 200")
    for j in job_list:
        j["params"] = loads(j.get("params_json", "{}"), {})
    return job_list


@app.get("/api/jobs/{job_id}/logs")
def get_job_logs(job_id: str) -> list[dict]:
    job = one("SELECT * FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return rows(
        "SELECT * FROM job_logs WHERE job_id = ? ORDER BY sequence",
        (job_id,),
    )


@app.get("/api/jobs/{job_id}/source-video")
def get_job_source_video(job_id: str) -> FileResponse:
    job = one("SELECT source_type, source_ref, params_json FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    params = loads(job.get("params_json", "{}"), {})
    candidates = [
        params.get("source_video_path"),
        job.get("source_ref"),
    ]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(str(candidate)).expanduser().resolve()
        if path.exists() and path.is_file():
            return FileResponse(path, media_type="video/mp4")
    raise HTTPException(status_code=404, detail="source video not found")


@app.get("/api/jobs/{job_id}/annotated-video")
def get_job_annotated_video(job_id: str) -> FileResponse:
    """Kept for backward compat — now serves the source video (annotations are frontend-rendered)."""
    return get_job_source_video(job_id)


@app.get("/api/jobs/{job_id}/detections")
def get_job_detections(job_id: str) -> FileResponse:
    job = one("SELECT status, params_json FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if job.get("status") != "complete":
        raise HTTPException(status_code=404, detail="detections not ready")
    params = loads(job.get("params_json", "{}"), {})
    candidates = [
        params.get("detections_path"),
        settings.output_dir / f"{job_id}_detections.json",
    ]
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(str(candidate)).expanduser().resolve()
        if path.exists() and path.is_file():
            return FileResponse(path, media_type="application/json")
    raise HTTPException(status_code=404, detail="detections file not found")


def _run_queued_video_job(job_id: str, payload: JobRequestIn) -> None:
    raw_max_frames = payload.params.get("max_frames")
    max_frames = int(raw_max_frames) if raw_max_frames not in (None, "") else None
    detect_match_bounds = _bool_param(
        payload.params.get("detect_match_bounds", payload.params.get("auto_detect_match_bounds")),
        False,
    )
    from .inference import _append_job_log
    with tx() as conn:
        _append_job_log(
            conn,
            job_id,
            "info",
            f"Queued params: detect_match_bounds={detect_match_bounds}; raw={payload.params.get('detect_match_bounds', None)!r}",
        )
    try:
        run_video_inference(
            video_path=payload.upload_path or "",
            model_id=payload.model_id,
            model_path=payload.params.get("model_path"),
            event_key=payload.event_key,
            match_key=payload.match_key,
            job_id=job_id,
            calibration_id=payload.calibration_id,
            confidence=float(payload.params.get("confidence", 0.35)),
            iou_threshold=float(payload.params.get("iou_threshold", 0.45)),
            frame_stride=max(1, int(payload.params.get("frame_stride", 1))),
            max_fps=float(payload.params["max_fps"]) if payload.params.get("max_fps") not in (None, "") else None,
            max_width=int(payload.params["max_width"]) if payload.params.get("max_width") not in (None, "") else None,
            max_frames=max_frames,
            tracker=str(payload.params.get("tracker", "custom")),
            detect_match_bounds=detect_match_bounds,
            match_duration_seconds=float(payload.params.get("match_duration_seconds", 163)),
        )
    except Exception as exc:
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET status = 'failed', error = ?, updated_at = ? WHERE job_id = ?",
                (str(exc), utcnow(), job_id),
            )
            _append_job_log(conn, job_id, "err", f"Job failed: {exc}")


def _start_local_video_job(job_id: str, payload: JobRequestIn) -> None:
    thread = threading.Thread(
        target=_run_queued_video_job,
        args=(job_id, payload),
        name=f"inference-{job_id}",
        daemon=True,
    )
    thread.start()


def _queue_remote_job_request(job_id: str, payload: JobRequestIn, now: str) -> None:
    record = {
        "request_id": job_id,
        "source_type": payload.source_type,
        "event_key": payload.event_key,
        "match_key": payload.match_key,
        "source_url": payload.source_url,
        "upload_path": payload.upload_path,
        "calibration_id": payload.calibration_id,
        "model_id": payload.model_id,
        "params": payload.params,
        "status": "queued_for_remote",
    }
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO job_requests
              (request_id, source_type, event_key, match_key, source_url, upload_path,
               calibration_id, model_id, params_json, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                payload.source_type,
                payload.event_key,
                payload.match_key,
                payload.source_url,
                payload.upload_path,
                payload.calibration_id,
                payload.model_id,
                dumps(payload.params),
                "queued_for_remote",
                now,
                now,
            ),
        )
    enqueue_change("job_requests", job_id)


@app.post("/api/jobs")
def create_job(payload: JobRequestIn) -> dict[str, object]:
    job_id = f"job_{uuid4().hex[:12]}"
    now = utcnow()
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO inference_jobs
              (job_id, request_id, event_key, match_key, model_id, status, progress,
               source_type, source_ref, params_json, started_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id, job_id,
                payload.event_key, payload.match_key,
                payload.model_id or "onnx-local",
                "queued", 0,
                payload.source_type,
                payload.upload_path or payload.source_url,
                dumps(payload.params),
                now, now,
            ),
        )
    if payload.upload_path:
        _start_local_video_job(job_id, payload)
    else:
        _queue_remote_job_request(job_id, payload, now)
    _invalidate_offline_snapshot()
    return {"ok": True, "job_id": job_id}


@app.post("/api/jobs/{job_id}/retry")
def retry_job(job_id: str) -> dict[str, object]:
    job = one("SELECT * FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    now = utcnow()
    with tx() as conn:
        conn.execute(
            "UPDATE inference_jobs SET status = 'queued', progress = 0, error = NULL, updated_at = ? WHERE job_id = ?",
            (now, job_id),
        )
        from .inference import _append_job_log
        _append_job_log(conn, job_id, "info", f"Retry queued with status queued")
    params = loads(job.get("params_json", "{}"), {})
    upload_path = job.get("source_ref") or params.get("video_path")
    payload = JobRequestIn(
        source_type=job.get("source_type", "upload"),
        event_key=job.get("event_key"),
        match_key=job.get("match_key"),
        upload_path=upload_path,
        calibration_id=params.get("calibration_id"),
        model_id=job.get("model_id"),
        params=params,
    )
    if upload_path:
        _start_local_video_job(job_id, payload)
    _invalidate_offline_snapshot()
    return {"ok": True, "job_id": job_id}


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict[str, object]:
    job = one("SELECT * FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if job.get("status") not in ("queued", "queued_for_remote"):
        raise HTTPException(status_code=400, detail="can only cancel queued jobs")
    with tx() as conn:
        conn.execute(
            "UPDATE inference_jobs SET status = 'cancelled', updated_at = ? WHERE job_id = ?",
            (utcnow(), job_id),
        )
    _invalidate_offline_snapshot()
    return {"ok": True, "job_id": job_id}


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str) -> dict[str, object]:
    job = one("SELECT * FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    with tx() as conn:
        track_ids = [
            row["track_id"]
            for row in conn.execute("SELECT track_id FROM tracks WHERE job_id = ?", (job_id,)).fetchall()
        ]
        for track_id in track_ids:
            conn.execute("DELETE FROM track_points WHERE track_id = ?", (track_id,))
        conn.execute("DELETE FROM tracks WHERE job_id = ?", (job_id,))
        conn.execute("DELETE FROM job_logs WHERE job_id = ?", (job_id,))
        conn.execute("DELETE FROM inference_jobs WHERE job_id = ?", (job_id,))
        conn.execute("DELETE FROM job_requests WHERE request_id = ?", (job_id,))
        conn.execute("DELETE FROM local_outbox WHERE entity_table = 'job_requests' AND entity_id = ?", (job_id,))
    _invalidate_offline_snapshot()
    return {"ok": True, "job_id": job_id}


# ─── Tracks ───────────────────────────────────────────────────

@app.get("/api/jobs/{job_id}/tracks")
def get_job_tracks(job_id: str) -> dict[str, object]:
    job = one("SELECT * FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    track_rows = rows("SELECT * FROM tracks WHERE job_id = ? ORDER BY track_id", (job_id,))
    return {"ok": True, "tracks": [dict(r) for r in track_rows]}


@app.post("/api/jobs/{job_id}/tracks/{track_id}/ignore")
def ignore_track(job_id: str, track_id: str) -> dict[str, object]:
    full_track_id = f"{job_id}_{track_id}"
    track = one("SELECT * FROM tracks WHERE track_id = ?", (full_track_id,))
    if not track:
        raise HTTPException(status_code=404, detail="track not found")
    with tx() as conn:
        conn.execute(
            "UPDATE tracks SET ignored = 1, updated_at = ? WHERE track_id = ?",
            (utcnow(), full_track_id),
        )
    return {"ok": True, "track_id": full_track_id, "ignored": True}


@app.post("/api/jobs/{job_id}/tracks/{track_id}/unignore")
def unignore_track(job_id: str, track_id: str) -> dict[str, object]:
    full_track_id = f"{job_id}_{track_id}"
    track = one("SELECT * FROM tracks WHERE track_id = ?", (full_track_id,))
    if not track:
        raise HTTPException(status_code=404, detail="track not found")
    with tx() as conn:
        conn.execute(
            "UPDATE tracks SET ignored = 0, updated_at = ? WHERE track_id = ?",
            (utcnow(), full_track_id),
        )
    return {"ok": True, "track_id": full_track_id, "ignored": False}


@app.put("/api/jobs/{job_id}/tracks/{track_id}/assignment")
def assign_track_team(job_id: str, track_id: str, payload: TrackAssignmentIn) -> dict[str, object]:
    full_track_id = f"{job_id}_{track_id}"
    track = one("SELECT * FROM tracks WHERE track_id = ?", (full_track_id,))
    if not track:
        raise HTTPException(status_code=404, detail="track not found")

    team_key = payload.team_key
    if payload.team_number is not None:
        team_key = f"frc{payload.team_number}"
    if team_key:
        team = one("SELECT team_key FROM teams WHERE team_key = ?", (team_key,))
        if not team:
            raise HTTPException(status_code=404, detail="team not found")
    station_row = None
    if team_key and track.get("match_key"):
        station_row = one(
            "SELECT alliance, station FROM match_alliances WHERE match_key = ? AND team_key = ?",
            (track["match_key"], team_key),
        )

    with tx() as conn:
        if team_key:
            conn.execute(
                "UPDATE tracks SET team_key = NULL, updated_at = ? WHERE job_id = ? AND team_key = ? AND track_id != ?",
                (utcnow(), job_id, team_key, full_track_id),
            )
        conn.execute(
            "UPDATE tracks SET team_key = ?, alliance = COALESCE(?, alliance), station = ?, updated_at = ? WHERE track_id = ?",
            (
                team_key,
                station_row["alliance"] if station_row else None,
                station_row["station"] if station_row else None,
                utcnow(),
                full_track_id,
            ),
        )
    return {
        "ok": True,
        "track_id": full_track_id,
        "team_key": team_key,
        "alliance": station_row["alliance"] if station_row else track.get("alliance"),
        "station": station_row["station"] if station_row else track.get("station"),
    }


# ─── Job Requests (remote sync) ──────────────────────────────

@app.post("/api/job-requests")
def create_job_request_for_remote_sync(payload: JobRequestIn) -> dict[str, object]:
    request_id = f"req_{uuid4().hex}"
    now = utcnow()
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO job_requests
              (request_id, source_type, event_key, match_key, source_url, upload_path,
               calibration_id, model_id, params_json, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                request_id,
                payload.source_type,
                payload.event_key,
                payload.match_key,
                payload.source_url,
                payload.upload_path,
                payload.calibration_id,
                payload.model_id,
                dumps(payload.params),
                "queued_for_remote",
                now,
                now,
            ),
        )
    enqueue_change("job_requests", request_id)
    return {"ok": True, "request_id": request_id}


# ─── Uploads ──────────────────────────────────────────────────

@app.post("/api/uploads")
async def upload_video(file: UploadFile = File(...)) -> dict[str, object]:
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "video.mp4").suffix or ".mp4"
    dest = settings.upload_dir / f"upl_{uuid4().hex}{ext}"
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)
    return {"ok": True, "path": str(dest), "filename": file.filename}


# ─── Calibrations ─────────────────────────────────────────────

@app.get("/api/calibrations")
def list_calibrations() -> list[dict]:
    cal_list = rows("SELECT * FROM calibrations ORDER BY created_at DESC")
    for c in cal_list:
        c["image_points"] = loads(c.get("image_points_json", "[]"), [])
        c["field_points"] = loads(c.get("field_points_json", "[]"), [])
        c["section_of_interest"] = loads(c.get("section_of_interest_json"), None)
        c["homography"] = loads(c.get("homography_json"), None)
    return cal_list


@app.get("/api/calibrations/{calibration_id}")
def get_calibration(calibration_id: str) -> dict:
    calibration = one("SELECT * FROM calibrations WHERE calibration_id = ?", (calibration_id,))
    if not calibration:
        raise HTTPException(status_code=404, detail="calibration not found")
    calibration["image_points"] = loads(calibration.get("image_points_json", "[]"), [])
    calibration["field_points"] = loads(calibration.get("field_points_json", "[]"), [])
    calibration["section_of_interest"] = loads(calibration.get("section_of_interest_json"), None)
    calibration["homography"] = loads(calibration.get("homography_json"), None)
    return calibration


@app.post("/api/calibrations")
def create_calibration(payload: CalibrationIn) -> dict[str, object]:
    cal_id = payload.calibration_id or f"cal_{uuid4().hex[:12]}"
    now = utcnow()
    solve = _compute_homography(payload.image_points, payload.field_points)
    section_of_interest = _normalize_section_of_interest(payload.section_of_interest)
    metadata = {
        "matrix": solve["homography"],
        "image_to_field": True,
        "field_units": "normalized_playing_surface",
        "source_video_path": payload.source_video_path,
        "source_video_time": payload.source_video_time,
        "point_errors": solve["errors"],
        "inliers": solve["inliers"],
    } if solve["homography"] is not None else None
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO calibrations
              (calibration_id, event_key, camera_label, image_points_json, field_points_json,
               section_of_interest_json, homography_json, rms_error, verified, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(calibration_id) DO UPDATE SET
              event_key=excluded.event_key,
              camera_label=excluded.camera_label,
              image_points_json=excluded.image_points_json,
              field_points_json=excluded.field_points_json,
              section_of_interest_json=excluded.section_of_interest_json,
              homography_json=excluded.homography_json,
              rms_error=excluded.rms_error,
              verified=excluded.verified,
              updated_at=excluded.updated_at
            """,
            (
                cal_id,
                payload.event_key,
                payload.camera_label,
                dumps(payload.image_points),
                dumps(payload.field_points),
                dumps(section_of_interest) if section_of_interest else None,
                dumps(metadata) if metadata else None,
                solve["rms_error"],
                1 if solve["homography"] is not None else 0,
                now,
                now,
            ),
        )
    _invalidate_offline_snapshot()
    return {"ok": True, "calibration_id": cal_id, **solve}


@app.delete("/api/calibrations/{calibration_id}")
def delete_calibration(calibration_id: str) -> dict[str, object]:
    calibration = one("SELECT * FROM calibrations WHERE calibration_id = ?", (calibration_id,))
    if not calibration:
        raise HTTPException(status_code=404, detail="calibration not found")
    with tx() as conn:
        conn.execute("DELETE FROM calibrations WHERE calibration_id = ?", (calibration_id,))
        conn.execute(
            "UPDATE job_requests SET calibration_id = NULL, updated_at = ? WHERE calibration_id = ?",
            (utcnow(), calibration_id),
        )
        conn.execute("DELETE FROM local_outbox WHERE entity_table = 'calibrations' AND entity_id = ?", (calibration_id,))
    _invalidate_offline_snapshot()
    return {"ok": True, "calibration_id": calibration_id}


# ─── Watch bots ───────────────────────────────────────────────

@app.post("/api/watch-bots")
def create_watch_bot(payload: WatchBotIn) -> dict[str, object]:
    watch_bot_id = f"wb_{uuid4().hex[:12]}"
    now = utcnow()
    settings_json = dumps(payload.settings)
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO watch_bots
              (watch_bot_id, name, stream_url, event_key, auto_track, settings_json, status, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                watch_bot_id,
                payload.name,
                payload.stream_url,
                payload.event_key,
                1 if payload.auto_track else 0,
                settings_json,
                "idle",
                now,
            ),
        )
    _invalidate_offline_snapshot()
    return {"ok": True, "watch_bot_id": watch_bot_id}


@app.get("/api/watch-bots")
def list_watch_bots() -> list[dict]:
    bots = rows("SELECT * FROM watch_bots ORDER BY name")
    for bot in bots:
        bot["auto_track"] = bool(bot["auto_track"])
    return bots


# ─── Offline snapshot ─────────────────────────────────────────

@app.get("/api/offline/snapshot")
def offline_snapshot() -> JSONResponse:
    return JSONResponse(
        _get_offline_snapshot(),
        headers={
            "Cache-Control": "no-store, max-age=0",
            "Pragma": "no-cache",
        },
    )


# ─── Local inference hook ─────────────────────────────────────

@app.post("/api/inference/video")
def direct_video_inference(payload: LocalVideoInferenceIn) -> dict[str, object]:
    result = run_video_inference(
        video_path=payload.video_path,
        model_id=payload.model_id,
        model_path=payload.model_path,
        event_key=payload.event_key,
        match_key=payload.match_key,
        calibration_id=payload.calibration_id,
        confidence=payload.confidence,
        iou_threshold=payload.iou_threshold,
        frame_stride=payload.frame_stride,
        max_fps=payload.max_fps,
        max_width=payload.max_width,
        max_frames=payload.max_frames,
        tracker=payload.tracker,
        detect_match_bounds=payload.detect_match_bounds,
        match_duration_seconds=payload.match_duration_seconds or 163,
    )
    return result
