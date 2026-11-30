import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.app.config import settings
from server.app.db import dumps, loads, one, rows, tx, utcnow
from server.app.inference import DetectionPipeline
from server.app.tracking import ByteTrackLayer, SideTrackAssignments

MATCH = "2026persist_qm1"
JOB = "job_persist_test"


def _pipeline_with_recovery():
    """Build a DetectionPipeline shell around a real tracker and drive a lost →
    recovered red track so a recovery event is produced, then hand-populate the
    accumulated track_data the way process() would."""
    pipe = DetectionPipeline(None)
    pipe.tracker = ByteTrackLayer(fps=1.0, max_lost_seconds=30.0)
    pipe.track_data = {}
    pipe.total_detections = 0

    from server.app.model_adapter import Detection

    def det(label, x, y):
        px, py = x * 1000, y * 1000
        return Detection((px - 20, py - 20, px + 20, py + 20), 0.9,
                         0 if label == "red" else 1, label, x, y)

    frames = {
        0: [det("red", 0.2, 0.2), det("red", 0.5, 0.5), det("red", 0.8, 0.8)],
    }
    # TWO reds vanish together so the recovery has a same-color candidate (a
    # zero-candidate recovery no longer emits an event at all).
    for f in range(1, 6):
        frames[f] = [det("red", 0.8, 0.8)]  # first and second red lost
    frames[6] = [det("red", 0.22, 0.2), det("red", 0.8, 0.8)]  # first recovers (candidate: second)
    frames[7] = [det("red", 0.22, 0.2), det("red", 0.5, 0.5), det("red", 0.8, 0.8)]  # second recovers

    for f in sorted(frames):
        pipe.tracker.update(f, frames[f])
        for tid, track in pipe.tracker.tracks.items():
            if track.last_frame != f:
                continue
            data = pipe.track_data.setdefault(tid, {"points": [], "start_frame": f,
                                                     "lost_count": 0, "reacquired_count": 0})
            data["reacquired_count"] = max(data["reacquired_count"], track.reacquired_count)
            data["end_frame"] = f
            d = track.detection
            data["points"].append({
                "frame_index": f, "video_ts": float(f),
                "bbox": list(d.bbox), "field_x": d.field_x, "field_y": d.field_y,
                "confidence": d.confidence,
            })
    return pipe


def test_save_tracks_persists_identity_artifacts_and_solves(temp_db):
    with tx() as conn:
        now = utcnow()
        conn.execute(
            "INSERT INTO inference_jobs (job_id, match_key, status, updated_at) VALUES (?, ?, 'processing', ?)",
            (JOB, MATCH, now),
        )
        for station, team in enumerate(["frc11", "frc22", "frc33"], start=1):
            conn.execute(
                "INSERT INTO match_alliances (match_key, alliance, station, team_key) VALUES (?, 'red', ?, ?)",
                (MATCH, station, team),
            )

    pipe = _pipeline_with_recovery()
    n = pipe.save_tracks(JOB, MATCH)
    assert n == 3

    # a recovery event was persisted with video ts populated
    evs = rows("SELECT * FROM track_events WHERE job_id = ?", (JOB,))
    assert any(e["event_type"] == "recovery" for e in evs)
    rec = next(e for e in evs if e["event_type"] == "recovery")
    assert rec["video_ts_start"] is not None
    assert rec["risk"] is not None

    # segments exist and each track has at least one; the recovered track is cut
    segs = rows("SELECT * FROM track_segments WHERE job_id = ?", (JOB,))
    assert segs
    by_track = {}
    for s in segs:
        by_track.setdefault(s["track_id"], []).append(s)
    assert len(by_track) == 3

    # prior evidence seeded from station order, one per first segment
    priors = rows("SELECT * FROM identity_evidence WHERE job_id = ? AND source = 'prior'", (JOB,))
    assert len(priors) == 3
    assert {p["team_key"] for p in priors} == {"frc11", "frc22", "frc33"}

    # solver ran: segments assigned and tracks backfilled with a majority team
    assert all(s["team_key"] is not None for s in rows(
        "SELECT team_key FROM track_segments WHERE job_id = ?", (JOB,)))
    tracks = rows("SELECT team_key FROM tracks WHERE job_id = ?", (JOB,))
    assert all(t["team_key"] is not None for t in tracks)


def test_save_tracks_replaces_prior_identity_artifacts_on_resave(temp_db):
    with tx() as conn:
        conn.execute(
            "INSERT INTO inference_jobs (job_id, match_key, status, updated_at) VALUES (?, ?, 'processing', ?)",
            (JOB, MATCH, utcnow()),
        )
        for station, team in enumerate(["frc11", "frc22", "frc33"], start=1):
            conn.execute(
                "INSERT INTO match_alliances (match_key, alliance, station, team_key) VALUES (?, 'red', ?, ?)",
                (MATCH, station, team),
            )

    _pipeline_with_recovery().save_tracks(JOB, MATCH)
    first_events = one("SELECT COUNT(*) AS c FROM track_events WHERE job_id = ?", (JOB,))["c"]
    assert first_events > 0
    stale_crop_dir = settings.output_dir / f"{JOB}_crops"
    stale_crop_dir.mkdir(parents=True)
    (stale_crop_dir / f"cl__{JOB}_cl0__t1__f6__post.jpg").write_bytes(b"old generation")

    # Event ids are generation-local counters. Mark the old ev0 cluster as a
    # human dismissal; a new tracking generation may also produce an ev0, but
    # it is not the same physical event and must not inherit this decision.
    with tx() as conn:
        cluster = conn.execute(
            "SELECT cluster_id FROM review_clusters WHERE job_id = ? LIMIT 1", (JOB,)
        ).fetchone()
        assert cluster is not None
        conn.execute(
            "UPDATE review_clusters SET status = 'dismissed', event_ids_json = ?"
            " WHERE cluster_id = ?",
            (dumps([f"{JOB}_ev0"]), cluster["cluster_id"]),
        )

    # a second save (as the refine pass would do) must not accumulate duplicates
    _pipeline_with_recovery().save_tracks(JOB, MATCH)
    second_events = one("SELECT COUNT(*) AS c FROM track_events WHERE job_id = ?", (JOB,))["c"]
    assert second_events == first_events
    assert not stale_crop_dir.exists()
    regenerated = rows("SELECT status, event_ids_json FROM review_clusters WHERE job_id = ?", (JOB,))
    assert regenerated
    assert all(cluster["status"] != "dismissed" for cluster in regenerated)


def test_station_assignment_uses_multiple_opening_observations(temp_db):
    """A robot detected later can still take the station its lineup position earns."""
    with tx() as conn:
        conn.execute(
            "INSERT INTO inference_jobs (job_id, match_key, status, updated_at) VALUES (?, ?, 'processing', ?)",
            (JOB, MATCH, utcnow()),
        )
        for station, team in enumerate(["frc11", "frc22", "frc33"], start=1):
            conn.execute(
                "INSERT INTO match_alliances (match_key, alliance, station, team_key) VALUES (?, 'red', ?, ?)",
                (MATCH, station, team),
            )

    pipe = DetectionPipeline(None)
    pipe.tracker = ByteTrackLayer()
    pipe.total_detections = 6

    def data(start, centers):
        return {
            "start_frame": start,
            "end_frame": start + len(centers) - 1,
            "lost_count": 0,
            "reacquired_count": 0,
            "points": [
                {
                    "frame_index": start + index,
                    "video_ts": float(start + index),
                    "bbox": [0, center - 10, 20, center + 10],
                    "field_x": None,
                    "field_y": None,
                    "confidence": 0.9,
                }
                for index, center in enumerate(centers)
            ],
        }

    # Provisional id 1 spawned first in the middle.  Provisional id 2 appears
    # later but is consistently the top station and must become final station 1.
    pipe.track_data = {
        1: data(0, [300, 302]),
        2: data(2, [100, 102]),
        3: data(0, [500, 498]),
    }
    pipe.save_tracks(JOB, MATCH)

    persisted = rows(
        """
        SELECT t.station, t.team_key, tp.bbox_json
        FROM tracks t JOIN track_points tp ON tp.track_id = t.track_id
        WHERE t.job_id = ? AND tp.frame_index = t.start_frame
        ORDER BY t.station
        """,
        (JOB,),
    )
    assert [row["team_key"] for row in persisted] == ["frc11", "frc22", "frc33"]
    centers = [sum(loads(row["bbox_json"])[1::2]) / 2 for row in persisted]
    assert centers == [100, 300, 500]


def test_station_prior_follows_first_main_observation_after_an_inset_handoff(temp_db):
    pipe = DetectionPipeline(None)
    pipe.side_assignments = SideTrackAssignments()
    pipe.side_assignments.events.append({
        "event_type": "spawn", "frame_start": 10, "frame_end": 10,
        "track_ids": [1], "risk": .85, "components": {"reason": "side_slot_handoff"},
    })
    with tx() as conn:
        conn.execute("INSERT INTO inference_jobs (job_id, status, updated_at) VALUES (?, 'processing', ?)",
                     (JOB, utcnow()))
        for tid in (1, 2, 3):
            conn.execute("INSERT INTO match_alliances (match_key,alliance,station,team_key) VALUES (?,'red',?,?)",
                         (MATCH, tid, f"frc{tid}"))
            points = [
                {"frame_index": i, "video_ts": float(i), "bbox": [0, tid * 100, 20, tid * 100 + 10],
                 "confidence": .9, "field_x": .25 * tid, "field_y": .5}
                for i in (10, 11)
            ]
            if tid == 1:
                points.insert(0, {**points[0], "frame_index": 0, "video_ts": 0., "view_id": "inset"})
            pipe.track_data[tid] = {"points": points, "start_frame": points[0]["frame_index"],
                                    "end_frame": 11, "lost_count": 0, "reacquired_count": 0}

    pipe.save_tracks(JOB, MATCH)

    assert rows(
        "SELECT s.start_frame, e.team_key FROM identity_evidence e JOIN track_segments s USING(segment_id) "
        "WHERE e.source = 'prior' AND s.track_id = ?",
        (f"{JOB}_1",),
    ) == [{"start_frame": 10, "team_key": "frc1"}]


def test_resave_remaps_manual_pin_to_regenerated_segment(temp_db):
    with tx() as conn:
        conn.execute(
            "INSERT INTO inference_jobs (job_id, match_key, status, updated_at) VALUES (?, ?, 'processing', ?)",
            (JOB, MATCH, utcnow()),
        )
        for station, team in enumerate(["frc11", "frc22", "frc33"], start=1):
            conn.execute(
                "INSERT INTO match_alliances (match_key, alliance, station, team_key) VALUES (?, 'red', ?, ?)",
                (MATCH, station, team),
            )

    _pipeline_with_recovery().save_tracks(JOB, MATCH)
    segment = one(
        "SELECT segment_id FROM track_segments WHERE job_id = ? AND track_id = ? ORDER BY start_frame DESC",
        (JOB, f"{JOB}_1"),
    )
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO identity_evidence
              (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)
            VALUES (?, ?, ?, 'frc22', 'manual', 50, '{"reviewed":true}', ?)
            """,
            (f"{JOB}_manual", JOB, segment["segment_id"], utcnow()),
        )

    _pipeline_with_recovery().save_tracks(JOB, MATCH)
    manual = one(
        "SELECT team_key, weight, details_json FROM identity_evidence WHERE job_id = ? AND source = 'manual'",
        (JOB,),
    )
    assert manual == {"team_key": "frc22", "weight": 50.0, "details_json": '{"reviewed":true}'}


def test_pre_migrate_preserves_old_track_events_as_legacy(tmp_path, monkeypatch):
    """The old-shape track_events (a diagnostic log, no event_id column) held
    real data on dev DBs — migration must rename it aside, not drop it."""
    import sqlite3

    from server.app.config import settings
    from server.app.db import init_db

    db_file = tmp_path / "app.sqlite3"
    monkeypatch.setattr(settings, "db_path", db_file)

    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE track_events (id INTEGER PRIMARY KEY, track_id TEXT, kind TEXT, created_at TEXT)")
    conn.execute(
        "INSERT INTO track_events (track_id, kind, created_at)"
        " VALUES ('j_1', 'reacquired_near_anchor', ?)",
        (utcnow(),),
    )
    conn.commit()
    conn.close()

    init_db()

    # new shape in place, old rows preserved under track_events_legacy
    assert one("SELECT COUNT(*) AS c FROM track_events")["c"] == 0
    te_cols = {r["name"] for r in rows("PRAGMA table_info(track_events)")}
    assert "event_id" in te_cols
    legacy = rows("SELECT * FROM track_events_legacy")
    assert len(legacy) == 1 and legacy[0]["kind"] == "reacquired_near_anchor"

    # re-running the migration must not stack copies or fail
    init_db()
    assert one("SELECT COUNT(*) AS c FROM track_events_legacy")["c"] == 1


def test_expired_legacy_events_are_exported_dropped_and_vacuumed(tmp_path, monkeypatch):
    import gzip
    import json
    import sqlite3

    from server.app.db import init_db

    db_file = tmp_path / "app.sqlite3"
    monkeypatch.setattr(settings, "db_path", db_file)
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        "CREATE TABLE track_events"
        " (id INTEGER PRIMARY KEY, track_id TEXT, kind TEXT, created_at TEXT)"
    )
    conn.executemany(
        "INSERT INTO track_events (track_id, kind, created_at) VALUES (?, ?, ?)",
        [
            ("job_1", "lost", "2026-05-01T00:00:00+00:00"),
            ("job_1", "reacquired", "2026-05-02T00:00:00+00:00"),
        ],
    )
    conn.commit()
    conn.close()

    init_db()

    assert one(
        "SELECT 1 AS found FROM sqlite_master WHERE type = 'table'"
        " AND name = 'track_events_legacy'"
    ) is None
    archives = list((tmp_path / "exports").glob("track_events_legacy_v1_*.jsonl.gz"))
    assert len(archives) == 1
    with gzip.open(archives[0], "rt", encoding="utf-8") as archive:
        records = [json.loads(line) for line in archive]
    assert records[0]["_meta"]["version"] == 1
    assert records[0]["_meta"]["rows"] == 2
    assert [record["kind"] for record in records[1:]] == ["lost", "reacquired"]
    assert one("PRAGMA freelist_count")["freelist_count"] == 0
