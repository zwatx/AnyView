from fastapi.testclient import TestClient

from server.app.config import settings
from server.app.db import one, rows
from server.app.main import app


def test_cloud_sync_endpoints_report_local_only_mode(temp_db):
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
    monkeypatch.setattr(settings, "bumper_model_path", tmp_path / "missing-bumpers.onnx")
    monkeypatch.setattr(settings, "offpalette_model_path", tmp_path / "missing-offpalette.onnx")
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


def test_retired_cloud_tables_are_absent(temp_db):
    existing = {row["name"] for row in rows("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert existing.isdisjoint({
        "sync_revisions", "data_freshness", "tba_cache_state", "models",
        "job_requests", "team_match_stats", "local_outbox",
    })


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
