from __future__ import annotations

import queue
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import cv2

from .config import settings
from .db import dumps, loads, one, rows, tx, utcnow
from .inference import (
    DetectionPipeline,
    append_log,
    crop_to_section,
    load_calibration,
    run_video_inference,
    write_job_outputs,
)
from .model_adapter import OnnxModelAdapter

# One runner thread per watch bot. Runners are in-memory only — a server
# restart returns every bot to idle.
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
    "start_consecutive": 3,     # consecutive positive samples required
    "end_seconds": 12.0,        # this long below the threshold ends the match
    "min_match_seconds": 30.0,  # ignore blips shorter than this
    "max_match_seconds": 240.0, # hard stop (163 s match + buffer)
    "calibration_id": None,
    "refine_after_capture": True,  # re-run the recording at refine_fps once the match ends
    "refine_fps": 20.0,            # upload-grade sampling rate for the refinement pass
}

# Refinement passes run one at a time so a re-inference never competes with
# the live inference worker of the next match for the model/CPU.
_REFINE_LOCK = threading.Lock()


# ─── Stream resolution ───────────────────────────────────────

_DIRECT_PREFIXES = ("rtsp://", "rtmp://", "udp://", "srt://")
_DIRECT_SUFFIXES = (".m3u8", ".mp4", ".ts", ".mkv", ".flv", ".mov", ".avi")


def _yt_dlp_cmd() -> list[str] | None:
    exe = shutil.which("yt-dlp")
    if exe:
        return [exe]
    try:
        import yt_dlp  # noqa: F401
        import sys
        return [sys.executable, "-m", "yt_dlp"]
    except ImportError:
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


def download_video(url: str, job_id: str) -> Path:
    """Download a VOD (e.g. a YouTube match video) into data/uploads."""
    cmd = _yt_dlp_cmd()
    if not cmd:
        raise RuntimeError("yt-dlp is not installed — needed to download video URLs (pip install yt-dlp)")
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    dest = settings.upload_dir / f"{job_id}_download.mp4"
    result = subprocess.run(
        cmd + [
            "-f", "best[ext=mp4][height<=1080]/best[height<=1080]/best",
            "--no-playlist", "-o", str(dest), url,
        ],
        capture_output=True, text=True, timeout=1800,
    )
    if result.returncode != 0 or not dest.exists():
        raise RuntimeError(f"download failed: {result.stderr.strip().splitlines()[-1] if result.stderr.strip() else 'unknown error'}")
    return dest


# ─── Match pairing ───────────────────────────────────────────

def guess_match_key(event_key: str | None) -> str | None:
    """Pair a detected match with the TBA schedule by wall-clock proximity."""
    if not event_key:
        return None
    now_epoch = datetime.now(timezone.utc).timestamp()
    candidates = rows(
        "SELECT match_key, scheduled_time, actual_time FROM matches WHERE event_key = ?",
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


# ─── Runner ──────────────────────────────────────────────────

class _MatchCapture:
    """Everything owned by one detected match: recording, inference worker, job row."""

    def __init__(self, runner: "WatchBotRunner", frame_shape, fps: float, start_video_ts: float) -> None:
        self.runner = runner
        self.fps = fps
        self.start_video_ts = start_video_ts
        self.job_id = f"job_{uuid4().hex[:12]}"
        self.match_key = guess_match_key(runner.event_key) if runner.event_key else None
        stamp = datetime.now().strftime("%H%M%S")
        settings.upload_dir.mkdir(parents=True, exist_ok=True)
        self.video_path = settings.upload_dir / f"{runner.watch_bot_id}_{stamp}_{self.job_id}.mp4"
        h, w = frame_shape[:2]
        self.frame_size = (w, h)
        self.writer = cv2.VideoWriter(
            str(self.video_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, self.frame_size,
        )
        self.queue: queue.Queue = queue.Queue(maxsize=64)
        self.frames: list[dict] = []
        self.dropped = 0
        self.last_robot_count = 0
        self.last_robot_ts = start_video_ts
        # fps here is the tracker's lost-timeout unit — source frames, not the
        # sampled inference rate.
        self.pipeline = DetectionPipeline(
            runner.adapter,
            confidence=runner.opts["confidence"],
            iou_threshold=runner.opts["iou_threshold"],
            homography=runner.homography,
            fps=fps,
            section=runner.section,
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
        }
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
        self.writer.write(frame)

    def submit_for_inference(self, frame, frame_index: int, video_ts: float) -> None:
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
        while True:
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
            if len(dets) >= 2:
                self.last_robot_ts = video_ts

    def finalize(self, reason: str) -> None:
        self.writer.release()
        self.queue.put(None)
        self.worker.join(timeout=120)
        elapsed = self.frames[-1]["video_ts"] if self.frames else 0.0
        try:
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
            self.params["total_detections"] = self.pipeline.total_detections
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
                threading.Thread(
                    target=self._refine, name=f"wb-refine-{self.job_id}", daemon=True,
                ).start()
        except Exception as exc:
            with tx() as conn:
                conn.execute(
                    "UPDATE inference_jobs SET status = 'failed', error = ?, updated_at = ? WHERE job_id = ?",
                    (str(exc), utcnow(), self.job_id),
                )
            append_log(self.job_id, "err", f"Match finalize failed: {exc}")

    def _refine(self) -> None:
        """Re-run the full recording at upload-grade sampling, replacing the live results.

        The live pass only sees frames sampled at infer_fps (minus any dropped
        under load); the recording has every frame. Re-inferring it closes the
        accuracy gap with upload jobs. The live results stay in place until the
        refinement lands, and are restored untouched if it fails.
        """
        live_snapshot = one(
            "SELECT status, params_json FROM inference_jobs WHERE job_id = ?", (self.job_id,)
        )
        refine_fps = float(self.runner.opts.get("refine_fps") or 20.0)
        with _REFINE_LOCK:
            append_log(self.job_id, "info",
                       f"Refinement pass started: re-running the recording at {refine_fps:g} fps")
            try:
                result = run_video_inference(
                    video_path=str(self.video_path),
                    event_key=self.runner.event_key,
                    match_key=self.match_key,
                    job_id=self.job_id,
                    calibration_id=self.runner.opts.get("calibration_id"),
                    confidence=self.runner.opts["confidence"],
                    iou_threshold=self.runner.opts["iou_threshold"],
                    max_fps=refine_fps,
                    max_width=self.runner.opts["max_width"],
                )
            except Exception as exc:
                # restore the live results — refinement must never break a job
                if live_snapshot:
                    with tx() as conn:
                        conn.execute(
                            """
                            UPDATE inference_jobs
                            SET status = ?, params_json = ?, progress = 1, error = NULL, updated_at = ?
                            WHERE job_id = ?
                            """,
                            (live_snapshot["status"], live_snapshot["params_json"],
                             utcnow(), self.job_id),
                        )
                append_log(self.job_id, "warn",
                           f"Refinement failed — keeping live results: {exc}")
                return
            # run_video_inference rewrote params_json; merge the watch-bot
            # provenance and live-pass stats back in
            row = one("SELECT params_json FROM inference_jobs WHERE job_id = ?", (self.job_id,))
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
            with tx() as conn:
                conn.execute(
                    "UPDATE inference_jobs SET params_json = ?, updated_at = ? WHERE job_id = ?",
                    (dumps(params), utcnow(), self.job_id),
                )
            append_log(self.job_id, "ok",
                       f"Refinement complete: {result['frames_processed']:,} frames "
                       f"({result['effective_fps']:.1f} fps effective), "
                       f"{result['total_detections']:,} detections, {result['tracks']} tracks "
                       f"(live pass had {len(self.frames):,} frames"
                       + (f", {self.dropped} dropped" if self.dropped else "") + ")")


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
                "UPDATE watch_bots SET status = ?, updated_at = ? WHERE watch_bot_id = ?",
                (state, utcnow(), self.watch_bot_id),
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
        cap = cv2.VideoCapture(resolved)
        if not cap.isOpened():
            raise RuntimeError(f"could not open stream: {self.stream_url}")
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0) or 30.0
        if fps > 120:  # some HLS streams report bogus fps
            fps = 30.0
        return cap, fps

    def _run_stream(self) -> None:
        if not settings.model_path.exists():
            raise RuntimeError(f"model not found at {settings.model_path}")
        self._log("info", f"Deploying watch bot on {self.stream_url}")
        # model classes: 0 = Blue Robots, 1 = Red Robots
        self.adapter = OnnxModelAdapter(settings.model_path, labels=["blue", "red"])
        self.homography, self.section = load_calibration(self.opts.get("calibration_id"))
        if self.opts.get("calibration_id") and self.homography is None:
            self._log("warn", f"Calibration {self.opts['calibration_id']} has no usable homography — captures will run without top-down")
        if self.section is not None:
            self._log("info", "Detection limited to the calibration's section of interest")

        cap, fps = self._open_capture()
        self._log("ok", f"Stream open at {fps:g} fps — watching for match start "
                        f"(≥{self.opts['min_robots_start']} robots × {self.opts['start_consecutive']} samples)")
        self._set_state("watching")

        detect_interval = max(1, round(fps / self.opts["detect_fps"]))
        infer_interval = max(1, round(fps / self.opts["infer_fps"]))
        consecutive_hits = 0
        capture: _MatchCapture | None = None
        frame_index = -1
        reconnects = 0

        while not self.stop_event.is_set():
            ok, frame = cap.read()
            if not ok:
                if capture:
                    self._end_match(capture, "stream ended")
                    capture = None
                if getattr(self, "is_file", False):
                    # a local file / finished VOD has no more frames coming
                    self._log("info", "Reached the end of the video")
                    break
                if reconnects >= 3:
                    self._log("err", "Stream ended and could not be reopened")
                    self._set_state("error", "stream ended")
                    return
                reconnects += 1
                self._log("warn", f"Stream read failed — reconnecting ({reconnects}/3)")
                cap.release()
                time.sleep(2.0 * reconnects)
                try:
                    cap, fps = self._open_capture()
                    detect_interval = max(1, round(fps / self.opts["detect_fps"]))
                    infer_interval = max(1, round(fps / self.opts["infer_fps"]))
                except Exception as exc:
                    self._log("warn", f"Reconnect failed: {exc}")
                continue
            reconnects = 0
            frame_index += 1
            self.frames_read += 1
            video_ts = frame_index / fps

            if capture is None:
                # WATCHING — cheap sampled detection until a match starts
                if frame_index % detect_interval != 0:
                    continue
                robots = self._count_robots(frame)
                self.last_robot_count = robots
                consecutive_hits = consecutive_hits + 1 if robots >= self.opts["min_robots_start"] else 0
                if consecutive_hits >= self.opts["start_consecutive"]:
                    consecutive_hits = 0
                    self.matches_detected += 1
                    self.last_detection_at = utcnow()
                    if not self.auto_track:
                        self._log("info", "Match start detected (auto-track off — not capturing)")
                        continue
                    capture = _MatchCapture(self, frame.shape, fps, video_ts)
                    self.current_job_id = capture.job_id
                    self._set_state("match")
                    with tx() as conn:
                        conn.execute(
                            "UPDATE live_sessions SET guessed_match_key = ?, updated_at = ? WHERE session_id = ?",
                            (capture.match_key, utcnow(), self.session_id),
                        )
                    self._log("ok", f"Match start detected → job {capture.job_id}"
                                    + (f" ({capture.match_key})" if capture.match_key else ""))
            else:
                # MATCH — record every frame, submit sampled frames for inference
                capture.add_frame(frame, video_ts)
                if frame_index % infer_interval == 0:
                    capture.submit_for_inference(frame, frame_index, video_ts)
                self.last_robot_count = capture.last_robot_count
                elapsed = video_ts - capture.start_video_ts
                quiet = video_ts - capture.last_robot_ts
                if elapsed >= self.opts["max_match_seconds"]:
                    self._end_match(capture, "max match length reached")
                    capture = None
                elif elapsed >= self.opts["min_match_seconds"] and quiet >= self.opts["end_seconds"]:
                    self._end_match(capture, "field went quiet")
                    capture = None

        if capture:
            self._end_match(capture, "watch bot stopped")
        cap.release()
        self._log("info", "Watch bot stopped")

    def _count_robots(self, frame) -> int:
        frame, _, _ = crop_to_section(frame, self.section)
        h, w = frame.shape[:2]
        target_w = 640
        if w > target_w:
            frame = cv2.resize(frame, (target_w, max(1, round(h * target_w / w))), interpolation=cv2.INTER_AREA)
        dets = self.adapter.predict(frame, confidence=self.opts["confidence"], iou_threshold=self.opts["iou_threshold"])
        return len(dets)

    def _end_match(self, capture: _MatchCapture, reason: str) -> None:
        self._log("info", f"Match end ({reason}) — finalizing job {capture.job_id}")
        capture.finalize(reason)
        self.current_job_id = None
        if not self.stop_event.is_set():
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
    with _RUNNERS_LOCK:
        existing = _RUNNERS.get(watch_bot_id)
        if existing and existing.is_alive():
            return {"ok": True, "already_running": True, **existing.snapshot()}
        runner = WatchBotRunner(bot)
        _RUNNERS[watch_bot_id] = runner
    runner.start()
    return {"ok": True, **runner.snapshot()}


def stop_watch_bot(watch_bot_id: str) -> dict[str, object]:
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
    return {"ok": True, "was_running": True}


def runner_snapshot(watch_bot_id: str) -> dict[str, object] | None:
    with _RUNNERS_LOCK:
        runner = _RUNNERS.get(watch_bot_id)
    return runner.snapshot() if runner and runner.is_alive() else None


def reset_watch_bots_on_startup() -> None:
    """Runners don't survive a server restart — reflect that in the DB."""
    with tx() as conn:
        conn.execute("UPDATE watch_bots SET status = 'idle' WHERE status != 'idle'")
