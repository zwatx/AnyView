from __future__ import annotations

import queue
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from math import hypot
from pathlib import Path
from typing import Callable
from uuid import uuid4

import cv2

from .bumper_digits import lineup_suggestions, save_lineup_suggestions
from .config import settings
from .db import dumps, loads, one, rows, tx, utcnow
from .execution import inference_executor
from .identity import solve_job
from .inference import (
    DetectionPipeline,
    append_log,
    crop_to_section,
    get_model_adapter,
    load_camera_setup,
    load_side_views,
    preferred_recorded_detector,
    run_video_inference,
    write_job_outputs,
)
from .match_bounds import DEFAULT_MATCH_DURATION_SECONDS, find_scoreboard_robot_icon
from .model_adapter import OnnxModelAdapter

# One runner thread per watch bot. Threads are in-memory; persisted `enabled`
# intent recreates them after a server restart.
_RUNNERS: dict[str, "WatchBotRunner"] = {}
_RUNNERS_LOCK = threading.Lock()

DEFAULTS = {
    "confidence": 0.5,          # detection threshold for both start-detection and match inference
    "iou_threshold": 0.55,
    "detect_fps": 5.0,          # sampling rate while waiting for a match — frames before
                                # the start trigger are never recorded, so latency here is
                                # footage the refinement pass can't recover
    "infer_fps": 10.0,          # sampling rate for inference during a match
    "max_width": 960,           # working resolution for inference
    "min_robots_start": 4,      # robots on the field to call a match start
    "start_consecutive": 3,     # consecutive official-icon samples required
    "start_arm_seconds": 1.0,   # observe staged robots before motion can trigger
    "start_motion_pixels": 8.0, # robot-center movement at the 640px detector scale
    "start_moving_robots": 2,    # this many moving robots indicates match play
    "start_motion_consecutive": 2,
    "allow_motion_start": False, # opt in only for fixed feeds without a scoreboard
    "end_seconds": 12.0,        # this long below the threshold ends the match
    "min_match_seconds": 150.0, # do not treat normal broadcast cutaways as match end
    "max_match_seconds": 185.0, # official 163 s match + field/broadcast buffer
    "match_cooldown_seconds": 60.0,
    "calibration_id": None,
    "auto_pair_schedule": True,
    "refine_after_capture": True,  # re-run the recording at refine_fps once the match ends
    "refine_fps": 20.0,            # upload-grade sampling rate for the refinement pass
}

# Refinement passes run one at a time to bound their own model/CPU load.
_REFINE_LOCK = threading.Lock()


# ─── Stream resolution ───────────────────────────────────────

_DIRECT_PREFIXES = ("rtsp://", "rtmp://", "udp://", "srt://")
_DIRECT_SUFFIXES = (".m3u8", ".mp4", ".ts", ".mkv", ".flv", ".mov", ".avi")
_STREAM_OPEN_TIMEOUT_MS = 15_000
_STREAM_READ_TIMEOUT_MS = 10_000


def _yt_dlp_cmd() -> list[str] | None:
    import sys
    # Prefer the yt-dlp that ships in this project's venv (next to the running
    # interpreter). A stale yt-dlp elsewhere on PATH — e.g. a system/conda one —
    # can fail YouTube's signature extraction and silently return only a 360p
    # stream, so PATH lookup is the last resort, not the first.
    venv_exe = Path(sys.executable).with_name("yt-dlp")
    if venv_exe.exists():
        return [str(venv_exe)]
    try:
        import yt_dlp  # noqa: F401
        return [sys.executable, "-m", "yt_dlp"]
    except ImportError:
        pass
    exe = shutil.which("yt-dlp")
    return [exe] if exe else None


# yt-dlp needs ffmpeg to merge YouTube's separate 1080p video + audio streams.
# When the server runs with a restricted PATH (no /opt/homebrew, /usr/local),
# it silently can't find ffmpeg and falls back to a 360p progressive stream —
# so locate ffmpeg ourselves and pass --ffmpeg-location.
def _ffmpeg_location() -> str | None:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    for candidate in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/usr/bin/ffmpeg"):
        if Path(candidate).exists():
            return candidate
    return None


def resolve_stream_url(url: str) -> str:
    """Return a URL OpenCV/ffmpeg can open directly.

    Page URLs (YouTube, Twitch, …) are resolved to their media URL with
    yt-dlp; direct media URLs and local paths pass through untouched.
    """
    stripped = url.strip()
    lowered = stripped.lower()
    if Path(stripped).expanduser().exists():
        return str(Path(stripped).expanduser())
    if lowered.startswith(_DIRECT_PREFIXES) or lowered.split("?")[0].endswith(_DIRECT_SUFFIXES):
        return stripped
    cmd = _yt_dlp_cmd()
    if not cmd:
        raise RuntimeError("yt-dlp is not installed — needed to resolve stream page URLs (pip install yt-dlp)")
    result = subprocess.run(
        cmd + ["-g", "-f", "best[height<=720]/best", "--no-playlist", stripped],
        capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0:
        raise RuntimeError(f"yt-dlp could not resolve the stream: {result.stderr.strip().splitlines()[-1] if result.stderr.strip() else 'unknown error'}")
    media_url = result.stdout.strip().splitlines()[0] if result.stdout.strip() else ""
    if not media_url:
        raise RuntimeError("yt-dlp returned no media URL for this stream")
    return media_url


def download_video(
    url: str,
    job_id: str,
    cancel_check: Callable[[], bool] | None = None,
) -> Path:
    """Download a VOD (e.g. a YouTube match video) into data/uploads."""
    cmd = _yt_dlp_cmd()
    if not cmd:
        raise RuntimeError("yt-dlp is not installed — needed to download video URLs (pip install yt-dlp)")
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    dest = settings.upload_dir / f"{job_id}_download.mp4"
    # Prefer merged 1080p (separate video+audio streams give true 1080p on
    # YouTube, where progressive mp4 tops out at 360-720p); fall back to the
    # best progressive stream when a merge tool isn't available.
    ffmpeg = _ffmpeg_location()
    process = subprocess.Popen(
        cmd + [
            "-f", "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
            "--merge-output-format", "mp4",
            *(["--ffmpeg-location", ffmpeg] if ffmpeg else []),
            "--no-playlist", "-o", str(dest), url,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 1800
    while True:
        try:
            stdout, stderr = process.communicate(timeout=0.25)
            break
        except subprocess.TimeoutExpired:
            if cancel_check and cancel_check():
                process.terminate()
                try:
                    process.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate()
                for partial in dest.parent.glob(f"{dest.name}*"):
                    partial.unlink(missing_ok=True)
                raise InterruptedError("download cancelled")
            if time.monotonic() >= deadline:
                process.kill()
                process.communicate()
                raise RuntimeError("download timed out")
    if process.returncode != 0 or not dest.exists():
        detail = stderr.strip().splitlines()[-1] if stderr.strip() else "unknown error"
        raise RuntimeError(f"download failed: {detail}")
    return dest


# ─── Match pairing ───────────────────────────────────────────

def guess_match_key(event_key: str | None) -> str | None:
    """Pair a detected match with the TBA schedule by wall-clock proximity."""
    if not event_key:
        return None
    now_epoch = datetime.now(timezone.utc).timestamp()
    candidates = rows(
        """
        SELECT m.match_key, m.scheduled_time, m.actual_time
        FROM matches m
        WHERE m.event_key = ? AND m.status != 'played'
          AND NOT EXISTS (
            SELECT 1 FROM inference_jobs j
            WHERE j.match_key = m.match_key AND j.status IN ('processing', 'complete')
          )
        """,
        (event_key,),
    )
    best_key, best_delta = None, 15 * 60.0  # within 15 minutes of schedule
    for m in candidates:
        raw = m.get("actual_time") or m.get("scheduled_time")
        try:
            ts = float(raw)
        except (TypeError, ValueError):
            continue
        delta = abs(now_epoch - ts)
        if delta < best_delta:
            best_key, best_delta = m["match_key"], delta
    return best_key


def _moving_robot_count(previous: list, current: list, min_distance: float) -> int:
    """Greedily match same-alliance detections and count meaningful movement."""
    available = list(previous)
    moved = 0
    for detection in current:
        x1, y1, x2, y2 = detection.bbox
        center = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)
        candidates = []
        for index, prior in enumerate(available):
            if getattr(prior, "label", None) != getattr(detection, "label", None):
                continue
            px1, py1, px2, py2 = prior.bbox
            distance = hypot(center[0] - (px1 + px2) / 2.0, center[1] - (py1 + py2) / 2.0)
            candidates.append((distance, index))
        if not candidates:
            continue
        distance, index = min(candidates)
        available.pop(index)
        if distance >= min_distance:
            moved += 1
    return moved


# ─── Runner ──────────────────────────────────────────────────

class _MatchCapture:
    """Everything owned by one detected match: recording, inference worker, job row."""

    WORKER_JOIN_TIMEOUT = 120.0
    WORKER_ABORT_JOIN_TIMEOUT = 2.0

    def __init__(
        self,
        runner: "WatchBotRunner",
        frame_shape,
        fps: float,
        start_video_ts: float,
        start_reason: str = "unknown",
    ) -> None:
        self.runner = runner
        self.fps = fps
        self.start_video_ts = start_video_ts
        self.start_reason = start_reason
        self.job_id = f"job_{uuid4().hex[:12]}"
        self.match_key = (
            guess_match_key(runner.event_key)
            if runner.event_key and runner.opts.get("auto_pair_schedule", True)
            else None
        )
        stamp = datetime.now().strftime("%H%M%S")
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        self.video_path = settings.upload_dir / f"{runner.watch_bot_id}_{stamp}_{self.job_id}.mp4"
        h, w = frame_shape[:2]
        self.frame_size = (w, h)
        self.writer = cv2.VideoWriter(
            str(self.video_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, self.frame_size,
        )
        if not self.writer.isOpened():
            self.writer.release()
            raise RuntimeError(f"could not open match recording at {self.video_path}")
        self.next_write_ts = start_video_ts
        self.frames_written = 0
        self.queue: queue.Queue = queue.Queue(maxsize=64)
        self.frames: list[dict] = []
        self.dropped = 0
        self.worker_error: BaseException | None = None
        self.worker_done = threading.Event()
        self.worker_stop = threading.Event()
        self.accepting_frames = True
        self.finalized = False
        self.last_robot_count = 0
        self.last_robot_ts = start_video_ts
        self.last_inference_ts = start_video_ts
        # fps here is the tracker's lost-timeout unit — source frames, not the
        # sampled inference rate.
        self.pipeline = DetectionPipeline(
            runner.adapter,
            confidence=runner.opts["confidence"],
            iou_threshold=runner.opts["iou_threshold"],
            homography=runner.homography,
            camera_lens=getattr(runner, "camera_lens", None),
            fps=fps,
            section=runner.section,
            side_views=getattr(runner, "side_views", ()),
        )
        now = utcnow()
        params = {
            "watch_bot_id": runner.watch_bot_id,
            "stream_url": runner.stream_url,
            "confidence": runner.opts["confidence"],
            "iou_threshold": runner.opts["iou_threshold"],
            "max_fps": runner.opts["infer_fps"],
            "max_width": runner.opts["max_width"],
            "calibration_id": runner.opts.get("calibration_id"),
            "video_path": str(self.video_path),
            "start_reason": start_reason,
        }
        if runner.opts.get("side_calibration_ids"):
            params["side_calibration_ids"] = runner.opts["side_calibration_ids"]
        with tx() as conn:
            conn.execute(
                """
                INSERT INTO inference_jobs
                  (job_id, request_id, event_key, match_key, model_id, status, progress,
                   source_type, source_ref, params_json, started_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'processing', 0, 'stream', ?, ?, ?, ?)
                """,
                (
                    self.job_id, runner.watch_bot_id, runner.event_key, self.match_key,
                    "onnx-local", str(self.video_path), dumps(params), now, now,
                ),
            )
        self.params = params
        append_log(self.job_id, "ok", f"Match start detected on {runner.name_label} — recording + live inference")
        if self.match_key:
            append_log(self.job_id, "info", f"Paired with {self.match_key} from the TBA schedule")
        self.worker = threading.Thread(
            target=self._inference_loop, name=f"wb-infer-{self.job_id}", daemon=True,
        )
        self.worker.start()

    def add_frame(self, frame, video_ts: float) -> None:
        interval = 1.0 / self.fps
        while video_ts + interval * 0.01 >= self.next_write_ts:
            self.writer.write(frame)
            self.frames_written += 1
            self.next_write_ts += interval

    def normalize_frame(self, frame):
        """Keep a capture stable if a reconnected stream changes resolution."""
        if (frame.shape[1], frame.shape[0]) != self.frame_size:
            return cv2.resize(frame, self.frame_size, interpolation=cv2.INTER_AREA)
        return frame

    def submit_for_inference(self, frame, frame_index: int, video_ts: float) -> None:
        self.ensure_worker_healthy()
        if not self.accepting_frames:
            return
        item = (frame.copy(), frame_index, video_ts)
        try:
            self.queue.put_nowait(item)
        except queue.Full:
            # drop the OLDEST queued frame: the worker stays close to real time,
            # which keeps last_robot_ts fresh for match-end detection
            self.dropped += 1
            try:
                self.queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self.queue.put_nowait(item)
            except queue.Full:
                pass

    def _inference_loop(self) -> None:
        try:
            while not self.worker_stop.is_set():
                item = self.queue.get()
                if item is None:
                    return
                frame, frame_index, video_ts = item
                rel_ts = video_ts - self.start_video_ts
                dets = self.pipeline.process(
                    frame, frame_index, rel_ts, max_width=self.runner.opts["max_width"],
                )
                self.frames.append({
                    "frame_index": frame_index,
                    "video_ts": round(rel_ts, 4),
                    "detections": dets,
                })
                self.last_robot_count = len(dets)
                self.last_inference_ts = video_ts
                if len(dets) >= 2:
                    self.last_robot_ts = video_ts
        except BaseException as exc:
            self.worker_error = exc
        finally:
            self.accepting_frames = False
            self.worker_done.set()

    def ensure_worker_healthy(self) -> None:
        if self.worker_error is not None:
            raise RuntimeError(f"live inference worker failed: {self.worker_error}") from self.worker_error
        if self.worker_done.is_set() and not self.finalized:
            raise RuntimeError("live inference worker stopped unexpectedly")

    def _signal_worker_stop(self) -> None:
        """Stop accepting frames and enqueue a sentinel without ever blocking."""
        self.accepting_frames = False
        for _ in range(self.queue.maxsize + 1):
            try:
                self.queue.put_nowait(None)
                return
            except queue.Full:
                try:
                    self.queue.get_nowait()
                    self.dropped += 1
                except queue.Empty:
                    continue

    def _mark_failed(self, exc: BaseException) -> None:
        message = str(exc) or exc.__class__.__name__
        with tx() as conn:
            conn.execute(
                "UPDATE inference_jobs SET status = 'failed', error = ?, updated_at = ? WHERE job_id = ?",
                (message, utcnow(), self.job_id),
            )
        append_log(self.job_id, "err", f"Match finalize failed: {message}")

    def finalize(self, reason: str) -> None:
        if self.finalized:
            return
        self.finalized = True
        try:
            self.writer.release()
            self._signal_worker_stop()
            self.worker.join(timeout=self.WORKER_JOIN_TIMEOUT)
            if self.worker.is_alive():
                self.worker_stop.set()
                self._signal_worker_stop()
                self.worker.join(timeout=self.WORKER_ABORT_JOIN_TIMEOUT)
            if self.worker.is_alive():
                raise RuntimeError("live inference worker did not stop before persistence")
            if self.worker_error is not None:
                raise RuntimeError(
                    f"live inference worker failed: {self.worker_error}"
                ) from self.worker_error

            elapsed = self.frames[-1]["video_ts"] if self.frames else 0.0
            outputs = write_job_outputs(
                self.job_id,
                frames=self.frames,
                video_width=self.frame_size[0],
                video_height=self.frame_size[1],
                source_fps=self.fps,
                effective_fps=self.runner.opts["infer_fps"],
                confidence=self.runner.opts["confidence"],
                iou_threshold=self.runner.opts["iou_threshold"],
                total_detections=self.pipeline.total_detections,
                source_path=self.video_path,
            )
            track_count = self.pipeline.save_tracks(self.job_id, self.match_key)
            self.params.update(outputs)
            self.params["frames_processed"] = len(self.frames)
            self.params["frames_recorded"] = self.frames_written
            self.params["total_detections"] = self.pipeline.total_detections
            if self.params.get("side_calibration_ids"):
                self.params["side_fusion"] = self.pipeline.side_fusion
            self.params["dropped_inference_frames"] = self.dropped
            self.params["source_fps"] = self.fps
            self.params["effective_fps"] = self.runner.opts["infer_fps"]
            with tx() as conn:
                conn.execute(
                    """
                    UPDATE inference_jobs
                    SET status = 'complete', progress = 1, params_json = ?, completed_at = ?, updated_at = ?
                    WHERE job_id = ?
                    """,
                    (dumps(self.params), utcnow(), utcnow(), self.job_id),
                )
            append_log(
                self.job_id, "ok",
                f"Match capture complete ({reason}): {elapsed:.0f}s, {len(self.frames)} inferred frames, "
                f"{self.pipeline.total_detections} detections, {track_count} tracks"
                + (f", {self.dropped} frames dropped under load" if self.dropped else ""),
            )
            if self.runner.opts.get("refine_after_capture") and self.frames and self.video_path.exists():
                if not inference_executor.submit(f"refine:{self.job_id}", self._refine):
                    append_log(
                        self.job_id, "warn",
                        "Refinement deferred: the bounded inference queue is full; live results remain active",
                    )
        except BaseException as exc:
            self._mark_failed(exc)
            raise

    def _refine(self) -> None:
        """Re-run the full recording at upload-grade sampling, replacing the live results.

        The live pass only sees frames sampled at infer_fps (minus any dropped
        under load); the recording has every frame. Re-inferring it closes the
        accuracy gap with upload jobs. The live results stay in place until the
        refinement lands, and are restored untouched if it fails.
        """
        stage_job_id = f"{self.job_id}_refine_{uuid4().hex[:8]}"
        with tx() as conn:
            manual_pins = DetectionPipeline._snapshot_manual_pins(conn, self.job_id)
        refine_fps = float(self.runner.opts.get("refine_fps") or 20.0)
        with _REFINE_LOCK:
            append_log(self.job_id, "info",
                       f"Refinement pass started: re-running the recording at {refine_fps:g} fps")
            try:
                result = run_video_inference(
                    video_path=str(self.video_path),
                    event_key=self.runner.event_key,
                    match_key=self.match_key,
                    job_id=stage_job_id,
                    calibration_id=self.runner.opts.get("calibration_id"),
                    side_calibration_ids=self.runner.opts.get("side_calibration_ids"),
                    auto_calibrate=self.runner.opts.get("calibration_mode", "auto") == "auto",
                    model_id=preferred_recorded_detector(),
                    confidence=self.runner.opts["confidence"],
                    iou_threshold=self.runner.opts["iou_threshold"],
                    max_fps=refine_fps,
                    max_width=self.runner.opts["max_width"],
                    detect_match_bounds=self.start_reason == "official start icon",
                    match_duration_seconds=DEFAULT_MATCH_DURATION_SECONDS,
                )
            except Exception as exc:
                self._discard_staged_job(stage_job_id)
                append_log(self.job_id, "warn",
                           f"Refinement failed — keeping live results: {exc}")
                return
            try:
                # Apply human answers and solve them against the staged segments
                # before publishing, while the original generation stays reviewable.
                with tx() as conn:
                    DetectionPipeline._restore_manual_pins(
                        conn, stage_job_id, manual_pins, utcnow()
                    )
                solve_job(stage_job_id)

                row = one("SELECT params_json FROM inference_jobs WHERE job_id = ?", (stage_job_id,))
                params = loads(row.get("params_json"), {}) if row else {}
                params.update({
                    "watch_bot_id": self.runner.watch_bot_id,
                    "stream_url": self.runner.stream_url,
                    "refined": True,
                    "refine_fps": refine_fps,
                    "live_frames_processed": len(self.frames),
                    "live_total_detections": self.pipeline.total_detections,
                    "live_dropped_inference_frames": self.dropped,
                })
                self._promote_staged_job(stage_job_id, params)
            except Exception as exc:
                self._discard_staged_job(stage_job_id)
                append_log(self.job_id, "warn",
                           f"Refinement publish failed — keeping live results: {exc}")
                return
            append_log(self.job_id, "ok",
                       f"Refinement complete: {result['frames_processed']:,} frames "
                       f"({result['effective_fps']:.1f} fps effective), "
                       f"{result['total_detections']:,} detections, {result['tracks']} tracks "
                       f"(live pass had {len(self.frames):,} frames"
                       + (f", {self.dropped} dropped" if self.dropped else "") + ")")

    def _discard_staged_job(self, stage_job_id: str) -> None:
        """Best-effort cleanup; never touches the published live generation."""
        try:
            with tx() as conn:
                track_ids = [
                    row["track_id"] for row in conn.execute(
                        "SELECT track_id FROM tracks WHERE job_id = ?", (stage_job_id,)
                    ).fetchall()
                ]
                for track_id in track_ids:
                    conn.execute("DELETE FROM track_points WHERE track_id = ?", (track_id,))
                for table in (
                    "review_clusters", "identity_event_evidence", "identity_evidence",
                    "track_segments", "track_events", "tracks", "job_logs",
                ):
                    conn.execute(f"DELETE FROM {table} WHERE job_id = ?", (stage_job_id,))
                conn.execute("DELETE FROM inference_jobs WHERE job_id = ?", (stage_job_id,))
        except Exception:
            pass
        for path in settings.output_dir.glob(f"{stage_job_id}_*"):
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)

    def _promote_staged_job(self, stage_job_id: str, params: dict) -> None:
        """Atomically publish a complete staged refinement generation."""
        target = self.job_id
        token = uuid4().hex[:8]
        moves: list[tuple[Path | None, Path, Path | None]] = []

        # Crop filenames embed cluster ids. Rewrite them while still hidden in
        # the stage directory, then swap the whole directory at publish time.
        stage_crop_dir = settings.output_dir / f"{stage_job_id}_crops"
        if stage_crop_dir.exists():
            hints = lineup_suggestions(stage_job_id)
            if hints:
                save_lineup_suggestions(stage_job_id, {
                    track.replace(stage_job_id, target, 1): hint
                    for track, hint in hints.items() if track.startswith(f"{stage_job_id}_")
                })
            for crop in list(stage_crop_dir.iterdir()):
                renamed = crop.name.replace(stage_job_id, target)
                if renamed != crop.name:
                    crop.rename(crop.with_name(renamed))

        staged_paths = {path.name.replace(stage_job_id, target, 1): path
                        for path in settings.output_dir.glob(f"{stage_job_id}_*")}
        # A stage with no review crops must also remove the old crop generation.
        staged_paths.setdefault(f"{target}_crops", None)
        path_rewrites: dict[str, str] = {}

        try:
            for target_name, staged in staged_paths.items():
                destination = settings.output_dir / target_name
                backup = None
                if destination.exists():
                    backup = settings.output_dir / f".{target_name}.refine_backup_{token}"
                    destination.replace(backup)
                if staged is not None:
                    old = str(staged)
                    staged.replace(destination)
                    path_rewrites[old] = str(destination)
                moves.append((staged, destination, backup))

            for key in ("detections_path", "source_video_path"):
                if params.get(key) in path_rewrites:
                    params[key] = path_rewrites[params[key]]

            with tx() as conn:
                staged_job = conn.execute(
                    "SELECT model_id, completed_at FROM inference_jobs WHERE job_id = ? AND status = 'complete'",
                    (stage_job_id,),
                ).fetchone()
                if staged_job is None:
                    raise RuntimeError("staged refinement is not complete")

                old_track_ids = [
                    row["track_id"] for row in conn.execute(
                        "SELECT track_id FROM tracks WHERE job_id = ?", (target,)
                    ).fetchall()
                ]
                for track_id in old_track_ids:
                    conn.execute("DELETE FROM track_points WHERE track_id = ?", (track_id,))
                for table in (
                    "review_clusters", "identity_event_evidence", "identity_evidence",
                    "track_segments", "track_events", "tracks",
                ):
                    conn.execute(f"DELETE FROM {table} WHERE job_id = ?", (target,))

                conn.execute(
                    "UPDATE track_points SET track_id = replace(track_id, ?, ?)"
                    " WHERE track_id IN (SELECT track_id FROM tracks WHERE job_id = ?)",
                    (stage_job_id, target, stage_job_id),
                )
                conn.execute(
                    "UPDATE tracks SET track_id = replace(track_id, ?, ?), job_id = ? WHERE job_id = ?",
                    (stage_job_id, target, target, stage_job_id),
                )
                conn.execute(
                    "UPDATE track_events SET event_id = replace(event_id, ?, ?), job_id = ? WHERE job_id = ?",
                    (stage_job_id, target, target, stage_job_id),
                )
                conn.execute(
                    "UPDATE track_segments SET segment_id = replace(segment_id, ?, ?),"
                    " track_id = replace(track_id, ?, ?), job_id = ? WHERE job_id = ?",
                    (stage_job_id, target, stage_job_id, target, target, stage_job_id),
                )
                conn.execute(
                    "UPDATE identity_evidence SET evidence_id = replace(evidence_id, ?, ?),"
                    " segment_id = replace(segment_id, ?, ?), job_id = ? WHERE job_id = ?",
                    (stage_job_id, target, stage_job_id, target, target, stage_job_id),
                )
                conn.execute(
                    "UPDATE identity_event_evidence SET evidence_id = replace(evidence_id, ?, ?),"
                    " event_id = replace(event_id, ?, ?), job_id = ? WHERE job_id = ?",
                    (stage_job_id, target, stage_job_id, target, target, stage_job_id),
                )
                conn.execute(
                    "UPDATE review_clusters SET cluster_id = replace(cluster_id, ?, ?),"
                    " event_ids_json = replace(event_ids_json, ?, ?), job_id = ? WHERE job_id = ?",
                    (stage_job_id, target, stage_job_id, target, target, stage_job_id),
                )
                conn.execute("DELETE FROM job_logs WHERE job_id = ?", (stage_job_id,))
                conn.execute("DELETE FROM inference_jobs WHERE job_id = ?", (stage_job_id,))
                updated = conn.execute(
                    """
                    UPDATE inference_jobs
                    SET model_id = ?, status = 'complete', progress = 1,
                        params_json = ?, error = NULL, completed_at = ?, updated_at = ?
                    WHERE job_id = ?
                    """,
                    (staged_job["model_id"], dumps(params), staged_job["completed_at"],
                     utcnow(), target),
                )
                if updated.rowcount != 1:
                    raise RuntimeError("published watch job disappeared during refinement")
        except Exception:
            # Put the exact live files back if the DB swap did not commit.
            for staged, destination, backup in reversed(moves):
                if destination.exists() and staged is not None:
                    destination.replace(staged)
                if backup is not None and backup.exists():
                    backup.replace(destination)
            raise
        else:
            for _staged, _destination, backup in moves:
                if backup is None or not backup.exists():
                    continue
                try:
                    if backup.is_dir():
                        shutil.rmtree(backup, ignore_errors=True)
                    else:
                        backup.unlink(missing_ok=True)
                except OSError:
                    pass


class WatchBotRunner(threading.Thread):
    def __init__(self, bot: dict) -> None:
        super().__init__(name=f"watchbot-{bot['watch_bot_id']}", daemon=True)
        self.watch_bot_id = bot["watch_bot_id"]
        self.name_label = bot["name"]
        self.stream_url = bot["stream_url"]
        self.event_key = bot.get("event_key")
        self.auto_track = bool(bot.get("auto_track", 1))
        self.opts = {**DEFAULTS, **(loads(bot.get("settings_json"), {}) or {})}
        self.stop_event = threading.Event()
        self.state = "connecting"
        self.error: str | None = None
        self.started_at = utcnow()
        self.frames_read = 0
        self.matches_detected = 0
        self.last_detection_at: str | None = None
        self.last_robot_count = 0
        self.current_job_id: str | None = None
        self.session_id = f"ls_{uuid4().hex[:12]}"
        self.adapter: OnnxModelAdapter | None = None
        self.homography = None
        self.section = None

    # ── state helpers ──
    def _set_state(self, state: str, error: str | None = None) -> None:
        self.state = state
        self.error = error
        with tx() as conn:
            conn.execute(
                "UPDATE watch_bots SET status = ?, last_error = ?, updated_at = ?"
                " WHERE watch_bot_id = ?",
                (state, error, utcnow(), self.watch_bot_id),
            )
            conn.execute(
                "UPDATE live_sessions SET state = ?, updated_at = ? WHERE session_id = ?",
                (state, utcnow(), self.session_id),
            )

    def _log(self, level: str, message: str) -> None:
        append_log(self.watch_bot_id, level, message)

    def stop(self) -> None:
        self.stop_event.set()

    # ── main loop ──
    def run(self) -> None:
        now = utcnow()
        with tx() as conn:
            conn.execute(
                """
                INSERT INTO live_sessions (session_id, watch_bot_id, stream_url, event_key, state, started_at, updated_at)
                VALUES (?, ?, ?, ?, 'connecting', ?, ?)
                """,
                (self.session_id, self.watch_bot_id, self.stream_url, self.event_key, now, now),
            )
        try:
            self._run_stream()
        except Exception as exc:
            self._log("err", f"Watch bot crashed: {exc}")
            self._set_state("error", str(exc))
        finally:
            with tx() as conn:
                conn.execute(
                    "UPDATE live_sessions SET ended_at = ?, updated_at = ? WHERE session_id = ?",
                    (utcnow(), utcnow(), self.session_id),
                )
            if self.state not in ("error",):
                self._set_state("idle")
            with _RUNNERS_LOCK:
                if _RUNNERS.get(self.watch_bot_id) is self:
                    del _RUNNERS[self.watch_bot_id]

    def _open_capture(self) -> tuple[cv2.VideoCapture, float]:
        resolved = resolve_stream_url(self.stream_url)
        self.is_file = Path(resolved).expanduser().exists()
        if self.is_file:
            cap = cv2.VideoCapture(resolved)
        else:
            cap = cv2.VideoCapture(
                resolved,
                cv2.CAP_FFMPEG,
                [
                    cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,
                    _STREAM_OPEN_TIMEOUT_MS,
                    cv2.CAP_PROP_READ_TIMEOUT_MSEC,
                    _STREAM_READ_TIMEOUT_MS,
                ],
            )
        if not cap.isOpened():
            raise RuntimeError(f"could not open stream: {self.stream_url}")
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0) or 30.0
        if fps > 120:  # some HLS streams report bogus fps
            fps = 30.0
        return cap, fps

    def _open_capture_with_retry(self, state: str) -> tuple[cv2.VideoCapture, float] | None:
        attempt = 0
        while not self.stop_event.is_set():
            try:
                opened = self._open_capture()
            except Exception as exc:
                attempt += 1
                self._log("warn", f"Stream open failed — retrying (attempt {attempt}): {exc}")
                self._set_state(state, str(exc))
                if self.stop_event.wait(min(30.0, 2.0 * attempt)):
                    return None
                continue
            if attempt:
                self._log("ok", f"Stream connected after {attempt} failed attempt{'s' if attempt != 1 else ''}")
            return opened
        return None

    def _run_stream(self) -> None:
        if not settings.model_path.exists():
            raise RuntimeError(f"model not found at {settings.model_path}")
        self._log("info", f"Deploying watch bot on {self.stream_url}")
        # model classes: 0 = Blue Robots, 1 = Red Robots
        self.adapter = get_model_adapter(settings.model_path, labels=["blue", "red"])
        self.homography, self.section, self.camera_lens = load_camera_setup(self.opts.get("calibration_id"))
        self.side_views = load_side_views(self.opts.get("calibration_id"), self.opts.get("side_calibration_ids"))
        if self.opts.get("calibration_id") and self.homography is None:
            self._log("warn", f"Calibration {self.opts['calibration_id']} has no usable homography — captures will run without top-down")
        if self.section is not None:
            self._log("info", "Detection limited to the calibration's section of interest")

        opened = self._open_capture_with_retry("connecting")
        if opened is None:
            self._log("info", "Watch bot stopped before the stream opened")
            return
        cap, fps = opened
        self._log(
            "ok",
            f"Stream open at {fps:g} fps — watching for the official start icon or "
            f"sustained motion with ≥{self.opts['min_robots_start']} robots",
        )
        self._set_state("watching")

        detect_interval = max(1, round(fps / self.opts["detect_fps"]))
        infer_interval = max(1, round(fps / self.opts["infer_fps"]))
        official_hits = 0
        motion_hits = 0
        armed_since: float | None = None
        previous_detections: list = []
        cooldown_until = 0.0
        capture: _MatchCapture | None = None
        frame_index = -1
        video_ts = 0.0

        try:
            while not self.stop_event.is_set():
                ok, frame = cap.read()
                if not ok:
                    official_hits = 0
                    motion_hits = 0
                    armed_since = None
                    previous_detections = []
                    if getattr(self, "is_file", False):
                        # a local file / finished VOD has no more frames coming
                        if capture:
                            self._end_match(capture, "stream ended", resume=False)
                            capture = None
                        self._log("info", "Reached the end of the video")
                        break
                    self._log("warn", "Stream read failed — reconnecting")
                    cap.release()
                    opened = self._open_capture_with_retry("reconnecting")
                    if opened is None:
                        break
                    cap, fps = opened
                    detect_interval = max(1, round(fps / self.opts["detect_fps"]))
                    infer_interval = max(1, round(fps / self.opts["infer_fps"]))
                    self._set_state("match" if capture else "watching")
                    self._log("ok", f"Stream reconnected at {fps:g} fps")
                    continue
                frame_index += 1
                self.frames_read += 1
                if frame_index:
                    video_ts += 1.0 / fps

                if capture is None:
                    # WATCHING — staged robots arm the watcher; the official
                    # scoreboard icon or sustained robot motion starts capture.
                    if frame_index % detect_interval != 0:
                        continue
                    if video_ts < cooldown_until:
                        continue
                    detections = self._robot_detections(frame)
                    robots = len(detections)
                    self.last_robot_count = robots
                    if robots < self.opts["min_robots_start"]:
                        official_hits = 0
                        motion_hits = 0
                        armed_since = None
                        previous_detections = detections
                        continue

                    if armed_since is None:
                        armed_since = video_ts
                    icon_found = find_scoreboard_robot_icon(frame) is not None
                    official_hits = official_hits + 1 if icon_found else 0
                    moving = _moving_robot_count(
                        previous_detections,
                        detections,
                        float(self.opts["start_motion_pixels"]),
                    )
                    armed = video_ts - armed_since >= float(self.opts["start_arm_seconds"])
                    motion_positive = (
                        bool(self.opts.get("allow_motion_start"))
                        and armed
                        and moving >= int(self.opts["start_moving_robots"])
                    )
                    motion_hits = motion_hits + 1 if motion_positive else 0
                    previous_detections = detections

                    start_reason = None
                    if official_hits >= self.opts["start_consecutive"]:
                        start_reason = "official start icon"
                    elif motion_hits >= self.opts["start_motion_consecutive"]:
                        start_reason = "sustained robot motion"
                    if start_reason:
                        official_hits = 0
                        motion_hits = 0
                        armed_since = None
                        previous_detections = []
                        self.matches_detected += 1
                        self.last_detection_at = utcnow()
                        if not self.auto_track:
                            self._log("info", f"Match start detected by {start_reason} (auto-track off — not capturing)")
                            cooldown_until = video_ts + float(self.opts["match_cooldown_seconds"])
                            continue
                        capture = _MatchCapture(
                            self,
                            frame.shape,
                            fps,
                            video_ts,
                            start_reason=start_reason,
                        )
                        self.current_job_id = capture.job_id
                        self._set_state("match")
                        with tx() as conn:
                            conn.execute(
                                "UPDATE live_sessions SET guessed_match_key = ?, updated_at = ? WHERE session_id = ?",
                                (capture.match_key, utcnow(), self.session_id),
                            )
                        frame = capture.normalize_frame(frame)
                        capture.add_frame(frame, video_ts)
                        capture.submit_for_inference(frame, frame_index, video_ts)
                        self._log("ok", f"Match start detected by {start_reason} → job {capture.job_id}"
                                        + (f" ({capture.match_key})" if capture.match_key else ""))
                else:
                    # MATCH — record every frame, submit sampled frames for inference
                    capture.ensure_worker_healthy()
                    frame = capture.normalize_frame(frame)
                    capture.add_frame(frame, video_ts)
                    if frame_index % infer_interval == 0:
                        capture.submit_for_inference(frame, frame_index, video_ts)
                    self.last_robot_count = capture.last_robot_count
                    elapsed = video_ts - capture.start_video_ts
                    quiet = video_ts - capture.last_robot_ts
                    inference_fresh = video_ts - capture.last_inference_ts <= 2.0
                    if elapsed >= self.opts["max_match_seconds"]:
                        self._end_match(capture, "max match length reached")
                        capture = None
                        cooldown_until = video_ts + float(self.opts["match_cooldown_seconds"])
                    elif (
                        elapsed >= self.opts["min_match_seconds"]
                        and inference_fresh
                        and quiet >= self.opts["end_seconds"]
                    ):
                        self._end_match(capture, "field went quiet")
                        capture = None
                        cooldown_until = video_ts + float(self.opts["match_cooldown_seconds"])
        finally:
            try:
                if capture:
                    reason = "watch bot stopped" if self.stop_event.is_set() else "watch bot interrupted"
                    self._end_match(capture, reason, resume=False)
            finally:
                cap.release()
        self._log("info", "Watch bot stopped")

    def _robot_detections(self, frame) -> list:
        frame, _, _ = crop_to_section(frame, self.section)
        h, w = frame.shape[:2]
        target_w = 640
        if w > target_w:
            frame = cv2.resize(frame, (target_w, max(1, round(h * target_w / w))), interpolation=cv2.INTER_AREA)
        return self.adapter.predict(
            frame,
            confidence=self.opts["confidence"],
            iou_threshold=self.opts["iou_threshold"],
        )

    def _end_match(self, capture: _MatchCapture, reason: str, *, resume: bool = True) -> None:
        self._log("info", f"Match end ({reason}) — finalizing job {capture.job_id}")
        try:
            capture.finalize(reason)
        finally:
            self.current_job_id = None
        if resume and not self.stop_event.is_set():
            self._set_state("watching")

    # ── runtime snapshot for the API ──
    def snapshot(self) -> dict[str, object]:
        return {
            "state": self.state,
            "error": self.error,
            "started_at": self.started_at,
            "frames_read": self.frames_read,
            "matches_detected": self.matches_detected,
            "last_detection_at": self.last_detection_at,
            "last_robot_count": self.last_robot_count,
            "current_job_id": self.current_job_id,
            "session_id": self.session_id,
        }


# ─── Registry API ────────────────────────────────────────────

def start_watch_bot(watch_bot_id: str) -> dict[str, object]:
    bot = one("SELECT * FROM watch_bots WHERE watch_bot_id = ?", (watch_bot_id,))
    if not bot:
        raise KeyError("watch bot not found")
    with tx() as conn:
        conn.execute(
            "UPDATE watch_bots SET enabled = 1, last_error = NULL, updated_at = ?"
            " WHERE watch_bot_id = ?",
            (utcnow(), watch_bot_id),
        )
    with _RUNNERS_LOCK:
        existing = _RUNNERS.get(watch_bot_id)
        if existing and existing.is_alive():
            return {"ok": True, "already_running": True, **existing.snapshot()}
        runner = WatchBotRunner(bot)
        _RUNNERS[watch_bot_id] = runner
    runner.start()
    return {"ok": True, **runner.snapshot()}


def stop_watch_bot(watch_bot_id: str, timeout: float = 12.0) -> dict[str, object]:
    with tx() as conn:
        conn.execute(
            "UPDATE watch_bots SET enabled = 0, updated_at = ? WHERE watch_bot_id = ?",
            (utcnow(), watch_bot_id),
        )
    with _RUNNERS_LOCK:
        runner = _RUNNERS.get(watch_bot_id)
    if not runner or not runner.is_alive():
        with tx() as conn:
            conn.execute(
                "UPDATE watch_bots SET status = 'idle', updated_at = ? WHERE watch_bot_id = ?",
                (utcnow(), watch_bot_id),
            )
        return {"ok": True, "was_running": False}
    runner.stop()
    runner.join(timeout=timeout)
    return {"ok": True, "was_running": True, "stopping": runner.is_alive()}


def runner_snapshot(watch_bot_id: str) -> dict[str, object] | None:
    with _RUNNERS_LOCK:
        runner = _RUNNERS.get(watch_bot_id)
    return runner.snapshot() if runner and runner.is_alive() else None


def shutdown_watch_bots(timeout: float = 10.0) -> int:
    """Signal every runner and wait briefly for stream resources to close."""
    with _RUNNERS_LOCK:
        runners = list(_RUNNERS.values())
    for runner in runners:
        runner.stop()
    deadline = time.monotonic() + timeout
    for runner in runners:
        runner.join(timeout=max(0.0, deadline - time.monotonic()))
    return sum(runner.is_alive() for runner in runners)


def restart_watch_bots_on_startup() -> int:
    """Restore watchers that were enabled before the server restarted."""
    enabled_ids = [
        row["watch_bot_id"]
        for row in rows("SELECT watch_bot_id FROM watch_bots WHERE enabled = 1")
    ]
    with tx() as conn:
        conn.execute("UPDATE watch_bots SET status = 'idle' WHERE status != 'idle'")
    for watch_bot_id in enabled_ids:
        start_watch_bot(watch_bot_id)
    return len(enabled_ids)
