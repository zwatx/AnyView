from fastapi.testclient import TestClient

from server.app.db import tx, utcnow
from server.app.main import app


def test_cloud_sync_endpoints_report_local_only_mode(temp_db):
    with tx() as conn:
        conn.execute(
            "INSERT INTO local_outbox"
            " (outbox_id, entity_table, entity_id, operation, payload_json, status, created_at)"
            " VALUES ('out_stale', 'calibrations', 'cal_1', 'upsert', '{}', 'pending', ?)",
            (utcnow(),),
        )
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
