from fastapi.testclient import TestClient

from server.app import inference
from server.app.config import settings
from server.app.db import tx, utcnow
from server.app.main import app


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
