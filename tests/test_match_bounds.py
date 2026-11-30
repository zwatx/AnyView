import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.app import inference as inference_module
from server.app import main as main_module
from server.app.db import one, rows
from server.app.match_bounds import (
    _robot_icon_template,
    detect_match_bounds,
    find_robot_icon,
    find_scoreboard_robot_icon,
)
from server.app.model_adapter import Detection
from server.app.models import JobRequestIn, LocalVideoInferenceIn


def approx(value: float, expected: float, tol: float = 1e-6) -> bool:
    return math.isclose(value, expected, abs_tol=tol)


def frame_with_icon(
    x: int | None = None,
    y: int | None = None,
    width: int = 640,
    height: int = 360,
) -> np.ndarray:
    frame = np.full((height, width, 3), 245, dtype=np.uint8)
    if x is None or y is None:
        return frame
    template = _robot_icon_template(34)
    icon = cv2.cvtColor(template, cv2.COLOR_GRAY2BGR)
    h, w = icon.shape[:2]
    frame[y:y + h, x:x + w] = icon
    return frame


def write_video(path: Path, frames: list[np.ndarray], fps: float = 10.0) -> None:
    h, w = frames[0].shape[:2]
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    assert writer.isOpened()
    for frame in frames:
        writer.write(frame)
    writer.release()


class DummyAdapter:
    def __init__(self, *_args, **_kwargs):
        pass

    def predict(self, _frame, **_kwargs):
        return [
            Detection(
                bbox=(100.0, 100.0, 140.0, 140.0),
                confidence=0.9,
                class_id=1,
                label="red",
            )
        ]


def test_find_robot_icon_scans_the_full_frame():
    top_left = frame_with_icon(24, 20)
    bottom_right = frame_with_icon(560, 290)

    first = find_robot_icon(top_left)
    second = find_robot_icon(bottom_right)

    assert first is not None
    assert first.bbox[0] < 80
    assert second is not None
    assert second.bbox[0] > 520
    assert second.bbox[1] > 260


def test_find_robot_icon_returns_none_when_absent():
    assert find_robot_icon(frame_with_icon()) is None


def test_scoreboard_detector_finds_low_resolution_official_icon():
    frame = np.full((360, 640, 3), 245, dtype=np.uint8)
    icon = cv2.cvtColor(_robot_icon_template(16), cv2.COLOR_GRAY2BGR)
    frame[28:44, 312:328] = icon

    match = find_scoreboard_robot_icon(frame)

    assert match is not None
    assert match.bbox == (312, 28, 328, 44)


def test_detect_match_bounds_requires_stable_icon_and_returns_match_window(tmp_path):
    video_path = tmp_path / "official.mp4"
    frames = [frame_with_icon() for _ in range(10)]
    frames.extend(frame_with_icon(300, 24) for _ in range(20))
    write_video(video_path, frames, fps=10.0)

    bounds = detect_match_bounds(
        video_path,
        fps=10.0,
        total_frames=len(frames),
        match_duration_seconds=1.5,
    )

    assert bounds.start_frame == 10
    assert approx(bounds.start_video_ts, 1.0)
    assert approx(bounds.end_video_ts, 2.5)
    assert bounds.confidence >= 0.74
    assert bounds.bbox[0] > 250


def test_run_video_inference_processes_only_match_window_and_persists_match_time(
    monkeypatch,
    tmp_path,
    temp_db,
):
    video_path = tmp_path / "match.mp4"
    frames = [frame_with_icon() for _ in range(10)]
    frames.extend(frame_with_icon(300, 24) for _ in range(20))
    write_video(video_path, frames, fps=10.0)
    monkeypatch.setattr(inference_module, "OnnxModelAdapter", DummyAdapter)

    result = inference_module.run_video_inference(
        video_path=str(video_path),
        job_id="job_match_bounds",
        detect_match_bounds=True,
        match_duration_seconds=1.0,
    )

    assert result["frames_processed"] == 11
    job = one("SELECT status, params_json FROM inference_jobs WHERE job_id = ?", (result["job_id"],))
    assert job["status"] == "complete"
    params = json.loads(job["params_json"])
    assert approx(params["match_start_video_ts"], 1.0)
    assert approx(params["match_end_video_ts"], 2.0)
    assert approx(params["source_video_offset_seconds"], 1.0)
    assert params["match_bounds_detection"]["start_frame"] == 10

    points = rows("SELECT frame_index, video_ts, match_ts FROM track_points ORDER BY frame_index")
    assert points
    assert points[0]["frame_index"] == 10
    assert approx(points[0]["video_ts"], 1.0)
    assert approx(points[0]["match_ts"], 0.0)
    assert points[-1]["frame_index"] <= 20
    assert points[-1]["match_ts"] <= 1.0

    with open(params["detections_path"]) as f:
        detections = json.load(f)
    assert approx(detections["match_start_video_ts"], 1.0)
    assert detections["match_bounds_detection"]["start_frame"] == 10
    assert detections["frames"][0]["frame_index"] == 10
    assert approx(detections["frames"][0]["match_ts"], 0.0)
    assert approx(detections["frames"][0]["detections"][0]["match_ts"], 0.0)
    assert detections["frames"][-1]["frame_index"] <= 20


def test_sparse_replay_passes_the_exact_sampled_frames_to_detector(monkeypatch, tmp_path, temp_db):
    video = tmp_path / "sampled.mp4"
    write_video(video, [np.full((80, 120, 3), index * 11, np.uint8) for index in range(20)])
    sampled_pixels = []

    class SamplingAdapter(DummyAdapter):
        def predict(self, frame, **kwargs):
            sampled_pixels.append(frame.copy())
            return super().predict(frame, **kwargs)

    monkeypatch.setattr(inference_module, "OnnxModelAdapter", SamplingAdapter)
    result = inference_module.run_video_inference(
        str(video), manual_match_start_seconds=.4, match_duration_seconds=1.0, max_fps=3.0,
    )
    assert result["frames_processed"] == 3
    params = json.loads(one("SELECT params_json FROM inference_jobs WHERE job_id=?", (result["job_id"],))["params_json"])
    saved = json.loads(Path(params["detections_path"]).read_text())
    indices = [frame["frame_index"] for frame in saved["frames"]]
    assert indices == [4, 8, 11]
    cap = cv2.VideoCapture(str(video))
    expected = []
    try:
        for i in range(12):
            ok, frame = cap.read()
            assert ok
            if i in indices:
                expected.append(frame)
    finally:
        cap.release()
    for actual, original in zip(sampled_pixels, expected, strict=True):
        np.testing.assert_array_equal(actual, original)


def test_manual_start_reprocesses_original_frames(monkeypatch, tmp_path, temp_db):
    video_path = tmp_path / "source.mp4"
    write_video(video_path, [frame_with_icon() for _ in range(20)], fps=10)
    monkeypatch.setattr(inference_module, "OnnxModelAdapter", DummyAdapter)

    result = inference_module.run_video_inference(
        str(video_path), detect_match_bounds=True,
        manual_match_start_seconds=0.375, match_duration_seconds=0.3,
    )

    params = json.loads(one(
        "SELECT params_json FROM inference_jobs WHERE job_id = ?", (result["job_id"],),
    )["params_json"])
    assert params["manual_match_start_seconds"] == 0.375
    assert params["match_start_video_ts"] == 0.4
    assert params["match_bounds_detection"] is None
    with open(params["detections_path"]) as handle:
        frames = json.load(handle)["frames"]
    assert [frame["frame_index"] for frame in frames] == [4, 5, 6]
    assert [frame["match_ts"] for frame in frames] == [0, 0.1, 0.2]


def test_enabled_detection_fails_truthfully_when_start_is_missing(tmp_path, temp_db):
    video_path = tmp_path / "no_start.mp4"
    write_video(video_path, [frame_with_icon() for _ in range(12)], fps=10.0)

    with pytest.raises(RuntimeError, match="Retry with match-bound detection off"):
        inference_module.run_video_inference(
            video_path=str(video_path),
            job_id="job_missing_bounds",
            detect_match_bounds=True,
            match_duration_seconds=1.0,
        )

    job = one(
        "SELECT status, error, params_json FROM inference_jobs WHERE job_id = ?",
        ("job_missing_bounds",),
    )
    assert job["status"] == "failed"
    assert "Retry with match-bound detection off" in job["error"]
    params = json.loads(job["params_json"])
    assert params["match_bounds_detection"] is None
    assert "not detected" in params["match_bounds_detection_error"]
    assert one("SELECT COUNT(*) AS c FROM track_points")["c"] == 0


def test_video_inference_cooperatively_cancels(monkeypatch, tmp_path, temp_db):
    video_path = tmp_path / "cancel.mp4"
    write_video(video_path, [frame_with_icon() for _ in range(12)], fps=10.0)
    monkeypatch.setattr(inference_module, "OnnxModelAdapter", DummyAdapter)
    checks = 0

    def cancelled():
        nonlocal checks
        checks += 1
        return checks > 3

    with pytest.raises(inference_module.InferenceCancelled):
        inference_module.run_video_inference(
            video_path=str(video_path), job_id="job_cancel", cancel_check=cancelled,
        )

    assert one("SELECT status FROM inference_jobs WHERE job_id = 'job_cancel'")["status"] == "cancelled"
    assert one("SELECT COUNT(*) AS c FROM tracks")["c"] == 0


def test_queued_and_direct_paths_forward_match_bound_settings(monkeypatch):
    calls = []

    def fake_run_video_inference(**kwargs):
        calls.append(kwargs)
        return {"ok": True, "job_id": kwargs.get("job_id", "direct")}

    monkeypatch.setattr(main_module, "run_video_inference", fake_run_video_inference)

    main_module._run_queued_video_job(
        "job_forward",
        JobRequestIn(
            upload_path="/tmp/source.mp4",
            params={"detect_match_bounds": "true", "match_duration_seconds": "151.5"},
        ),
    )
    main_module.direct_video_inference(
        LocalVideoInferenceIn(
            video_path="/tmp/source.mp4",
            detect_match_bounds=True,
            match_duration_seconds=149.0,
        )
    )

    assert calls[0]["detect_match_bounds"] is True
    assert calls[0]["match_duration_seconds"] == 151.5
    assert calls[1]["detect_match_bounds"] is True
    assert calls[1]["match_duration_seconds"] == 149.0
