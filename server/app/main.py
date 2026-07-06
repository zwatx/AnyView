from __future__ import annotations

import shutil
import subprocess
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .db import dumps, init_db, loads, one, rows, tx, utcnow
from .homography import fit_homography
from .inference import _append_job_log, run_video_inference
from .models import AppSettingsIn, CalibrationIn, JobRequestIn, LocalVideoInferenceIn, TbaSettingsIn, TbaSyncIn, TbaTestIn, WatchBotIn
from .outbox import enqueue_change
from .sync import run_sync, sync_status
from .tba import get_tba_settings, set_setting, sync_tba_event_detail, sync_tba_events, test_tba_connection
from .watchbot import (
    download_video,
    reset_watch_bots_on_startup,
    runner_snapshot,
    start_watch_bot,
    stop_watch_bot,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.work_dir.mkdir(parents=True, exist_ok=True)
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    reset_watch_bots_on_startup()
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:5174", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _setting(key: str, fallback: object = None) -> object:
    row = one("SELECT value_json FROM app_settings WHERE key = ?", (key,))
    return loads(row["value_json"], fallback) if row else fallback


def _default_inference_settings() -> dict[str, object]:
    return {
        "confidence": 0.5,
        "iou_threshold": 0.55,
        "max_width": 960,
        "max_fps": 20,
    }


def _storage_targets() -> dict[str, dict[str, object]]:
    return {
        "uploads": {"label": "data/uploads", "path": settings.upload_dir, "mode": "open"},
        "work": {"label": "data/work", "path": settings.work_dir, "mode": "clean"},
        "outputs": {"label": "data/outputs", "path": settings.output_dir, "mode": "open"},
    }


def _storage_rows() -> list[dict[str, object]]:
    out = []
    for key, target in _storage_targets().items():
        path = Path(target["path"])
        total_bytes = 0
        files = 0
        if path.exists():
            for child in path.rglob("*"):
                if child.is_file():
                    files += 1
                    total_bytes += child.stat().st_size
        out.append({
            "key": key,
            "label": target["label"],
            "path": str(path),
            "mode": target["mode"],
            "bytes": total_bytes,
            "files": files,
        })
    return out


def _settings_payload() -> dict[str, object]:
    tba = get_tba_settings()
    return {
        "tba": {
            # never echo the key itself back to the client
            "tba_key_configured": bool(tba.get("auth_key")),
            "options": tba.get("options") or {},
            "last_test": tba.get("last_test"),
            "last_sync": tba.get("last_sync"),
        },
        "inference_defaults": _setting("inference.defaults", _default_inference_settings()),
        "storage": _storage_rows(),
        "model": {
            "model_path": str(settings.model_path),
            "model_exists": settings.model_path.exists(),
        },
    }


# ─── Health ───────────────────────────────────────────────────

@app.get("/api/health")
def health() -> dict[str, object]:
    return {
        "ok": True,
        "db_path": str(settings.db_path),
        "model_path": str(settings.model_path),
        "model_exists": settings.model_path.exists(),
        "local_inference_available": settings.model_path.exists(),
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
    return _settings_payload()


@app.put("/api/settings")
def update_settings(payload: AppSettingsIn) -> dict[str, object]:
    if payload.tba is not None:
        set_setting("tba.options", payload.tba)
    if payload.inference_defaults is not None:
        defaults = {**_default_inference_settings(), **payload.inference_defaults}
        set_setting("inference.defaults", defaults)
    return {"ok": True, **_settings_payload()}


@app.put("/api/settings/tba")
def update_tba_key(payload: TbaSettingsIn) -> dict[str, object]:
    set_setting("tba.auth_key", payload.auth_key)
    test = test_tba_connection(payload.auth_key)
    return {"ok": True, "test": test, **_settings_payload()}


def _storage_path(storage_key: str) -> Path:
    targets = _storage_targets()
    if storage_key not in targets:
        raise HTTPException(status_code=404, detail="storage key not found")
    return Path(targets[storage_key]["path"])


@app.post("/api/storage/{storage_key}/open")
def open_storage(storage_key: str) -> dict[str, object]:
    path = _storage_path(storage_key)
    path.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(["open", str(path)])
    return {"ok": True, "storage": _storage_rows()}


@app.post("/api/storage/{storage_key}/clean")
def clean_storage(storage_key: str) -> dict[str, object]:
    path = _storage_path(storage_key)
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)
    return {"ok": True, "path": str(path), "storage": _storage_rows()}


# ─── TBA ──────────────────────────────────────────────────────

@app.post("/api/tba/test")
def tba_test(payload: TbaTestIn) -> dict[str, object]:
    return test_tba_connection(payload.auth_key)


@app.post("/api/tba/sync")
def tba_sync(payload: TbaSyncIn) -> dict[str, object]:
    return sync_tba_events(payload.year)


@app.post("/api/tba/events/{event_key}/sync")
def tba_event_sync(event_key: str) -> dict[str, object]:
    return sync_tba_event_detail(event_key)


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
    try:
        run_video_inference(
            video_path=payload.upload_path or "",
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


def _run_url_video_job(job_id: str, payload: JobRequestIn) -> None:
    """Download a video URL (YouTube VOD, direct link) with yt-dlp, then run inference."""
    try:
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET status = 'processing', updated_at = ? WHERE job_id = ?",
                (utcnow(), job_id),
            )
            _append_job_log(conn, job_id, "info", f"Downloading {payload.source_url}")
        dest = download_video(payload.source_url or "", job_id)
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET source_ref = ?, updated_at = ? WHERE job_id = ?",
                (str(dest), utcnow(), job_id),
            )
            _append_job_log(conn, job_id, "ok", f"Download complete: {dest.name}")
        _run_queued_video_job(job_id, payload.model_copy(update={"upload_path": str(dest)}))
    except Exception as exc:
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET status = 'failed', error = ?, updated_at = ? WHERE job_id = ?",
                (str(exc), utcnow(), job_id),
            )
            _append_job_log(conn, job_id, "err", f"Download failed: {exc}")


def _start_url_video_job(job_id: str, payload: JobRequestIn) -> None:
    thread = threading.Thread(
        target=_run_url_video_job,
        args=(job_id, payload),
        name=f"download-{job_id}",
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
    if payload.upload_path and settings.model_path.exists():
        _start_local_video_job(job_id, payload)
    elif payload.source_url and settings.model_path.exists():
        _start_url_video_job(job_id, payload)
    else:
        _queue_remote_job_request(job_id, payload, now)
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
        _append_job_log(conn, job_id, "info", "Retry queued")
    params = loads(job.get("params_json", "{}"), {})
    source_ref = job.get("source_ref") or params.get("video_path")
    is_url = bool(source_ref) and str(source_ref).lower().startswith(("http://", "https://"))
    payload = JobRequestIn(
        source_type=job.get("source_type", "upload"),
        event_key=job.get("event_key"),
        match_key=job.get("match_key"),
        source_url=source_ref if is_url else None,
        upload_path=None if is_url else source_ref,
        calibration_id=params.get("calibration_id"),
        params=params,
    )
    if settings.model_path.exists():
        if is_url:
            _start_url_video_job(job_id, payload)
        elif source_ref:
            _start_local_video_job(job_id, payload)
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
    return {"ok": True, "job_id": job_id}


# ─── Tracks ───────────────────────────────────────────────────

@app.get("/api/jobs/{job_id}/tracks")
def get_job_tracks(job_id: str) -> dict[str, object]:
    job = one("SELECT * FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    track_rows = rows("SELECT * FROM tracks WHERE job_id = ? ORDER BY track_id", (job_id,))
    return {"ok": True, "tracks": [dict(r) for r in track_rows]}


def _set_track_ignored(job_id: str, track_id: str, ignored: bool) -> dict[str, object]:
    full_track_id = f"{job_id}_{track_id}"
    track = one("SELECT 1 FROM tracks WHERE track_id = ?", (full_track_id,))
    if not track:
        raise HTTPException(status_code=404, detail="track not found")
    with tx() as conn:
        conn.execute(
            "UPDATE tracks SET ignored = ?, updated_at = ? WHERE track_id = ?",
            (1 if ignored else 0, utcnow(), full_track_id),
        )
    return {"ok": True, "track_id": full_track_id, "ignored": ignored}


@app.post("/api/jobs/{job_id}/tracks/{track_id}/ignore")
def ignore_track(job_id: str, track_id: str) -> dict[str, object]:
    return _set_track_ignored(job_id, track_id, True)


@app.post("/api/jobs/{job_id}/tracks/{track_id}/unignore")
def unignore_track(job_id: str, track_id: str) -> dict[str, object]:
    return _set_track_ignored(job_id, track_id, False)


def _latest_complete_job(match_key: str) -> str | None:
    row = one(
        """
        SELECT job_id FROM inference_jobs
        WHERE match_key = ? AND status = 'complete'
        ORDER BY completed_at DESC LIMIT 1
        """,
        (match_key,),
    )
    return row["job_id"] if row else None


@app.get("/api/track-points")
def get_track_points(
    job_id: str | None = None,
    match_key: str | None = None,
    team_key: str | None = None,
) -> dict[str, object]:
    """Robot tracks with field-projected points, for top-down replay and heatmaps.

    Filter by one of job_id / match_key / team_key. For match and team queries,
    only the most recent complete job per match contributes, so re-tracked
    matches don't double-count.
    """
    if job_id:
        track_rows = rows("SELECT * FROM tracks WHERE job_id = ?", (job_id,))
    elif match_key:
        latest = _latest_complete_job(match_key)
        track_rows = rows("SELECT * FROM tracks WHERE job_id = ?", (latest,)) if latest else []
    elif team_key:
        if team_key.isdigit():
            team_key = f"frc{team_key}"
        candidates = rows("SELECT * FROM tracks WHERE team_key = ?", (team_key,))
        latest_by_match: dict[str, str | None] = {}
        track_rows = []
        for t in candidates:
            mk = t.get("match_key")
            if not mk:
                continue
            if mk not in latest_by_match:
                latest_by_match[mk] = _latest_complete_job(mk)
            if t["job_id"] == latest_by_match[mk]:
                track_rows.append(t)
    else:
        raise HTTPException(status_code=400, detail="pass job_id, match_key, or team_key")

    out = []
    for t in track_rows:
        points = rows(
            """
            SELECT video_ts, match_ts, field_x, field_y, confidence FROM track_points
            WHERE track_id = ? AND field_x IS NOT NULL
            ORDER BY frame_index
            """,
            (t["track_id"],),
        )
        # Points are keyed by match-relative time (t=0 = match start) so phase
        # filters line up; video_offset converts back to video time for the
        # synced review player. Jobs without match bounds fall back to video_ts.
        offset = next(
            (p["video_ts"] - p["match_ts"] for p in points if p["match_ts"] is not None),
            0.0,
        )
        out.append({
            "track_id": t["track_id"],
            "job_id": t["job_id"],
            "match_key": t.get("match_key"),
            "team_key": t.get("team_key"),
            "alliance": t.get("alliance"),
            "station": t.get("station"),
            "ignored": bool(t.get("ignored")),
            "video_offset": round(offset, 3),
            "points": [
                [
                    round(p["match_ts"] if p["match_ts"] is not None else p["video_ts"], 3),
                    p["field_x"],
                    p["field_y"],
                    p["confidence"],
                ]
                for p in points
            ],
        })
    return {"ok": True, "tracks": out}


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
    return cal_list


@app.post("/api/calibrations/preview")
def preview_calibration(payload: CalibrationIn) -> dict[str, object]:
    """Fit a homography without saving — used by the editor for live RMS feedback."""
    return {"ok": True, **fit_homography(payload.image_points, payload.field_points, payload.image_size)}


@app.post("/api/calibrations")
def create_calibration(payload: CalibrationIn) -> dict[str, object]:
    cal_id = payload.calibration_id or f"cal_{uuid4().hex[:12]}"
    now = utcnow()
    fit = fit_homography(payload.image_points, payload.field_points, payload.image_size)
    homography_json = dumps(fit["homography"]) if fit["homography"] is not None else None
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO calibrations
              (calibration_id, event_key, camera_label, image_points_json, field_points_json,
               homography_json, rms_error, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(calibration_id) DO UPDATE SET
              event_key=excluded.event_key,
              camera_label=excluded.camera_label,
              image_points_json=excluded.image_points_json,
              field_points_json=excluded.field_points_json,
              homography_json=excluded.homography_json,
              rms_error=excluded.rms_error,
              local_dirty=1,
              updated_at=excluded.updated_at
            """,
            (
                cal_id,
                payload.event_key,
                payload.camera_label,
                dumps(payload.image_points),
                dumps(payload.field_points),
                homography_json,
                fit["rms_error"],
                now,
                now,
            ),
        )
    enqueue_change("calibrations", cal_id)
    return {"ok": True, "calibration_id": cal_id, **fit}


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
    out: dict[str, object] = {"ok": True, "watch_bot_id": watch_bot_id}
    if payload.start:
        try:
            out["runner"] = start_watch_bot(watch_bot_id)
        except Exception as exc:
            out["runner_error"] = str(exc)
    return out


def _watch_bot_rows() -> list[dict]:
    bots = rows("SELECT * FROM watch_bots ORDER BY name")
    for bot in bots:
        bot["auto_track"] = bool(bot["auto_track"])
        bot["settings"] = loads(bot.get("settings_json", "{}"), {})
        bot["runner"] = runner_snapshot(bot["watch_bot_id"])
        counts = one(
            """
            SELECT COUNT(*) AS jobs,
                   SUM(CASE WHEN status = 'complete' THEN 1 ELSE 0 END) AS complete,
                   MAX(started_at) AS last_job_at
            FROM inference_jobs WHERE request_id = ?
            """,
            (bot["watch_bot_id"],),
        )
        bot["jobs"] = counts["jobs"] if counts else 0
        bot["jobs_complete"] = (counts["complete"] or 0) if counts else 0
        bot["last_job_at"] = counts["last_job_at"] if counts else None
        if bot["runner"] is None and bot["status"] not in ("idle", "error"):
            bot["status"] = "idle"
    return bots


@app.get("/api/watch-bots")
def list_watch_bots() -> list[dict]:
    return _watch_bot_rows()


@app.post("/api/watch-bots/{watch_bot_id}/start")
def start_watch_bot_endpoint(watch_bot_id: str) -> dict[str, object]:
    try:
        return start_watch_bot(watch_bot_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="watch bot not found")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/watch-bots/{watch_bot_id}/stop")
def stop_watch_bot_endpoint(watch_bot_id: str) -> dict[str, object]:
    bot = one("SELECT 1 FROM watch_bots WHERE watch_bot_id = ?", (watch_bot_id,))
    if not bot:
        raise HTTPException(status_code=404, detail="watch bot not found")
    return stop_watch_bot(watch_bot_id)


@app.delete("/api/watch-bots/{watch_bot_id}")
def delete_watch_bot(watch_bot_id: str) -> dict[str, object]:
    bot = one("SELECT 1 FROM watch_bots WHERE watch_bot_id = ?", (watch_bot_id,))
    if not bot:
        raise HTTPException(status_code=404, detail="watch bot not found")
    stop_watch_bot(watch_bot_id)
    with tx() as conn:
        conn.execute("DELETE FROM watch_bots WHERE watch_bot_id = ?", (watch_bot_id,))
        conn.execute("DELETE FROM job_logs WHERE job_id = ?", (watch_bot_id,))
    # captured jobs are kept — they stand on their own in the jobs list
    return {"ok": True, "watch_bot_id": watch_bot_id}


@app.get("/api/watch-bots/{watch_bot_id}/logs")
def get_watch_bot_logs(watch_bot_id: str) -> list[dict]:
    bot = one("SELECT 1 FROM watch_bots WHERE watch_bot_id = ?", (watch_bot_id,))
    if not bot:
        raise HTTPException(status_code=404, detail="watch bot not found")
    return rows(
        "SELECT * FROM job_logs WHERE job_id = ? ORDER BY sequence DESC LIMIT 200",
        (watch_bot_id,),
    )


# ─── Offline snapshot ─────────────────────────────────────────

@app.get("/api/offline/snapshot")
def offline_snapshot() -> dict[str, object]:
    return {
        "events": rows("SELECT * FROM events ORDER BY start_date DESC"),
        "teams": rows("SELECT * FROM teams ORDER BY team_number LIMIT 500"),
        "matches": rows(
            "SELECT m.*, (SELECT COUNT(*) > 0 FROM match_videos mv WHERE mv.match_key = m.match_key) as has_video FROM matches m ORDER BY m.event_key, m.comp_level, m.match_number"
        ),
        "match_alliances": rows("SELECT * FROM match_alliances ORDER BY match_key, alliance, station"),
        "calibrations": rows("SELECT * FROM calibrations ORDER BY created_at DESC"),
        "jobs": rows("SELECT * FROM inference_jobs ORDER BY started_at DESC LIMIT 200"),
        "watch_bots": rows("SELECT * FROM watch_bots ORDER BY name"),
    }


# ─── Local inference hook ─────────────────────────────────────

@app.post("/api/inference/video")
def direct_video_inference(payload: LocalVideoInferenceIn) -> dict[str, object]:
    result = run_video_inference(
        video_path=payload.video_path,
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
    )
    return result
