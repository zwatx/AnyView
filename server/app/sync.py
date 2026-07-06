from __future__ import annotations

from .db import one


def sync_status() -> dict[str, object]:
    rev = one("SELECT * FROM sync_revisions WHERE id = 1")
    pending = one("SELECT COUNT(*) as cnt FROM local_outbox WHERE status = 'pending'")
    return {
        "ok": True,
        "local_server_id": rev["local_server_id"] if rev else None,
        "cloud_revision": rev["cloud_revision"] if rev else 0,
        "local_revision": rev["local_revision"] if rev else 0,
        "pending_local_changes": pending["cnt"] if pending else 0,
        "last_pull_at": rev.get("last_pull_at") if rev else None,
        "last_push_at": rev.get("last_push_at") if rev else None,
        # Cloud sync isn't implemented yet, so local data is never "behind".
        "stale": False,
        "stale_reason": None,
    }


def run_sync() -> dict[str, object]:
    return {"ok": True, "message": "sync not yet implemented"}
