import pytest
from fastapi import HTTPException

from server.app import main
from server.app.db import one, tx, utcnow


def test_cancel_queued_job_cancels_scheduler(temp_db, monkeypatch):
    with tx() as conn:
        conn.execute(
            "INSERT INTO inference_jobs (job_id, status, updated_at) VALUES ('job_queue', 'queued', ?)",
            (utcnow(),),
        )
    monkeypatch.setattr(main.inference_executor, "state", lambda _job_id: "queued")
    monkeypatch.setattr(main.inference_executor, "request_cancel", lambda _job_id: True)

    assert main.cancel_job("job_queue")["ok"] is True
    assert one("SELECT status FROM inference_jobs WHERE job_id = 'job_queue'")["status"] == "cancelled"


def test_cancel_processing_job_requests_cooperative_stop(temp_db, monkeypatch):
    with tx() as conn:
        conn.execute(
            "INSERT INTO inference_jobs (job_id, status, updated_at)"
            " VALUES ('job_running', 'processing', ?)",
            (utcnow(),),
        )
    monkeypatch.setattr(main.inference_executor, "state", lambda _job_id: "running")
    requested = []
    monkeypatch.setattr(
        main.inference_executor, "request_cancel", lambda job_id: requested.append(job_id) or True,
    )

    result = main.cancel_job("job_running")
    assert result["status"] == "cancelling"
    assert requested == ["job_running"]
    assert one("SELECT status FROM inference_jobs WHERE job_id = 'job_running'")["status"] == "processing"
    assert one("SELECT message FROM job_logs WHERE job_id = 'job_running'")["message"] == "Cancellation requested"


def test_retry_does_not_overwrite_job_that_became_active(temp_db, monkeypatch):
    with tx() as conn:
        conn.execute(
            "INSERT INTO inference_jobs (job_id, status, updated_at)"
            " VALUES ('job_race', 'processing', ?)",
            (utcnow(),),
        )
    monkeypatch.setattr(
        main,
        "one",
        lambda *_args, **_kwargs: {"job_id": "job_race", "status": "failed"},
    )

    with pytest.raises(HTTPException) as error:
        main.retry_job("job_race")

    assert error.value.status_code == 409
    assert one("SELECT status FROM inference_jobs WHERE job_id = 'job_race'")["status"] == "processing"
