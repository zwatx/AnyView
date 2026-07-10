import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.app.db import one, rows, tx, utcnow
from server.app.inference import _finalize_job_artifacts


def _seed_processing_job(job_id: str) -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO inference_jobs (job_id, status, progress, updated_at)"
            " VALUES (?, 'processing', 0.99, ?)",
            (job_id, utcnow()),
        )


def test_job_becomes_complete_only_after_evidence_returns(temp_db, monkeypatch):
    import server.app.evidence as evidence

    job_id = "job_finalize_order"
    _seed_processing_job(job_id)
    observed = []

    def fake_evidence_pass(actual_job_id):
        job = one("SELECT status, completed_at FROM inference_jobs WHERE job_id = ?", (actual_job_id,))
        observed.append((job["status"], job["completed_at"]))
        return {"skipped": "test"}

    monkeypatch.setattr(evidence, "run_evidence_pass", fake_evidence_pass)

    assert _finalize_job_artifacts(job_id, "ready") is True
    assert observed == [("processing", None)]
    job = one("SELECT status, progress, completed_at FROM inference_jobs WHERE job_id = ?", (job_id,))
    assert job["status"] == "complete"
    assert job["progress"] == 1
    assert job["completed_at"] is not None


def test_evidence_failure_is_logged_before_usable_tracks_complete(temp_db, monkeypatch):
    import server.app.evidence as evidence

    job_id = "job_finalize_failure"
    _seed_processing_job(job_id)

    def failing_evidence_pass(actual_job_id):
        assert one("SELECT status FROM inference_jobs WHERE job_id = ?", (actual_job_id,))["status"] == "processing"
        raise RuntimeError("synthetic evidence failure")

    monkeypatch.setattr(evidence, "run_evidence_pass", failing_evidence_pass)

    assert _finalize_job_artifacts(job_id, "tracking ready") is False
    assert one("SELECT status FROM inference_jobs WHERE job_id = ?", (job_id,))["status"] == "complete"
    logs = rows("SELECT level, message FROM job_logs WHERE job_id = ? ORDER BY sequence", (job_id,))
    assert [(row["level"], row["message"]) for row in logs] == [
        ("warn", "Evidence pass failed: synthetic evidence failure"),
        ("ok", "tracking ready"),
    ]
