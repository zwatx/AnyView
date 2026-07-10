from fastapi.testclient import TestClient

from server.app.config import settings
from server.app.main import app


def _isolated_storage(tmp_path, monkeypatch):
    paths = {
        "uploads": tmp_path / "uploads",
        "work": tmp_path / "work",
        "outputs": tmp_path / "outputs",
    }
    for path in paths.values():
        path.mkdir(parents=True, exist_ok=True)
        (path / "keep.txt").write_text("keep", encoding="utf-8")
    monkeypatch.setattr(settings, "upload_dir", paths["uploads"])
    monkeypatch.setattr(settings, "work_dir", paths["work"])
    monkeypatch.setattr(settings, "output_dir", paths["outputs"])
    return paths


def test_only_cleanable_storage_target_can_be_deleted(tmp_path, monkeypatch, temp_db):
    paths = _isolated_storage(tmp_path, monkeypatch)
    client = TestClient(app)

    response = client.post(
        "/api/storage/uploads/clean",
        json={"confirm": "clean-uploads"},
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 403
    assert (paths["uploads"] / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_cross_site_mutation_is_blocked_before_route_execution(tmp_path, monkeypatch, temp_db):
    paths = _isolated_storage(tmp_path, monkeypatch)
    client = TestClient(app)

    response = client.post(
        "/api/storage/work/clean",
        headers={"Origin": "https://attacker.example", "Sec-Fetch-Site": "cross-site"},
    )

    assert response.status_code == 403
    assert (paths["work"] / "keep.txt").read_text(encoding="utf-8") == "keep"

    rebound = client.post(
        "/api/storage/work/clean",
        json={"confirm": "clean-work"},
        headers={"Host": "attacker.example"},
    )
    assert rebound.status_code == 403
    assert (paths["work"] / "keep.txt").exists()


def test_clean_requires_explicit_matching_confirmation(tmp_path, monkeypatch, temp_db):
    paths = _isolated_storage(tmp_path, monkeypatch)
    client = TestClient(app)

    rejected = client.post(
        "/api/storage/work/clean",
        json={"confirm": "clean-uploads"},
        headers={"Origin": "http://localhost:5173"},
    )
    assert rejected.status_code == 400
    assert (paths["work"] / "keep.txt").exists()

    accepted = client.post(
        "/api/storage/work/clean",
        json={"confirm": "clean-work"},
        headers={"Origin": "http://localhost:5173"},
    )
    assert accepted.status_code == 200
    assert paths["work"].is_dir()
    assert not (paths["work"] / "keep.txt").exists()
