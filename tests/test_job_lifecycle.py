from server.app import main
from server.app.db import one, tx, utcnow


def test_cancel_queued_job_cancels_scheduler_and_remote_request(temp_db, monkeypatch):
    with tx() as conn:
        conn.execute(
            "INSERT INTO inference_jobs (job_id, status, updated_at) VALUES ('job_queue', 'queued', ?)",
            (utcnow(),),
        )
        conn.execute(
            "INSERT INTO job_requests"
            " (request_id, source_type, params_json, status, created_at, updated_at)"
            " VALUES ('job_queue', 'upload', '{}', 'queued_for_remote', ?, ?)",
            (utcnow(), utcnow()),
        )
    monkeypatch.setattr(main.inference_executor, "state", lambda _job_id: "queued")
    monkeypatch.setattr(main.inference_executor, "request_cancel", lambda _job_id: True)

    assert main.cancel_job("job_queue")["ok"] is True
    assert one("SELECT status FROM inference_jobs WHERE job_id = 'job_queue'")["status"] == "cancelled"
    assert one("SELECT status FROM job_requests WHERE request_id = 'job_queue'")["status"] == "cancelled"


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
