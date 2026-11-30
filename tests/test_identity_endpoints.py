import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from server.app.db import dumps, init_db, one, rows, tx, utcnow
from server.app.identity import solve_job
from server.app.main import app

MATCH = "2026endpoint_qm1"
JOB = "job_endpoint_test"
RED_TEAMS = ["frc1", "frc2", "frc3"]


def _seed_flagged_job(conn):
    """A single high-risk red conflict with balanced priors → needs_review.

    Mirrors the solver-test seeding: 3 whole-match red tracks, one segment
    each, one event at frame 50 with only weak priors, so the solver flags it.
    """
    now = utcnow()
    conn.execute(
        "INSERT INTO inference_jobs (job_id, match_key, status, updated_at) VALUES (?, ?, 'complete', ?)",
        (JOB, MATCH, now),
    )
    for station, team in enumerate(RED_TEAMS, start=1):
        conn.execute(
            "INSERT INTO match_alliances (match_key, alliance, station, team_key) VALUES (?, 'red', ?, ?)",
            (MATCH, station, team),
        )
    for tid in (1, 2, 3):
        full = f"{JOB}_{tid}"
        conn.execute(
            "INSERT INTO tracks (track_id, job_id, match_key, alliance, station, start_frame, end_frame, updated_at)"
            " VALUES (?, ?, ?, 'red', ?, 0, 100, ?)",
            (full, JOB, MATCH, tid, now),
        )
        conn.execute(
            "INSERT INTO track_segments (segment_id, job_id, track_id, start_frame, end_frame, updated_at)"
            " VALUES (?, ?, ?, 0, 100, ?)",
            (f"{full}_s0", JOB, full, now),
        )
        conn.execute(
            "INSERT INTO identity_evidence (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)"
            " VALUES (?, ?, ?, ?, 'prior', 0.5, '{}', ?)",
            (f"prior_{tid}", JOB, f"{full}_s0", RED_TEAMS[tid - 1], now),
        )
    conn.execute(
        "INSERT INTO track_events (event_id, job_id, event_type, frame_start, frame_end,"
        " track_ids_json, risk, status, created_at, updated_at)"
        " VALUES (?, ?, 'conflict', 50, 50, ?, 0.9, 'auto', ?, ?)",
        (f"{JOB}_ev0", JOB, dumps([1, 2]), now, now),
    )


def test_video_track_anchors_are_exact_bounded_and_hide_ignored_tracks(temp_db):
    with tx() as conn:
        _seed_flagged_job(conn)
        conn.execute("UPDATE tracks SET ignored = 1 WHERE track_id = ?", (f"{JOB}_2",))
        conn.executemany(
            "INSERT INTO track_points (track_id, frame_index, video_ts, bbox_json, confidence) VALUES (?, ?, ?, ?, 0.9)",
            [(f"{JOB}_{slot}", frame, frame / 10, dumps([10, 20.5, 30, 40]))
             for slot in (1, 2) for frame in reversed(range(6))],
        )

    anchors = TestClient(app).get(f"/api/jobs/{JOB}/identity").json()["video_track_anchors"]

    assert sorted(anchors, key=lambda anchor: anchor["frame_index"]) == [
        {"track_id": f"{JOB}_1", "frame_index": frame, "alliance": "red", "bbox": [10, 20.5, 30, 40]}
        for frame in range(4)
    ]


def test_dismiss_marks_event_and_survives_resolve(temp_db):
    with tx() as conn:
        _seed_flagged_job(conn)
    solve_job(JOB)
    assert one("SELECT status FROM track_events WHERE event_id = ?", (f"{JOB}_ev0",))["status"] == "needs_review"

    client = TestClient(app)

    # unknown job / event → 404
    assert client.post(f"/api/jobs/nope/identity/events/{JOB}_ev0/dismiss").status_code == 404
    assert client.post(f"/api/jobs/{JOB}/identity/events/nope/dismiss").status_code == 404

    res = client.post(f"/api/jobs/{JOB}/identity/events/{JOB}_ev0/dismiss")
    assert res.status_code == 200
    payload = res.json()
    # refreshed payload reflects the dismissal
    ev = next(e for e in payload["events"] if e["event_id"] == f"{JOB}_ev0")
    assert ev["status"] == "dismissed"

    # re-solving must leave the dismissed status alone
    solve_job(JOB)
    assert one("SELECT status FROM track_events WHERE event_id = ?", (f"{JOB}_ev0",))["status"] == "dismissed"


def test_manual_identity_correction_replaces_previous_answer(temp_db):
    with tx() as conn:
        _seed_flagged_job(conn)
    solve_job(JOB)
    client = TestClient(app)
    segment_id = f"{JOB}_1_s0"

    first = client.post(
        f"/api/jobs/{JOB}/identity/evidence",
        json={"segment_id": segment_id, "team_key": "frc1", "source": "appearance"},
    )
    assert first.status_code == 200

    corrected = client.post(
        f"/api/jobs/{JOB}/identity/evidence",
        json={"segment_id": segment_id, "team_key": "frc2", "source": "appearance"},
    )
    assert corrected.status_code == 200

    manual = rows(
        "SELECT team_key, source, weight FROM identity_evidence"
        " WHERE job_id = ? AND segment_id = ? AND source = 'manual'",
        (JOB, segment_id),
    )
    assert manual == [{"team_key": "frc2", "source": "manual", "weight": 50.0}]

    solved_segment = next(
        segment for segment in corrected.json()["segments"]
        if segment["segment_id"] == segment_id
    )
    assert solved_segment["team_key"] == "frc2"


def test_opening_lineup_without_clusters_updates_team_paths_atomically(temp_db):
    with tx() as conn:
        _seed_flagged_job(conn)
        conn.execute("DELETE FROM track_events WHERE job_id = ?", (JOB,))
        conn.executemany(
            "INSERT INTO track_points (track_id, frame_index, video_ts, match_ts, bbox_json,"
            " field_x, field_y, confidence) VALUES (?, ?, ?, ?, '[]', ?, 0.5, 1)",
            [(f"{JOB}_{tid}", 40, 42, 2, tid / 10) for tid in (1, 2, 3)],
        )
    solve_job(JOB)
    client = TestClient(app)
    route = f"/api/jobs/{JOB}/identity/lineup"
    segment1, segment2, segment3 = (f"{JOB}_{tid}_s0" for tid in (1, 2, 3))
    bad = client.put(route, json={"assignments": {segment1: "frc2", segment2: "frc2"}})
    assert bad.status_code == 400
    assert client.put(route, json={"assignments": {segment1: ""}}).status_code == 400
    assert not rows("SELECT * FROM identity_evidence WHERE source = 'manual'")

    good = client.put(route, json={"assignments": {segment1: "frc2", segment2: "frc1", segment3: "frc3"}})
    assert good.status_code == 200
    assert not good.json()["clusters"]
    assert [row["manual_team_key"] for row in good.json()["lineup"]] == ["frc2", "frc1", "frc3"]
    solve_job(JOB)
    track = client.get("/api/track-points", params={"team_key": "frc2"}).json()["tracks"][0]
    assert track["track_id"] == f"{JOB}_1"
    assert track["points"][0][:3] == [2, 0.1, 0.5]
    assert track["video_offset"] == 40


def test_migration_keeps_latest_legacy_manual_answer(temp_db):
    with tx() as conn:
        _seed_flagged_job(conn)
        # Simulate the pre-fix schema/data, where the endpoint could append
        # contradictory manual rows for one segment.
        conn.execute("DROP INDEX uq_identity_evidence_manual_segment")
        conn.executemany(
            "INSERT INTO identity_evidence"
            " (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)"
            " VALUES (?, ?, ?, ?, 'manual', 50.0, '{}', ?)",
            [
                ("legacy_manual_old", JOB, f"{JOB}_1_s0", "frc1", "2026-01-01T00:00:00+00:00"),
                ("legacy_manual_new", JOB, f"{JOB}_1_s0", "frc2", "2026-01-02T00:00:00+00:00"),
            ],
        )

    init_db()

    manual = rows(
        "SELECT evidence_id, team_key FROM identity_evidence"
        " WHERE job_id = ? AND segment_id = ? AND source = 'manual'",
        (JOB, f"{JOB}_1_s0"),
    )
    assert manual == [{"evidence_id": "legacy_manual_new", "team_key": "frc2"}]
    assert one(
        "SELECT 1 AS present FROM sqlite_master"
        " WHERE type = 'index' AND name = 'uq_identity_evidence_manual_segment'"
    ) == {"present": 1}
