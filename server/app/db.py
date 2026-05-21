from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from .config import settings


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def dumps(obj: object) -> str:
    return json.dumps(obj)


def loads(raw: str | None, fallback: object = None) -> object:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return fallback


def _dict_factory(cursor, row):
    return {col[0]: row[idx] for idx, col in enumerate(cursor.description)}


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(settings.db_path), timeout=10)
    conn.row_factory = _dict_factory
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def tx():
    conn = _get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def one(sql: str, params=()) -> dict | None:
    with tx() as conn:
        row = conn.execute(sql, params).fetchone()
    return row


def rows(sql: str, params=()) -> list[dict]:
    with tx() as conn:
        result = conn.execute(sql, params).fetchall()
    return result


SCHEMA = """
CREATE TABLE IF NOT EXISTS sync_revisions (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  local_server_id TEXT NOT NULL,
  cloud_revision INTEGER NOT NULL DEFAULT 0,
  local_revision INTEGER NOT NULL DEFAULT 0,
  last_pull_at TEXT,
  last_push_at TEXT,
  last_successful_server_contact_at TEXT,
  last_error TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS data_freshness (
  entity_type TEXT NOT NULL,
  entity_key TEXT NOT NULL,
  cloud_revision INTEGER NOT NULL DEFAULT 0,
  local_revision INTEGER NOT NULL DEFAULT 0,
  stale_reason TEXT,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (entity_type, entity_key)
);

CREATE TABLE IF NOT EXISTS app_settings (
  key TEXT PRIMARY KEY,
  value_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
  event_key TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  city TEXT,
  venue TEXT,
  start_date TEXT,
  end_date TEXT,
  status TEXT NOT NULL DEFAULT 'unknown',
  official INTEGER NOT NULL DEFAULT 1,
  raw_tba_json TEXT,
  cloud_revision INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS teams (
  team_key TEXT PRIMARY KEY,
  team_number INTEGER NOT NULL,
  nickname TEXT,
  city TEXT,
  state_prov TEXT,
  country TEXT,
  raw_tba_json TEXT,
  cloud_revision INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS event_teams (
  event_key TEXT NOT NULL,
  team_key TEXT NOT NULL,
  PRIMARY KEY (event_key, team_key)
);

CREATE TABLE IF NOT EXISTS matches (
  match_key TEXT PRIMARY KEY,
  event_key TEXT NOT NULL,
  comp_level TEXT NOT NULL,
  set_number INTEGER NOT NULL DEFAULT 1,
  match_number INTEGER NOT NULL,
  scheduled_time TEXT,
  actual_time TEXT,
  red_score INTEGER,
  blue_score INTEGER,
  status TEXT NOT NULL DEFAULT 'scheduled',
  raw_tba_json TEXT,
  cloud_revision INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS match_alliances (
  match_key TEXT NOT NULL,
  alliance TEXT NOT NULL,
  station INTEGER NOT NULL,
  team_key TEXT NOT NULL,
  PRIMARY KEY (match_key, alliance, station)
);

CREATE TABLE IF NOT EXISTS match_videos (
  id TEXT PRIMARY KEY,
  match_key TEXT,
  source_type TEXT NOT NULL,
  url TEXT NOT NULL,
  tba_video_key TEXT,
  cloud_revision INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tba_cache_state (
  cache_key TEXT PRIMARY KEY,
  etag TEXT,
  cache_control TEXT,
  last_fetched_at TEXT,
  last_status INTEGER,
  payload_json TEXT
);

CREATE TABLE IF NOT EXISTS models (
  model_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  runtime_type TEXT NOT NULL,
  artifact_path TEXT NOT NULL,
  labels_json TEXT NOT NULL DEFAULT '[]',
  default_confidence REAL NOT NULL DEFAULT 0.5,
  active INTEGER NOT NULL DEFAULT 1,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS calibrations (
  calibration_id TEXT PRIMARY KEY,
  event_key TEXT,
  camera_label TEXT NOT NULL,
  image_points_json TEXT NOT NULL DEFAULT '[]',
  field_points_json TEXT NOT NULL DEFAULT '[]',
  section_of_interest_json TEXT,
  homography_json TEXT,
  rms_error REAL,
  verified INTEGER NOT NULL DEFAULT 0,
  local_dirty INTEGER NOT NULL DEFAULT 1,
  cloud_revision INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_requests (
  request_id TEXT PRIMARY KEY,
  source_type TEXT NOT NULL,
  event_key TEXT,
  match_key TEXT,
  source_url TEXT,
  upload_path TEXT,
  calibration_id TEXT,
  model_id TEXT,
  params_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'queued_for_remote',
  remote_job_id TEXT,
  local_dirty INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inference_jobs (
  job_id TEXT PRIMARY KEY,
  request_id TEXT,
  event_key TEXT,
  match_key TEXT,
  model_id TEXT,
  status TEXT NOT NULL,
  progress REAL NOT NULL DEFAULT 0,
  source_type TEXT,
  source_ref TEXT,
  params_json TEXT NOT NULL DEFAULT '{}',
  error TEXT,
  cloud_revision INTEGER NOT NULL DEFAULT 0,
  started_at TEXT,
  completed_at TEXT,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id TEXT NOT NULL,
  sequence INTEGER NOT NULL,
  level TEXT NOT NULL,
  message TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS live_sessions (
  session_id TEXT PRIMARY KEY,
  watch_bot_id TEXT,
  stream_url TEXT NOT NULL,
  event_key TEXT,
  guessed_match_key TEXT,
  state TEXT NOT NULL,
  started_at TEXT,
  ended_at TEXT,
  cloud_revision INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS live_chunks (
  chunk_id TEXT PRIMARY KEY,
  session_id TEXT NOT NULL,
  chunk_index INTEGER NOT NULL,
  source_started_at TEXT,
  source_ended_at TEXT,
  processing_status TEXT NOT NULL,
  cloud_revision INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tracks (
  track_id TEXT PRIMARY KEY,
  job_id TEXT,
  session_id TEXT,
  match_key TEXT,
  team_key TEXT,
  alliance TEXT,
  station INTEGER,
  start_frame INTEGER,
  end_frame INTEGER,
  lost_count INTEGER NOT NULL DEFAULT 0,
  reacquired_count INTEGER NOT NULL DEFAULT 0,
  ignored INTEGER NOT NULL DEFAULT 0,
  cloud_revision INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS track_points (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  track_id TEXT NOT NULL,
  frame_index INTEGER NOT NULL,
  video_ts REAL NOT NULL,
  match_ts REAL,
  bbox_json TEXT NOT NULL,
  field_x REAL,
  field_y REAL,
  confidence REAL NOT NULL,
  source_chunk_id TEXT,
  cloud_revision INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS track_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  track_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  frame_index INTEGER,
  video_ts REAL,
  details_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS watch_bots (
  watch_bot_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  stream_url TEXT NOT NULL,
  event_key TEXT,
  status TEXT NOT NULL DEFAULT 'idle',
  auto_track INTEGER NOT NULL DEFAULT 1,
  settings_json TEXT NOT NULL DEFAULT '{}',
  local_dirty INTEGER NOT NULL DEFAULT 1,
  cloud_revision INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS team_match_stats (
  match_key TEXT NOT NULL,
  team_key TEXT NOT NULL,
  stats_json TEXT NOT NULL,
  cloud_revision INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (match_key, team_key)
);

CREATE TABLE IF NOT EXISTS local_outbox (
  outbox_id TEXT PRIMARY KEY,
  entity_table TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  operation TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT NOT NULL,
  synced_at TEXT,
  error TEXT
);
"""


def _migrate(conn) -> None:
    track_cols = {row["name"] for row in conn.execute("PRAGMA table_info(tracks)").fetchall()}
    if "ignored" not in track_cols:
        conn.execute("ALTER TABLE tracks ADD COLUMN ignored INTEGER NOT NULL DEFAULT 0")
    calibration_cols = {row["name"] for row in conn.execute("PRAGMA table_info(calibrations)").fetchall()}
    if "section_of_interest_json" not in calibration_cols:
        conn.execute("ALTER TABLE calibrations ADD COLUMN section_of_interest_json TEXT")


def init_db() -> None:
    now = utcnow()
    with tx() as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.execute(
            """
            INSERT OR IGNORE INTO sync_revisions
              (id, local_server_id, updated_at)
            VALUES (1, lower(hex(randomblob(16))), ?)
            """,
            (now,),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO models
              (model_id, name, runtime_type, artifact_path, labels_json, default_confidence, active, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("onnx-local", "Local ONNX", "onnxruntime", str(settings.model_path), '["red","blue"]', 0.5, 1, now),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO models
              (model_id, name, runtime_type, artifact_path, labels_json, default_confidence, active, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("rfdetr-small-local", "RF-DETR Small local checkpoint", "rfdetr-pytorch", str(settings.rfdetr_small_path), '["red","blue"]', 0.5, 1, now),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO models
              (model_id, name, runtime_type, artifact_path, labels_json, default_confidence, active, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("rfdetr-large-local", "RF-DETR Large local checkpoint", "rfdetr-pytorch", str(settings.rfdetr_large_path), '["red","blue"]', 0.5, 1, now),
        )
