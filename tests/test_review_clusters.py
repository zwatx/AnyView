import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from server.app.db import dumps, one, rows, tx, utcnow
from server.app.identity import _build_clusters, solve_job
from server.app.main import app


def _seed_job(conn, job, match="2026cl_qm1", fps=30.0):
    conn.execute(
        "INSERT INTO inference_jobs (job_id, match_key, status, params_json, updated_at)"
        " VALUES (?, ?, 'complete', ?, ?)",
        (job, match, dumps({"source_fps": fps}), utcnow()),
    )


def _ev(conn, job, n, tids, fs, ts_start, ts_end=None, status="auto", margin=None,
        risk=0.5, ftype="conflict", fe=None):
    now = utcnow()
    ts_end = ts_start if ts_end is None else ts_end
    fe = fs if fe is None else fe
    conn.execute(
        "INSERT INTO track_events (event_id, job_id, event_type, frame_start, frame_end,"
        " video_ts_start, video_ts_end, track_ids_json, risk, margin, status,"
        " details_json, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', ?, ?)",
        (f"{job}_ev{n}", job, ftype, fs, fe, ts_start, ts_end, dumps(tids),
         risk, margin, status, now, now),
    )


def _seg(conn, job, tid, s, start, end, conf, team="frc1"):
    conn.execute(
        "INSERT INTO track_segments (segment_id, job_id, track_id, start_frame, end_frame,"
        " team_key, confidence, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (f"{job}_{tid}_s{s}", job, f"{job}_{tid}", start, end, team, conf, utcnow()),
    )


def _clusters(job):
    return rows("SELECT * FROM review_clusters WHERE job_id = ? ORDER BY frame_start", (job,))


# --- gap rule + union -------------------------------------------------------

def test_events_within_gap_merge_and_beyond_gap_split(temp_db):
    job = "j_gap"
    with tx() as conn:
        _seed_job(conn, job)
        # red events at ts 10.0 and 11.5 (gap 1.3s <= 2.5) merge; ts 20 splits off
        _ev(conn, job, 0, [1, 2], 300, 10.0, 10.2)
        _ev(conn, job, 1, [2, 3], 345, 11.5, 11.7)
        _ev(conn, job, 2, [1, 3], 600, 20.0, 20.2)
        _build_clusters(conn, job, utcnow())

    cls = _clusters(job)
    assert len(cls) == 2
    # first cluster merges the two nearby events and unions their participants
    assert json.loads(cls[0]["event_ids_json"]) == [f"{job}_ev0", f"{job}_ev1"]
    assert set(json.loads(cls[0]["track_ids_json"])) == {1, 2, 3}
    assert json.loads(cls[1]["event_ids_json"]) == [f"{job}_ev2"]


def test_alliances_cluster_independently(temp_db):
    job = "j_alliance"
    with tx() as conn:
        _seed_job(conn, job)
        # a red and a blue event at the same instant are never one cluster
        _ev(conn, job, 0, [1, 2], 300, 10.0, 10.2)
        _ev(conn, job, 1, [4, 5], 300, 10.0, 10.2)
        _build_clusters(conn, job, utcnow())
    cls = _clusters(job)
    assert {c["alliance"] for c in cls} == {"red", "blue"}
    assert len(cls) == 2


# --- status ----------------------------------------------------------------

def test_cluster_is_needs_review_when_any_member_is(temp_db):
    job = "j_status"
    with tx() as conn:
        _seed_job(conn, job)
        _ev(conn, job, 0, [1, 2], 300, 10.0, 10.2, status="auto", margin=9.0)
        _ev(conn, job, 1, [2, 3], 320, 10.5, 10.7, status="needs_review", margin=0.1)
        _build_clusters(conn, job, utcnow())
    cls = _clusters(job)
    assert len(cls) == 1
    assert cls[0]["status"] == "needs_review"
    # cluster margin is the min (most ambiguous) member margin
    assert cls[0]["margin"] == 0.1
    assert cls[0]["risk"] == 0.5


# --- carry-over ------------------------------------------------------------

def test_dismissed_status_carries_over_on_rebuild(temp_db):
    job = "j_dismiss_carry"
    with tx() as conn:
        _seed_job(conn, job)
        _ev(conn, job, 0, [1, 2], 300, 10.0, 10.2, status="needs_review", margin=0.1)
        _build_clusters(conn, job, utcnow())
    # user dismisses the cluster
    with tx() as conn:
        conn.execute("UPDATE review_clusters SET status = 'dismissed' WHERE job_id = ?", (job,))
    # a later re-solve rebuilds clusters; the dismissal must survive
    with tx() as conn:
        _build_clusters(conn, job, utcnow())
    assert _clusters(job)[0]["status"] == "dismissed"


def test_resolved_when_flippable_members_settle(temp_db):
    job = "j_resolve"
    with tx() as conn:
        _seed_job(conn, job)
        _ev(conn, job, 0, [1, 2], 300, 10.0, 10.2, status="needs_review", margin=0.1)
        _build_clusters(conn, job, utcnow())
    assert _clusters(job)[0]["status"] == "needs_review"
    # a pin lifted the margin above threshold and cleared the flag (what solve does)
    with tx() as conn:
        conn.execute(
            "UPDATE track_events SET status = 'auto', margin = 9.0 WHERE job_id = ?", (job,)
        )
        _build_clusters(conn, job, utcnow())
    # was previously in review, now settled → 'resolved', not silently 'auto'
    assert _clusters(job)[0]["status"] == "resolved"


# --- impact ranking --------------------------------------------------------

def test_rank_puts_higher_impact_cluster_first(temp_db):
    job = "j_impact"
    with tx() as conn:
        _seed_job(conn, job)
        # two needs_review red clusters, equal margins; A is quickly re-anchored,
        # B has no strong anchor after it → far more downstream data hangs on B
        _ev(conn, job, 0, [1, 2], 300, 10.0, 10.2, status="needs_review", margin=0.1)
        _ev(conn, job, 1, [1, 2], 900, 30.0, 30.2, status="needs_review", margin=0.1)
        for tid in (1, 2):
            _seg(conn, job, tid, 0, 0, 359, 0.4)      # low-conf lead-in
            _seg(conn, job, tid, 1, 360, 3000, 0.9)   # strong anchor at frame 360
        _build_clusters(conn, job, utcnow())

    cls = rows("SELECT * FROM review_clusters WHERE job_id = ? ORDER BY rank", (job,))
    # cluster B (frame 900, no strong anchor after it) outranks A (anchored at 360)
    first, second = cls[0], cls[1]
    assert first["frame_start"] == 900
    assert second["frame_start"] == 300
    assert first["impact"] > second["impact"]
    assert first["rank"] == 1 and second["rank"] == 2


# --- end-to-end + dismiss cascade ------------------------------------------

def _seed_flagged(conn, job, match, teams=("frc1", "frc2", "frc3")):
    """Balanced priors + a high-risk conflict → the solver flags it needs_review
    and builds a needs_review cluster."""
    now = utcnow()
    conn.execute(
        "INSERT INTO inference_jobs (job_id, match_key, status, params_json, updated_at)"
        " VALUES (?, ?, 'complete', ?, ?)",
        (job, match, dumps({"source_fps": 30.0}), now),
    )
    for station, team in enumerate(teams, start=1):
        conn.execute(
            "INSERT INTO match_alliances (match_key, alliance, station, team_key) VALUES (?, 'red', ?, ?)",
            (match, station, team),
        )
    for tid in (1, 2, 3):
        full = f"{job}_{tid}"
        conn.execute(
            "INSERT INTO tracks (track_id, job_id, match_key, alliance, station, start_frame, end_frame, updated_at)"
            " VALUES (?, ?, ?, 'red', ?, 0, 100, ?)",
            (full, job, match, tid, now),
        )
        conn.execute(
            "INSERT INTO track_segments (segment_id, job_id, track_id, start_frame, end_frame, updated_at)"
            " VALUES (?, ?, ?, 0, 100, ?)",
            (f"{full}_s0", job, full, now),
        )
        conn.execute(
            "INSERT INTO identity_evidence (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)"
            " VALUES (?, ?, ?, ?, 'prior', 0.5, '{}', ?)",
            (f"prior_{tid}", job, f"{full}_s0", teams[tid - 1], now),
        )
    conn.execute(
        "INSERT INTO track_events (event_id, job_id, event_type, frame_start, frame_end,"
        " track_ids_json, risk, status, created_at, updated_at)"
        " VALUES (?, ?, 'conflict', 50, 50, ?, 0.9, 'auto', ?, ?)",
        (f"{job}_ev0", job, dumps([1, 2]), now, now),
    )


def test_solve_builds_needs_review_cluster(temp_db):
    job, match = "j_solve_cl", "2026solvecl_qm1"
    with tx() as conn:
        _seed_flagged(conn, job, match)
    solve_job(job)
    cls = _clusters(job)
    assert len(cls) == 1
    assert cls[0]["status"] == "needs_review"
    assert json.loads(cls[0]["event_ids_json"]) == [f"{job}_ev0"]


def test_cluster_dismiss_cascades_and_survives_resolve(temp_db):
    job, match = "j_cl_dismiss", "2026cldismiss_qm1"
    with tx() as conn:
        _seed_flagged(conn, job, match)
    solve_job(job)
    cid = _clusters(job)[0]["cluster_id"]

    client = TestClient(app)
    # unknown job / cluster → 404
    assert client.post(f"/api/jobs/nope/identity/clusters/{cid}/dismiss").status_code == 404
    assert client.post(f"/api/jobs/{job}/identity/clusters/nope/dismiss").status_code == 404

    res = client.post(f"/api/jobs/{job}/identity/clusters/{cid}/dismiss")
    assert res.status_code == 200
    payload = res.json()
    cl = next(c for c in payload["clusters"] if c["cluster_id"] == cid)
    assert cl["status"] == "dismissed"
    # member events cascaded to dismissed
    assert one("SELECT status FROM track_events WHERE event_id = ?", (f"{job}_ev0",))["status"] == "dismissed"

    # re-solve leaves the dismissal alone (events) and carries it on the cluster
    solve_job(job)
    assert one("SELECT status FROM track_events WHERE event_id = ?", (f"{job}_ev0",))["status"] == "dismissed"
    assert _clusters(job)[0]["status"] == "dismissed"
