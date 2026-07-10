from __future__ import annotations

import gzip
import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from .config import settings


# SQLite serializes writes internally, and this local app gains nothing from
# opening/closing several connections at the exact same instant. On macOS,
# sustained concurrent polling can otherwise wedge SQLite's reusable-file-
# descriptor mutex while one request closes a WAL connection and others open
# new ones. Keep each short transaction atomic at the process boundary.
_transaction_lock = threading.RLock()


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
    conn.execute("PRAGMA busy_timeout=10000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def tx():
    with _transaction_lock:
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
  followed INTEGER NOT NULL DEFAULT 0,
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
  homography_json TEXT,
  section_of_interest_json TEXT,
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

-- identity-risk events emitted by the tracker (Phase 1 robot-identity resolution).
-- One row per recovery / conflict episode / respawn; the solver fills margin,
-- chosen_json, and status.
CREATE TABLE IF NOT EXISTS track_events (
  event_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  frame_start INTEGER,
  frame_end INTEGER,
  video_ts_start REAL,
  video_ts_end REAL,
  track_ids_json TEXT NOT NULL DEFAULT '[]',
  risk REAL NOT NULL DEFAULT 0,
  details_json TEXT NOT NULL DEFAULT '{}',
  margin REAL,
  chosen_json TEXT,
  status TEXT NOT NULL DEFAULT 'auto',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

-- Each track cut at every event that involves it. team_key/confidence are
-- solver output.
CREATE TABLE IF NOT EXISTS track_segments (
  segment_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL,
  track_id TEXT NOT NULL,
  start_frame INTEGER,
  end_frame INTEGER,
  team_key TEXT,
  confidence REAL,
  updated_at TEXT NOT NULL
);

-- Evidence attaching a segment to a team, weighted log-odds-style.
CREATE TABLE IF NOT EXISTS identity_evidence (
  evidence_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL,
  segment_id TEXT NOT NULL,
  team_key TEXT NOT NULL,
  source TEXT NOT NULL,
  weight REAL NOT NULL DEFAULT 0,
  details_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);

-- Evidence attaching a *pairing* to an event boundary (Phase-3 motion cues).
-- map_json = {post_slot: pre_slot} over the event's participating slots: the
-- solver rewards the transition that realizes exactly that slot-to-slot handoff.
CREATE TABLE IF NOT EXISTS identity_event_evidence (
  evidence_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL,
  event_id TEXT NOT NULL,
  map_json TEXT NOT NULL DEFAULT '{}',
  source TEXT NOT NULL,
  weight REAL NOT NULL DEFAULT 0,
  details_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);

-- Review clusters group the tracker's raw risk events (which still define
-- segment cuts + Viterbi boundaries) into the units the review queue and review
-- actions operate on. One physical scuffle emits many events but is ONE cluster.
-- Rebuilt from scratch on every solve (delete+rebuild per job); terminal
-- statuses ('resolved'/'dismissed') carry over from an overlapping prior cluster.
CREATE TABLE IF NOT EXISTS review_clusters (
  cluster_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL,
  alliance TEXT NOT NULL,
  frame_start INTEGER,
  frame_end INTEGER,
  video_ts_start REAL,
  video_ts_end REAL,
  track_ids_json TEXT NOT NULL DEFAULT '[]',
  risk REAL NOT NULL DEFAULT 0,
  margin REAL,
  impact REAL NOT NULL DEFAULT 0,
  rank INTEGER,
  status TEXT NOT NULL DEFAULT 'auto',
  event_ids_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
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

CREATE TABLE IF NOT EXISTS match_notes (
  match_key TEXT PRIMARY KEY,
  content TEXT NOT NULL DEFAULT '',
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

CREATE INDEX IF NOT EXISTS idx_track_points_track_frame
  ON track_points(track_id, frame_index);
CREATE INDEX IF NOT EXISTS idx_tracks_job
  ON tracks(job_id, track_id);
CREATE INDEX IF NOT EXISTS idx_tracks_match
  ON tracks(match_key, job_id);
CREATE INDEX IF NOT EXISTS idx_tracks_team
  ON tracks(team_key, match_key);
CREATE INDEX IF NOT EXISTS idx_inference_jobs_match_status
  ON inference_jobs(match_key, status, completed_at);
CREATE INDEX IF NOT EXISTS idx_inference_jobs_status_updated
  ON inference_jobs(status, updated_at);
CREATE INDEX IF NOT EXISTS idx_track_segments_track_frames
  ON track_segments(track_id, start_frame, end_frame);
CREATE INDEX IF NOT EXISTS idx_track_segments_job_team
  ON track_segments(job_id, team_key);
CREATE INDEX IF NOT EXISTS idx_track_events_job_frame
  ON track_events(job_id, frame_start);
CREATE INDEX IF NOT EXISTS idx_identity_evidence_job_segment
  ON identity_evidence(job_id, segment_id);
CREATE INDEX IF NOT EXISTS idx_identity_event_evidence_job_event
  ON identity_event_evidence(job_id, event_id);
CREATE INDEX IF NOT EXISTS idx_review_clusters_job_status_rank
  ON review_clusters(job_id, status, rank);
CREATE INDEX IF NOT EXISTS idx_job_logs_job_sequence
  ON job_logs(job_id, sequence);
CREATE INDEX IF NOT EXISTS idx_matches_event_schedule
  ON matches(event_key, comp_level, set_number, match_number);
CREATE INDEX IF NOT EXISTS idx_event_teams_team_event
  ON event_teams(team_key, event_key);
CREATE INDEX IF NOT EXISTS idx_match_alliances_team_match
  ON match_alliances(team_key, match_key);
"""


def _migrate(conn) -> None:
    # Cloud sync has never shipped. Discard its unreachable pending queue so
    # local edits do not accumulate records that no worker can deliver.
    conn.execute("DELETE FROM local_outbox")
    cols = {row["name"] for row in conn.execute("PRAGMA table_info(tracks)").fetchall()}
    if "ignored" not in cols:
        conn.execute("ALTER TABLE tracks ADD COLUMN ignored INTEGER NOT NULL DEFAULT 0")
    event_cols = {row["name"] for row in conn.execute("PRAGMA table_info(events)").fetchall()}
    if "followed" not in event_cols:
        conn.execute("ALTER TABLE events ADD COLUMN followed INTEGER NOT NULL DEFAULT 0")
    cal_cols = {row["name"] for row in conn.execute("PRAGMA table_info(calibrations)").fetchall()}
    if "section_of_interest_json" not in cal_cols:
        conn.execute("ALTER TABLE calibrations ADD COLUMN section_of_interest_json TEXT")

    # Manual identity evidence is an authoritative answer, not an accumulating
    # vote. Older builds appended a new weight-50 row for every correction,
    # leaving equally strong, contradictory pins. Keep the latest answer per
    # segment before enforcing the invariant for future writes.
    conn.execute(
        """
        DELETE FROM identity_evidence
        WHERE evidence_id IN (
          SELECT evidence_id FROM (
            SELECT evidence_id,
                   ROW_NUMBER() OVER (
                     PARTITION BY job_id, segment_id
                     ORDER BY created_at DESC, rowid DESC
                   ) AS answer_rank
            FROM identity_evidence
            WHERE source = 'manual'
          )
          WHERE answer_rank > 1
        )
        """
    )
    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_identity_evidence_manual_segment
        ON identity_evidence(job_id, segment_id)
        WHERE source = 'manual'
        """
    )


def _pre_migrate(conn) -> None:
    """Schema fixups that must run before CREATE TABLE IF NOT EXISTS."""
    # track_events was previously a per-track diagnostic log written by a
    # since-deleted tracker; Phase 1 repurposes the name for identity-risk
    # events with a new PK/columns. Nothing reads the old rows, but they are
    # user data — preserve them as track_events_legacy (safe to drop manually)
    # and let SCHEMA recreate the new shape. If a legacy copy already exists,
    # drop the old table instead of stacking copies.
    te_cols = {row["name"] for row in conn.execute("PRAGMA table_info(track_events)").fetchall()}
    if te_cols and "event_id" not in te_cols:
        legacy = conn.execute("PRAGMA table_info(track_events_legacy)").fetchall()
        if legacy:
            conn.execute("DROP TABLE track_events")
        else:
            conn.execute("ALTER TABLE track_events RENAME TO track_events_legacy")


_LEGACY_EVENT_RETENTION = timedelta(days=30)


def _archive_expired_legacy_events(conn, now: datetime) -> bool:
    """Export and drop the retired diagnostic table after its retention window."""
    columns = conn.execute("PRAGMA table_info(track_events_legacy)").fetchall()
    if not columns or "created_at" not in {column["name"] for column in columns}:
        return False
    summary = conn.execute(
        "SELECT COUNT(*) AS count, MAX(created_at) AS newest FROM track_events_legacy"
    ).fetchone()
    if not summary or not summary["count"] or not summary["newest"]:
        return False
    try:
        newest = datetime.fromisoformat(str(summary["newest"]).replace("Z", "+00:00"))
    except ValueError:
        return False
    if newest.tzinfo is None:
        newest = newest.replace(tzinfo=timezone.utc)
    if now - newest.astimezone(timezone.utc) < _LEGACY_EVENT_RETENTION:
        return False

    archive_dir = settings.db_path.parent / "exports"
    archive_dir.mkdir(parents=True, exist_ok=True)
    archive = archive_dir / f"track_events_legacy_v1_{newest:%Y%m%d}.jsonl.gz"
    staging = archive.with_suffix(f"{archive.suffix}.tmp")
    exported = 0
    try:
        with gzip.open(staging, "wt", encoding="utf-8") as output:
            output.write(json.dumps({
                "_meta": {
                    "format": "frc-strategy-scout.track-events-legacy",
                    "version": 1,
                    "rows": summary["count"],
                    "newest_created_at": summary["newest"],
                    "exported_at": now.isoformat(),
                }
            }) + "\n")
            for row in conn.execute("SELECT * FROM track_events_legacy"):
                output.write(json.dumps(row, separators=(",", ":")) + "\n")
                exported += 1
        if exported != summary["count"]:
            raise RuntimeError("legacy track-event export row count mismatch")
        staging.replace(archive)
    except Exception:
        staging.unlink(missing_ok=True)
        raise
    conn.execute("DROP TABLE track_events_legacy")
    return True


def init_db() -> None:
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    archived_legacy_events = False
    with tx() as conn:
        # Journal mode is persistent database metadata; set it once at startup
        # instead of renegotiating it on every short request connection.
        conn.execute("PRAGMA journal_mode=WAL")
        _pre_migrate(conn)
        conn.executescript(SCHEMA)
        _migrate(conn)
        archived_legacy_events = _archive_expired_legacy_events(conn, now_dt)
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
            ("onnx-local", "Local ONNX", "onnxruntime", str(settings.model_path), '["robot","red","blue"]', 0.5, 1, now),
        )
    if archived_legacy_events:
        with _transaction_lock:
            conn = _get_conn()
            try:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                conn.execute("VACUUM")
            finally:
                conn.close()
