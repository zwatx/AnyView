from __future__ import annotations

import shutil
import subprocess
import threading
import time
import re
from datetime import date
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
from .tba import get_tba_settings, normalize_event_keys, set_setting, sync_tba_event_detail, sync_tba_events, test_tba_connection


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


def _slugify_filename(value: str, fallback: str = "video") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", (value or "").strip()).strip("-._")
    return cleaned[:80] or fallback


def _clean_external_error(exc: Exception) -> str:
    message = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).strip()
    if "Failed to resolve" in message or "nodename nor servname provided" in message:
        return "Could not reach YouTube because DNS lookup failed. Check internet/DNS, then retry the job."
    return message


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
        "default_model_id": "rfdetr-large-local",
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


def _storage_stats(key: str, target: dict[str, object]) -> dict[str, object]:
    path = Path(target["path"])
    exists = path.exists()
    bytes_total = 0
    file_count = 0
    dir_count = 0
    if exists:
        for item in path.rglob("*"):
            try:
                if item.is_file():
                    file_count += 1
                    bytes_total += item.stat().st_size
                elif item.is_dir():
                    dir_count += 1
            except OSError:
                continue
    return {
        **target,
        "key": key,
        "path": str(path),
        "exists": exists,
        "bytes": bytes_total,
        "files": file_count,
        "directories": dir_count,
    }


def _build_offline_snapshot() -> dict[str, object]:
    configured_event_keys = normalize_event_keys(get_tba_settings().get("configured_event_keys"), date.today().year)
    event_filter = ""
    event_params: tuple[str, ...] = ()
    if configured_event_keys:
        event_filter = f" WHERE event_key IN ({','.join('?' for _ in configured_event_keys)})"
        event_params = tuple(configured_event_keys)
    else:
        event_filter = " WHERE 1 = 0"
    job_list = rows("SELECT * FROM inference_jobs ORDER BY started_at DESC LIMIT 200")
    for job in job_list:
        job["params"] = loads(job.get("params_json", "{}"), {})
    calibration_list = rows("SELECT * FROM calibrations ORDER BY created_at DESC")
    for calibration in calibration_list:
        calibration["image_points"] = loads(calibration.get("image_points_json", "[]"), [])
        calibration["field_points"] = loads(calibration.get("field_points_json", "[]"), [])
        calibration["homography"] = loads(calibration.get("homography_json"), None)

    return {
        "events": rows(f"SELECT * FROM events{event_filter} ORDER BY start_date DESC", event_params),
        "configured_event_keys": configured_event_keys,
        "teams": rows("SELECT * FROM teams ORDER BY team_number LIMIT 500"),
        "matches": rows(
            f"SELECT m.*, (SELECT COUNT(*) > 0 FROM match_videos mv WHERE mv.match_key = m.match_key) as has_video FROM matches m{event_filter} ORDER BY m.event_key, m.comp_level, m.match_number",
            event_params,
        ),
        "match_alliances": rows(
            f"""
            SELECT ma.*
            FROM match_alliances ma
            JOIN matches m ON m.match_key = ma.match_key
            {event_filter}
            ORDER BY ma.match_key, ma.alliance, ma.station
            """,
            event_params,
        ),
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


def _resume_pending_youtube_jobs() -> None:
    pending_jobs = rows(
        """
        SELECT j.job_id, j.event_key, j.match_key, j.model_id, j.source_type, j.source_ref, j.params_json,
               r.source_url, r.upload_path, r.calibration_id
        FROM inference_jobs j
        LEFT JOIN job_requests r ON r.request_id = j.job_id
        WHERE j.source_type = 'youtube' AND j.status = 'queued'
        ORDER BY j.started_at DESC
        """
    )
    for job in pending_jobs:
        params = loads(job.get("params_json", "{}"), {})
        source_url = job.get("source_ref") if str(job.get("source_ref") or "").startswith("http") else None
        source_url = job.get("source_url") or params.get("original_source_url") or source_url
        if not source_url:
            continue
        payload = JobRequestIn(
            source_type="youtube",
            event_key=job.get("event_key"),
            match_key=job.get("match_key"),
            source_url=source_url,
            upload_path=job.get("upload_path"),
            calibration_id=job.get("calibration_id") or params.get("calibration_id"),
            model_id=job.get("model_id"),
            params=params,
        )
        _start_youtube_job(job["job_id"], payload)


@app.on_event("startup")
def on_startup() -> None:
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.work_dir.mkdir(parents=True, exist_ok=True)
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    _resume_pending_youtube_jobs()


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
    storage = {key: _storage_stats(key, target) for key, target in _storage_targets().items()}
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
    if payload.tba_event_keys is not None:
        set_setting("tba.configured_event_keys", normalize_event_keys(payload.tba_event_keys, date.today().year))
    if payload.inference:
        set_setting("inference.defaults", payload.inference)
    _invalidate_offline_snapshot()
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
    return {"ok": True, "storage": _storage_stats(storage_key, targets[storage_key])}


@app.post("/api/storage/{storage_key}/clean")
def clean_storage(storage_key: str) -> dict[str, object]:
    targets = _storage_targets()
    if storage_key not in targets:
        raise HTTPException(status_code=404, detail="storage key not found")
    path = Path(targets[storage_key]["path"])
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)
    return {"ok": True, "storage": _storage_stats(storage_key, targets[storage_key])}


# ─── TBA ──────────────────────────────────────────────────────

@app.post("/api/tba/test")
def tba_test(payload: TbaTestIn) -> dict[str, object]:
    return test_tba_connection(payload.auth_key)


@app.post("/api/tba/sync")
def tba_sync(payload: TbaSyncIn) -> dict[str, object]:
    result = sync_tba_events(payload.year, payload.include_details, payload.detail_limit, payload.event_keys)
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
    configured_event_keys = normalize_event_keys(get_tba_settings().get("configured_event_keys"), date.today().year)
    if not configured_event_keys:
        return []
    placeholders = ",".join("?" for _ in configured_event_keys)
    return rows(
        f"SELECT * FROM events WHERE event_key IN ({placeholders}) ORDER BY start_date DESC",
        tuple(configured_event_keys),
    )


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


def _download_youtube_video(
    job_id: str,
    source_url: str,
    inference_max_width: int | None,
    inference_max_fps: float | None,
) -> tuple[Path, Path, dict[str, object]]:
    try:
        import yt_dlp
    except Exception as exc:
        raise RuntimeError("yt-dlp is required for YouTube jobs. Run `pip install -r requirements.txt`.") from exc

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required for YouTube jobs and video transcoding.")

    job_work_dir = settings.work_dir / job_id
    job_work_dir.mkdir(parents=True, exist_ok=True)
    high_quality_path = job_work_dir / "source_hq.mp4"
    low_quality_path = job_work_dir / "source_lq.mp4"

    outtmpl = str(job_work_dir / "downloaded.%(ext)s")
    ydl_opts = {
        "format": (
            "bestvideo[height=1080][ext=mp4]/"
            "bestvideo[height=1080]/"
            "bestvideo[height=720][ext=mp4]/"
            "bestvideo[height=720]/"
            "bestvideo[height<=1080][height>=720][ext=mp4]/"
            "bestvideo[height<=1080][height>=720]/"
            "bestvideo[height<=1080][ext=mp4]/"
            "bestvideo[height<=1080]/"
            "bestvideo[ext=mp4]/"
            "bestvideo/best[ext=mp4]/best"
        ),
        "outtmpl": outtmpl,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "merge_output_format": "mp4",
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(source_url, download=True)
        downloaded = Path(ydl.prepare_filename(info))

    if downloaded.suffix.lower() != ".mp4":
        alt = downloaded.with_suffix(".mp4")
        if alt.exists():
            downloaded = alt
    if not downloaded.exists():
        candidates = sorted(job_work_dir.glob("downloaded.*"))
        if not candidates:
            raise FileNotFoundError("yt-dlp did not produce a downloadable video file.")
        downloaded = candidates[0]

    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(downloaded),
            "-an",
            "-c:v",
            "copy",
            str(high_quality_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    vf_parts: list[str] = []
    if inference_max_width and inference_max_width > 0:
        vf_parts.append(f"scale='min({inference_max_width},iw)':-2")
    if inference_max_fps and inference_max_fps > 0:
        vf_parts.append(f"fps={inference_max_fps:g}")
    command = [ffmpeg, "-y", "-i", str(high_quality_path), "-an"]
    if vf_parts:
        command.extend(["-vf", ",".join(vf_parts)])
    command.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "28",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(low_quality_path),
        ]
    )
    subprocess.run(command, check=True, capture_output=True, text=True)

    selected_height = info.get("height")
    selected_width = info.get("width")
    requested_formats = info.get("requested_formats") or []
    if (not selected_height or not selected_width) and requested_formats:
        for fmt in requested_formats:
            if not isinstance(fmt, dict):
                continue
            selected_height = selected_height or fmt.get("height")
            selected_width = selected_width or fmt.get("width")
            if selected_height and selected_width:
                break
    metadata = {
        "title": info.get("title"),
        "width": int(selected_width) if selected_width else None,
        "height": int(selected_height) if selected_height else None,
        "format_id": info.get("format_id"),
    }
    return high_quality_path, low_quality_path, metadata


def _run_youtube_job(job_id: str, payload: JobRequestIn) -> None:
    from .inference import _append_job_log

    source_url = (payload.source_url or "").strip()
    if not source_url:
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET status = 'failed', error = ?, updated_at = ? WHERE job_id = ?",
                ("missing YouTube URL", utcnow(), job_id),
            )
            _append_job_log(conn, job_id, "err", "Job failed: missing YouTube URL")
        return

    raw_max_width = payload.params.get("max_width")
    raw_max_fps = payload.params.get("max_fps")
    inference_max_width = int(raw_max_width) if raw_max_width not in (None, "") else None
    inference_max_fps = float(raw_max_fps) if raw_max_fps not in (None, "") else None

    with tx() as conn:
        conn.execute(
            "UPDATE inference_jobs SET status = 'processing', progress = 0.02, error = NULL, updated_at = ? WHERE job_id = ?",
            (utcnow(), job_id),
        )
        conn.execute(
            "UPDATE job_requests SET status = 'downloading', updated_at = ? WHERE request_id = ?",
            (utcnow(), job_id),
        )
        _append_job_log(conn, job_id, "info", f"Downloading YouTube video from {source_url}")

    try:
        high_quality_path, low_quality_path, source_metadata = _download_youtube_video(job_id, source_url, inference_max_width, inference_max_fps)
        payload.upload_path = str(low_quality_path)
        payload.params = {
            **payload.params,
            "source_video_path": str(high_quality_path),
            "original_source_url": source_url,
            "source_video_title": source_metadata.get("title"),
            "source_video_width": source_metadata.get("width"),
            "source_video_height": source_metadata.get("height"),
            "source_video_format_id": source_metadata.get("format_id"),
        }
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET source_ref = ?, params_json = ?, progress = 0.08, updated_at = ? WHERE job_id = ?",
                (str(high_quality_path), dumps(payload.params), utcnow(), job_id),
            )
            conn.execute(
                "UPDATE job_requests SET upload_path = ?, status = 'downloaded', params_json = ?, updated_at = ? WHERE request_id = ?",
                (str(low_quality_path), dumps(payload.params), utcnow(), job_id),
            )
            _append_job_log(
                conn,
                job_id,
                "ok",
                f"Downloaded source video to {_slugify_filename(high_quality_path.name)}"
                + (
                    f" at {source_metadata['width']}x{source_metadata['height']}"
                    if source_metadata.get("width") and source_metadata.get("height")
                    else ""
                )
                + f" and prepared inference copy {_slugify_filename(low_quality_path.name)}",
            )
    except Exception as exc:
        error_message = _clean_external_error(exc)
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET status = 'failed', error = ?, updated_at = ? WHERE job_id = ?",
                (error_message, utcnow(), job_id),
            )
            conn.execute(
                "UPDATE job_requests SET status = 'failed', updated_at = ? WHERE request_id = ?",
                (utcnow(), job_id),
            )
            _append_job_log(conn, job_id, "err", f"YouTube ingest failed: {error_message}")
        return

    _run_queued_video_job(job_id, payload)
    with tx() as conn:
        conn.execute(
            "UPDATE job_requests SET status = ?, updated_at = ? WHERE request_id = ?",
            ("complete", utcnow(), job_id),
        )


def _start_local_video_job(job_id: str, payload: JobRequestIn) -> None:
    thread = threading.Thread(
        target=_run_queued_video_job,
        args=(job_id, payload),
        name=f"inference-{job_id}",
        daemon=True,
    )
    thread.start()


def _start_youtube_job(job_id: str, payload: JobRequestIn) -> None:
    thread = threading.Thread(
        target=_run_youtube_job,
        args=(job_id, payload),
        name=f"youtube-{job_id}",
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
    elif payload.source_type == "youtube" and payload.source_url:
        _queue_remote_job_request(job_id, payload, now)
        _start_youtube_job(job_id, payload)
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
    if job.get("source_type") == "youtube" and str(upload_path or "").startswith("http"):
        upload_path = None
    source_url = params.get("original_source_url")
    if not source_url and job.get("source_type") == "youtube":
        source_url = job.get("source_ref") if str(job.get("source_ref") or "").startswith("http") else None
        if not source_url:
            request_row = one("SELECT source_url FROM job_requests WHERE request_id = ?", (job_id,))
            source_url = request_row.get("source_url") if request_row else None
    payload = JobRequestIn(
        source_type=job.get("source_type", "upload"),
        event_key=job.get("event_key"),
        match_key=job.get("match_key"),
        source_url=source_url,
        upload_path=upload_path,
        calibration_id=params.get("calibration_id"),
        model_id=job.get("model_id"),
        params=params,
    )
    if upload_path:
        _start_local_video_job(job_id, payload)
    elif payload.source_type == "youtube" and payload.source_url:
        _start_youtube_job(job_id, payload)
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


@app.get("/api/jobs/{job_id}/track-events")
def get_job_track_events(job_id: str) -> dict[str, object]:
    job = one("SELECT * FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    event_rows = rows(
        """
        SELECT e.*, t.team_key, t.alliance, t.station
        FROM track_events e
        LEFT JOIN tracks t ON t.track_id = e.track_id
        WHERE e.track_id = ? OR e.track_id LIKE ?
        ORDER BY COALESCE(e.frame_index, 0), e.id
        """,
        (job_id, f"{job_id}_%"),
    )
    events: list[dict[str, object]] = []
    for row in event_rows:
        event = dict(row)
        details = loads(event.get("details_json"), {}) if event.get("details_json") else {}
        full_track_id = event.get("track_id")
        short_track_id = None
        if isinstance(full_track_id, str) and full_track_id.startswith(f"{job_id}_"):
            short_track_id = full_track_id.removeprefix(f"{job_id}_")
        event["details"] = details if isinstance(details, dict) else {}
        event["short_track_id"] = short_track_id
        events.append(event)
    return {"ok": True, "events": events}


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
