from fastapi.testclient import TestClient

from server.app import main
from server.app.db import tx, utcnow
from server.app.main import app


def test_watch_bot_feed_includes_runtime_state_and_job_counts(temp_db, monkeypatch):
    now = utcnow()
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO watch_bots
              (watch_bot_id, name, stream_url, status, auto_track, updated_at)
            VALUES ('wb_test', 'Test watcher', 'https://stream.test/live', 'watching', 1, ?)
            """,
            (now,),
        )
        conn.execute(
            """
            INSERT INTO inference_jobs
              (job_id, request_id, status, progress, params_json, started_at, updated_at)
            VALUES ('job_complete', 'wb_test', 'complete', 1, '{}', ?, ?)
            """,
            (now, now),
        )
        conn.execute(
            """
            INSERT INTO inference_jobs
              (job_id, request_id, status, progress, params_json, started_at, updated_at)
            VALUES ('job_live', 'wb_test', 'processing', 0.5, '{}', ?, ?)
            """,
            (now, now),
        )

    runner = {
        "state": "tracking",
        "frames_read": 4321,
        "last_robot_count": 6,
        "matches_detected": 2,
        "current_job_id": "job_live",
    }
    monkeypatch.setattr(
        main,
        "runner_snapshot",
        lambda watch_bot_id: runner if watch_bot_id == "wb_test" else None,
    )

    response = TestClient(app).get("/api/watch-bots")

    assert response.status_code == 200
    bot = response.json()[0]
    assert bot["runner"] == runner
    assert bot["jobs"] == 2
    assert bot["jobs_complete"] == 1
    assert bot["last_job_at"] == now


def test_watch_bot_changes_do_not_rebuild_offline_snapshot(temp_db):
    now = utcnow()
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO watch_bots
              (watch_bot_id, name, stream_url, status, updated_at)
            VALUES ('wb_test', 'Test watcher', 'https://stream.test/live', 'idle', ?)
            """,
            (now,),
        )

    client = TestClient(app)
    first = client.get("/api/offline/snapshot")
    assert first.status_code == 200
    assert "watch_bots" not in first.json()
    etag = first.headers["etag"]

    with tx() as conn:
        conn.execute(
            "UPDATE watch_bots SET status = 'watching', updated_at = ? WHERE watch_bot_id = 'wb_test'",
            (f"{now}-changed",),
        )

    unchanged = client.get("/api/offline/snapshot", headers={"If-None-Match": etag})
    assert unchanged.status_code == 304
    assert unchanged.content == b""
