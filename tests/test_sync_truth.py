from fastapi.testclient import TestClient

from server.app.config import settings
from server.app.db import one, tx, utcnow
from server.app.main import app


def test_cloud_sync_endpoints_report_local_only_mode(temp_db):
    with tx() as conn:
        conn.execute(
            "INSERT INTO local_outbox"
            " (outbox_id, entity_table, entity_id, operation, payload_json, status, created_at)"
            " VALUES ('out_stale', 'calibrations', 'cal_1', 'upsert', '{}', 'pending', ?)",
            (utcnow(),),
        )
    client = TestClient(app)

    status = client.get("/api/sync/status")
    run = client.post("/api/sync/run")

    assert status.status_code == 200
    assert status.json()["available"] is False
    assert status.json()["pending_local_changes"] == 0
    assert run.status_code == 501
    assert run.json() == {
        "ok": False,
        "available": False,
        "message": "Cloud sync is not available in this local-only build.",
    }


def test_missing_local_model_does_not_queue_fake_remote_work(tmp_path, monkeypatch, temp_db):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    source = uploads / "blob_video.mp4"
    source.write_bytes(b"video")
    monkeypatch.setattr(settings, "upload_dir", uploads)
    monkeypatch.setattr(settings, "model_path", tmp_path / "missing.onnx")
    client = TestClient(app)

    job = client.post(
        "/api/jobs",
        json={"source_type": "upload", "upload_path": str(source)},
    )
    remote = client.post("/api/job-requests", json={"source_type": "upload"})

    assert job.status_code == 503
    assert "cloud inference is not configured" in job.json()["detail"]
    assert remote.status_code == 501
    assert one("SELECT COUNT(*) AS count FROM inference_jobs")["count"] == 0
    assert one("SELECT COUNT(*) AS count FROM job_requests")["count"] == 0


def test_settings_drop_unimplemented_tba_options(temp_db):
    response = TestClient(app).put(
        "/api/settings",
        json={
            "tba": {
                "auto_create_match_slots": False,
                "pull_youtube_urls": True,
                "pull_rankings_opr_dpr": True,
            }
        },
    )

    assert response.status_code == 200
    assert response.json()["tba"]["options"] == {
        "auto_create_match_slots": False,
        "pull_youtube_urls": True,
    }
