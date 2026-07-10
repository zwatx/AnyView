from fastapi.testclient import TestClient

from server.app.config import settings
from server.app.main import app
from server.app import main


def test_upload_rejects_unsupported_media_without_writing(tmp_path, monkeypatch, temp_db):
    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    client = TestClient(app)

    response = client.post(
        "/api/uploads",
        files={"file": ("notes.txt", b"not video", "text/plain")},
    )

    assert response.status_code == 415
    assert list(upload_dir.iterdir()) == []


def test_upload_enforces_limit_and_cleans_partial_file(tmp_path, monkeypatch, temp_db):
    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    monkeypatch.setattr(main, "_MAX_UPLOAD_BYTES", 4)
    monkeypatch.setattr(main, "_UPLOAD_DISK_RESERVE_BYTES", 0)
    client = TestClient(app)

    response = client.post(
        "/api/uploads",
        files={"file": ("match.mp4", b"12345", "video/mp4")},
    )

    assert response.status_code == 413
    assert list(upload_dir.iterdir()) == []


def test_upload_streams_supported_video_to_owned_directory(tmp_path, monkeypatch, temp_db):
    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    monkeypatch.setattr(main, "_MAX_UPLOAD_BYTES", 16)
    monkeypatch.setattr(main, "_UPLOAD_DISK_RESERVE_BYTES", 0)
    client = TestClient(app)

    response = client.post(
        "/api/uploads",
        files={"file": ("match.MP4", b"1234", "video/mp4")},
    )

    assert response.status_code == 200
    assert response.json()["bytes"] == 4
    files = list(upload_dir.iterdir())
    assert len(files) == 1
    assert files[0].suffix == ".mp4"
    assert files[0].read_bytes() == b"1234"


def test_upload_reuses_existing_content_blob(tmp_path, monkeypatch, temp_db):
    upload_dir = tmp_path / "uploads"
    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    monkeypatch.setattr(main, "_UPLOAD_DISK_RESERVE_BYTES", 0)
    client = TestClient(app)

    first = client.post("/api/uploads", files={"file": ("a.mp4", b"same", "video/mp4")})
    second = client.post("/api/uploads", files={"file": ("b.mov", b"same", "video/quicktime")})

    assert first.json()["path"] == second.json()["path"]
    assert first.json()["deduplicated"] is False
    assert second.json()["deduplicated"] is True
    assert len(list(upload_dir.iterdir())) == 1
