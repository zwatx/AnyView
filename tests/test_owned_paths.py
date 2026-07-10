from fastapi.testclient import TestClient

from server.app.config import settings
from server.app.db import tx, utcnow
from server.app.main import app


def test_job_video_never_serves_path_outside_owned_storage(tmp_path, monkeypatch, temp_db):
    monkeypatch.setattr(settings, "upload_dir", tmp_path / "uploads")
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO inference_jobs
              (job_id, status, progress, source_ref, params_json, updated_at)
            VALUES ('job_escape', 'complete', 1, '/etc/hosts', '{"source_video_path":"/etc/hosts"}', ?)
            """,
            (utcnow(),),
        )
    client = TestClient(app)

    response = client.get("/api/jobs/job_escape/source-video")

    assert response.status_code == 404


def test_job_video_uses_container_mime_from_owned_file(tmp_path, monkeypatch, temp_db):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    source = upload_dir / "match.mov"
    source.write_bytes(b"video")
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO inference_jobs
              (job_id, status, progress, source_ref, params_json, updated_at)
            VALUES ('job_mov', 'complete', 1, ?, '{}', ?)
            """,
            (str(source), utcnow()),
        )
    client = TestClient(app)

    response = client.get("/api/jobs/job_mov/source-video")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("video/quicktime")


def test_job_creation_rejects_arbitrary_local_upload_path(tmp_path, monkeypatch, temp_db):
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    outside = tmp_path / "private.mp4"
    outside.write_bytes(b"private")
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    client = TestClient(app)

    response = client.post(
        "/api/jobs",
        json={"source_type": "upload", "upload_path": str(outside)},
    )

    assert response.status_code == 400
    assert "created by /api/uploads" in response.json()["detail"]
