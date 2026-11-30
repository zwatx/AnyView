from __future__ import annotations

import hashlib
import math
import mimetypes
import os
import re
import shutil
import subprocess
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool

from .bumper_digits import lineup_suggestions
from .config import settings
from .db import dumps, init_db, loads, one, rows, tx, utcnow
from .homography import fit_homography
from .evidence import crops_payload, run_evidence_pass
from .execution import inference_executor
from .inference import (
    DEFAULT_DETECTOR, RECORDED_DETECTORS, InferenceCancelled, _append_job_log,
    detector_path, load_side_views, preferred_recorded_detector, run_video_inference, saved_camera_role,
)
from .identity import opening_lineup, solve_job
from .models import AppSettingsIn, CalibrationIn, EventFollowIn, IdentityEvidenceIn, JobRequestIn, LocalVideoInferenceIn, MatchNotesIn, OpeningLineupIn, RetrackIn, StorageCleanIn, TbaSettingsIn, TbaSyncIn, TbaTestIn, WatchBotIn
from .models import TagCalibrationIn
from .sync import run_sync, sync_status
from .tag_calibration import MIN_TAGS, fit_camera, load_layout, scan_tags
from .tba import get_tba_settings, match_auto_summary, set_setting, sync_tba_event_detail, sync_tba_events, test_tba_connection
from .watchbot import (
    download_video,
    restart_watch_bots_on_startup,
    runner_snapshot,
    shutdown_watch_bots,
    start_watch_bot,
    stop_watch_bot,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.work_dir.mkdir(parents=True, exist_ok=True)
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    with tx() as conn:
        interrupted_jobs = conn.execute(
            "SELECT job_id FROM inference_jobs WHERE status = 'processing'"
        ).fetchall()
        conn.execute(
            """
            UPDATE inference_jobs
            SET status = 'failed', progress = MIN(progress, 0.99),
                error = COALESCE(error, 'Interrupted by application restart; retry this job.'),
                updated_at = ?
            WHERE status = 'processing'
            """,
            (utcnow(),),
        )
        for job in interrupted_jobs:
            _append_job_log(conn, job["job_id"], "warn", "Job interrupted by application restart; retry is available")
    restart_watch_bots_on_startup()
    try:
        yield
    finally:
        try:
            await run_in_threadpool(shutdown_watch_bots)
        finally:
            await run_in_threadpool(inference_executor.shutdown)


_ALLOWED_UI_ORIGINS = {
    "http://localhost:5173",
    "http://localhost:5174",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:5174",
}
_ALLOWED_API_HOSTS = {"localhost", "127.0.0.1", "::1", "testserver"}
_LOCAL_BROWSER_HOSTS = {"localhost", "127.0.0.1", "::1"}
_snapshot_lock = threading.Lock()
_snapshot_cache: dict[str, object] = {"etag": None, "value": None}
_job_source_lock = threading.RLock()
_ACTIVE_JOB_STATUSES = {"processing", "active", "running"}
_MAX_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024
_UPLOAD_DISK_RESERVE_BYTES = 64 * 1024 * 1024
_VIDEO_UPLOAD_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv"}
_VIDEO_UPLOAD_CONTENT_TYPES = {
    "application/octet-stream",
    "video/mp4",
    "video/quicktime",
    "video/x-matroska",
    "video/x-msvideo",
}


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(_ALLOWED_UI_ORIGINS),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _request_hostname(request: Request) -> str | None:
    raw_host = request.headers.get("host", "")
    return urlsplit(f"//{raw_host}").hostname


def _is_local_browser_origin(origin: str) -> bool:
    parsed = urlsplit(origin)
    return parsed.scheme in {"http", "https"} and parsed.hostname in _LOCAL_BROWSER_HOSTS


def _owned_file_path(candidate: object, *roots: Path) -> Path | None:
    if not candidate:
        return None
    path = Path(str(candidate)).expanduser().resolve()
    allowed = False
    for root in roots:
        try:
            path.relative_to(root.expanduser().resolve())
            allowed = True
            break
        except ValueError:
            continue
    return path if allowed and path.is_file() else None


@app.middleware("http")
async def protect_local_mutations(request: Request, call_next):
    """Reject browser-to-localhost mutation requests from foreign sites.

    CORS controls whether JavaScript can read a response; it does not stop a
    simple cross-origin request from executing. Keep direct local API clients
    working when they omit Origin, while requiring browser origins and the Host
    header to identify this local application.
    """
    is_mutation = request.method not in {"GET", "HEAD", "OPTIONS"}
    if is_mutation and request.url.path.startswith("/api/"):
        hostname = _request_hostname(request)
        origin = request.headers.get("origin")
        fetch_site = request.headers.get("sec-fetch-site", "").lower()
        if hostname not in _ALLOWED_API_HOSTS:
            return JSONResponse(status_code=403, content={"detail": "Untrusted API host"})
        if fetch_site == "cross-site" or (origin is not None and not _is_local_browser_origin(origin)):
            return JSONResponse(status_code=403, content={"detail": "Cross-site API mutation blocked"})
    return await call_next(request)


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


def _supported_tba_options(options: object) -> dict[str, bool]:
    values = options if isinstance(options, dict) else {}
    return {
        "auto_create_match_slots": values.get("auto_create_match_slots") is not False,
        "pull_youtube_urls": values.get("pull_youtube_urls") is not False,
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
    recorded_detector = preferred_recorded_detector()
    model = detector_path(recorded_detector)
    return {
        "tba": {
            # never echo the key itself back to the client
            "tba_key_configured": bool(tba.get("auth_key")),
            "options": _supported_tba_options(tba.get("options")),
            "last_test": tba.get("last_test"),
            "last_sync": tba.get("last_sync"),
        },
        "inference_defaults": _setting("inference.defaults", _default_inference_settings()),
        "storage": _storage_rows(),
        "model": {
            "model_path": str(model),
            "model_exists": model.is_file(),
            "default_detector": recorded_detector,
            "detectors": [
                {"id": model_id, "name": name}
                for model_id, (name, _) in RECORDED_DETECTORS.items()
                if detector_path(model_id).is_file()
            ],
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
def trigger_sync() -> JSONResponse:
    return JSONResponse(status_code=501, content=run_sync())


# ─── Settings ─────────────────────────────────────────────────

@app.get("/api/settings")
def get_settings() -> dict[str, object]:
    return _settings_payload()


@app.put("/api/settings")
def update_settings(payload: AppSettingsIn) -> dict[str, object]:
    if payload.tba is not None:
        set_setting("tba.options", _supported_tba_options(payload.tba))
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


def _cleanable_storage_path(storage_key: str) -> Path:
    targets = _storage_targets()
    target = targets.get(storage_key)
    if target is None:
        raise HTTPException(status_code=404, detail="storage key not found")
    if target["mode"] != "clean":
        raise HTTPException(status_code=403, detail="storage target cannot be cleaned")
    return Path(target["path"])


@app.post("/api/storage/{storage_key}/open")
def open_storage(storage_key: str) -> dict[str, object]:
    path = _storage_path(storage_key)
    path.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(["open", str(path)])
    return {"ok": True, "storage": _storage_rows()}


@app.post("/api/storage/{storage_key}/clean")
def clean_storage(storage_key: str, payload: StorageCleanIn) -> dict[str, object]:
    path = _cleanable_storage_path(storage_key)
    if payload.confirm != f"clean-{storage_key}":
        raise HTTPException(status_code=400, detail="storage clean confirmation did not match")
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)
    return {"ok": True, "path": str(path), "storage": _storage_rows()}


def _orphan_storage_paths(conn) -> set[Path]:
    """Find app-owned artifacts that no current database row can reach."""
    referenced_uploads: set[Path] = set()
    for ref in conn.execute(
        "SELECT source_ref AS path FROM inference_jobs WHERE source_ref IS NOT NULL"
    ).fetchall():
        path = _owned_file_path(ref.get("path"), settings.upload_dir)
        if path is not None:
            referenced_uploads.add(path)
    for match in conn.execute("SELECT match_key FROM matches").fetchall():
        cache = _match_video_path(match["match_key"])
        if cache.exists():
            referenced_uploads.add(cache.resolve())

    orphans = {
        path.resolve()
        for path in settings.upload_dir.iterdir()
        if path.is_file() and path.resolve() not in referenced_uploads
    } if settings.upload_dir.exists() else set()

    job_ids = {
        row["job_id"]
        for row in conn.execute("SELECT job_id FROM inference_jobs").fetchall()
    }
    if settings.output_dir.exists():
        orphans.update(
            path.resolve()
            for path in settings.output_dir.iterdir()
            if not any(path.name.startswith(f"{job_id}_") for job_id in job_ids)
        )
    return orphans


@app.post("/api/storage/cleanup/orphans")
def clean_orphan_storage(payload: StorageCleanIn) -> dict[str, object]:
    if payload.confirm != "clean-orphans":
        raise HTTPException(status_code=400, detail="storage clean confirmation did not match")
    with _job_source_lock:
        with tx() as conn:
            orphans = _orphan_storage_paths(conn)
        files = sum(
            1 if path.is_file() else sum(1 for child in path.rglob("*") if child.is_file())
            for path in orphans
        )
        total_bytes = sum(
            path.stat().st_size if path.is_file() else sum(
                child.stat().st_size for child in path.rglob("*") if child.is_file()
            )
            for path in orphans
        )
        for path in orphans:
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
    return {
        "ok": True,
        "removed_files": files,
        "removed_bytes": total_bytes,
        "storage": _storage_rows(),
    }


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


@app.post("/api/events/{event_key}/follow")
def follow_event(event_key: str, payload: EventFollowIn) -> dict[str, object]:
    with tx() as conn:
        cur = conn.execute(
            "UPDATE events SET followed = ?, updated_at = ? WHERE event_key = ?",
            (1 if payload.followed else 0, utcnow(), event_key),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail=f"Unknown event {event_key}")
    return {"ok": True, "event_key": event_key, "followed": payload.followed}


def _owned_job_upload_sources(conn, job_id: str) -> set[Path]:
    """Return job-owned files under uploads, excluding shared match caches."""
    refs = conn.execute(
        "SELECT source_ref AS path FROM inference_jobs WHERE job_id = ?",
        (job_id,),
    ).fetchall()
    sources: set[Path] = set()
    for ref in refs:
        path = _owned_file_path(ref.get("path"), settings.upload_dir)
        if path is None:
            continue
        # match_<match key>_download.mp4 is the cache shared by calibration,
        # playback, and potentially several tracking jobs. Event/job deletion
        # must never treat it as a job-owned artifact.
        if path.name.startswith("match_") and path.name.endswith("_download.mp4"):
            continue
        sources.add(path)
    return sources


def _unreferenced_upload_sources(conn, candidates: set[Path]) -> set[Path]:
    """Filter candidates against every remaining job and queued request."""
    if not candidates:
        return set()
    referenced: set[Path] = set()
    refs = conn.execute(
        "SELECT source_ref AS path FROM inference_jobs WHERE source_ref IS NOT NULL"
    ).fetchall()
    for ref in refs:
        path = _owned_file_path(ref.get("path"), settings.upload_dir)
        if path is not None:
            referenced.add(path)
    return candidates - referenced


def _remove_upload_sources(paths: set[Path]) -> None:
    """Best-effort filesystem cleanup, called only after the DB commit."""
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _remove_job_outputs(job_ids: set[str]) -> None:
    """Best-effort output cleanup after the database transaction commits."""
    for job_id in job_ids:
        for path in settings.output_dir.glob(f"{job_id}_*"):
            try:
                if path.is_dir():
                    shutil.rmtree(path, ignore_errors=True)
                else:
                    path.unlink(missing_ok=True)
            except OSError:
                pass


def _delete_job_rows(conn, job_id: str) -> set[Path]:
    """Remove a job and everything hanging off it: tracks, points, logs, the
    request row, outbox entries, and its output files on disk.

    Upload sources are returned to the caller so they can be reference-checked
    in the same transaction and unlinked only after that transaction commits.
    """
    upload_sources = _owned_job_upload_sources(conn, job_id)
    conn.execute("DELETE FROM review_clusters WHERE job_id = ?", (job_id,))
    conn.execute("DELETE FROM identity_event_evidence WHERE job_id = ?", (job_id,))
    conn.execute("DELETE FROM identity_evidence WHERE job_id = ?", (job_id,))
    conn.execute("DELETE FROM track_segments WHERE job_id = ?", (job_id,))
    conn.execute("DELETE FROM track_events WHERE job_id = ?", (job_id,))
    track_ids = [
        row["track_id"]
        for row in conn.execute("SELECT track_id FROM tracks WHERE job_id = ?", (job_id,)).fetchall()
    ]
    for track_id in track_ids:
        conn.execute("DELETE FROM track_points WHERE track_id = ?", (track_id,))
    conn.execute("DELETE FROM tracks WHERE job_id = ?", (job_id,))
    conn.execute("DELETE FROM job_logs WHERE job_id = ?", (job_id,))
    conn.execute("DELETE FROM inference_jobs WHERE job_id = ?", (job_id,))
    return upload_sources


@app.delete("/api/events/{event_key}/data")
def clear_event_data(event_key: str) -> dict[str, object]:
    """Wipe everything for an event: schedule, team list, calibrations, and all
    tracking jobs (including their tracks, points, and output files). The event
    row itself stays in the season catalog and is unfollowed."""
    event_matches = "SELECT match_key FROM matches WHERE event_key = ?"
    removable_sources: set[Path] = set()
    event_cache_paths: set[Path] = set()
    with _job_source_lock:
        with tx() as conn:
            # Reserve the writer before checking statuses. A worker cannot move
            # a job into processing between this check and the cascading delete.
            conn.execute("BEGIN IMMEDIATE")
            if not conn.execute("SELECT 1 FROM events WHERE event_key = ?", (event_key,)).fetchone():
                raise HTTPException(status_code=404, detail=f"Unknown event {event_key}")
            match_keys = [
                row["match_key"]
                for row in conn.execute(event_matches, (event_key,)).fetchall()
            ]
            event_cache_paths = {_match_video_path(match_key) for match_key in match_keys}

            # A job belongs to the event if tagged directly or paired to one of
            # its matches. Include request-only jobs as well as local jobs.
            affected_jobs = conn.execute(
                """
                SELECT job_id AS id, status FROM inference_jobs
                WHERE event_key = ?
                   OR match_key IN (SELECT match_key FROM matches WHERE event_key = ?)
                """,
                (event_key, event_key),
            ).fetchall()
            active_ids = sorted({
                row["id"] for row in affected_jobs
                if str(row.get("status") or "").lower() in _ACTIVE_JOB_STATUSES
            })
            if active_ids:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "message": "Stop active workers before clearing event data",
                        "active_job_ids": active_ids,
                    },
                )

            job_ids = {row["id"] for row in affected_jobs}
            candidates: set[Path] = set()
            for job_id in job_ids:
                candidates.update(_delete_job_rows(conn, job_id))
            removable_sources = _unreferenced_upload_sources(conn, candidates)
            calibrations = conn.execute("DELETE FROM calibrations WHERE event_key = ?", (event_key,)).rowcount
            conn.execute(f"DELETE FROM match_alliances WHERE match_key IN ({event_matches})", (event_key,))
            conn.execute(f"DELETE FROM match_videos WHERE match_key IN ({event_matches})", (event_key,))
            notes = conn.execute(
                f"DELETE FROM match_notes WHERE match_key IN ({event_matches})", (event_key,)
            ).rowcount
            matches = conn.execute("DELETE FROM matches WHERE event_key = ?", (event_key,)).rowcount
            conn.execute("DELETE FROM event_teams WHERE event_key = ?", (event_key,))
            # Now that this event's matches and jobs are gone, drop teams no longer
            # referenced by any remaining roster or track.
            teams = conn.execute(
                "DELETE FROM teams WHERE team_key NOT IN (SELECT team_key FROM event_teams)"
                " AND team_key NOT IN (SELECT team_key FROM tracks WHERE team_key IS NOT NULL)"
            ).rowcount
            conn.execute("UPDATE events SET followed = 0, updated_at = ? WHERE event_key = ?", (utcnow(), event_key))
        _remove_upload_sources(removable_sources | event_cache_paths)
        _remove_job_outputs(job_ids)
    return {
        "ok": True,
        "event_key": event_key,
        "matches": matches,
        "notes": notes,
        "teams": teams,
        "jobs": len(job_ids),
        "calibrations": calibrations,
    }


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


@app.get("/api/matches/{match_key}/notes")
def get_match_notes(match_key: str) -> dict[str, object]:
    row = one("SELECT content, updated_at FROM match_notes WHERE match_key = ?", (match_key,))
    return row or {"content": "", "updated_at": None}


@app.put("/api/matches/{match_key}/notes")
def put_match_notes(match_key: str, payload: MatchNotesIn) -> dict[str, object]:
    now = utcnow()
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO match_notes (match_key, content, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(match_key) DO UPDATE SET content = excluded.content, updated_at = excluded.updated_at
            """,
            (match_key, payload.content, now),
        )
    return {"ok": True, "match_key": match_key, "updated_at": now}


# ─── Match videos (TBA YouTube links, cached locally) ────────
# Lets the calibration editor grab frames from any match with a TBA video,
# without queueing a tracking job. Downloads run on a daemon thread; the
# frontend polls video-status until the cache file lands.

_match_video_fetches: dict[str, dict] = {}
_match_video_lock = threading.Lock()


def _match_video_path(match_key: str) -> Path:
    return settings.upload_dir / f"match_{match_key}_download.mp4"


def _match_video_url(match_key: str) -> str | None:
    row = one(
        "SELECT url FROM match_videos WHERE match_key = ? ORDER BY updated_at DESC",
        (match_key,),
    )
    return row["url"] if row else None


@app.get("/api/matches/{match_key}/video-status")
def match_video_status(match_key: str) -> dict[str, object]:
    if _match_video_path(match_key).exists():
        return {"status": "ready"}
    with _match_video_lock:
        fetch = _match_video_fetches.get(match_key)
    if fetch:
        return {"status": fetch["state"], "error": fetch.get("error")}
    return {"status": "none" if _match_video_url(match_key) is None else "available"}


@app.post("/api/matches/{match_key}/fetch-video")
def fetch_match_video(match_key: str) -> dict[str, object]:
    if _match_video_path(match_key).exists():
        return {"status": "ready"}
    url = _match_video_url(match_key)
    if not url:
        raise HTTPException(status_code=404, detail="no video link for this match")
    with _match_video_lock:
        fetch = _match_video_fetches.get(match_key)
        if fetch and fetch["state"] == "downloading":
            return {"status": "downloading"}
        _match_video_fetches[match_key] = {"state": "downloading"}

    def run() -> None:
        try:
            download_video(url, f"match_{match_key}")
            with _match_video_lock:
                _match_video_fetches.pop(match_key, None)
        except Exception as exc:  # surfaced to the frontend via video-status
            with _match_video_lock:
                _match_video_fetches[match_key] = {"state": "error", "error": str(exc)}

    threading.Thread(target=run, daemon=True).start()
    return {"status": "downloading"}


@app.get("/api/matches/{match_key}/source-video")
def get_match_source_video(match_key: str) -> FileResponse:
    path = _match_video_path(match_key)
    if path.exists():
        return FileResponse(path, media_type="video/mp4")
    raise HTTPException(status_code=404, detail="match video not cached — POST fetch-video first")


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


def _job_video_source(job: dict, params: dict) -> Path | None:
    for candidate in (params.get("source_video_path"), job.get("source_ref")):
        path = _owned_file_path(candidate, settings.upload_dir, settings.output_dir)
        if path is not None:
            return path
    return None


@app.get("/api/jobs/{job_id}/shift-order")
def get_job_shift_order(job_id: str) -> dict:
    from .scoreboard import read_shift_order

    job = one("SELECT * FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    params = loads(job.get("params_json"), {})
    key = str(job.get("match_key") or job.get("event_key") or "")
    year = int(key[:4]) if re.match(r"^\d{4}", key) else None
    start = params.get("match_start_video_ts") or params.get("source_video_offset_seconds") or 0
    try:
        start = max(0.0, float(start))
    except (TypeError, ValueError):
        start = 0.0
    return read_shift_order(_job_video_source(job, params), year=year, start=start)


@app.get("/api/jobs/{job_id}/source-video")
def get_job_source_video(job_id: str) -> FileResponse:
    job = one("SELECT source_ref, params_json FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    path = _job_video_source(job, loads(job["params_json"], {}))
    if path is None:
        raise HTTPException(status_code=404, detail="source video not found")
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return FileResponse(path, media_type=media_type)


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
        path = _owned_file_path(candidate, settings.output_dir)
        if path is not None:
            return FileResponse(path, media_type="application/json")
    raise HTTPException(status_code=404, detail="detections file not found")


def _identity_payload(job_id: str) -> dict[str, object]:
    """Assemble the identity view for a job: risk events, segments, evidence,
    and the alliance team lists (for the review UI to pick from)."""
    match_row = one("SELECT match_key FROM inference_jobs WHERE job_id = ?", (job_id,))
    match_key = match_row["match_key"] if match_row else None
    teams: dict[str, list[str]] = {"red": [], "blue": []}
    if match_key:
        for r in rows(
            "SELECT alliance, station, team_key FROM match_alliances WHERE match_key = ? ORDER BY alliance, station",
            (match_key,),
        ):
            teams.setdefault(r["alliance"], []).append(r["team_key"])
    with tx() as conn:
        lineup = opening_lineup(conn, job_id)
        # Detector artifacts keep provisional IDs. Expose a few exact frame
        # observations so the replay can join old and new artifacts alike.
        video_anchors = conn.execute(
            """
            SELECT t.track_id, t.alliance, p.frame_index, p.bbox_json
            FROM tracks t JOIN track_points p ON p.id IN (
                SELECT id FROM track_points WHERE track_id = t.track_id
                ORDER BY frame_index, id LIMIT 4
            )
            WHERE t.job_id = ? AND t.ignored = 0
            """, (job_id,),
        ).fetchall()
    suggestions = lineup_suggestions(job_id)
    for track in lineup:
        reading = suggestions.get(track["track_id"])
        if isinstance(reading, dict) and reading.get("team_key") in teams.get(track["alliance"], []):
            track["bumper_read"] = reading
    return {
        "ok": True,
        "job_id": job_id,
        "teams": teams,
        "lineup": lineup,
        "video_track_anchors": [
            {"track_id": anchor["track_id"], "alliance": anchor["alliance"],
             "frame_index": anchor["frame_index"], "bbox": loads(anchor["bbox_json"], [])}
            for anchor in video_anchors
        ],
        "events": rows("SELECT * FROM track_events WHERE job_id = ? ORDER BY frame_start", (job_id,)),
        "clusters": rows(
            "SELECT * FROM review_clusters WHERE job_id = ? ORDER BY rank", (job_id,)
        ),
        "segments": rows(
            "SELECT * FROM track_segments WHERE job_id = ? ORDER BY track_id, start_frame", (job_id,)
        ),
        "evidence": rows("SELECT * FROM identity_evidence WHERE job_id = ? ORDER BY created_at", (job_id,)),
        "event_evidence": rows(
            "SELECT * FROM identity_event_evidence WHERE job_id = ? ORDER BY created_at", (job_id,)
        ),
        "crops": crops_payload(job_id),
    }


@app.put("/api/jobs/{job_id}/identity/lineup")
def save_opening_lineup(job_id: str, payload: OpeningLineupIn) -> dict[str, object]:
    with tx() as conn:
        job = conn.execute("SELECT status, match_key FROM inference_jobs WHERE job_id = ?", (job_id,)).fetchone()
        if not job:
            raise HTTPException(status_code=404, detail="job not found")
        if job["status"] != "complete":
            raise HTTPException(status_code=409, detail="opening lineup is available after tracking completes")
        lineup = {row["segment_id"]: row for row in opening_lineup(conn, job_id)}
        roster = {
            (row["alliance"], row["team_key"])
            for row in conn.execute(
                "SELECT alliance, team_key FROM match_alliances WHERE match_key = ?", (job["match_key"],),
            )
        }
        if not payload.assignments.keys() <= lineup.keys():
            raise HTTPException(status_code=409, detail="opening tracks changed; reload the lineup")
        assigned = {
            segment: payload.assignments.get(segment, row["manual_team_key"])
            for segment, row in lineup.items()
        }
        selected = [(lineup[segment]["alliance"], team) for segment, team in assigned.items() if team is not None]
        if any(pair not in roster for pair in selected):
            raise HTTPException(status_code=400, detail="choose teams from each robot's alliance")
        if len(selected) != len(set(selected)):
            raise HTTPException(status_code=400, detail="each team can be assigned to only one opening track")
        conn.executemany(
            """
            INSERT INTO identity_evidence
              (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)
            VALUES (?, ?, ?, ?, 'manual', 50.0, '{"opening_lineup":true}', ?)
            ON CONFLICT(job_id, segment_id) WHERE source = 'manual'
            DO UPDATE SET team_key = excluded.team_key, weight = excluded.weight,
                          details_json = excluded.details_json, created_at = excluded.created_at
            """,
            [(f"{job_id}_manual_{uuid4().hex[:8]}", job_id, segment, team, utcnow())
             for segment, team in payload.assignments.items()],
        )
        solve_job(job_id, conn=conn)
        if any(
            row["manual_team_key"] and row["team_key"] != row["manual_team_key"]
            for row in opening_lineup(conn, job_id)
        ):
            raise HTTPException(status_code=409, detail="these assignments conflict with saved identity evidence")
    return _identity_payload(job_id)


@app.get("/api/jobs/{job_id}/identity")
def get_job_identity(job_id: str) -> dict[str, object]:
    if not one("SELECT 1 FROM inference_jobs WHERE job_id = ?", (job_id,)):
        raise HTTPException(status_code=404, detail="job not found")
    return _identity_payload(job_id)


# Crop filenames are flat (no slashes/dots beyond the extension); this rejects
# path traversal before touching the filesystem.
_CROP_NAME_RE = re.compile(r"[A-Za-z0-9_]+\.jpg")


@app.get("/api/jobs/{job_id}/identity/crops/{filename}")
def get_identity_crop(job_id: str, filename: str) -> FileResponse:
    """Serve a review crop JPEG from the job's crop dir. Strict filename pattern
    (no slashes, no traversal); 404 for anything malformed or missing."""
    if not one("SELECT 1 FROM inference_jobs WHERE job_id = ?", (job_id,)):
        raise HTTPException(status_code=404, detail="job not found")
    if not _CROP_NAME_RE.fullmatch(filename):
        raise HTTPException(status_code=404, detail="crop not found")
    path = settings.output_dir / f"{job_id}_crops" / filename
    if path.exists() and path.is_file():
        return FileResponse(path, media_type="image/jpeg")
    raise HTTPException(status_code=404, detail="crop not found")


@app.post("/api/jobs/{job_id}/identity/evidence")
def add_job_identity_evidence(job_id: str, payload: IdentityEvidenceIn) -> dict[str, object]:
    """Set a manual identity on a segment, re-solve, and return the refreshed view.

    The manual weight dominates the priors so the solver folds the pin into the
    most-supported assignment, flipping identity at the highest-risk boundary
    between conflicting evidence. A later answer replaces the segment's prior
    manual answer instead of adding another equally authoritative vote.
    """
    if not one("SELECT 1 FROM inference_jobs WHERE job_id = ?", (job_id,)):
        raise HTTPException(status_code=404, detail="job not found")
    seg = one(
        "SELECT segment_id, track_id FROM track_segments WHERE segment_id = ? AND job_id = ?",
        (payload.segment_id, job_id),
    )
    if not seg:
        raise HTTPException(status_code=404, detail="segment not found for this job")
    tid = int(seg["track_id"].rsplit("_", 1)[1])
    alliance = "red" if tid <= 3 else "blue"
    valid_teams = {
        r["team_key"]
        for r in rows(
            "SELECT ma.team_key FROM match_alliances ma"
            " JOIN inference_jobs j ON j.match_key = ma.match_key"
            " WHERE j.job_id = ? AND ma.alliance = ?",
            (job_id, alliance),
        )
    }
    if valid_teams and payload.team_key not in valid_teams:
        raise HTTPException(status_code=400, detail="team_key not on this segment's alliance")
    now = utcnow()
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO identity_evidence
              (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)
            VALUES (?, ?, ?, ?, 'manual', 50.0, '{}', ?)
            ON CONFLICT(job_id, segment_id) WHERE source = 'manual'
            DO UPDATE SET
              team_key = excluded.team_key,
              weight = excluded.weight,
              details_json = excluded.details_json,
              created_at = excluded.created_at
            """,
            (f"{job_id}_manual_{uuid4().hex[:8]}", job_id, payload.segment_id,
             payload.team_key, now),
        )
    solve_job(job_id)
    return _identity_payload(job_id)


@app.post("/api/jobs/{job_id}/identity/events/{event_id}/dismiss")
def dismiss_job_identity_event(job_id: str, event_id: str) -> dict[str, object]:
    """Mark a flagged event 'dismissed' so it leaves the review queue.

    This is a "can't tell" signal, not evidence: the solver leaves 'dismissed'
    events untouched on re-solve (it only rewrites 'auto'/'needs_review'), so
    the status sticks without touching the assignment.
    """
    if not one("SELECT 1 FROM inference_jobs WHERE job_id = ?", (job_id,)):
        raise HTTPException(status_code=404, detail="job not found")
    if not one("SELECT 1 FROM track_events WHERE event_id = ? AND job_id = ?", (event_id, job_id)):
        raise HTTPException(status_code=404, detail="event not found for this job")
    with tx() as conn:
        conn.execute(
            "UPDATE track_events SET status = 'dismissed', updated_at = ? WHERE event_id = ?",
            (utcnow(), event_id),
        )
    return _identity_payload(job_id)


@app.post("/api/jobs/{job_id}/identity/clusters/{cluster_id}/dismiss")
def dismiss_job_identity_cluster(job_id: str, cluster_id: str) -> dict[str, object]:
    """Dismiss a whole review cluster ("can't tell") in one action.

    Cascades to every member event so the solver leaves them (and the cluster's
    assignment) alone on re-solve — it only rewrites 'auto'/'needs_review'. The
    cluster rebuild carries the terminal 'dismissed' status forward, so it stays
    out of the queue across future solves.
    """
    if not one("SELECT 1 FROM inference_jobs WHERE job_id = ?", (job_id,)):
        raise HTTPException(status_code=404, detail="job not found")
    cluster = one(
        "SELECT event_ids_json FROM review_clusters WHERE cluster_id = ? AND job_id = ?",
        (cluster_id, job_id),
    )
    if not cluster:
        raise HTTPException(status_code=404, detail="cluster not found for this job")
    event_ids = loads(cluster["event_ids_json"], []) or []
    now = utcnow()
    with tx() as conn:
        conn.execute(
            "UPDATE review_clusters SET status = 'dismissed', updated_at = ? WHERE cluster_id = ?",
            (now, cluster_id),
        )
        for event_id in event_ids:
            conn.execute(
                "UPDATE track_events SET status = 'dismissed', updated_at = ? WHERE event_id = ? AND job_id = ?",
                (now, event_id, job_id),
            )
    return _identity_payload(job_id)


@app.post("/api/jobs/{job_id}/identity/solve")
def solve_job_identity(job_id: str) -> dict[str, object]:
    if not one("SELECT 1 FROM inference_jobs WHERE job_id = ?", (job_id,)):
        raise HTTPException(status_code=404, detail="job not found")
    summary = solve_job(job_id)
    return {"ok": True, "job_id": job_id, **summary}


@app.post("/api/jobs/{job_id}/identity/evidence-pass")
def run_job_evidence_pass(job_id: str) -> dict[str, object]:
    """Refresh identity evidence and any available opening bumper suggestions."""
    if not one("SELECT 1 FROM inference_jobs WHERE job_id = ?", (job_id,)):
        raise HTTPException(status_code=404, detail="job not found")
    summary = run_evidence_pass(job_id)
    return {"ok": True, "job_id": job_id, **summary}


def _bool_param(value: object, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off", ""}:
        return False
    return default


def _run_queued_video_job(job_id: str, payload: JobRequestIn) -> None:
    try:
        raw_max_frames = payload.params.get("max_frames")
        max_frames = int(raw_max_frames) if raw_max_frames not in (None, "") else None
        detect_bounds = _bool_param(
            payload.params.get("detect_match_bounds", payload.params.get("auto_detect_match_bounds")),
            False,
        )
        duration = float(payload.params.get("match_duration_seconds") or 163.0)
        manual_start = payload.params.get("manual_match_start_seconds")
        run_video_inference(
            video_path=payload.upload_path or "",
            event_key=payload.event_key,
            match_key=payload.match_key,
            job_id=job_id,
            calibration_id=payload.calibration_id,
            side_calibration_ids=payload.side_calibration_ids,
            auto_calibrate=payload.params.get("calibration_mode", "auto") == "auto",
            model_id=payload.model_id or DEFAULT_DETECTOR,
            confidence=float(payload.params.get("confidence", 0.35)),
            iou_threshold=float(payload.params.get("iou_threshold", 0.45)),
            frame_stride=max(1, int(payload.params.get("frame_stride", 1))),
            max_fps=float(payload.params["max_fps"]) if payload.params.get("max_fps") not in (None, "") else None,
            max_width=int(payload.params["max_width"]) if payload.params.get("max_width") not in (None, "") else None,
            max_frames=max_frames,
            detect_match_bounds=detect_bounds,
            match_duration_seconds=duration,
            manual_match_start_seconds=float(manual_start) if manual_start is not None else None,
            cancel_check=lambda: inference_executor.is_cancel_requested(job_id),
        )
    except InferenceCancelled:
        _mark_job_cancelled(job_id)
        return
    except Exception as exc:
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET status = 'failed', error = ?, updated_at = ? WHERE job_id = ?",
                (str(exc), utcnow(), job_id),
            )
            _append_job_log(conn, job_id, "err", f"Job failed: {exc}")


def _start_local_video_job(job_id: str, payload: JobRequestIn) -> bool:
    return inference_executor.submit(job_id, _run_queued_video_job, job_id, payload)


def _run_url_video_job(job_id: str, payload: JobRequestIn) -> None:
    """Download a video URL (YouTube VOD, direct link) with yt-dlp, then run inference."""
    try:
        if inference_executor.is_cancel_requested(job_id):
            raise InferenceCancelled("Download cancelled")
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET status = 'processing', updated_at = ? WHERE job_id = ?",
                (utcnow(), job_id),
            )
            _append_job_log(conn, job_id, "info", f"Downloading {payload.source_url}")
        dest = download_video(
            payload.source_url or "",
            job_id,
            cancel_check=lambda: inference_executor.is_cancel_requested(job_id),
        )
        if inference_executor.is_cancel_requested(job_id):
            raise InferenceCancelled("Download cancelled")
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET source_ref = ?, updated_at = ? WHERE job_id = ?",
                (str(dest), utcnow(), job_id),
            )
            _append_job_log(conn, job_id, "ok", f"Download complete: {dest.name}")
        _run_queued_video_job(job_id, payload.model_copy(update={"upload_path": str(dest)}))
    except (InferenceCancelled, InterruptedError):
        _mark_job_cancelled(job_id)
    except Exception as exc:
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET status = 'failed', error = ?, updated_at = ? WHERE job_id = ?",
                (str(exc), utcnow(), job_id),
            )
            _append_job_log(conn, job_id, "err", f"Download failed: {exc}")


def _run_tba_video_job(job_id: str, payload: JobRequestIn, match_key: str) -> None:
    """Track a match straight from its TBA YouTube link, reusing the shared
    match-video cache (so a calibration and a tracking job never download the
    same VOD twice)."""
    try:
        if inference_executor.is_cancel_requested(job_id):
            raise InferenceCancelled("Download cancelled")
        cached = _match_video_path(match_key)
        if not cached.exists():
            with tx() as conn:
                conn.execute(
                    "UPDATE inference_jobs SET status = 'processing', updated_at = ? WHERE job_id = ?",
                    (utcnow(), job_id),
                )
                _append_job_log(conn, job_id, "info", f"Downloading TBA video for {match_key}")
            download_video(
                payload.source_url or "",
                f"match_{match_key}",
                cancel_check=lambda: inference_executor.is_cancel_requested(job_id),
            )
        if inference_executor.is_cancel_requested(job_id):
            raise InferenceCancelled("Download cancelled")
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET source_ref = ?, updated_at = ? WHERE job_id = ?",
                (str(cached), utcnow(), job_id),
            )
            _append_job_log(conn, job_id, "ok", f"Using {cached.name}")
        _run_queued_video_job(job_id, payload.model_copy(update={"upload_path": str(cached)}))
    except (InferenceCancelled, InterruptedError):
        _mark_job_cancelled(job_id)
    except Exception as exc:
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET status = 'failed', error = ?, updated_at = ? WHERE job_id = ?",
                (str(exc), utcnow(), job_id),
            )
            _append_job_log(conn, job_id, "err", f"TBA video job failed: {exc}")


def _start_url_video_job(job_id: str, payload: JobRequestIn) -> bool:
    return inference_executor.submit(job_id, _run_url_video_job, job_id, payload)


def _mark_job_cancelled(job_id: str) -> None:
    with tx() as conn:
        updated = conn.execute(
            "UPDATE inference_jobs SET status = 'cancelled', error = NULL, updated_at = ?"
            " WHERE job_id = ? AND status NOT IN ('complete', 'cancelled')",
            (utcnow(), job_id),
        )
        if updated.rowcount:
            _append_job_log(conn, job_id, "warn", "Job cancelled")


def _reject_over_capacity(job_id: str) -> None:
    with tx() as conn:
        conn.execute("DELETE FROM inference_jobs WHERE job_id = ?", (job_id,))
    raise HTTPException(
        status_code=503,
        detail="local inference queue is full; retry after a running job completes",
    )


def _reject_unavailable_inference(job_id: str, detail: str, status_code: int = 503) -> None:
    with tx() as conn:
        conn.execute("DELETE FROM inference_jobs WHERE job_id = ?", (job_id,))
    raise HTTPException(status_code=status_code, detail=detail)


@app.post("/api/jobs")
def create_job(payload: JobRequestIn) -> dict[str, object]:
    if payload.model_id is not None and payload.model_id not in RECORDED_DETECTORS:
        raise HTTPException(status_code=400, detail="unknown local detector")
    try:
        load_side_views(payload.calibration_id, payload.side_calibration_ids)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    params = payload.params.copy()
    params["calibration_mode"] = "existing" if payload.calibration_id else (
        "none" if params.get("calibration_mode") == "none" else "auto"
    )
    params["calibration_id"] = payload.calibration_id
    params.pop("side_calibration_ids", None)
    if payload.side_calibration_ids:
        params["side_calibration_ids"] = payload.side_calibration_ids
    payload = payload.model_copy(update={"model_id": payload.model_id or preferred_recorded_detector(), "params": params})
    job_id = f"job_{uuid4().hex[:12]}"
    now = utcnow()

    # A "tba" source needs only event + match: resolve the match's TBA YouTube
    # link into a real source_url so event + match # is a complete video source.
    tba_match_key = None
    if payload.source_type == "tba":
        if not payload.match_key:
            raise HTTPException(status_code=400, detail="tba source needs a match_key")
        url = _match_video_url(payload.match_key)
        if not url:
            raise HTTPException(status_code=404, detail="no TBA video link for this match")
        tba_match_key = payload.match_key
        payload = payload.model_copy(update={"source_url": url})

    # Registration and deletion share this lock so a reused upload cannot be
    # unlinked between path validation and inserting its new reference.
    with _job_source_lock:
        if payload.upload_path:
            upload_path = _owned_file_path(payload.upload_path, settings.upload_dir)
            if upload_path is None:
                raise HTTPException(status_code=400, detail="upload_path must reference a file created by /api/uploads")
            payload = payload.model_copy(update={"upload_path": str(upload_path)})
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
                    payload.model_id or DEFAULT_DETECTOR,
                    "queued", 0,
                    payload.source_type,
                    payload.upload_path or payload.source_url,
                    dumps(params),
                    now, now,
                ),
            )
    if not detector_path(payload.model_id).is_file():
        _reject_unavailable_inference(
            job_id,
            "the selected local inference model is unavailable; cloud inference is not configured",
        )
    if tba_match_key:
        if not inference_executor.submit(
            job_id, _run_tba_video_job, job_id, payload, tba_match_key
        ):
            _reject_over_capacity(job_id)
    elif payload.upload_path:
        if not _start_local_video_job(job_id, payload):
            _reject_over_capacity(job_id)
    elif payload.source_url:
        if not _start_url_video_job(job_id, payload):
            _reject_over_capacity(job_id)
    else:
        _reject_unavailable_inference(job_id, "a video upload or URL is required", 400)
    return {"ok": True, "job_id": job_id}


def _queue_stored_job_video(job: dict, params: dict, payload: JobRequestIn) -> dict[str, object]:
    promoted = None
    with _job_source_lock:
        source = _job_video_source(job, params)
        if source is None:
            raise HTTPException(status_code=404, detail="source video is unavailable")
        upload = _owned_file_path(job["source_ref"], settings.upload_dir)
        if upload is not None and source.samefile(upload):
            source = upload
        elif not source.is_relative_to(settings.upload_dir.resolve()):
            settings.upload_dir.mkdir(parents=True, exist_ok=True)
            promoted = settings.upload_dir / f"replay_{uuid4().hex}{source.suffix}"
            try:
                os.link(source, promoted)
            except OSError:
                try:
                    shutil.copy2(source, promoted)
                except OSError:
                    promoted.unlink(missing_ok=True)
                    raise
            source = promoted
        # Register the new reference before job deletion or storage cleanup can
        # unlink the original upload or the promoted output.
        try:
            local = payload.model_copy(update={
                "source_type": "upload", "upload_path": str(source), "source_url": None,
            })
            return create_job(local)
        except Exception:
            if promoted:
                promoted.unlink(missing_ok=True)
            raise


@app.post("/api/jobs/{job_id}/reanalyze")
def reanalyze_job(job_id: str, payload: JobRequestIn) -> dict[str, object]:
    """Analyze a stored recording using a new match, calibration, or settings."""
    job = one("SELECT status, source_ref, params_json, match_key, event_key FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if job["status"] in _ACTIVE_JOB_STATUSES:
        raise HTTPException(status_code=409, detail="wait for the source job to finish before reusing its video")
    previous = loads(job["params_json"], {})
    match = payload.match_key if "match_key" in payload.model_fields_set else job["match_key"]
    event = payload.event_key
    if "event_key" not in payload.model_fields_set:
        if match == job["match_key"]:
            event = job["event_key"]
        elif match:
            row = one("SELECT event_key FROM matches WHERE match_key = ?", (match,))
            event = row["event_key"] if row else None
    params = payload.params.copy()
    same_match = match == job["match_key"] and (match is not None or event == job["event_key"])
    timing_options = ("manual_match_start_seconds", "detect_match_bounds", "auto_detect_match_bounds")
    if job["status"] == "complete" and same_match and not any(option in params for option in timing_options):
        # Keep the exact source-frame boundary, including a start of zero.
        start = previous.get("match_start_video_ts")
        if isinstance(start, (int, float)) and math.isfinite(start) and start >= 0:
            params["manual_match_start_seconds"] = start
            duration = previous.get("match_duration_seconds")
            if isinstance(duration, (int, float)) and math.isfinite(duration) and duration > 0:
                params.setdefault("match_duration_seconds", duration)
    payload = payload.model_copy(update={"match_key": match, "event_key": event, "params": params})
    return _queue_stored_job_video(job, previous, payload)


@app.post("/api/jobs/{job_id}/retrack")
def retrack_job(job_id: str, payload: RetrackIn) -> dict[str, object]:
    """Queue a replacement analysis while the completed job remains playable."""
    job = one("SELECT * FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if job["status"] != "complete":
        raise HTTPException(status_code=409, detail="only completed jobs can be retracked")
    params = loads(job["params_json"], {})
    start = payload.manual_match_start_seconds
    duration = params.get("duration_seconds")
    if isinstance(duration, (int, float)) and duration > 0 and start >= duration:
        raise HTTPException(status_code=400, detail="match start must be within the source video")
    options = {
        name: params[name]
        for name in ("confidence", "iou_threshold", "frame_stride", "max_fps", "max_width",
                     "detect_match_bounds", "match_duration_seconds", "calibration_id", "calibration_mode")
        if name in params
    }
    options["manual_match_start_seconds"] = start
    previous_detector = job["model_id"] if job["model_id"] in RECORDED_DETECTORS else DEFAULT_DETECTOR
    return _queue_stored_job_video(job, params, JobRequestIn(
        event_key=job["event_key"],
        match_key=job["match_key"],
        calibration_id=params.get("calibration_id"),
        side_calibration_ids=params.get("side_calibration_ids") or [],
        model_id=payload.model_id if payload.model_id is not None else previous_detector,
        params=options,
    ))


@app.post("/api/jobs/{job_id}/retry")
def retry_job(job_id: str) -> dict[str, object]:
    job = one("SELECT * FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    if job.get("status") not in ("queued", "queued_for_remote", "failed", "cancelled"):
        raise HTTPException(status_code=409, detail="active or completed jobs cannot be retried")
    if not detector_path(job.get("model_id")).is_file():
        raise HTTPException(status_code=503, detail="the selected local inference model is unavailable")
    now = utcnow()
    with tx() as conn:
        updated = conn.execute(
            """
            UPDATE inference_jobs
            SET status = 'queued', progress = 0, error = NULL, updated_at = ?
            WHERE job_id = ?
              AND status IN ('queued', 'queued_for_remote', 'failed', 'cancelled')
            """,
            (now, job_id),
        )
        if updated.rowcount != 1:
            raise HTTPException(status_code=409, detail="job became active before retry")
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
        side_calibration_ids=params.get("side_calibration_ids") or [],
        model_id=job["model_id"] if job["model_id"] in RECORDED_DETECTORS else DEFAULT_DETECTOR,
        params=params,
    )
    if is_url:
        accepted = _start_url_video_job(job_id, payload)
    elif source_ref:
        accepted = _start_local_video_job(job_id, payload)
    else:
        accepted = False
    if not accepted:
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET status = 'failed', error = ?, updated_at = ? WHERE job_id = ?",
                ("local inference queue is full", utcnow(), job_id),
            )
        raise HTTPException(status_code=503, detail="local inference queue is full")
    return {"ok": True, "job_id": job_id}


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict[str, object]:
    job = one("SELECT * FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    status = job.get("status")
    if status not in ("queued", "queued_for_remote", "processing"):
        raise HTTPException(status_code=400, detail="can only cancel queued or processing jobs")
    scheduler_state = inference_executor.state(job_id)
    if status == "processing" and scheduler_state is None:
        raise HTTPException(status_code=409, detail="processing worker is not locally controllable")
    if status in ("queued", "processing") and scheduler_state is not None:
        if not inference_executor.request_cancel(job_id):
            raise HTTPException(status_code=409, detail="job has already stopped")
    if status == "processing" or scheduler_state == "running":
        with tx() as conn:
            _append_job_log(conn, job_id, "info", "Cancellation requested")
        return {"ok": True, "job_id": job_id, "status": "cancelling"}
    with tx() as conn:
        updated = conn.execute(
            "UPDATE inference_jobs SET status = 'cancelled', updated_at = ?"
            " WHERE job_id = ? AND status = ?",
            (utcnow(), job_id, status),
        )
        if updated.rowcount != 1:
            raise HTTPException(status_code=409, detail="job state changed while cancelling")
    return {"ok": True, "job_id": job_id}


@app.get("/api/inference/capacity")
def inference_capacity() -> dict[str, int]:
    return inference_executor.snapshot()


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: str) -> dict[str, object]:
    removable_sources: set[Path] = set()
    with _job_source_lock:
        with tx() as conn:
            conn.execute("BEGIN IMMEDIATE")
            job = conn.execute("SELECT * FROM inference_jobs WHERE job_id = ?", (job_id,)).fetchone()
            if not job:
                raise HTTPException(status_code=404, detail="job not found")
            if str(job.get("status") or "").lower() in _ACTIVE_JOB_STATUSES:
                raise HTTPException(status_code=409, detail="stop the active worker before deleting this job")
            candidates = _delete_job_rows(conn, job_id)
            removable_sources = _unreferenced_upload_sources(conn, candidates)
        _remove_upload_sources(removable_sources)
        _remove_job_outputs({job_id})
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
        ORDER BY completed_at DESC, job_id DESC LIMIT 1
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
    """Robot track segments with field-projected points for replay and heatmaps.

    Filter by one of job_id / match_key / team_key. For match and team queries,
    only the most recent complete job per match contributes, so re-tracked
    matches don't double-count. Identity is segment-scoped: consecutive segments
    with the same solved team are coalesced into one identity run, while a team
    change splits the physical track into separate rows. Each row contains only
    points inside its run's inclusive frame span.
    """
    if job_id:
        track_rows = rows("SELECT * FROM tracks WHERE job_id = ? ORDER BY track_id", (job_id,))
    elif match_key:
        latest = _latest_complete_job(match_key)
        track_rows = rows(
            "SELECT * FROM tracks WHERE job_id = ? ORDER BY track_id", (latest,)
        ) if latest else []
    elif team_key:
        if team_key.isdigit():
            team_key = f"frc{team_key}"
        # Segment identities are authoritative. The track-level team is only a
        # backward-compatible majority and must not decide which team's points
        # are returned. Retain a legacy fallback for jobs with no segments.
        track_rows = rows(
            """
            WITH latest_jobs AS (
              SELECT match_key, job_id,
                     ROW_NUMBER() OVER (
                       PARTITION BY match_key
                       ORDER BY completed_at DESC, job_id DESC
                     ) AS recency
              FROM inference_jobs
              WHERE status = 'complete' AND match_key IS NOT NULL
            )
            SELECT DISTINCT t.* FROM tracks t
            JOIN latest_jobs latest
              ON latest.job_id = t.job_id AND latest.recency = 1
            WHERE (
              EXISTS (
                SELECT 1 FROM track_segments s
                WHERE s.track_id = t.track_id AND s.team_key = ?
              ) OR (
                t.team_key = ? AND NOT EXISTS (
                  SELECT 1 FROM track_segments s WHERE s.track_id = t.track_id
                )
              )
            )
            ORDER BY t.track_id
            """,
            (team_key, team_key),
        )
    else:
        raise HTTPException(status_code=400, detail="pass job_id, match_key, or team_key")

    track_ids = [track["track_id"] for track in track_rows]
    segment_rows_by_track: dict[str, list[dict]] = {track_id: [] for track_id in track_ids}
    for offset in range(0, len(track_ids), 500):
        batch = track_ids[offset:offset + 500]
        placeholders = ",".join("?" for _ in batch)
        segment_batch = rows(
            f"""
            SELECT
              s.track_id, s.segment_id, s.start_frame, s.end_frame,
              s.team_key AS segment_team_key,
              s.confidence AS identity_confidence,
              p.frame_index, p.video_ts, p.match_ts,
              p.field_x, p.field_y, p.confidence
            FROM track_segments s
            LEFT JOIN track_points p
              ON p.track_id = s.track_id
             AND (s.start_frame IS NULL OR p.frame_index >= s.start_frame)
             AND (s.end_frame IS NULL OR p.frame_index <= s.end_frame)
             AND p.field_x IS NOT NULL
            WHERE s.track_id IN ({placeholders})
            ORDER BY s.track_id, s.start_frame, s.end_frame, s.segment_id, p.frame_index
            """,
            tuple(batch),
        )
        for row in segment_batch:
            segment_rows_by_track[row["track_id"]].append(row)

    legacy_ids = [track_id for track_id in track_ids if not segment_rows_by_track[track_id]]
    legacy_points_by_track: dict[str, list[dict]] = {track_id: [] for track_id in legacy_ids}
    for offset in range(0, len(legacy_ids), 500):
        batch = legacy_ids[offset:offset + 500]
        placeholders = ",".join("?" for _ in batch)
        for row in rows(
            f"""
            SELECT track_id, frame_index, video_ts, match_ts,
                   field_x, field_y, confidence
            FROM track_points
            WHERE track_id IN ({placeholders}) AND field_x IS NOT NULL
            ORDER BY track_id, frame_index
            """,
            tuple(batch),
        ):
            legacy_points_by_track[row["track_id"]].append(row)

    out: list[dict[str, object]] = []
    for t in track_rows:
        segment_rows = segment_rows_by_track[t["track_id"]]

        has_segments = bool(segment_rows)
        if team_key is not None:
            segment_rows = [
                row for row in segment_rows if row["segment_team_key"] == team_key
            ]

        if segment_rows:
            grouped: dict[str, dict[str, object]] = {}
            for row in segment_rows:
                segment_id = row["segment_id"]
                segment = grouped.setdefault(
                    segment_id,
                    {
                        "segment_id": segment_id,
                        "start_frame": row["start_frame"],
                        "end_frame": row["end_frame"],
                        "team_key": row["segment_team_key"],
                        "identity_confidence": row["identity_confidence"],
                        "points": [],
                    },
                )
                if row["frame_index"] is not None:
                    segment["points"].append(row)
            # Tracker-risk events can create many segment boundaries without an
            # identity change. Coalesce those adjacent, same-team segments so a
            # normal six-robot replay stays six paths; split only where identity
            # actually changes.
            segment_groups = []
            for segment in grouped.values():
                previous = segment_groups[-1] if segment_groups else None
                previous_end = previous.get("end_frame") if previous else None
                segment_start = segment.get("start_frame")
                contiguous = (
                    previous is not None
                    and (
                        previous_end is None
                        or segment_start is None
                        or segment_start <= previous_end + 1
                    )
                )
                if previous and previous["team_key"] == segment["team_key"] and contiguous:
                    previous["end_frame"] = segment["end_frame"]
                    previous["segment_ids"].append(segment["segment_id"])
                    previous["points"].extend(segment["points"])
                    confidences = [
                        value
                        for value in (
                            previous["identity_confidence"],
                            segment["identity_confidence"],
                        )
                        if value is not None
                    ]
                    previous["identity_confidence"] = min(confidences) if confidences else None
                else:
                    segment["segment_ids"] = [segment["segment_id"]]
                    segment_groups.append(segment)
        else:
            if has_segments:
                # The segment assignment may have changed between candidate
                # selection and this read; never fall back to a stale majority
                # label when authoritative segments exist.
                continue
            # Pre-segmentation jobs retain their historical track-level shape.
            # A team query reaches this branch only when the legacy team matches.
            legacy_points = legacy_points_by_track[t["track_id"]]
            segment_groups = [{
                "segment_id": None,
                "segment_ids": [],
                "start_frame": t.get("start_frame"),
                "end_frame": t.get("end_frame"),
                "team_key": t.get("team_key"),
                "identity_confidence": None,
                "points": legacy_points,
            }]

        for segment in segment_groups:
            points = segment.pop("points")
            segment_ids = segment.get("segment_ids", [])
            identity_run_id = (
                segment_ids[0]
                if len(segment_ids) == 1
                else f"{segment_ids[0]}..{segment_ids[-1]}"
                if segment_ids
                else t["track_id"]
            )
            # Points are keyed by match-relative time (t=0 = match start) so
            # phase filters line up; video_offset converts back to video time.
            # Jobs without match bounds fall back to video_ts.
            offset = next(
                (p["video_ts"] - p["match_ts"] for p in points if p["match_ts"] is not None),
                0.0,
            )
            out.append({
                "track_id": t["track_id"],
                "job_id": t["job_id"],
                "match_key": t.get("match_key"),
                "identity_run_id": identity_run_id,
                **segment,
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
    del payload
    raise HTTPException(
        status_code=501,
        detail="cloud inference requests are not available in this local-only build",
    )


# ─── Uploads ──────────────────────────────────────────────────

class _UploadTooLarge(Exception):
    pass


class _UploadDiskFull(Exception):
    pass


def _copy_upload_limited(source, destination: Path) -> tuple[int, str]:
    copied = 0
    digest = hashlib.sha256()
    with destination.open("wb") as output:
        while chunk := source.read(1024 * 1024):
            copied += len(chunk)
            if copied > _MAX_UPLOAD_BYTES:
                raise _UploadTooLarge
            if shutil.disk_usage(destination.parent).free < len(chunk) + _UPLOAD_DISK_RESERVE_BYTES:
                raise _UploadDiskFull
            output.write(chunk)
            digest.update(chunk)
    return copied, digest.hexdigest()

@app.post("/api/uploads")
async def upload_video(file: UploadFile = File(...)) -> dict[str, object]:
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "").suffix.lower()
    if ext not in _VIDEO_UPLOAD_EXTENSIONS:
        raise HTTPException(status_code=415, detail="upload must be an MP4, MOV, AVI, or MKV video")
    if file.content_type and file.content_type not in _VIDEO_UPLOAD_CONTENT_TYPES:
        raise HTTPException(status_code=415, detail="upload content type is not a supported video")
    staging = settings.upload_dir / f".upload_{uuid4().hex}.part"
    try:
        copied, digest = await run_in_threadpool(_copy_upload_limited, file.file, staging)
    except _UploadTooLarge as exc:
        staging.unlink(missing_ok=True)
        raise HTTPException(status_code=413, detail="video exceeds the 2 GB upload limit") from exc
    except _UploadDiskFull as exc:
        staging.unlink(missing_ok=True)
        raise HTTPException(status_code=507, detail="not enough free disk space for this upload") from exc
    except Exception:
        staging.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    with _job_source_lock:
        existing = next(settings.upload_dir.glob(f"blob_{digest}.*"), None)
        if existing is None:
            dest = settings.upload_dir / f"blob_{digest}{ext}"
            staging.replace(dest)
        else:
            dest = existing
            staging.unlink(missing_ok=True)
    return {
        "ok": True,
        "path": str(dest),
        "filename": file.filename,
        "bytes": copied,
        "deduplicated": existing is not None,
    }


# ─── Calibrations ─────────────────────────────────────────────

@app.get("/api/calibrations")
def list_calibrations() -> list[dict]:
    cal_list = rows("SELECT * FROM calibrations ORDER BY created_at DESC")
    for c in cal_list:
        c["image_points"] = loads(c.get("image_points_json", "[]"), [])
        c["field_points"] = loads(c.get("field_points_json", "[]"), [])
        c["section_of_interest"] = loads(c.get("section_of_interest_json"), None)
    return cal_list


def normalize_section(raw: dict | None) -> dict | None:
    """Clamp a section-of-interest rect to 0..1 and order its corners.

    Returns None for malformed rects and for spans under 10% (which the
    inference loader ignores anyway — see inference.load_calibration).
    """
    if not isinstance(raw, dict):
        return None
    try:
        xs = sorted(max(0.0, min(1.0, float(raw[k]))) for k in ("x1", "x2"))
        ys = sorted(max(0.0, min(1.0, float(raw[k]))) for k in ("y1", "y2"))
    except (KeyError, TypeError, ValueError):
        return None
    if xs[1] - xs[0] < 0.1 or ys[1] - ys[0] < 0.1:
        return None
    return {"x1": xs[0], "y1": ys[0], "x2": xs[1], "y2": ys[1]}


@app.post("/api/calibrations/preview")
def preview_calibration(payload: CalibrationIn) -> dict[str, object]:
    """Fit a homography without saving — used by the editor for live RMS feedback."""
    return {"ok": True, **fit_homography(payload.image_points, payload.field_points, payload.image_size)}


@app.post("/api/calibrations")
def create_calibration(payload: CalibrationIn) -> dict[str, object]:
    fit = fit_homography(payload.image_points, payload.field_points, payload.image_size)
    return _save_calibration(payload, fit)


def _save_calibration(payload: CalibrationIn, fit: dict, lens: dict | None = None) -> dict[str, object]:
    cal_id = payload.calibration_id or f"cal_{uuid4().hex[:12]}"
    now = utcnow()
    section = normalize_section(payload.section_of_interest)
    section_json = dumps(section) if section else None
    with tx() as conn:
        row = None
        if payload.camera_role is None or "section_of_interest" not in payload.model_fields_set:
            row = conn.execute(
                "SELECT homography_json, section_of_interest_json FROM calibrations WHERE calibration_id = ?",
                (cal_id,),
            ).fetchone()
        if "section_of_interest" not in payload.model_fields_set:
            # Callers that don't know about the field keep the stored crop.
            if row:
                section_json = row["section_of_interest_json"]
        role = payload.camera_role or saved_camera_role(row)
        metadata = lens or fit["homography"]
        if role == "side":
            if not section_json:
                raise HTTPException(status_code=422, detail="Draw a field area for this side camera.")
            if metadata is None:
                raise HTTPException(status_code=422, detail="The side camera needs a usable calibration.")
            metadata = (lens or {"matrix": fit["homography"]}) | {"camera_role": "side"}
        homography_json = dumps(metadata) if metadata is not None else None
        conn.execute(
            """
            INSERT INTO calibrations
              (calibration_id, event_key, camera_label, image_points_json, field_points_json,
               homography_json, section_of_interest_json, rms_error, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(calibration_id) DO UPDATE SET
              event_key=excluded.event_key,
              camera_label=excluded.camera_label,
              image_points_json=excluded.image_points_json,
              field_points_json=excluded.field_points_json,
              homography_json=excluded.homography_json,
              section_of_interest_json=excluded.section_of_interest_json,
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
                section_json,
                fit["rms_error"],
                now,
                now,
            ),
        )
    return {"ok": True, "calibration_id": cal_id, **fit}


@app.post("/api/calibrations/tags")
def tag_calibration(payload: TagCalibrationIn) -> dict[str, object]:
    if bool(payload.job_id) == bool(payload.match_key):
        raise HTTPException(status_code=400, detail="Choose one recorded job or cached match.")
    section = normalize_section(payload.section_of_interest)
    camera_role = payload.camera_role
    if camera_role is None and payload.calibration_id:
        camera_role = saved_camera_role(one(
            "SELECT homography_json FROM calibrations WHERE calibration_id = ?", (payload.calibration_id,),
        ))
    if payload.section_of_interest is not None and section is None:
        raise HTTPException(status_code=422, detail="The field area must span at least 10% of the frame.")
    if camera_role == "side" and section is None:
        raise HTTPException(status_code=422, detail="Draw a field area for this side camera.")
    if payload.job_id:
        job = one("SELECT * FROM inference_jobs WHERE job_id = ?", (payload.job_id,))
        if not job:
            raise HTTPException(status_code=404, detail="Recorded job not found.")
        params = loads(job["params_json"], {}) or {}
        source = _job_video_source(job, params)
        match_key = job.get("match_key")
        event_key = job.get("event_key") or (match_key.split("_")[0] if match_key else None)
        calibration_id = params.get("calibration_id")
        if section is None and "section_of_interest" not in payload.model_fields_set and calibration_id:
            cal = one("SELECT section_of_interest_json FROM calibrations WHERE calibration_id = ?", (calibration_id,))
            if cal:
                section = normalize_section(loads(cal["section_of_interest_json"]))
    else:
        match_key = payload.match_key
        source = _owned_file_path(_match_video_path(match_key), settings.upload_dir)
        event_key = match_key.split("_")[0]
    if source is None:
        raise HTTPException(status_code=404, detail="The source recording is unavailable.")
    layout_event = payload.event_key or event_key or ""
    year = payload.season or (int(layout_event[:4]) if layout_event[:4].isdigit() else 2026)
    try:
        layout, dimensions = load_layout(year, payload.field)
        if payload.tag_centers:
            if camera_role != "side" or section is None:
                raise ValueError("Marked tag centers require a side-camera field area.")
            for tag, (x, y) in payload.tag_centers.items():
                if tag not in layout:
                    raise ValueError(f"Tag {tag} is not in the selected field layout.")
                if not (section["x1"] <= x <= section["x2"] and section["y1"] <= y <= section["y2"]):
                    raise ValueError(f"The center for tag {tag} is outside the side-camera field area.")
        anchors, size, decoded = scan_tags(
            source, payload.frame_time, section, set(layout), side_view=camera_role == "side",
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    width, height = size
    length, field_width = dimensions
    def field_position(tag):
        x, y, _ = layout[tag].mean(axis=0)
        return [1 - x/length, y/field_width]

    tags = [{"id": tag, "corners": (corners / [width, height]).tolist(), "field_position": field_position(tag)}
            for tag, corners in sorted(anchors.items())]
    result = {"ok": True, "season": year, "field": payload.field, "tags": tags,
              "decoded_ids": decoded, "minimum_tags": MIN_TAGS, "section_of_interest": section}
    marked = {tag: (x * width, y * height) for tag, (x, y) in payload.tag_centers.items() if tag not in anchors}
    if camera_role == "side":
        result["layout_tags"] = [{"id": tag, "field_position": field_position(tag)} for tag in sorted(layout)]
        result["marked_ids"] = sorted(marked)
    try:
        lens = fit_camera(anchors, layout, dimensions, size, section, side_view=camera_role == "side",
                          marked_centers=marked)
    except ValueError as exc:
        if payload.save:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {**result, "available": False, "reason": str(exc)}
    result.update(available=True, rms_error=lens["rms_error"])
    if "field_x_range" in lens:
        result["field_x_range"] = lens["field_x_range"]
    if "held_out_tag_error_px" in lens:
        result["held_out_tag_error_px"] = lens["held_out_tag_error_px"]
    if payload.save:
        lens["tag_fit"] = {"season": year, "field": payload.field, "ids": [tag["id"] for tag in tags]}
        if marked:
            lens["tag_fit"].update(tag_centers={tag: payload.tag_centers[tag] for tag in marked},
                                   source_id=payload.job_id or f"yt:{payload.match_key}", frame_time=payload.frame_time,
                                   image_size=[width, height])
        saved = _save_calibration(CalibrationIn(
            calibration_id=payload.calibration_id,
            event_key=payload.event_key if "event_key" in payload.model_fields_set else event_key,
            camera_label=payload.camera_label.strip() or "Main camera",
            camera_role=camera_role,
            section_of_interest=section,
        ), {"homography": lens["matrix"], "rms_error": lens["rms_error"]}, lens)
        result["calibration_id"] = saved["calibration_id"]
    return result


# ─── Watch bots ───────────────────────────────────────────────

@app.post("/api/watch-bots")
def create_watch_bot(payload: WatchBotIn) -> dict[str, object]:
    try:
        load_side_views(payload.settings.get("calibration_id"), payload.settings.get("side_calibration_ids"))
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    watch_bot_id = f"wb_{uuid4().hex[:12]}"
    now = utcnow()
    settings_json = dumps(payload.settings)
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO watch_bots
              (watch_bot_id, name, stream_url, event_key, enabled, auto_track,
               settings_json, status, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                watch_bot_id,
                payload.name,
                payload.stream_url,
                payload.event_key,
                1 if payload.start else 0,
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
    stopped = stop_watch_bot(watch_bot_id)
    if stopped.get("stopping"):
        raise HTTPException(
            status_code=409,
            detail="watch bot is still stopping; wait for it to become idle before deleting",
        )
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

def _snapshot_revision() -> str:
    versioned_tables = (
        ("events", "updated_at"),
        ("teams", "updated_at"),
        ("matches", "updated_at"),
        ("calibrations", "updated_at"),
        ("inference_jobs", "updated_at"),
        ("event_teams", None),
        ("match_alliances", None),
    )
    state: list[object] = [str(settings.db_path)]
    with tx() as conn:
        for table, updated_column in versioned_tables:
            updated_sql = f", COALESCE(MAX({updated_column}), '') AS max_updated" if updated_column else ""
            row = conn.execute(
                f"SELECT COUNT(*) AS row_count{updated_sql} FROM {table}"
            ).fetchone()
            state.append((table, row.get("row_count", 0), row.get("max_updated", "")))
    return hashlib.sha256(dumps(state).encode("utf-8")).hexdigest()[:24]


def _snapshot_matches() -> list[dict[str, object]]:
    matches = rows(
        """
        SELECT m.match_key, m.event_key, m.comp_level, m.set_number,
               m.match_number, m.scheduled_time, m.actual_time, m.red_score,
               m.blue_score, m.status, m.raw_tba_json, m.cloud_revision,
               m.updated_at,
               EXISTS(SELECT 1 FROM match_videos mv WHERE mv.match_key = m.match_key) AS has_video
        FROM matches m
        ORDER BY m.event_key, m.comp_level, m.match_number
        """
    )
    for match in matches:
        raw = loads(match.pop("raw_tba_json", None), {})
        match.update(match_auto_summary(raw if isinstance(raw, dict) else {}))
    return matches


def _build_offline_snapshot() -> dict[str, object]:
    return {
        "events": rows(
            """
            SELECT event_key, name, city, venue, start_date, end_date, status,
                   official, followed, cloud_revision, updated_at
            FROM events ORDER BY start_date DESC
            """
        ),
        "teams": rows(
            """
            SELECT team_key, team_number, nickname, city, state_prov, country,
                   cloud_revision, updated_at
            FROM teams ORDER BY team_number
            """
        ),
        "event_teams": rows("SELECT event_key, team_key FROM event_teams ORDER BY event_key, team_key"),
        "matches": _snapshot_matches(),
        "match_alliances": rows("SELECT * FROM match_alliances ORDER BY match_key, alliance, station"),
        "calibrations": rows("SELECT * FROM calibrations ORDER BY created_at DESC"),
        "jobs": rows(
            """
            SELECT j.*,
                   EXISTS(SELECT 1 FROM tracks t WHERE t.job_id = j.job_id) AS has_tracks,
                   EXISTS(
                     SELECT 1 FROM tracks t JOIN track_points p ON p.track_id = t.track_id
                     WHERE t.job_id = j.job_id AND p.field_x IS NOT NULL AND p.field_y IS NOT NULL
                   ) AS has_projection
            FROM inference_jobs j ORDER BY j.started_at DESC LIMIT 200
            """
        ),
    }


def _get_offline_snapshot() -> tuple[str, dict[str, object]]:
    revision = _snapshot_revision()
    etag = f'"{revision}"'
    with _snapshot_lock:
        if _snapshot_cache["etag"] != etag or _snapshot_cache["value"] is None:
            snapshot = _build_offline_snapshot()
            _snapshot_cache["etag"] = etag
            _snapshot_cache["value"] = snapshot
        return etag, _snapshot_cache["value"]  # type: ignore[return-value]

@app.get("/api/offline/snapshot")
def offline_snapshot(request: Request) -> Response:
    etag, snapshot = _get_offline_snapshot()
    headers = {"Cache-Control": "no-cache", "ETag": etag}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return JSONResponse(snapshot, headers=headers)


# ─── Local inference hook ─────────────────────────────────────

@app.post("/api/inference/video")
def direct_video_inference(payload: LocalVideoInferenceIn) -> dict[str, object]:
    try:
        load_side_views(payload.calibration_id, payload.side_calibration_ids)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    future = inference_executor.submit_future(
        f"direct:{uuid4().hex}",
        run_video_inference,
        video_path=payload.video_path,
        model_path=payload.model_path,
        event_key=payload.event_key,
        match_key=payload.match_key,
        calibration_id=payload.calibration_id,
        side_calibration_ids=payload.side_calibration_ids,
        confidence=payload.confidence,
        iou_threshold=payload.iou_threshold,
        frame_stride=payload.frame_stride,
        max_fps=payload.max_fps,
        max_width=payload.max_width,
        max_frames=payload.max_frames,
        detect_match_bounds=payload.detect_match_bounds,
        match_duration_seconds=payload.match_duration_seconds or 163.0,
        manual_match_start_seconds=payload.manual_match_start_seconds,
    )
    if future is None:
        raise HTTPException(status_code=503, detail="local inference queue is full")
    return future.result()
