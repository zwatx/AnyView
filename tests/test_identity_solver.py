import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

from server.app.db import dumps, one, rows, tx, utcnow
from server.app.identity import MARGIN_THRESHOLD, _confidence, solve_job

MATCH = "2026test_qm1"
JOB = "job_solver_test"
TEAMS = ["frc1", "frc2", "frc3"]


def _t(tid: int, alliance: str = "red") -> int:
    """Map a within-alliance station tid (1-3) to the real tracker tid (1-6)."""
    return tid + (0 if alliance == "red" else 3)


def _sid(tid: int, s: int, alliance: str = "red") -> str:
    return f"{JOB}_{_t(tid, alliance)}_s{s}"


def _seed_job(conn, events, seg_frames, alliance="red"):
    """Set up ONE alliance with 3 tracks. seg_frames maps station tid (1-3) ->
    list of (start, end) segment spans (already cut at events). events is a list
    of (event_type, frame, [station tids], risk). Station tids are mapped to
    real tracker tids (4-6 for blue) so the same scenarios run on both
    alliances — the class of bug where blue was silently skipped must not
    recur."""
    now = utcnow()
    conn.execute(
        "INSERT INTO inference_jobs (job_id, match_key, status, updated_at) VALUES (?, ?, 'complete', ?)",
        (JOB, MATCH, now),
    )
    for station, team in enumerate(TEAMS, start=1):
        conn.execute(
            "INSERT INTO match_alliances (match_key, alliance, station, team_key) VALUES (?, ?, ?, ?)",
            (MATCH, alliance, station, team),
        )
    for tid in (1, 2, 3):
        full = f"{JOB}_{_t(tid, alliance)}"
        spans = seg_frames[tid]
        conn.execute(
            "INSERT INTO tracks (track_id, job_id, match_key, alliance, station, start_frame, end_frame, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (full, JOB, MATCH, alliance, tid, spans[0][0], spans[-1][1], now),
        )
        for s, (a, b) in enumerate(spans):
            conn.execute(
                "INSERT INTO track_segments (segment_id, job_id, track_id, start_frame, end_frame, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (f"{full}_s{s}", JOB, full, a, b, now),
            )
            # a couple of track_points so majority backfill has data
            for f in (a, b):
                conn.execute(
                    "INSERT INTO track_points (track_id, frame_index, video_ts, bbox_json, confidence)"
                    " VALUES (?, ?, ?, ?, 0.9)",
                    (full, f, float(f), dumps([0, 0, 1, 1])),
                )
    for n, (etype, frame, tids, risk) in enumerate(events):
        real_tids = [_t(t, alliance) for t in tids]
        conn.execute(
            "INSERT INTO track_events (event_id, job_id, event_type, frame_start, frame_end,"
            " track_ids_json, risk, status, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'auto', ?, ?)",
            (f"{JOB}_ev{n}", JOB, etype, frame, frame, dumps(real_tids), risk, now, now),
        )


def _prior(conn, tid, team, alliance="red"):
    seg = _sid(tid, 0, alliance)
    conn.execute(
        "INSERT INTO identity_evidence (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)"
        " VALUES (?, ?, ?, ?, 'prior', 0.5, '{}', ?)",
        (f"prior_{alliance}_{tid}", JOB, seg, team, utcnow()),
    )


def _manual(conn, segment_id, team):
    conn.execute(
        "INSERT INTO identity_evidence (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)"
        " VALUES (?, ?, ?, ?, 'manual', 50.0, '{}', ?)",
        (f"manual_{segment_id}", JOB, segment_id, team, utcnow()),
    )


def _seg_teams():
    return {
        r["segment_id"]: r["team_key"]
        for r in rows("SELECT segment_id, team_key FROM track_segments WHERE job_id = ?", (JOB,))
    }


def test_unrelated_recoveries_do_not_amplify_segment_evidence(temp_db):
    with tx() as conn:
        _seed_job(
            conn,
            events=[("recovery", 30, [2], 0.5), ("recovery", 60, [2], 0.5)],
            seg_frames={1: [(0, 100)], 2: [(0, 29), (30, 59), (60, 100)], 3: [(0, 100)]},
        )
        conn.executemany(
            "INSERT INTO identity_evidence (evidence_id, job_id, segment_id, team_key, source, weight, created_at)"
            " VALUES (?, ?, ?, 'frc1', 'bumper', ?, ?)",
            [(f"read_{tid}", JOB, _sid(tid, segment), weight, utcnow())
             for tid, segment, weight in [(1, 0, 4), (2, 2, 5)]],
        )

    solve_job(JOB)
    teams = _seg_teams()
    assert teams[_sid(1, 0)] != "frc1"
    assert all(teams[_sid(2, segment)] == "frc1" for segment in range(3))


@pytest.mark.parametrize("source", ["bumper", "reference_detector"])
def test_automatic_evidence_cannot_displace_a_manual_pin(temp_db, source):
    with tx() as conn:
        _seed_job(conn, [], {tid: [(0, 100)] for tid in (1, 2, 3)})
        _prior(conn, 1, "frc1")
        conn.execute(
            "INSERT INTO identity_evidence (evidence_id, job_id, segment_id, team_key, source, weight, created_at)"
            " VALUES ('read', ?, ?, 'frc2', ?, 51, ?)",
            (JOB, _sid(1, 0), source, utcnow()),
        )

    solve_job(JOB)
    assert _seg_teams()[_sid(1, 0)] == "frc2"

    with tx() as conn:
        _manual(conn, _sid(1, 0), "frc1")
    solve_job(JOB)
    assert _seg_teams()[_sid(1, 0)] == "frc1"


@pytest.mark.parametrize("alliance", ["red", "blue"])
def test_sustained_bumper_reads_resolve_a_weak_opening_guess(temp_db, alliance):
    # Two tracks have short, ambiguous recovery gaps. A blurry opening read
    # agrees with the station guess, but the other track carries the same
    # number across many later frames. There is independent evidence for the
    # third robot, so the opening can use roster elimination.
    with tx() as conn:
        spans = [(0, 299), (300, 1200)]
        _seed_job(
            conn, [("recovery", 300, [2, 3], 0.3)],
            {1: [(0, 1200)], 2: spans, 3: spans}, alliance=alliance,
        )
        for tid, team in enumerate(TEAMS, 1):
            _prior(conn, tid, team, alliance)
        conn.executemany(
            "INSERT INTO identity_evidence"
            " (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)"
            " VALUES (?, ?, ?, ?, 'bumper', 4, ?, ?)",
            [(f"opening_read_{tid}", JOB, _sid(tid, segment, alliance), team,
              dumps({"contrast": True, "span_seconds": span}), utcnow())
             for tid, segment, team, span in [
                 (1, 0, "frc1", 6), (3, 0, "frc3", 6), (2, 1, "frc3", 24),
             ]],
        )

    solve_job(JOB)
    teams = _seg_teams()
    assert teams[_sid(1, 0, alliance)] == "frc1"
    assert all(teams[_sid(2, segment, alliance)] == "frc3" for segment in range(2))
    assert all(teams[_sid(3, segment, alliance)] == "frc2" for segment in range(2))

    with tx() as conn:
        _manual(conn, _sid(3, 0, alliance), "frc3")
    solve_job(JOB)
    assert _seg_teams()[_sid(3, 0, alliance)] == "frc3"


@pytest.mark.parametrize("alliance", ["red", "blue"])
def test_priors_only_follow_the_station_guess_and_flag_high_risk_event(temp_db, alliance):
    # single conflict between slots 1 and 2 with no evidence to move identity;
    # each track is one segment before + after (here one segment, event at edge)
    with tx() as conn:
        _seed_job(
            conn,
            events=[("conflict", 50, [1, 2], 0.9)],
            seg_frames={1: [(0, 100)], 2: [(0, 100)], 3: [(0, 100)]},
            alliance=alliance,
        )
        _prior(conn, 1, "frc1", alliance)
        _prior(conn, 2, "frc2", alliance)
        _prior(conn, 3, "frc3", alliance)

    summary = solve_job(JOB)
    assert summary["alliances"] == [alliance]
    assert summary["segments_assigned"] == 3

    seg = _seg_teams()
    assert seg[_sid(1, 0, alliance)] == "frc1"
    assert seg[_sid(2, 0, alliance)] == "frc2"
    assert seg[_sid(3, 0, alliance)] == "frc3"
    ev = one("SELECT margin, status FROM track_events WHERE job_id = ?", (JOB,))
    # a high-risk event with only weak balanced priors is ambiguous → review
    assert ev["status"] == "needs_review"
    assert ev["margin"] is not None and ev["margin"] < MARGIN_THRESHOLD


@pytest.mark.parametrize("alliance", ["red", "blue"])
def test_late_manual_pin_flips_identity_at_highest_risk_boundary(temp_db, alliance):
    # tracks 1 and 2 each split into 3 segments by two same-slot events.
    # events: a LOW-risk conflict at frame 30, a HIGH-risk conflict at frame 60.
    # prior says s0(t1)=frc1. A manual pin on t1's LAST segment = frc2 forces a
    # flip; it must land at the high-risk boundary (frame 60), not the low one.
    spans = [(0, 29), (30, 59), (60, 100)]
    with tx() as conn:
        _seed_job(
            conn,
            events=[
                ("conflict", 30, [1, 2], 0.2),   # low risk
                ("conflict", 60, [1, 2], 0.95),  # high risk
            ],
            seg_frames={1: spans, 2: spans, 3: [(0, 100)]},
            alliance=alliance,
        )
        _prior(conn, 1, "frc1", alliance)
        _prior(conn, 2, "frc2", alliance)
        _prior(conn, 3, "frc3", alliance)
        _manual(conn, _sid(1, 2, alliance), "frc2")  # late pin contradicting the prior

    solve_job(JOB)
    seg = _seg_teams()

    # core backtracking behavior: identity stays with the prior up to the
    # high-risk boundary, and the flip lands THERE (frame 60), never at the
    # low-risk boundary (frame 30) — the solver spends the flip on the cheapest
    # (highest-risk) event between the contradicting evidence.
    assert seg[_sid(1, 0, alliance)] == "frc1"
    assert seg[_sid(1, 1, alliance)] == "frc1"   # no flip at the low-risk frame-30 event
    assert seg[_sid(1, 2, alliance)] == "frc2"   # flip honors the manual pin, at frame 60
    # exclusivity across the flip: t2 gives up frc2 exactly where t1 takes it
    assert seg[_sid(2, 0, alliance)] == "frc2"
    assert seg[_sid(2, 1, alliance)] == "frc2"
    assert seg[_sid(2, 2, alliance)] == "frc1"


@pytest.mark.parametrize("alliance", ["red", "blue"])
def test_max_risk_conflict_never_flips_without_evidence_but_manual_pin_does(temp_db, alliance):
    # a near-certain conflict (risk 0.99) with nothing but balanced priors must
    # NOT swap identities — the tracker's association is still the best guess
    # absent evidence. Risk only lowers the cost of a flip.
    spans = [(0, 49), (50, 100)]
    with tx() as conn:
        _seed_job(
            conn,
            events=[("conflict", 50, [1, 2], 0.99)],
            seg_frames={1: spans, 2: spans, 3: [(0, 100)]},
            alliance=alliance,
        )
        _prior(conn, 1, "frc1", alliance)
        _prior(conn, 2, "frc2", alliance)
        _prior(conn, 3, "frc3", alliance)

    solve_job(JOB)
    seg = _seg_teams()
    assert seg[_sid(1, 0, alliance)] == "frc1" and seg[_sid(1, 1, alliance)] == "frc1"
    assert seg[_sid(2, 0, alliance)] == "frc2" and seg[_sid(2, 1, alliance)] == "frc2"
    # ...but the decision was a hair's breadth, so it is flagged for review
    ev = one("SELECT margin, status FROM track_events WHERE job_id = ?", (JOB,))
    assert ev["status"] == "needs_review"

    # a manual pin contradicting the prior on the post-event segment provides
    # the sliver of evidence the high-risk boundary needs: now it flips there
    with tx() as conn:
        _manual(conn, _sid(1, 1, alliance), "frc2")
    solve_job(JOB)
    seg = _seg_teams()
    assert seg[_sid(1, 0, alliance)] == "frc1"   # pre-event identity keeps the prior
    assert seg[_sid(1, 1, alliance)] == "frc2"   # flip lands at the risky boundary
    assert seg[_sid(2, 1, alliance)] == "frc1"   # exclusivity: t2 takes the freed team


@pytest.mark.parametrize("alliance", ["red", "blue"])
def test_concurrent_segments_never_share_a_team(temp_db, alliance):
    with tx() as conn:
        _seed_job(
            conn,
            events=[("conflict", 50, [1, 2], 0.9)],
            seg_frames={1: [(0, 100)], 2: [(0, 100)], 3: [(0, 100)]},
            alliance=alliance,
        )
        _prior(conn, 1, "frc1", alliance)
        _prior(conn, 2, "frc2", alliance)
        _prior(conn, 3, "frc3", alliance)

    solve_job(JOB)
    seg = _seg_teams()
    # all three concurrent segments span the whole match → must be distinct teams
    teams = [seg[_sid(t, 0, alliance)] for t in (1, 2, 3)]
    assert len(set(teams)) == 3, teams


def test_multi_participant_recovery_can_flip_and_ambiguous_one_is_flagged(temp_db):
    # recoveries now list their same-color candidates as participants, so the
    # solver can swap identities at a recovery boundary — previously impossible
    # (a single slot of a permutation can never change alone).
    spans = [(0, 49), (50, 100)]
    with tx() as conn:
        _seed_job(
            conn,
            events=[("recovery", 50, [1, 2], 0.9)],  # recovered t1, candidate t2
            seg_frames={1: spans, 2: spans, 3: [(0, 100)]},
        )
        _prior(conn, 1, "frc1")
        _prior(conn, 2, "frc2")
        _prior(conn, 3, "frc3")

    solve_job(JOB)
    # ambiguous (priors only, high risk): no flip, but margin exists and flags review
    seg = _seg_teams()
    assert seg[f"{JOB}_1_s1"] == "frc1" and seg[f"{JOB}_2_s1"] == "frc2"
    ev = one("SELECT margin, status FROM track_events WHERE job_id = ?", (JOB,))
    assert ev["margin"] is not None
    assert ev["status"] == "needs_review"

    # contradicting downstream evidence CAN now flip at the recovery boundary
    with tx() as conn:
        _manual(conn, f"{JOB}_1_s1", "frc2")
    solve_job(JOB)
    seg = _seg_teams()
    assert seg[f"{JOB}_1_s0"] == "frc1"
    assert seg[f"{JOB}_1_s1"] == "frc2"   # flip lands at the recovery event
    assert seg[f"{JOB}_2_s1"] == "frc1"   # exclusivity: the candidate takes the freed team


def test_single_participant_recovery_gets_no_margin_and_stays_auto(temp_db):
    # zero-candidate recovery: a permutation can never change one slot alone,
    # so every alternative is infeasible — margin=None and the event stays
    # 'auto' (nothing to review; the assignment is forced by exclusivity).
    with tx() as conn:
        _seed_job(
            conn,
            events=[("recovery", 50, [1], 0.0)],
            seg_frames={1: [(0, 49), (50, 100)], 2: [(0, 100)], 3: [(0, 100)]},
        )
        _prior(conn, 1, "frc1")
        _prior(conn, 2, "frc2")
        _prior(conn, 3, "frc3")

    solve_job(JOB)
    ev = one("SELECT margin, status FROM track_events WHERE job_id = ?", (JOB,))
    assert ev["margin"] is None
    assert ev["status"] == "auto"


def _seg_conf(job=JOB):
    return {
        r["segment_id"]: r["confidence"]
        for r in rows("SELECT segment_id, confidence FROM track_segments WHERE job_id = ?", (job,))
    }


def test_untouched_segment_gets_high_confidence(temp_db):
    # track 3 spans the whole match and no event ever touches it: it has no
    # flippable adjacent boundary, so its assignment is forced -> confidence 0.95.
    with tx() as conn:
        _seed_job(
            conn,
            events=[("conflict", 50, [1, 2], 0.9)],
            seg_frames={1: [(0, 49), (50, 100)], 2: [(0, 49), (50, 100)], 3: [(0, 100)]},
        )
        _prior(conn, 1, "frc1")
        _prior(conn, 2, "frc2")
        _prior(conn, 3, "frc3")

    solve_job(JOB)
    conf = _seg_conf()
    assert conf[f"{JOB}_3_s0"] == 0.95
    # the frame-50 conflict does bound tracks 1 and 2, so theirs is NOT 0.95
    assert conf[f"{JOB}_1_s0"] != 0.95


def test_segment_confidence_uses_only_adjacent_event_margins(temp_db):
    # two conflicts on slots 1&2: a LOW-risk one at frame 50 (large margin ->
    # high confidence) and a HIGH-risk one at frame 75 (small margin -> low
    # confidence). Track 1 is cut into three segments at those frames.
    spans = [(0, 49), (50, 74), (75, 100)]
    with tx() as conn:
        _seed_job(
            conn,
            events=[
                ("conflict", 50, [1, 2], 0.2),
                ("conflict", 75, [1, 2], 0.95),
            ],
            seg_frames={1: spans, 2: spans, 3: [(0, 100)]},
        )
        _prior(conn, 1, "frc1")
        _prior(conn, 2, "frc2")
        _prior(conn, 3, "frc3")

    solve_job(JOB)

    margins = {
        r["frame_start"]: r["margin"]
        for r in rows("SELECT frame_start, margin FROM track_events WHERE job_id = ?", (JOB,))
    }
    m50, m75 = margins[50], margins[75]
    assert m50 is not None and m75 is not None
    # precondition: the higher-risk boundary is the more ambiguous (smaller) one
    assert m75 < m50

    conf = _seg_conf()
    # s0 = [0,49] is adjacent ONLY to the frame-50 event (end_frame+1 == 50); the
    # frame-75 event is NOT adjacent and must not drag its confidence down.
    assert conf[f"{JOB}_1_s0"] == _confidence(m50)
    # s1 = [50,74] is adjacent to BOTH boundaries -> the smaller margin wins.
    assert conf[f"{JOB}_1_s1"] == _confidence(min(m50, m75))
    # s2 = [75,100] is adjacent only to the frame-75 event (start_frame == 75).
    assert conf[f"{JOB}_1_s2"] == _confidence(m75)
    # concretely: s0 stays high while s1/s2 sink to the risky boundary's level.
    assert conf[f"{JOB}_1_s0"] > conf[f"{JOB}_1_s1"]


def test_no_team_list_leaves_segments_unassigned(temp_db):
    with tx() as conn:
        now = utcnow()
        conn.execute(
            "INSERT INTO inference_jobs (job_id, match_key, status, updated_at) VALUES (?, NULL, 'complete', ?)",
            (JOB, now),
        )
        full = f"{JOB}_1"
        conn.execute(
            "INSERT INTO tracks (track_id, job_id, alliance, station, start_frame, end_frame, updated_at)"
            " VALUES (?, ?, 'red', 1, 0, 100, ?)",
            (full, JOB, now),
        )
        conn.execute(
            "INSERT INTO track_segments (segment_id, job_id, track_id, start_frame, end_frame, updated_at)"
            " VALUES (?, ?, ?, 0, 100, ?)",
            (f"{full}_s0", JOB, full, now),
        )

    summary = solve_job(JOB)
    assert summary["segments_assigned"] == 0
    assert one("SELECT team_key FROM track_segments WHERE job_id = ?", (JOB,))["team_key"] is None
