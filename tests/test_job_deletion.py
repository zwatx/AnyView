from fastapi.testclient import TestClient

from server.app import main
from server.app.config import settings
from server.app.db import one, tx, utcnow
from server.app.main import app


def _seed_job_graph(
    job_id: str,
    status: str = "complete",
    *,
    event_key: str | None = None,
    match_key: str | None = None,
    source_ref: str | None = None,
) -> None:
    now = utcnow()
    track_id = f"{job_id}_1"
    segment_id = f"{job_id}_seg1"
    event_id = f"{job_id}_ev1"
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO inference_jobs
              (job_id, event_key, match_key, status, progress, source_ref, params_json, updated_at)
            VALUES (?, ?, ?, ?, 1, ?, '{}', ?)
            """,
            (job_id, event_key, match_key, status, source_ref, now),
        )
        conn.execute(
            "INSERT INTO tracks (track_id, job_id, updated_at) VALUES (?, ?, ?)",
            (track_id, job_id, now),
        )
        conn.execute(
            """
            INSERT INTO track_points
              (track_id, frame_index, video_ts, bbox_json, confidence)
            VALUES (?, 1, 0.1, '[]', 0.9)
            """,
            (track_id,),
        )
        conn.execute(
            """
            INSERT INTO track_events
              (event_id, job_id, event_type, track_ids_json, created_at, updated_at)
            VALUES (?, ?, 'conflict', '[]', ?, ?)
            """,
            (event_id, job_id, now, now),
        )
        conn.execute(
            """
            INSERT INTO track_segments
              (segment_id, job_id, track_id, start_frame, end_frame, updated_at)
            VALUES (?, ?, ?, 0, 10, ?)
            """,
            (segment_id, job_id, track_id, now),
        )
        conn.execute(
            """
            INSERT INTO identity_evidence
              (evidence_id, job_id, segment_id, team_key, source, weight, created_at)
            VALUES (?, ?, ?, 'frc1', 'manual', 50, ?)
            """,
            (f"{job_id}_evidence", job_id, segment_id, now),
        )
        conn.execute(
            """
            INSERT INTO identity_event_evidence
              (evidence_id, job_id, event_id, source, weight, created_at)
            VALUES (?, ?, ?, 'motion', 1, ?)
            """,
            (f"{job_id}_event_evidence", job_id, event_id, now),
        )
        conn.execute(
            """
            INSERT INTO review_clusters
              (cluster_id, job_id, alliance, track_ids_json, event_ids_json, created_at, updated_at)
            VALUES (?, ?, 'red', '[]', '[]', ?, ?)
            """,
            (f"{job_id}_cluster", job_id, now, now),
        )
        conn.execute(
            "INSERT INTO job_logs (job_id, sequence, level, message, created_at) VALUES (?, 1, 'info', 'test', ?)",
            (job_id, now),
        )


def test_job_delete_removes_complete_identity_graph_and_outputs(tmp_path, monkeypatch, temp_db):
    _seed_job_graph("job_delete")
    output = settings.output_dir / "job_delete_detections.json"
    output.write_text("{}", encoding="utf-8")
    crop_dir = settings.output_dir / "job_delete_crops"
    crop_dir.mkdir()
    (crop_dir / "crop.jpg").write_bytes(b"crop")
    client = TestClient(app)

    response = client.delete("/api/jobs/job_delete")

    assert response.status_code == 200
    for table in (
        "inference_jobs", "tracks", "track_points", "track_events",
        "track_segments", "identity_evidence", "identity_event_evidence",
        "review_clusters", "job_logs",
    ):
        assert one(f"SELECT COUNT(*) AS count FROM {table}")["count"] == 0
    assert not output.exists()
    assert not crop_dir.exists()


def test_active_job_cannot_be_deleted_or_retried(temp_db):
    _seed_job_graph("job_active", status="processing")
    client = TestClient(app)

    deleted = client.delete("/api/jobs/job_active")
    retried = client.post("/api/jobs/job_active/retry")

    assert deleted.status_code == 409
    assert retried.status_code == 409
    assert one("SELECT status FROM inference_jobs WHERE job_id = 'job_active'")["status"] == "processing"


def test_startup_marks_interrupted_worker_retryable(tmp_path, monkeypatch, temp_db):
    _seed_job_graph("job_interrupted", status="processing")
    monkeypatch.setattr(settings, "upload_dir", tmp_path / "uploads")
    monkeypatch.setattr(settings, "work_dir", tmp_path / "work")
    shutdowns = []
    monkeypatch.setattr(main, "shutdown_watch_bots", lambda: shutdowns.append("watchbots"))
    monkeypatch.setattr(
        main.inference_executor, "shutdown", lambda: shutdowns.append("inference")
    )

    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200

    job = one("SELECT status, error FROM inference_jobs WHERE job_id = 'job_interrupted'")
    assert job["status"] == "failed"
    assert "Interrupted by application restart" in job["error"]
    assert one(
        "SELECT 1 AS found FROM job_logs WHERE job_id = 'job_interrupted' AND message LIKE 'Job interrupted%'"
    )["found"] == 1
    assert shutdowns == ["watchbots", "inference"]


def test_event_delete_rejects_active_local_and_request_jobs(temp_db):
    now = utcnow()
    with tx() as conn:
        conn.execute(
            "INSERT INTO events (event_key, name, status, updated_at) VALUES ('2026test', 'Test', 'live', ?)",
            (now,),
        )
        conn.execute(
            """
            INSERT INTO matches
              (match_key, event_key, comp_level, match_number, status, updated_at)
            VALUES ('2026test_qm1', '2026test', 'qm', 1, 'scheduled', ?)
            """,
            (now,),
        )
        conn.execute(
            """
            INSERT INTO job_requests
              (request_id, source_type, event_key, status, created_at, updated_at)
            VALUES ('req_active', 'upload', '2026test', 'running', ?, ?)
            """,
            (now, now),
        )
    _seed_job_graph("job_active_event", status="processing", match_key="2026test_qm1")
    client = TestClient(app)

    response = client.delete("/api/events/2026test/data")

    assert response.status_code == 409
    assert response.json()["detail"]["active_job_ids"] == ["job_active_event", "req_active"]
    assert one("SELECT 1 AS found FROM events WHERE event_key = '2026test'")["found"] == 1
    assert one("SELECT 1 AS found FROM matches WHERE match_key = '2026test_qm1'")["found"] == 1
    assert one("SELECT status FROM inference_jobs WHERE job_id = 'job_active_event'")["status"] == "processing"
    assert one("SELECT status FROM job_requests WHERE request_id = 'req_active'")["status"] == "running"


def test_event_delete_clears_notes_and_shared_match_cache(tmp_path, monkeypatch, temp_db):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    cache = upload_dir / "match_2026test_qm1_download.mp4"
    cache.write_bytes(b"cached match")
    now = utcnow()
    with tx() as conn:
        conn.execute(
            "INSERT INTO events (event_key, name, status, followed, updated_at)"
            " VALUES ('2026test', 'Test', 'live', 1, ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO matches"
            " (match_key, event_key, comp_level, match_number, status, updated_at)"
            " VALUES ('2026test_qm1', '2026test', 'qm', 1, 'complete', ?)",
            (now,),
        )
        conn.execute(
            "INSERT INTO match_notes (match_key, content, updated_at)"
            " VALUES ('2026test_qm1', 'private note', ?)",
            (now,),
        )

    response = TestClient(app).delete("/api/events/2026test/data")

    assert response.status_code == 200
    assert response.json()["notes"] == 1
    assert one("SELECT followed FROM events WHERE event_key = '2026test'")["followed"] == 0
    assert one("SELECT 1 AS found FROM matches WHERE match_key = '2026test_qm1'") is None
    assert one("SELECT 1 AS found FROM match_notes WHERE match_key = '2026test_qm1'") is None
    assert not cache.exists()


def test_job_delete_removes_unreferenced_owned_upload(tmp_path, monkeypatch, temp_db):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    source = upload_dir / "upl_owned.mp4"
    source.write_bytes(b"video")
    _seed_job_graph("job_owned", source_ref=str(source))
    client = TestClient(app)

    response = client.delete("/api/jobs/job_owned")

    assert response.status_code == 200
    assert not source.exists()


def test_job_delete_keeps_upload_referenced_by_another_job_or_request(tmp_path, monkeypatch, temp_db):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    shared_by_job = upload_dir / "upl_shared_job.mp4"
    shared_by_job.write_bytes(b"video")
    _seed_job_graph("job_shared_a", source_ref=str(shared_by_job))
    _seed_job_graph("job_shared_b", source_ref=str(shared_by_job))
    client = TestClient(app)

    assert client.delete("/api/jobs/job_shared_a").status_code == 200
    assert shared_by_job.exists()
    assert client.delete("/api/jobs/job_shared_b").status_code == 200
    assert not shared_by_job.exists()

    shared_by_request = upload_dir / "upl_shared_request.mp4"
    shared_by_request.write_bytes(b"video")
    _seed_job_graph("job_with_request_ref", source_ref=str(shared_by_request))
    now = utcnow()
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO job_requests
              (request_id, source_type, upload_path, status, created_at, updated_at)
            VALUES ('req_other', 'upload', ?, 'queued_for_remote', ?, ?)
            """,
            (str(shared_by_request), now, now),
        )

    assert client.delete("/api/jobs/job_with_request_ref").status_code == 200
    assert shared_by_request.exists()


def test_job_delete_never_removes_shared_tba_match_cache(tmp_path, monkeypatch, temp_db):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    cache = upload_dir / "match_2026test_qm1_download.mp4"
    cache.write_bytes(b"cached match")
    _seed_job_graph("job_tba", source_ref=str(cache))
    client = TestClient(app)

    response = client.delete("/api/jobs/job_tba")

    assert response.status_code == 200
    assert cache.exists()
