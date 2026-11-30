from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from server.app import watchbot
from server.app.db import one
from server.app.inference import DetectionPipeline


class _FakeStream:
    def __init__(self, reads):
        self.reads = list(reads)
        self.released = False

    def read(self):
        if not self.reads:
            return False, None
        item = self.reads.pop(0)
        if callable(item):
            return item()
        return item

    def release(self):
        self.released = True


class _FakeMatchCapture:
    instances = []

    def __init__(self, runner, frame_shape, fps, start_video_ts, start_reason="unknown"):
        self.runner = runner
        self.fps = fps
        self.frame_size = (frame_shape[1], frame_shape[0])
        self.start_video_ts = start_video_ts
        self.start_reason = start_reason
        self.job_id = f"job_fake_{len(self.instances)}"
        self.match_key = None
        self.last_robot_count = 6
        self.last_robot_ts = start_video_ts
        self.last_inference_ts = start_video_ts
        self.frames_added = 0
        self.recorded_timestamps = []
        self.recorded_shapes = []
        self.finalize_reasons = []
        self.instances.append(self)

    def ensure_worker_healthy(self):
        return None

    def add_frame(self, frame, video_ts):
        self.frames_added += 1
        self.recorded_timestamps.append(video_ts)
        self.recorded_shapes.append(frame.shape)

    def normalize_frame(self, frame):
        if (frame.shape[1], frame.shape[0]) != self.frame_size:
            return watchbot.cv2.resize(frame, self.frame_size)
        return frame

    def submit_for_inference(self, _frame, _frame_index, video_ts):
        self.last_robot_ts = video_ts
        self.last_inference_ts = video_ts

    def finalize(self, reason):
        self.finalize_reasons.append(reason)


def _runner(monkeypatch, settings=None):
    opts = {
        **watchbot.DEFAULTS,
        "detect_fps": 1.0,
        "infer_fps": 1.0,
        "start_consecutive": 1,
        "min_match_seconds": 300.0,
    }
    opts.update(settings or {})
    runner = watchbot.WatchBotRunner({
        "watch_bot_id": "wb_runtime",
        "name": "Runtime watcher",
        "stream_url": "https://stream.test/live",
        "auto_track": 1,
        "settings_json": watchbot.dumps(opts),
    })
    monkeypatch.setattr(watchbot, "get_model_adapter", lambda *_args, **_kwargs: object())
    monkeypatch.setattr(watchbot, "load_camera_setup", lambda _calibration_id: (None, None, None))
    detections = [
        SimpleNamespace(bbox=(float(i * 20), 0.0, float(i * 20 + 10), 10.0), label="red" if i < 3 else "blue")
        for i in range(6)
    ]
    monkeypatch.setattr(runner, "_robot_detections", lambda _frame: detections)
    monkeypatch.setattr(watchbot, "find_scoreboard_robot_icon", lambda _frame: object())
    monkeypatch.setattr(runner, "_log", lambda *_args: None)

    def set_state(state, error=None):
        runner.state = state
        runner.error = error

    monkeypatch.setattr(runner, "_set_state", set_state)
    return runner


def test_transient_read_failure_keeps_active_match_open(monkeypatch, temp_db):
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    resized_frame = np.zeros((16, 16, 3), dtype=np.uint8)
    runner = _runner(monkeypatch)
    first = _FakeStream([(True, frame), (True, frame), (False, None)])

    def final_read():
        runner.stop_event.set()
        return True, resized_frame

    second = _FakeStream([final_read])
    streams = iter((first, second))

    def open_capture():
        runner.is_file = False
        stream = next(streams)
        return stream, 1.0 if stream is first else 2.0

    _FakeMatchCapture.instances = []
    monkeypatch.setattr(runner, "_open_capture", open_capture)
    monkeypatch.setattr(watchbot, "_MatchCapture", _FakeMatchCapture)
    monkeypatch.setattr(runner.stop_event, "wait", lambda _seconds: False)

    runner._run_stream()

    assert len(_FakeMatchCapture.instances) == 1
    capture = _FakeMatchCapture.instances[0]
    assert capture.frames_added == 3
    assert capture.recorded_timestamps == [0.0, 1.0, 1.5]
    assert capture.recorded_shapes == [(8, 8, 3)] * 3
    assert capture.finalize_reasons == ["watch bot stopped"]
    assert first.released is True
    assert second.released is True


def test_active_capture_is_finalized_and_stream_released_on_error(monkeypatch, temp_db):
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    runner = _runner(monkeypatch)
    stream = _FakeStream([(True, frame), (True, frame)])

    class BrokenCapture(_FakeMatchCapture):
        def ensure_worker_healthy(self):
            raise RuntimeError("live inference failed")

    BrokenCapture.instances = []
    monkeypatch.setattr(runner, "_open_capture", lambda: (stream, 1.0))
    monkeypatch.setattr(watchbot, "_MatchCapture", BrokenCapture)

    with pytest.raises(RuntimeError, match="live inference failed"):
        runner._run_stream()

    assert len(BrokenCapture.instances) == 1
    assert BrokenCapture.instances[0].finalize_reasons == ["watch bot interrupted"]
    assert stream.released is True


def test_reconnect_keeps_retrying_until_stream_recovers(monkeypatch):
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    runner = _runner(monkeypatch)
    first = _FakeStream([(False, None)])

    def recovered_read():
        runner.stop_event.set()
        return True, frame

    recovered = _FakeStream([recovered_read])
    attempts = iter((first, RuntimeError("one"), RuntimeError("two"), RuntimeError("three"), RuntimeError("four"), recovered))
    open_count = 0

    def open_capture():
        nonlocal open_count
        open_count += 1
        item = next(attempts)
        if isinstance(item, Exception):
            raise item
        runner.is_file = False
        return item, 1.0

    monkeypatch.setattr(runner, "_open_capture", open_capture)
    monkeypatch.setattr(runner.stop_event, "wait", lambda _seconds: False)
    monkeypatch.setattr(runner, "_robot_detections", lambda _frame: [])

    runner._run_stream()

    assert open_count == 6
    assert runner.state == "watching"
    assert first.released is True
    assert recovered.released is True


def test_initial_stream_open_retries_until_source_is_available(monkeypatch):
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    runner = _runner(monkeypatch)

    def recovered_read():
        runner.stop_event.set()
        return True, frame

    recovered = _FakeStream([recovered_read])
    attempts = iter((RuntimeError("one"), RuntimeError("two"), RuntimeError("three"), recovered))
    open_count = 0

    def open_capture():
        nonlocal open_count
        open_count += 1
        item = next(attempts)
        if isinstance(item, Exception):
            raise item
        runner.is_file = False
        return item, 1.0

    monkeypatch.setattr(runner, "_open_capture", open_capture)
    monkeypatch.setattr(runner.stop_event, "wait", lambda _seconds: False)
    monkeypatch.setattr(runner, "_robot_detections", lambda _frame: [])

    runner._run_stream()

    assert open_count == 4
    assert runner.state == "watching"
    assert recovered.released is True


def test_match_capture_rejects_unopened_video_writer(temp_db, monkeypatch):
    class ClosedWriter:
        def isOpened(self):
            return False

        def release(self):
            return None

    runner = SimpleNamespace(
        watch_bot_id="wb_writer",
        event_key=None,
        stream_url="https://stream.test/live",
        name_label="Writer watcher",
        opts={**watchbot.DEFAULTS, "refine_after_capture": False},
        adapter=object(),
        homography=None,
        section=None,
    )
    monkeypatch.setattr(watchbot.cv2, "VideoWriter", lambda *_args, **_kwargs: ClosedWriter())

    with pytest.raises(RuntimeError, match="could not open match recording"):
        watchbot._MatchCapture(runner, (8, 8, 3), 30.0, 0.0)

    assert one("SELECT 1 FROM inference_jobs WHERE request_id = 'wb_writer'") is None


def test_match_capture_resamples_frames_to_fixed_writer_fps():
    class CountingWriter:
        def __init__(self):
            self.frames = 0

        def write(self, _frame):
            self.frames += 1

    capture = watchbot._MatchCapture.__new__(watchbot._MatchCapture)
    capture.fps = 30.0
    capture.next_write_ts = 0.0
    capture.frames_written = 0
    capture.writer = CountingWriter()
    frame = np.zeros((8, 8, 3), dtype=np.uint8)

    for video_ts in (0.0, 1 / 60, 2 / 60, 3 / 60, 4 / 60):
        capture.add_frame(frame, video_ts)

    assert capture.writer.frames == 3
    assert capture.frames_written == 3

    capture.next_write_ts = 0.0
    capture.frames_written = 0
    capture.writer.frames = 0
    for video_ts in (0.0, 1 / 15, 2 / 15):
        capture.add_frame(frame, video_ts)

    assert capture.writer.frames == 5
    assert capture.frames_written == 5


def test_static_staged_robots_do_not_trigger_without_official_start(monkeypatch):
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    runner = _runner(monkeypatch, {"start_consecutive": 2})
    stream = _FakeStream([(True, frame)] * 8 + [(False, None)])

    def open_capture():
        runner.is_file = True
        return stream, 5.0

    _FakeMatchCapture.instances = []
    monkeypatch.setattr(runner, "_open_capture", open_capture)
    monkeypatch.setattr(watchbot, "_MatchCapture", _FakeMatchCapture)
    monkeypatch.setattr(watchbot, "find_scoreboard_robot_icon", lambda _frame: None)

    runner._run_stream()

    assert _FakeMatchCapture.instances == []
    assert stream.released is True


def test_fresh_quiet_inference_ends_match_near_official_duration(monkeypatch, temp_db):
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    runner = _runner(monkeypatch, {
        "min_match_seconds": 2.0,
        "end_seconds": 1.0,
        "max_match_seconds": 10.0,
        "match_cooldown_seconds": 999.0,
    })
    stream = _FakeStream([(True, frame)] * 5 + [(False, None)])

    class QuietCapture(_FakeMatchCapture):
        def submit_for_inference(self, _frame, _frame_index, video_ts):
            self.last_inference_ts = video_ts
            self.last_robot_count = 0

    QuietCapture.instances = []

    def open_capture():
        runner.is_file = True
        return stream, 1.0

    monkeypatch.setattr(runner, "_open_capture", open_capture)
    monkeypatch.setattr(watchbot, "_MatchCapture", QuietCapture)

    runner._run_stream()

    assert QuietCapture.instances[0].finalize_reasons == ["field went quiet"]


def test_stale_inference_cannot_false_trigger_quiet_end(monkeypatch, temp_db):
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    runner = _runner(monkeypatch, {
        "min_match_seconds": 1.0,
        "end_seconds": 1.0,
        "max_match_seconds": 3.0,
        "match_cooldown_seconds": 999.0,
    })
    stream = _FakeStream([(True, frame)] * 5 + [(False, None)])

    class StalledCapture(_FakeMatchCapture):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.last_inference_ts = -100.0

        def submit_for_inference(self, _frame, _frame_index, _video_ts):
            self.last_robot_count = 0

    StalledCapture.instances = []

    def open_capture():
        runner.is_file = True
        return stream, 1.0

    monkeypatch.setattr(runner, "_open_capture", open_capture)
    monkeypatch.setattr(watchbot, "_MatchCapture", StalledCapture)

    runner._run_stream()

    assert StalledCapture.instances[0].finalize_reasons == ["max match length reached"]


def test_moving_robot_count_matches_same_alliance_detections():
    previous = [
        SimpleNamespace(bbox=(0.0, 0.0, 10.0, 10.0), label="red"),
        SimpleNamespace(bbox=(20.0, 0.0, 30.0, 10.0), label="red"),
        SimpleNamespace(bbox=(40.0, 0.0, 50.0, 10.0), label="blue"),
    ]
    current = [
        SimpleNamespace(bbox=(10.0, 0.0, 20.0, 10.0), label="red"),
        SimpleNamespace(bbox=(20.0, 0.0, 30.0, 10.0), label="red"),
        SimpleNamespace(bbox=(55.0, 0.0, 65.0, 10.0), label="blue"),
    ]

    assert watchbot._moving_robot_count(previous, current, min_distance=8.0) == 2


def test_detection_pipeline_uses_the_onnx_adapter_contract():
    class StrictAdapter:
        def predict(self, _frame, confidence=0.5, iou_threshold=0.45):
            assert confidence == 0.1
            assert iou_threshold == 0.55
            return []

    pipeline = DetectionPipeline(StrictAdapter(), confidence=0.5, iou_threshold=0.55, fps=30.0)

    assert pipeline.process(np.zeros((8, 8, 3), dtype=np.uint8), 0, 0.0) == []


def test_start_and_stop_persist_watcher_intent(temp_db, monkeypatch):
    with watchbot.tx() as conn:
        conn.execute(
            "INSERT INTO watch_bots (watch_bot_id, name, stream_url, status, updated_at)"
            " VALUES ('wb_enabled', 'Enabled watcher', 'https://stream.test/live', 'idle', ?)",
            (watchbot.utcnow(),),
        )

    class FakeRunner:
        def __init__(self, _bot):
            self.stopped = False

        def start(self):
            return None

        def stop(self):
            self.stopped = True

        def join(self, timeout=None):
            return None

        def is_alive(self):
            return True

        def snapshot(self):
            return {"state": "connecting"}

    monkeypatch.setattr(watchbot, "_RUNNERS", {})
    monkeypatch.setattr(watchbot, "WatchBotRunner", FakeRunner)

    watchbot.start_watch_bot("wb_enabled")
    assert one("SELECT enabled FROM watch_bots WHERE watch_bot_id = 'wb_enabled'")["enabled"] == 1

    watchbot.stop_watch_bot("wb_enabled")
    assert one("SELECT enabled FROM watch_bots WHERE watch_bot_id = 'wb_enabled'")["enabled"] == 0


def test_startup_restarts_only_enabled_watchers(temp_db, monkeypatch):
    with watchbot.tx() as conn:
        conn.execute(
            "INSERT INTO watch_bots (watch_bot_id, name, stream_url, status, enabled, updated_at)"
            " VALUES ('wb_on', 'On', 'https://stream.test/on', 'watching', 1, ?)",
            (watchbot.utcnow(),),
        )
        conn.execute(
            "INSERT INTO watch_bots (watch_bot_id, name, stream_url, status, enabled, updated_at)"
            " VALUES ('wb_off', 'Off', 'https://stream.test/off', 'error', 0, ?)",
            (watchbot.utcnow(),),
        )
    started = []
    monkeypatch.setattr(watchbot, "start_watch_bot", lambda watch_bot_id: started.append(watch_bot_id))

    count = watchbot.restart_watch_bots_on_startup()

    assert count == 1
    assert started == ["wb_on"]
    assert one("SELECT status FROM watch_bots WHERE watch_bot_id = 'wb_off'")["status"] == "idle"


def test_runner_error_is_persisted_after_runtime_snapshot_disappears(temp_db):
    now = watchbot.utcnow()
    with watchbot.tx() as conn:
        conn.execute(
            "INSERT INTO watch_bots (watch_bot_id, name, stream_url, status, updated_at)"
            " VALUES ('wb_error', 'Error', 'https://stream.test/error', 'connecting', ?)",
            (now,),
        )
    runner = watchbot.WatchBotRunner({
        "watch_bot_id": "wb_error",
        "name": "Error",
        "stream_url": "https://stream.test/error",
        "settings_json": "{}",
    })
    with watchbot.tx() as conn:
        conn.execute(
            "INSERT INTO live_sessions"
            " (session_id, watch_bot_id, stream_url, state, updated_at) VALUES (?, ?, ?, 'connecting', ?)",
            (runner.session_id, "wb_error", runner.stream_url, now),
        )

    runner._set_state("error", "stream refused connection")

    bot = one("SELECT status, last_error FROM watch_bots WHERE watch_bot_id = 'wb_error'")
    assert bot == {"status": "error", "last_error": "stream refused connection"}


def test_schedule_pairing_skips_played_and_already_captured_matches(temp_db):
    now = datetime.now(timezone.utc).timestamp()
    with watchbot.tx() as conn:
        for key, number, offset, status in (
            ("2026test_qm1", 1, -60, "played"),
            ("2026test_qm2", 2, 0, "scheduled"),
            ("2026test_qm3", 3, 60, "scheduled"),
        ):
            conn.execute(
                "INSERT INTO matches"
                " (match_key, event_key, comp_level, match_number, status, scheduled_time, updated_at)"
                " VALUES (?, '2026test', 'qm', ?, ?, ?, ?)",
                (key, number, status, str(now + offset), watchbot.utcnow()),
            )
        conn.execute(
            "INSERT INTO inference_jobs (job_id, match_key, status, updated_at)"
            " VALUES ('job_qm2', '2026test_qm2', 'complete', ?)",
            (watchbot.utcnow(),),
        )

    assert watchbot.guess_match_key("2026test") == "2026test_qm3"
