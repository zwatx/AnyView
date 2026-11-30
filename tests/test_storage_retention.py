from fastapi.testclient import TestClient
import pytest

from server.app import inference
from server.app import main
from server.app.config import settings
from server.app.db import dumps, one, tx, utcnow
from server.app.inference import OFFPALETTE_DETECTOR, TEAM_2102_DETECTOR
from server.app.main import app
from server.app.models import JobRequestIn


def test_job_source_artifact_uses_zero_copy_hard_link(tmp_path, monkeypatch):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video bytes")
    outputs = tmp_path / "outputs"
    monkeypatch.setattr(settings, "output_dir", outputs)

    result = inference.write_job_outputs(
        "job_link",
        frames=[],
        video_width=1,
        video_height=1,
        source_fps=30,
        effective_fps=30,
        confidence=0.5,
        iou_threshold=0.5,
        total_detections=0,
        source_path=source,
    )

    linked = outputs / "job_link_source.mp4"
    assert result["source_video_path"] == str(linked)
    assert linked.stat().st_ino == source.stat().st_ino


def test_retrack_preserves_original_and_queues_a_new_job(temp_db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", tmp_path / "uploads")
    settings.upload_dir.mkdir()
    changed_cache = settings.upload_dir / "cache.mp4"
    changed_cache.write_bytes(b"different video")
    source = settings.output_dir / "job_old_source.mp4"
    source.write_bytes(b"source video")
    with tx() as conn:
        conn.execute(
            "INSERT INTO inference_jobs (job_id, match_key, status, model_id, source_ref, params_json, updated_at)"
            " VALUES ('job_old', '2026test_qm1', 'complete', 'yolo11m', ?, ?, ?)",
            (str(changed_cache), dumps({"source_video_path": str(source), "duration_seconds": 20,
                    "max_fps": 10, "calibration_id": "cal_test"}), utcnow()),
        )
    monkeypatch.setattr(main, "_start_local_video_job", lambda *_args: False)
    client = TestClient(app)
    url = "/api/jobs/job_old/retrack"
    assert client.post(url, json={"manual_match_start_seconds": 20}).status_code == 400
    assert client.post(url, json={"manual_match_start_seconds": 5}).status_code == 503
    assert list(settings.upload_dir.iterdir()) == [changed_cache]

    queued = []
    monkeypatch.setattr(main, "_start_local_video_job", lambda *args: queued.append(args) or True)
    response = client.post(url, json={"manual_match_start_seconds": 5})
    assert response.status_code == 200
    new_id, request = queued[0]
    assert new_id == response.json()["job_id"] and new_id != "job_old"
    assert request.params == {"manual_match_start_seconds": 5, "max_fps": 10, "calibration_id": "cal_test",
                              "calibration_mode": "existing"}
    assert request.calibration_id == "cal_test"
    assert request.model_id == "onnx-local"
    assert one("SELECT source_ref FROM inference_jobs WHERE job_id = ?", (new_id,))["source_ref"] != str(changed_cache)
    assert one("SELECT status FROM inference_jobs WHERE job_id = 'job_old'")["status"] == "complete"
    assert client.get("/api/jobs/job_old/source-video").content == b"source video"


def test_optional_detector_availability_and_retry(temp_db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", tmp_path)
    weights = tmp_path / "optional.onnx"
    offpalette = tmp_path / "offpalette.onnx"
    monkeypatch.setattr(settings, "bumper_model_path", weights)
    monkeypatch.setattr(settings, "offpalette_model_path", offpalette)
    source = tmp_path / "source.mp4"
    source.touch()
    client = TestClient(app)
    options = {"model_id": TEAM_2102_DETECTOR, "upload_path": str(source)}
    assert client.post("/api/jobs", json={**options, "model_id": "typo"}).status_code == 400
    assert client.post("/api/jobs", json=options).status_code == 503
    assert not one("SELECT job_id FROM inference_jobs")

    weights.touch()
    queued = []
    monkeypatch.setattr(main, "_start_local_video_job", lambda *args: queued.append(args) or True)
    model = client.get("/api/settings").json()["model"]
    assert model["default_detector"] == TEAM_2102_DETECTOR
    detectors = model["detectors"]
    assert TEAM_2102_DETECTOR in {item["id"] for item in detectors}
    created = client.post("/api/jobs", json={"upload_path": str(source)})
    assert created.status_code == 200
    job_id = created.json()["job_id"]
    with tx() as conn:
        conn.execute("UPDATE inference_jobs SET status = 'failed' WHERE job_id = ?", (job_id,))
    assert client.post(f"/api/jobs/{job_id}/retry").status_code == 200
    assert [request.model_id for _, request in queued] == [TEAM_2102_DETECTOR] * 2
    assert [request.params["calibration_mode"] for _, request in queued] == ["auto"] * 2
    explicit = client.post("/api/jobs", json={"upload_path": str(source), "model_id": "onnx-local",
                                               "params": {"calibration_mode": "none"}})
    assert explicit.status_code == 200
    assert queued[-1][1].model_id == "onnx-local" and queued[-1][1].params["calibration_mode"] == "none"
    offpalette.touch()
    assert client.post("/api/jobs", json={"upload_path": str(source)}).status_code == 200
    assert queued[-1][1].model_id == OFFPALETTE_DETECTOR
    assert client.get("/api/settings").json()["model"]["default_detector"] == OFFPALETTE_DETECTOR


def test_retry_keeps_queued_camera_override(temp_db, tmp_path, monkeypatch):
    source = tmp_path / "recording.mp4"
    source.touch()
    monkeypatch.setattr(settings, "upload_dir", tmp_path)
    queued = []
    monkeypatch.setattr(main, "_start_local_video_job", lambda *args: queued.append(args) or True)
    client = TestClient(app)
    result = client.post("/api/jobs", json={"upload_path": str(source), "calibration_id": "manual"})
    assert result.status_code == 200
    job_id = result.json()["job_id"]
    assert client.post(f"/api/jobs/{job_id}/retry").status_code == 200
    assert queued[-1][1].calibration_id == "manual"
    assert queued[-1][1].params["calibration_mode"] == "existing"


def test_worker_marks_early_calibration_cancellation_once(temp_db, monkeypatch):
    with tx() as conn:
        conn.execute("INSERT INTO inference_jobs(job_id, status, updated_at) VALUES ('cal', 'processing', ?)", (utcnow(),))

    def cancel(**_kwargs):
        raise inference.InferenceCancelled()

    monkeypatch.setattr(main, "run_video_inference", cancel)
    main._run_queued_video_job("cal", JobRequestIn())
    main._mark_job_cancelled("cal")
    assert one("SELECT status FROM inference_jobs WHERE job_id='cal'")["status"] == "cancelled"
    assert one("SELECT count(*) AS n FROM job_logs WHERE job_id='cal'")["n"] == 1


def test_reanalyze_reuses_recording_with_new_calibration(temp_db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", tmp_path / "uploads")
    monkeypatch.setattr(settings, "output_dir", tmp_path / "outputs")
    weights = tmp_path / "best.onnx"
    weights.touch()
    monkeypatch.setattr(settings, "model_path", weights)
    settings.output_dir.mkdir(exist_ok=True)
    original = settings.output_dir / "job_stream_source.mp4"
    original.write_bytes(b"stored stream recording")
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO inference_jobs (job_id, status, source_type, params_json, updated_at)
            VALUES ('job_stream', 'complete', 'stream', ?, ?)
            """,
            (dumps({"source_video_path": str(original), "calibration_id": "old"}), utcnow()),
        )
    client = TestClient(app)
    params = {"calibration_id": "new", "match_key": "2026test_qm1"}

    monkeypatch.setattr(main, "_start_local_video_job", lambda *_: False)
    assert client.post("/api/jobs/job_stream/reanalyze", json=params).status_code == 503
    assert list(settings.upload_dir.iterdir()) == []

    queued = []
    monkeypatch.setattr(main, "_start_local_video_job", lambda *args: queued.append(args) or True)
    result = client.post("/api/jobs/job_stream/reanalyze", json=params)
    assert result.status_code == 200
    new_id, request = queued[0]
    assert result.json()["job_id"] == new_id
    assert request.calibration_id == "new"
    assert request.match_key == "2026test_qm1"
    assert request.source_type == "upload"
    promoted, = settings.upload_dir.iterdir()
    assert request.upload_path == str(promoted)
    assert promoted.samefile(original)
    assert one("SELECT status FROM inference_jobs WHERE job_id='job_stream'")["status"] == "complete"


@pytest.mark.parametrize("payload, match, event, timing", [
    ({}, "2026test_qm1", "2026test", {"manual_match_start_seconds": 0, "match_duration_seconds": 160}),
    ({"params": {"match_duration_seconds": 163}}, "2026test_qm1", "2026test",
     {"manual_match_start_seconds": 0, "match_duration_seconds": 163}),
    ({"params": {"detect_match_bounds": True}}, "2026test_qm1", "2026test", {"detect_match_bounds": True}),
    ({"params": {"detect_match_bounds": False}}, "2026test_qm1", "2026test", {"detect_match_bounds": False}),
    ({"params": {"manual_match_start_seconds": 8}}, "2026test_qm1", "2026test", {"manual_match_start_seconds": 8}),
    ({"match_key": "2026other_qm2"}, "2026other_qm2", "2026other", {}),
    ({"match_key": None, "event_key": None}, None, None, {}),
])
def test_reanalysis_reuses_saved_timing_only_for_the_same_match(temp_db, tmp_path, monkeypatch, payload, match, event, timing):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    source = uploads / "stored.mp4"
    source.touch()
    weights = tmp_path / "best.onnx"
    weights.touch()
    monkeypatch.setattr(settings, "model_path", weights)
    monkeypatch.setattr(settings, "upload_dir", uploads)
    saved = dumps({"match_start_video_ts": 0, "match_duration_seconds": 160, "detect_match_bounds": True})
    with tx() as conn:
        conn.execute(
            "INSERT INTO matches (match_key, event_key, comp_level, match_number, updated_at)"
            " VALUES ('2026other_qm2', '2026other', 'qm', 2, ?)", (utcnow(),),
        )
        conn.execute(
            "INSERT INTO inference_jobs (job_id, match_key, event_key, status, source_ref, params_json, updated_at)"
            " VALUES ('original', '2026test_qm1', '2026test', 'complete', ?, ?, ?)", (str(source), saved, utcnow()),
        )
    queued = []
    monkeypatch.setattr(main, "_start_local_video_job", lambda *args: queued.append(args) or True)

    response = TestClient(app).post("/api/jobs/original/reanalyze", json={"model_id": "onnx-local", **payload})

    assert response.status_code == 200
    new_id, request = queued[0]
    assert new_id == response.json()["job_id"]
    assert request.match_key == match and request.event_key == event
    assert request.params == {**timing, "calibration_mode": "auto", "calibration_id": None}
    assert request.upload_path == str(source)
    assert one("SELECT status, params_json FROM inference_jobs WHERE job_id='original'") == {
        "status": "complete", "params_json": saved,
    }


def test_orphan_cleanup_preserves_referenced_uploads_caches_and_outputs(
    tmp_path, monkeypatch, temp_db
):
    uploads = tmp_path / "uploads"
    outputs = tmp_path / "outputs"
    work = tmp_path / "work"
    for path in (uploads, outputs, work):
        path.mkdir(exist_ok=True)
    monkeypatch.setattr(settings, "upload_dir", uploads)
    monkeypatch.setattr(settings, "output_dir", outputs)
    monkeypatch.setattr(settings, "work_dir", work)

    referenced = uploads / "blob_keep.mp4"
    orphan_upload = uploads / "blob_orphan.mp4"
    cache = uploads / "match_2026test_qm1_download.mp4"
    live_output = outputs / "job_keep_detections.json"
    stale_output = outputs / "job_gone_detections.json"
    stale_crops = outputs / "job_gone_crops"
    for path in (referenced, orphan_upload, cache, live_output, stale_output):
        path.write_bytes(b"data")
    stale_crops.mkdir()
    (stale_crops / "crop.jpg").write_bytes(b"crop")
    now = utcnow()
    with tx() as conn:
        conn.execute(
            "INSERT INTO matches"
            " (match_key, event_key, comp_level, match_number, updated_at)"
            " VALUES ('2026test_qm1', '2026test', 'qm', 1, ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO inference_jobs (job_id, source_ref, status, updated_at)"
            " VALUES ('job_keep', ?, 'complete', ?)",
            (str(referenced), now),
        )

    response = TestClient(app).post(
        "/api/storage/cleanup/orphans", json={"confirm": "clean-orphans"}
    )

    assert response.status_code == 200
    assert response.json()["removed_files"] == 3
    assert referenced.exists() and cache.exists() and live_output.exists()
    assert not orphan_upload.exists() and not stale_output.exists() and not stale_crops.exists()
