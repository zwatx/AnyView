from fastapi.testclient import TestClient

from server.app import main
from server.app.db import tx, utcnow
from server.app.main import app


MATCH = "2026segments_qm1"
JOB = "job_segment_points"
TRACK = f"{JOB}_1"


def _seed_switched_track(conn):
    now = utcnow()
    conn.execute(
        "INSERT INTO inference_jobs"
        " (job_id, match_key, status, completed_at, updated_at)"
        " VALUES (?, ?, 'complete', ?, ?)",
        (JOB, MATCH, now, now),
    )
    # Deliberately retain the old majority label (frc2). The endpoint must use
    # the frame-scoped segment identities instead of this compatibility field.
    conn.execute(
        "INSERT INTO tracks"
        " (track_id, job_id, match_key, team_key, alliance, station,"
        "  start_frame, end_frame, updated_at)"
        " VALUES (?, ?, ?, 'frc2', 'red', 1, 0, 99, ?)",
        (TRACK, JOB, MATCH, now),
    )
    conn.executemany(
        "INSERT INTO track_segments"
        " (segment_id, job_id, track_id, start_frame, end_frame, team_key, confidence, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (f"{TRACK}_s0", JOB, TRACK, 0, 24, "frc1", 0.93, now),
            # A risk boundary without an identity change must not create another
            # replay robot/path.
            (f"{TRACK}_s1", JOB, TRACK, 25, 49, "frc1", 0.91, now),
            (f"{TRACK}_s2", JOB, TRACK, 50, 99, "frc2", 0.87, now),
        ],
    )
    for frame in (0, 24, 25, 49, 50, 99):
        conn.execute(
            "INSERT INTO track_points"
            " (track_id, frame_index, video_ts, match_ts, bbox_json,"
            "  field_x, field_y, confidence)"
            " VALUES (?, ?, ?, ?, '{}', ?, ?, 0.8)",
            (TRACK, frame, 10 + frame / 10, frame / 10, frame, frame + 0.5),
        )


def test_track_points_are_split_and_filtered_by_segment_identity(temp_db):
    with tx() as conn:
        _seed_switched_track(conn)
    client = TestClient(app)

    by_job = client.get("/api/track-points", params={"job_id": JOB})
    assert by_job.status_code == 200
    split = by_job.json()["tracks"]
    assert len(split) == 2
    assert {row["track_id"] for row in split} == {TRACK}
    assert [row["segment_id"] for row in split] == [f"{TRACK}_s0", f"{TRACK}_s2"]
    assert split[0]["segment_ids"] == [f"{TRACK}_s0", f"{TRACK}_s1"]
    assert split[1]["segment_ids"] == [f"{TRACK}_s2"]
    assert [row["team_key"] for row in split] == ["frc1", "frc2"]
    assert [point[0] for point in split[0]["points"]] == [0.0, 2.4, 2.5, 4.9]
    assert [point[0] for point in split[1]["points"]] == [5.0, 9.9]
    assert [row["video_offset"] for row in split] == [10.0, 10.0]

    # Numeric and canonical team filters both select only the matching segment,
    # even though tracks.team_key says the whole physical track belongs to frc2.
    frc1 = client.get("/api/track-points", params={"team_key": "1"}).json()["tracks"]
    assert len(frc1) == 1
    assert frc1[0]["segment_id"] == f"{TRACK}_s0"
    assert frc1[0]["segment_ids"] == [f"{TRACK}_s0", f"{TRACK}_s1"]
    assert [point[0] for point in frc1[0]["points"]] == [0.0, 2.4, 2.5, 4.9]

    frc2 = client.get("/api/track-points", params={"team_key": "frc2"}).json()["tracks"]
    assert len(frc2) == 1
    assert frc2[0]["segment_id"] == f"{TRACK}_s2"
    assert [point[0] for point in frc2[0]["points"]] == [5.0, 9.9]

    by_match = client.get("/api/track-points", params={"match_key": MATCH}).json()["tracks"]
    assert [row["segment_id"] for row in by_match] == [f"{TRACK}_s0", f"{TRACK}_s2"]


def test_track_point_segment_reads_are_batched_per_job(temp_db, monkeypatch):
    second_track = f"{JOB}_2"
    now = utcnow()
    with tx() as conn:
        _seed_switched_track(conn)
        conn.execute(
            "INSERT INTO tracks"
            " (track_id, job_id, match_key, team_key, updated_at) VALUES (?, ?, ?, 'frc3', ?)",
            (second_track, JOB, MATCH, now),
        )
        conn.execute(
            "INSERT INTO track_segments"
            " (segment_id, job_id, track_id, start_frame, end_frame, team_key, updated_at)"
            " VALUES (?, ?, ?, 0, 10, 'frc3', ?)",
            (f"{second_track}_s0", JOB, second_track, now),
        )

    segment_queries = []
    original_rows = main.rows

    def counted_rows(sql, params=()):
        if "FROM track_segments s" in sql:
            segment_queries.append(sql)
        return original_rows(sql, params)

    monkeypatch.setattr(main, "rows", counted_rows)

    payload = main.get_track_points(job_id=JOB)

    assert {row["track_id"] for row in payload["tracks"]} == {TRACK, second_track}
    assert len(segment_queries) == 1
