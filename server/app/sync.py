from __future__ import annotations

def sync_status() -> dict[str, object]:
    return {
        "ok": True,
        "available": False,
        "mode": "local_only",
        "message": "Cloud sync is not available in this local-only build.",
        "local_server_id": None,
        "cloud_revision": 0,
        "local_revision": 0,
        "pending_local_changes": 0,
        "last_pull_at": None,
        "last_push_at": None,
        # Cloud sync isn't implemented yet, so local data is never "behind".
        "stale": False,
        "stale_reason": None,
    }


def run_sync() -> dict[str, object]:
    return {
        "ok": False,
        "available": False,
        "message": "Cloud sync is not available in this local-only build.",
    }
