import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2
import numpy as np
from fastapi.testclient import TestClient

from server.app.config import settings
from server.app.db import dumps, tx, utcnow
from server.app.evidence import (
    _CLUSTER_CROP_RE,
    _LINEUP_CROP_RE,
    export_labeled_crops,
    run_evidence_pass,
)
from server.app.main import app

W, H, FPS = 320, 240, 20
RED_TEAMS = ["frc1", "frc2", "frc3"]
GREEN = (0, 255, 0)
MAGENTA = (255, 0, 255)

JOB, MATCH = "job_crop", "2026crop_qm1"
CROSS = 60
N = 120
CLUSTER = f"{JOB}_cl0"


def _boxA(f):
    x = 20 + (240 * f) / (N - 1)
    return (x, 80, x + 40, 140)


def _boxB(f):
    x = 260 - (240 * f) / (N - 1)
    return (x, 100, x + 40, 160)


def _write_video(path):
    # both robots share a colour so appearance densification can't resolve the
    # cluster — it stays needs_review across re-solves, keeping the crop pass
    # active on every run (the idempotency contract we exercise below).
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (W, H))
    for f in range(N):
        frame = np.full((H, W, 3), 128, dtype=np.uint8)
        for (x1, y1, x2, y2) in (_boxA(f), _boxB(f)):
            cv2.rectangle(frame, (int(x1), int(y1)), (int(x2), int(y2)), GREEN, -1)
        writer.write(frame)
    writer.release()


def _seed(conn, video):
    now = utcnow()
    conn.execute(
        "INSERT INTO inference_jobs (job_id, match_key, status, params_json, updated_at)"
        " VALUES (?, ?, 'complete', ?, ?)",
        (JOB, MATCH, dumps({"source_video_path": str(video), "source_fps": FPS}), now),
    )
    for station, team in enumerate(RED_TEAMS, start=1):
        conn.execute(
            "INSERT INTO match_alliances (match_key, alliance, station, team_key) VALUES (?, 'red', ?, ?)",
            (MATCH, station, team),
        )
    for tid, box_fn in ((1, _boxA), (2, _boxB)):
        full = f"{JOB}_{tid}"
        conn.execute(
            "INSERT INTO tracks (track_id, job_id, match_key, alliance, station, start_frame, end_frame, updated_at)"
            " VALUES (?, ?, ?, 'red', ?, 0, ?, ?)",
            (full, JOB, MATCH, tid, N - 1, now),
        )
        for f in range(N):
            conn.execute(
                "INSERT INTO track_points (track_id, frame_index, video_ts, bbox_json, confidence)"
                " VALUES (?, ?, ?, ?, 0.9)",
                (full, f, float(f) / FPS, dumps(list(box_fn(f)))),
            )
        # one high-confidence full-match segment (keeps the appearance pass a no-op)
        conn.execute(
            "INSERT INTO track_segments (segment_id, job_id, track_id, start_frame, end_frame, team_key, confidence, updated_at)"
            " VALUES (?, ?, ?, 0, ?, ?, 0.9, ?)",
            (f"{full}_s0", JOB, full, N - 1, RED_TEAMS[tid - 1], now),
        )
    # a single flagged conflict + the review cluster it collapses into (the crop
    # pass reads review_clusters, which the solve before it would have built)
    conn.execute(
        "INSERT INTO track_events (event_id, job_id, event_type, frame_start, frame_end,"
        " track_ids_json, risk, status, details_json, created_at, updated_at)"
        " VALUES (?, ?, 'conflict', ?, ?, ?, 0.9, 'needs_review', '{}', ?, ?)",
        (f"{JOB}_ev0", JOB, CROSS, CROSS, dumps([1, 2]), now, now),
    )
    conn.execute(
        "INSERT INTO review_clusters (cluster_id, job_id, alliance, frame_start, frame_end,"
        " video_ts_start, video_ts_end, track_ids_json, risk, margin, impact, rank, status,"
        " event_ids_json, created_at, updated_at)"
        " VALUES (?, ?, 'red', ?, ?, ?, ?, ?, 0.9, 0.0, 0.0, 1, 'needs_review', ?, ?, ?)",
        (CLUSTER, JOB, CROSS, CROSS, float(CROSS) / FPS, float(CROSS) / FPS,
         dumps([1, 2]), dumps([f"{JOB}_ev0"]), now, now),
    )


def _setup(tmp_path, temp_db, monkeypatch):
    # keep crops out of the real data/outputs dir
    out = tmp_path / "outputs"
    out.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(settings, "output_dir", out)
    video = tmp_path / "crop.avi"
    _write_video(video)
    with tx() as conn:
        _seed(conn, video)
    return video


def _crop_dir():
    return settings.output_dir / f"{JOB}_crops"


# --- 1. crop pass writes expected files, idempotent -------------------------

def test_crop_pass_writes_lineup_and_cluster_crops(tmp_path, temp_db, monkeypatch):
    _setup(tmp_path, temp_db, monkeypatch)
    summary = run_evidence_pass(JOB)

    crop_dir = _crop_dir()
    files = sorted(p.name for p in crop_dir.iterdir())
    assert summary["crops"] == len(files)

    lineup = [f for f in files if _LINEUP_CROP_RE.fullmatch(f)]
    cluster = [f for f in files if _CLUSTER_CROP_RE.fullmatch(f)]
    # every file is one of the two known conventions
    assert len(lineup) + len(cluster) == len(files)

    # 2 lineup (one per track)
    assert {int(_LINEUP_CROP_RE.fullmatch(f).group("tid")) for f in lineup} == {1, 2}

    # cluster crops: both tracks, up to 3 pre + 3 post each, all naming CLUSTER
    parsed = [_CLUSTER_CROP_RE.fullmatch(f) for f in cluster]
    assert all(m.group("cid") == CLUSTER for m in parsed)
    assert {int(m.group("tid")) for m in parsed} == {1, 2}
    for tid in (1, 2):
        pre = [m for m in parsed if int(m.group("tid")) == tid and m.group("pos") == "pre"]
        post = [m for m in parsed if int(m.group("tid")) == tid and m.group("pos") == "post"]
        assert 1 <= len(pre) <= 3
        assert 1 <= len(post) <= 3

    # each crop is a real, legible JPEG
    for p in crop_dir.iterdir():
        assert p.stat().st_size > 0


def test_crop_pass_is_idempotent(tmp_path, temp_db, monkeypatch):
    _setup(tmp_path, temp_db, monkeypatch)
    run_evidence_pass(JOB)
    crop_dir = _crop_dir()
    first = sorted(p.name for p in crop_dir.iterdir())

    # a stale file from a prior run must be cleared on re-run
    (crop_dir / "stale_t9_f9.jpg").write_bytes(b"junk")
    run_evidence_pass(JOB)
    second = sorted(p.name for p in crop_dir.iterdir())

    assert second == first
    assert "stale_t9_f9.jpg" not in second


# --- 2. payload + serving endpoint ------------------------------------------

def test_identity_payload_includes_crops(tmp_path, temp_db, monkeypatch):
    _setup(tmp_path, temp_db, monkeypatch)
    run_evidence_pass(JOB)

    client = TestClient(app)
    body = client.get(f"/api/jobs/{JOB}/identity").json()
    crops = body["crops"]

    assert set(crops["lineup"].keys()) == {"1", "2"}
    cl = crops["clusters"][CLUSTER]
    assert set(cl.keys()) == {"1", "2"}
    for by_pos in cl.values():
        assert set(by_pos.keys()) == {"pre", "post"}
        assert 1 <= len(by_pos["pre"]) <= 3
        assert 1 <= len(by_pos["post"]) <= 3
        # pre/post lists are ordered by source frame
        pre_frames = [int(_CLUSTER_CROP_RE.fullmatch(n).group("frame")) for n in by_pos["pre"]]
        assert pre_frames == sorted(pre_frames)
        assert all(_CLUSTER_CROP_RE.fullmatch(n).group("pos") == "pre" for n in by_pos["pre"])
        assert all(_CLUSTER_CROP_RE.fullmatch(n).group("pos") == "post" for n in by_pos["post"])


def test_crop_endpoint_serves_and_rejects(tmp_path, temp_db, monkeypatch):
    _setup(tmp_path, temp_db, monkeypatch)
    run_evidence_pass(JOB)
    a_crop = next(_crop_dir().iterdir()).name

    client = TestClient(app)

    ok = client.get(f"/api/jobs/{JOB}/identity/crops/{a_crop}")
    assert ok.status_code == 200
    assert ok.headers["content-type"] == "image/jpeg"

    # unknown-but-valid name → 404
    assert client.get(f"/api/jobs/{JOB}/identity/crops/lineup_t9_f9.jpg").status_code == 404
    # unknown job → 404
    assert client.get(f"/api/jobs/nope/identity/crops/{a_crop}").status_code == 404
    # malformed / traversal attempts never 200
    assert client.get(f"/api/jobs/{JOB}/identity/crops/evil..jpg").status_code == 404
    assert client.get(f"/api/jobs/{JOB}/identity/crops/..%2f..%2fapp.py").status_code != 200


# --- 3. classifier label export ---------------------------------------------

def test_export_labeled_crops_only_inside_pinned_segments(tmp_path, temp_db, monkeypatch):
    _setup(tmp_path, temp_db, monkeypatch)
    run_evidence_pass(JOB)

    # nothing pinned yet → no labels
    assert export_labeled_crops(JOB) == []

    # pin track 1's full-match segment to frc1
    with tx() as conn:
        conn.execute(
            "INSERT INTO identity_evidence"
            " (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)"
            " VALUES (?, ?, ?, 'frc1', 'manual', 50.0, '{}', ?)",
            (f"{JOB}_manual_1", JOB, f"{JOB}_1_s0", utcnow()),
        )

    labeled = export_labeled_crops(JOB)

    def _tid(name):
        m = _CLUSTER_CROP_RE.fullmatch(name) or _LINEUP_CROP_RE.fullmatch(name)
        return int(m.group("tid"))

    # every track-1 crop (lineup + cluster pre/post) qualifies; track-2 crops do not
    t1_files = [p for p in _crop_dir().iterdir() if _tid(p.name) == 1]
    assert len(labeled) == len(t1_files) > 0
    assert all(team == "frc1" for _, team in labeled)
    assert all(_tid(path.name) == 1 for path, _ in labeled)
