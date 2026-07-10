from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from server.app import db


def test_concurrent_reads_do_not_wedge_connection_lifecycle(tmp_path, monkeypatch):
    database = tmp_path / "concurrent.sqlite3"
    monkeypatch.setattr(db.settings, "db_path", database)
    db.init_db()

    def read_repeatedly(_worker: int) -> int:
        seen = 0
        for _ in range(40):
            row = db.one("SELECT COUNT(*) AS count FROM events")
            seen += int(row["count"])
        return seen

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(read_repeatedly, range(12)))

    assert results == [0] * 12
