from __future__ import annotations

from uuid import uuid4

from .db import dumps, tx, utcnow


def enqueue_change(entity_table: str, entity_id: str, operation: str = "upsert", payload: dict | None = None) -> str:
    outbox_id = f"out_{uuid4().hex[:12]}"
    now = utcnow()
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO local_outbox
              (outbox_id, entity_table, entity_id, operation, payload_json, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (outbox_id, entity_table, entity_id, operation, dumps(payload or {}), now),
        )
    return outbox_id
