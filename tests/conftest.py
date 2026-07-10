import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from server.app.config import settings
from server.app.db import init_db


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    """Point the app's sqlite path at a fresh temp file and init the schema.

    db._get_conn() reads settings.db_path on every call, so overriding the
    attribute is enough to isolate a test database. output_dir is redirected
    too: the evidence pass writes review crops under it, and tests must never
    land files in the real data/outputs.
    """
    db_file = tmp_path / "app.sqlite3"
    monkeypatch.setattr(settings, "db_path", db_file)
    out_dir = tmp_path / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "output_dir", out_dir)
    init_db()
    return db_file
