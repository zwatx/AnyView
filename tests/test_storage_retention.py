from server.app import inference
from server.app.config import settings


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
