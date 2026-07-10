import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2
import numpy as np
from fastapi.testclient import TestClient

from server.app.db import dumps, rows, tx, utcnow
from server.app.evidence import run_evidence_pass
from server.app.identity import solve_job
from server.app.main import app

W, H, FPS = 320, 240, 20
RED_TEAMS = ["frc1", "frc2", "frc3"]

GREEN = (0, 255, 0)
MAGENTA = (255, 0, 255)


# --- synthetic video + seeding helpers -------------------------------------

def _write_video(path, n_frames, boxes_fn):
    """boxes_fn(frame_idx) -> list of (x1, y1, x2, y2, bgr_color)."""
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (W, H))
    for f in range(n_frames):
        frame = np.full((H, W, 3), 128, dtype=np.uint8)
        for x1, y1, x2, y2, color in boxes_fn(f):
            cv2.rectangle(frame, (int(x1), int(y1)), (int(x2), int(y2)), color, -1)
        writer.write(frame)
    writer.release()


def _seed_job(conn, job, match, video_path):
    now = utcnow()
    conn.execute(
        "INSERT INTO inference_jobs (job_id, match_key, status, params_json, updated_at)"
        " VALUES (?, ?, 'complete', ?, ?)",
        (job, match, dumps({"source_video_path": str(video_path), "source_fps": FPS}), now),
    )
    for station, team in enumerate(RED_TEAMS, start=1):
        conn.execute(
            "INSERT INTO match_alliances (match_key, alliance, station, team_key) VALUES (?, 'red', ?, ?)",
            (match, station, team),
        )


def _add_track(conn, job, match, tid):
    now = utcnow()
    conn.execute(
        "INSERT INTO tracks (track_id, job_id, match_key, alliance, station, start_frame, end_frame, updated_at)"
        " VALUES (?, ?, ?, 'red', ?, 0, 200, ?)",
        (f"{job}_{tid}", job, match, ((tid - 1) % 3) + 1, now),
    )


def _add_points(conn, job, tid, box_fn, frames):
    full = f"{job}_{tid}"
    for f in frames:
        box = box_fn(f)
        conn.execute(
            "INSERT INTO track_points (track_id, frame_index, video_ts, bbox_json, confidence)"
            " VALUES (?, ?, ?, ?, 0.9)",
            (full, f, float(f) / FPS, dumps(list(box))),
        )


def _add_segment(conn, job, tid, s, start, end, team, conf):
    full = f"{job}_{tid}"
    conn.execute(
        "INSERT INTO track_segments (segment_id, job_id, track_id, start_frame, end_frame, team_key, confidence, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (f"{full}_s{s}", job, full, start, end, team, conf, utcnow()),
    )


# --- 1. appearance ----------------------------------------------------------

def _boxA(f):
    return (40, 80, 90, 160)


def _boxB(f):
    return (220, 80, 270, 160)


def _run_appearance(tmp_path, temp_db, color_a, color_b):
    job, match = "job_app", "2026app_qm1"
    video = tmp_path / "app.avi"
    n = 120  # >= 3s of trusted footage per team at FPS=20 (the template bar)

    def boxes(f):
        return [(*_boxA(f), color_a), (*_boxB(f), color_b)]

    _write_video(video, n, boxes)
    frames = list(range(n))
    with tx() as conn:
        _seed_job(conn, job, match, video)
        _add_track(conn, job, match, 1)
        _add_track(conn, job, match, 2)
        _add_points(conn, job, 1, _boxA, frames)
        _add_points(conn, job, 2, _boxB, frames)
        # tid1: trusted first 4s (>= 3s bar) + low-confidence tail
        _add_segment(conn, job, 1, 0, 0, 79, "frc1", 0.9)
        _add_segment(conn, job, 1, 1, 80, 119, "frc1", 0.4)
        # tid2: one trusted full segment (template source only)
        _add_segment(conn, job, 2, 0, 0, 119, "frc2", 0.9)
    return job


def test_appearance_emits_for_distinct_bodies(tmp_path, temp_db):
    job = _run_appearance(tmp_path, temp_db, GREEN, MAGENTA)
    run_evidence_pass(job)
    app_rows = rows(
        "SELECT * FROM identity_evidence WHERE job_id = ? AND source = 'appearance'", (job,)
    )
    assert len(app_rows) == 1
    row = app_rows[0]
    assert row["segment_id"] == f"{job}_1_s1"
    assert row["team_key"] == "frc1"          # low-conf green segment matches the green team
    assert row["weight"] > 0


def test_appearance_emits_nothing_for_identical_bodies(tmp_path, temp_db):
    job = _run_appearance(tmp_path, temp_db, GREEN, GREEN)
    run_evidence_pass(job)
    app_rows = rows(
        "SELECT * FROM identity_evidence WHERE job_id = ? AND source = 'appearance'", (job,)
    )
    assert app_rows == []                     # margin gate: "can't tell"


def test_appearance_template_fallback_on_long_segment(tmp_path, temp_db):
    # frc1 has NO trusted segment (evidence starvation), but one long
    # uninterrupted 8s track — that alone qualifies it as a template source, so
    # its low-confidence tail can still be appearance-scored against frc2.
    job, match = "job_fallback", "2026fb_qm1"
    video = tmp_path / "fb.avi"
    n = 240  # 12s at FPS=20

    def boxes(f):
        return [(*_boxA(f), GREEN), (*_boxB(f), MAGENTA)]

    _write_video(video, n, boxes)
    frames = list(range(n))
    with tx() as conn:
        _seed_job(conn, job, match, video)
        _add_track(conn, job, match, 1)
        _add_track(conn, job, match, 2)
        _add_points(conn, job, 1, _boxA, frames)
        _add_points(conn, job, 2, _boxB, frames)
        # tid1 (green): a long 9s segment at 0.65 conf — NOT trusted (< 0.75) and
        # NOT low-conf (>= 0.6), so it is only a fallback template source; plus a
        # genuinely low-conf tail that gets scored.
        _add_segment(conn, job, 1, 0, 0, 179, "frc1", 0.65)
        _add_segment(conn, job, 1, 1, 180, 239, "frc1", 0.4)
        # tid2 (magenta): a trusted full segment (>= 3s) — the second template.
        _add_segment(conn, job, 2, 0, 0, 239, "frc2", 0.9)

    run_evidence_pass(job)
    app_rows = rows(
        "SELECT * FROM identity_evidence WHERE job_id = ? AND source = 'appearance'", (job,)
    )
    assert len(app_rows) == 1
    assert app_rows[0]["segment_id"] == f"{job}_1_s1"
    assert app_rows[0]["team_key"] == "frc1"   # green tail matches the green fallback template


# --- 2. motion / conflict ---------------------------------------------------

def _cross_boxes(color_a, color_b, n):
    """Robot A moves left->right, robot B right->left; distinct colors."""
    def a(f):
        x = 20 + (240 * f) / (n - 1)
        return (x, 80, x + 40, 140)

    def b(f):
        x = 260 - (240 * f) / (n - 1)
        return (x, 100, x + 40, 160)

    def boxes(f):
        return [(*a(f), color_a), (*b(f), color_b)]

    return a, b, boxes


def _run_motion(tmp_path, temp_db, swapped):
    job, match = "job_mot", "2026mot_qm1"
    video = tmp_path / "mot.avi"
    n = 120
    a, b, boxes = _cross_boxes(GREEN, MAGENTA, n)
    _write_video(video, n, boxes)
    frames = list(range(n))
    cross = 60
    with tx() as conn:
        _seed_job(conn, job, match, video)
        for tid in (1, 2):
            _add_track(conn, job, match, tid)

        if swapped:
            # tracker mislabels after the crossing: track1's post points follow B
            _add_points(conn, job, 1, lambda f: a(f) if f <= cross else b(f), frames)
            _add_points(conn, job, 2, lambda f: b(f) if f <= cross else a(f), frames)
        else:
            _add_points(conn, job, 1, a, frames)
            _add_points(conn, job, 2, b, frames)

        conn.execute(
            "INSERT INTO track_events (event_id, job_id, event_type, frame_start, frame_end,"
            " track_ids_json, risk, status, details_json, created_at, updated_at)"
            " VALUES (?, ?, 'conflict', ?, ?, ?, 0.9, 'needs_review', '{}', ?, ?)",
            (f"{job}_ev0", job, cross, cross, dumps([1, 2]), utcnow(), utcnow()),
        )
    return job


class _ColorBoxTracker:
    """Deterministic synthetic-video tracker for motion mapping tests.

    Real CSRT behavior varies across OpenCV builds and CPU architectures. These
    tests exercise our pairing and persistence logic, so follow the synthetic
    colored body directly and leave CSRT availability to its dedicated test.
    """

    def init(self, frame, rect):
        x, y, w, h = (int(round(value)) for value in rect)
        crop = frame[y:y + h, x:x + w]
        mean = crop.reshape(-1, 3).mean(axis=0)
        self.color = "green" if mean[1] > mean[0] + mean[2] / 2 else "magenta"

    def update(self, frame):
        blue, green, red = cv2.split(frame)
        if self.color == "green":
            mask = (green > blue + 40) & (green > red + 40)
        else:
            mask = (blue > green + 40) & (red > green + 40)
        ys, xs = np.nonzero(mask)
        if xs.size == 0:
            return False, (0, 0, 0, 0)
        x1, x2 = int(xs.min()), int(xs.max()) + 1
        y1, y2 = int(ys.min()), int(ys.max()) + 1
        return True, (x1, y1, x2 - x1, y2 - y1)


def _use_deterministic_motion_tracker(monkeypatch):
    import server.app.evidence as evidence

    monkeypatch.setattr(evidence, "_new_csrt_tracker", _ColorBoxTracker)


def test_motion_conflict_swap_map(tmp_path, temp_db, monkeypatch):
    _use_deterministic_motion_tracker(monkeypatch)
    job = _run_motion(tmp_path, temp_db, swapped=True)
    t0 = time.perf_counter()
    run_evidence_pass(job)
    elapsed = time.perf_counter() - t0
    mot = rows("SELECT * FROM identity_event_evidence WHERE job_id = ? AND source = 'motion'", (job,))
    assert len(mot) == 1
    import json

    m = json.loads(mot[0]["map_json"])
    assert m == {"1": 2, "2": 1}              # identities swapped across the crossing
    print(f"\n[motion swap] one event window took {elapsed:.3f}s")
    assert elapsed < 5.0


def test_motion_pass_selects_highest_risk_events_in_frame_order(tmp_path, temp_db, monkeypatch):
    # 15 needs_review events but only _MAX_MOTION_EVENTS (12) fit the budget: the
    # cap must SELECT the highest-risk boundaries, then hand them over in
    # ascending frame order (decode locality — never seek backwards mid-pass).
    import server.app.evidence as evidence

    job, match = "job_cap", "2026cap_qm1"
    video = tmp_path / "cap.avi"
    _write_video(video, 10, lambda f: [(10, 10, 40, 40, GREEN)])
    with tx() as conn:
        _seed_job(conn, job, match, video)
        _add_track(conn, job, match, 1)
        _add_points(conn, job, 1, lambda f: (10, 10, 40, 40), list(range(10)))
        # high-conf segment so the appearance pass is a no-op (isolates motion)
        _add_segment(conn, job, 1, 0, 0, 9, "frc1", 0.9)
        now = utcnow()
        for i in range(15):
            risk = round(0.05 * (i + 1), 3)  # 0.05 .. 0.75, all distinct
            conn.execute(
                "INSERT INTO track_events (event_id, job_id, event_type, frame_start, frame_end,"
                " track_ids_json, risk, status, details_json, created_at, updated_at)"
                " VALUES (?, ?, 'conflict', ?, ?, ?, ?, 'needs_review', '{}', ?, ?)",
                (f"{job}_ev{i}", job, i, i, dumps([1, 2]), risk, now, now),
            )

    captured = {}

    def fake_motion(cap, job_id, events, points_by_track, fps, now):
        captured["events"] = events
        return {"written": 0, "frames": 0, "events": len(events)}

    monkeypatch.setattr(evidence, "_motion_pass", fake_motion)
    run_evidence_pass(job)

    risks = [e["risk"] for e in captured["events"]]
    assert len(risks) == 12                      # capped at _MAX_MOTION_EVENTS
    assert min(risks) == 0.20                    # the 3 lowest-risk events were dropped
    starts = [e["frame_start"] for e in captured["events"]]
    assert starts == sorted(starts)              # processed in frame order


def test_missing_csrt_skips_only_motion_evidence(tmp_path, temp_db, monkeypatch):
    import server.app.evidence as evidence

    job = _run_motion(tmp_path, temp_db, swapped=True)
    monkeypatch.setattr(evidence, "_csrt_factory", lambda: None)

    def motion_must_not_run(*_args, **_kwargs):
        raise AssertionError("motion pass ran without a CSRT implementation")

    monkeypatch.setattr(evidence, "_motion_pass", motion_must_not_run)
    summary = run_evidence_pass(job)

    assert summary["motion"] == 0
    assert summary["motion_skipped"] == "csrt unavailable"
    assert rows(
        "SELECT * FROM identity_event_evidence WHERE job_id = ? AND source = 'motion'", (job,)
    ) == []
    warnings = rows(
        "SELECT message FROM job_logs WHERE job_id = ? AND level = 'warn'", (job,)
    )
    assert any("opencv-contrib-python-headless" in row["message"] for row in warnings)


def test_motion_conflict_straight_map(tmp_path, temp_db, monkeypatch):
    _use_deterministic_motion_tracker(monkeypatch)
    job = _run_motion(tmp_path, temp_db, swapped=False)
    run_evidence_pass(job)
    mot = rows("SELECT * FROM identity_event_evidence WHERE job_id = ? AND source = 'motion'", (job,))
    assert len(mot) == 1
    import json

    m = json.loads(mot[0]["map_json"])
    assert m == {"1": 1, "2": 2}              # identities held across the crossing


# --- 3. solver acts on an event-evidence map --------------------------------

def _seed_solver_job(conn, event_map=None, weight=4.0, event_type="conflict"):
    job, match = "job_evmap", "2026evmap_qm1"
    now = utcnow()
    conn.execute(
        "INSERT INTO inference_jobs (job_id, match_key, status, updated_at) VALUES (?, ?, 'complete', ?)",
        (job, match, now),
    )
    for station, team in enumerate(RED_TEAMS, start=1):
        conn.execute(
            "INSERT INTO match_alliances (match_key, alliance, station, team_key) VALUES (?, 'red', ?, ?)",
            (match, station, team),
        )
    spans = {1: [(0, 49), (50, 100)], 2: [(0, 49), (50, 100)], 3: [(0, 100)]}
    for tid in (1, 2, 3):
        full = f"{job}_{tid}"
        conn.execute(
            "INSERT INTO tracks (track_id, job_id, match_key, alliance, station, start_frame, end_frame, updated_at)"
            " VALUES (?, ?, ?, 'red', ?, 0, 100, ?)",
            (full, job, match, ((tid - 1) % 3) + 1, now),
        )
        for s, (a, b) in enumerate(spans[tid]):
            conn.execute(
                "INSERT INTO track_segments (segment_id, job_id, track_id, start_frame, end_frame, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (f"{full}_s{s}", job, full, a, b, now),
            )
            conn.execute(
                "INSERT INTO identity_evidence (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)"
                " VALUES (?, ?, ?, ?, 'prior', 0.5, '{}', ?)",
                (f"prior_{tid}_{s}", job, f"{full}_s{s}", RED_TEAMS[tid - 1], now),
            ) if s == 0 else None
    conn.execute(
        "INSERT INTO track_events (event_id, job_id, event_type, frame_start, frame_end,"
        " track_ids_json, risk, status, created_at, updated_at)"
        " VALUES (?, ?, ?, 50, 50, ?, 0.5, 'auto', ?, ?)",
        (f"{job}_ev0", job, event_type, dumps([1, 2]), now, now),
    )
    if event_map is not None:
        conn.execute(
            "INSERT INTO identity_event_evidence (evidence_id, job_id, event_id, map_json, source, weight, details_json, created_at)"
            " VALUES (?, ?, ?, ?, 'motion', ?, '{}', ?)",
            (f"{job}_ev0_motion", job, f"{job}_ev0", dumps(event_map), weight, now),
        )
    return job


def _seg_teams(job):
    return {
        r["segment_id"]: r["team_key"]
        for r in rows("SELECT segment_id, team_key FROM track_segments WHERE job_id = ?", (job,))
    }


def test_event_evidence_swap_map_flips_assignment(temp_db):
    with tx() as conn:
        job = _seed_solver_job(conn, event_map={"1": 2, "2": 1}, weight=4.0)
    solve_job(job)
    seg = _seg_teams(job)
    assert seg[f"{job}_1_s0"] == "frc1"
    assert seg[f"{job}_1_s1"] == "frc2"       # swap map flips identity at the event
    assert seg[f"{job}_2_s1"] == "frc1"


def test_recovery_swap_map_is_actionable(temp_db):
    # recoveries list their candidates as participants (track_ids [1, 2]), so a
    # motion swap map at a recovery boundary applies: the bonus rewards the
    # swap transition and the solver flips there.
    with tx() as conn:
        job = _seed_solver_job(conn, event_map={"1": 2, "2": 1}, weight=4.0, event_type="recovery")
    solve_job(job)
    seg = _seg_teams(job)
    assert seg[f"{job}_1_s0"] == "frc1"
    assert seg[f"{job}_1_s1"] == "frc2"       # swap applied at the recovery event
    assert seg[f"{job}_2_s1"] == "frc1"


def test_no_event_evidence_leaves_assignment_stable(temp_db):
    with tx() as conn:
        job = _seed_solver_job(conn, event_map=None)
    solve_job(job)
    seg = _seg_teams(job)
    assert seg[f"{job}_1_s0"] == "frc1"
    assert seg[f"{job}_1_s1"] == "frc1"       # no evidence -> tracker's guess holds
    assert seg[f"{job}_2_s1"] == "frc2"


# --- 4. endpoint smoke ------------------------------------------------------

def test_evidence_pass_endpoint_404s_unknown_job(temp_db):
    client = TestClient(app)
    assert client.post("/api/jobs/nope/identity/evidence-pass").status_code == 404


def test_evidence_pass_endpoint_noops_without_video(temp_db):
    job = "job_noop"
    with tx() as conn:
        conn.execute(
            "INSERT INTO inference_jobs (job_id, status, updated_at) VALUES (?, 'complete', ?)",
            (job, utcnow()),
        )
    client = TestClient(app)
    t0 = time.perf_counter()
    res = client.post(f"/api/jobs/{job}/identity/evidence-pass")
    elapsed = time.perf_counter() - t0
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["appearance"] == 0 and body["motion"] == 0
    assert body["frames"] == 0
    assert elapsed < 1.0                       # nothing to do -> no video decode
