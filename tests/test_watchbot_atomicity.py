import queue
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.app.bumper_digits import lineup_suggestions, save_lineup_suggestions
from server.app.config import settings
from server.app.db import loads, one, tx, utcnow
from server.app.watchbot import _MatchCapture


class _Writer:
    def __init__(self):
        self.released = False

    def release(self):
        self.released = True


class _Worker:
    def __init__(self, alive=False):
        self.alive = alive
        self.joins = []

    def join(self, timeout=None):
        self.joins.append(timeout)

    def is_alive(self):
        return self.alive


def _capture_shell(job_id: str) -> _MatchCapture:
    capture = _MatchCapture.__new__(_MatchCapture)
    capture.job_id = job_id
    capture.writer = _Writer()
    capture.queue = queue.Queue(maxsize=2)
    capture.worker = _Worker()
    capture.worker_error = None
    capture.worker_done = threading.Event()
    capture.worker_stop = threading.Event()
    capture.accepting_frames = True
    capture.finalized = False
    capture.dropped = 0
    capture.frames = []
    return capture


def test_worker_exception_fails_closed_before_persistence(temp_db, monkeypatch):
    job_id = "job_watch_worker_failure"
    with tx() as conn:
        conn.execute(
            "INSERT INTO inference_jobs (job_id, status, updated_at) VALUES (?, 'processing', ?)",
            (job_id, utcnow()),
        )

    capture = _capture_shell(job_id)
    capture.worker_error = ValueError("detector exploded")
    wrote_outputs = False

    def should_not_write(*args, **kwargs):
        nonlocal wrote_outputs
        wrote_outputs = True

    monkeypatch.setattr("server.app.watchbot.write_job_outputs", should_not_write)

    with pytest.raises(RuntimeError, match="detector exploded"):
        capture.finalize("test")

    assert capture.writer.released is True
    assert wrote_outputs is False
    job = one("SELECT status, error FROM inference_jobs WHERE job_id = ?", (job_id,))
    assert job["status"] == "failed"
    assert "detector exploded" in job["error"]


def test_full_queue_shutdown_signal_never_blocks(temp_db):
    capture = _capture_shell("job_full_queue")
    capture.queue.put_nowait("old-1")
    capture.queue.put_nowait("old-2")

    capture._signal_worker_stop()

    assert capture.accepting_frames is False
    assert capture.dropped == 1
    assert list(capture.queue.queue)[-1] is None


def test_live_worker_records_exception_and_stops():
    capture = _capture_shell("job_loop_failure")

    class BrokenPipeline:
        def process(self, *args, **kwargs):
            raise RuntimeError("onnx failure")

    capture.pipeline = BrokenPipeline()
    capture.start_video_ts = 0.0
    capture.runner = type("Runner", (), {"opts": {"max_width": 640}})()
    capture.queue.put_nowait((object(), 1, 0.1))

    capture._inference_loop()

    assert capture.worker_done.is_set()
    assert isinstance(capture.worker_error, RuntimeError)
    with pytest.raises(RuntimeError, match="onnx failure"):
        capture.ensure_worker_healthy()


@pytest.mark.parametrize("with_lineup", [False, True])
def test_staged_refinement_replaces_database_and_files_together(temp_db, with_lineup):
    target = "job_watch_live"
    stage = f"{target}_refine_test"
    now = utcnow()
    with tx() as conn:
        conn.execute(
            "INSERT INTO inference_jobs (job_id, model_id, status, params_json, completed_at, updated_at)"
            " VALUES (?, 'old', 'complete', '{}', ?, ?)",
            (target, now, now),
        )
        conn.execute(
            "INSERT INTO inference_jobs (job_id, model_id, status, params_json, completed_at, updated_at)"
            " VALUES (?, 'new-model', 'complete', '{}', ?, ?)",
            (stage, now, now),
        )
        conn.execute(
            "INSERT INTO tracks (track_id, job_id, start_frame, end_frame, updated_at)"
            " VALUES (?, ?, 0, 0, ?)",
            (f"{target}_1", target, now),
        )
        conn.execute(
            "INSERT INTO track_points (track_id, frame_index, video_ts, bbox_json, confidence)"
            " VALUES (?, 0, 0, '[0,0,1,1]', 0.1)",
            (f"{target}_1",),
        )
        conn.execute(
            "INSERT INTO tracks (track_id, job_id, team_key, start_frame, end_frame, updated_at)"
            " VALUES (?, ?, 'frc999', 4, 4, ?)",
            (f"{stage}_1", stage, now),
        )
        conn.execute(
            "INSERT INTO track_points (track_id, frame_index, video_ts, bbox_json, confidence)"
            " VALUES (?, 4, 1.5, '[1,2,3,4]', 0.9)",
            (f"{stage}_1",),
        )
        conn.execute(
            "INSERT INTO track_segments (segment_id, job_id, track_id, start_frame, end_frame, team_key, updated_at)"
            " VALUES (?, ?, ?, 4, 4, 'frc999', ?)",
            (f"{stage}_1_s0", stage, f"{stage}_1", now),
        )

    target_detection = settings.output_dir / f"{target}_detections.json"
    stage_detection = settings.output_dir / f"{stage}_detections.json"
    target_detection.write_text("old")
    stage_detection.write_text("new")
    old_crops = settings.output_dir / f"{target}_crops"
    old_crops.mkdir()
    (old_crops / "old.jpg").write_text("stale")
    hint = {"team_key": "frc999", "video_ts": 1.5, "reads": 2, "span_seconds": 0.5}
    if with_lineup:
        (settings.output_dir / f"{stage}_crops").mkdir()
        save_lineup_suggestions(stage, {f"{stage}_1": hint})

    capture = _capture_shell(target)
    capture._promote_staged_job(stage, {"detections_path": str(stage_detection)})

    assert one("SELECT 1 FROM inference_jobs WHERE job_id = ?", (stage,)) is None
    published = one(
        "SELECT model_id, status, params_json FROM inference_jobs WHERE job_id = ?", (target,)
    )
    assert published["model_id"] == "new-model"
    assert published["status"] == "complete"
    assert loads(published["params_json"])["detections_path"] == str(target_detection)
    point = one(
        "SELECT frame_index, confidence FROM track_points WHERE track_id = ?", (f"{target}_1",)
    )
    assert point == {"frame_index": 4, "confidence": 0.9}
    assert target_detection.read_text() == "new"
    assert not (old_crops / "old.jpg").exists()
    assert old_crops.exists() is with_lineup
    assert lineup_suggestions(target) == ({f"{target}_1": hint} if with_lineup else {})


def test_failed_stage_publish_restores_live_files(temp_db):
    target = "job_watch_rollback"
    stage = f"{target}_refine_test"
    with tx() as conn:
        conn.execute(
            "INSERT INTO inference_jobs (job_id, status, updated_at) VALUES (?, 'complete', ?)",
            (target, utcnow()),
        )
        conn.execute(
            "INSERT INTO inference_jobs (job_id, status, updated_at) VALUES (?, 'failed', ?)",
            (stage, utcnow()),
        )
    target_detection = settings.output_dir / f"{target}_detections.json"
    stage_detection = settings.output_dir / f"{stage}_detections.json"
    target_detection.write_text("live")
    stage_detection.write_text("unpublishable")

    capture = _capture_shell(target)
    with pytest.raises(RuntimeError, match="not complete"):
        capture._promote_staged_job(stage, {"detections_path": str(stage_detection)})

    assert target_detection.read_text() == "live"
    assert stage_detection.read_text() == "unpublishable"
    assert one("SELECT status FROM inference_jobs WHERE job_id = ?", (target,))["status"] == "complete"
