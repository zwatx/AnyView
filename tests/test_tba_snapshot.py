from datetime import date

import httpx
from fastapi.testclient import TestClient

from server.app.db import dumps, one, rows, tx, utcnow
from server.app.main import _build_offline_snapshot, app
from server.app import tba


def _response(status: int, payload: object) -> httpx.Response:
    return httpx.Response(status, json=payload, request=httpx.Request("GET", "https://tba.test"))


def test_2026_auto_summary_never_substitutes_final_score():
    assert tba.match_auto_summary({"alliances": {"red": {"score": 10}, "blue": {"score": 500}}}) == {
        "auto_red_score": None,
        "auto_blue_score": None,
        "auto_winner": None,
        "auto_tied": False,
    }
    assert tba.match_auto_summary({
        "score_breakdown": {
            "red": {"totalAutoPoints": 22},
            "blue": {"totalAutoPoints": 18},
        }
    })["auto_winner"] == "red"
    tied = tba.match_auto_summary({
        "score_breakdown": {
            "red": {"totalAutoPoints": 20},
            "blue": {"totalAutoPoints": 20},
        }
    })
    assert tied["auto_winner"] is None
    assert tied["auto_tied"] is True


def test_event_status_is_derived_from_dates():
    today = date(2026, 7, 9)
    assert tba._event_status("2026-07-10", "2026-07-12", today) == "upcoming"
    assert tba._event_status("2026-07-08", "2026-07-10", today) == "live"
    assert tba._event_status("2026-07-01", "2026-07-03", today) == "complete"
    assert tba._event_status("not-a-date", None, today) == "unknown"


def test_event_list_sync_persists_raw_data_and_derived_status(temp_db, monkeypatch):
    tba.set_setting("tba.auth_key", "test-key")
    monkeypatch.setattr(
        tba,
        "_tba_get",
        lambda _path, _key: _response(200, [{
            "key": "2099test",
            "name": "Future Test",
            "city": "Testville",
            "venue": "Test Arena",
            "start_date": "2099-03-01",
            "end_date": "2099-03-03",
        }]),
    )

    result = tba.sync_tba_events(2099)

    assert result["ok"] is True
    event = one("SELECT status, raw_tba_json FROM events WHERE event_key = '2099test'")
    assert event["status"] == "upcoming"
    assert "Future Test" in event["raw_tba_json"]


def test_event_detail_sync_is_transactional_and_persists_breakdown(temp_db, monkeypatch):
    tba.set_setting("tba.auth_key", "test-key")
    tba.set_setting("tba.options", {"pull_youtube_urls": False})
    with tx() as conn:
        conn.execute(
            "INSERT INTO event_teams (event_key, team_key) VALUES ('2026test', 'frc999')"
        )

    def failed_get(path: str, _key: str):
        if path.endswith("teams/simple"):
            return _response(200, [])
        return _response(503, {"error": "unavailable"})

    monkeypatch.setattr(tba, "_tba_get", failed_get)
    failed = tba.sync_tba_event_detail("2026test")
    assert failed["ok"] is False
    assert one("SELECT team_key FROM event_teams WHERE event_key = '2026test'")["team_key"] == "frc999"

    match = {
        "key": "2026test_qm1",
        "event_key": "2026test",
        "comp_level": "qm",
        "set_number": 1,
        "match_number": 1,
        "time": 1780000000,
        "actual_time": 1780000100,
        "alliances": {
            "red": {"score": 100, "team_keys": ["frc1", "frc2", "frc3"]},
            "blue": {"score": 120, "team_keys": ["frc4", "frc5", "frc6"]},
        },
        "score_breakdown": {
            "red": {"totalAutoPoints": 30},
            "blue": {"totalAutoPoints": 20},
        },
        "videos": [{"type": "youtube", "key": "ignored-by-setting"}],
    }

    def successful_get(path: str, _key: str):
        if path.endswith("teams/simple"):
            return _response(200, [{"key": "frc1", "team_number": 1, "nickname": "One"}])
        assert path.endswith("/matches")
        return _response(200, [match])

    monkeypatch.setattr(tba, "_tba_get", successful_get)
    result = tba.sync_tba_event_detail("2026test")
    assert result["ok"] is True
    stored = one("SELECT raw_tba_json, scheduled_time, actual_time FROM matches WHERE match_key = '2026test_qm1'")
    assert "totalAutoPoints" in stored["raw_tba_json"]
    assert stored["scheduled_time"] == "1780000000"
    assert stored["actual_time"] == "1780000100"
    assert [row["team_key"] for row in rows("SELECT team_key FROM event_teams WHERE event_key = '2026test'")] == ["frc1"]
    assert one("SELECT COUNT(*) AS count FROM match_videos")["count"] == 0


def test_snapshot_projects_raw_json_and_supports_conditional_get(temp_db):
    now = utcnow()
    raw = {
        "score_breakdown": {
            "red": {"totalAutoPoints": 35},
            "blue": {"totalAutoPoints": 25},
        }
    }
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO events (event_key, name, status, raw_tba_json, updated_at)
            VALUES ('2026test', 'Test Event', 'complete', ?, ?)
            """,
            (dumps({"large": "payload"}), now),
        )
        conn.execute(
            "INSERT INTO teams (team_key, team_number, raw_tba_json, updated_at) VALUES ('frc1', 1, ?, ?)",
            (dumps({"large": "payload"}), now),
        )
        conn.execute("INSERT INTO event_teams (event_key, team_key) VALUES ('2026test', 'frc1')")
        conn.execute(
            """
            INSERT INTO matches
              (match_key, event_key, comp_level, set_number, match_number, status,
               raw_tba_json, updated_at)
            VALUES ('2026test_qm1', '2026test', 'qm', 1, 1, 'played', ?, ?)
            """,
            (dumps(raw), now),
        )

    client = TestClient(app)
    first = client.get("/api/offline/snapshot")
    assert first.status_code == 200
    etag = first.headers["etag"]
    payload = first.json()
    assert "raw_tba_json" not in payload["events"][0]
    assert "raw_tba_json" not in payload["teams"][0]
    assert "raw_tba_json" not in payload["matches"][0]
    assert payload["matches"][0]["auto_winner"] == "red"
    assert payload["event_teams"] == [{"event_key": "2026test", "team_key": "frc1"}]

    unchanged = client.get("/api/offline/snapshot", headers={"If-None-Match": etag})
    assert unchanged.status_code == 304
    assert unchanged.content == b""

    raw["score_breakdown"] = {
        "red": {"totalAutoPoints": 10},
        "blue": {"totalAutoPoints": 40},
    }
    with tx() as conn:
        conn.execute(
            "UPDATE matches SET raw_tba_json = ?, updated_at = ? WHERE match_key = '2026test_qm1'",
            (dumps(raw), f"{now}-changed"),
        )
    changed = client.get("/api/offline/snapshot", headers={"If-None-Match": etag})
    assert changed.status_code == 200
    assert changed.headers["etag"] != etag
    assert changed.json()["matches"][0]["auto_winner"] == "blue"


def test_snapshot_reports_job_capabilities_independently(temp_db):
    now = utcnow()
    with tx() as conn:
        for job_id, detections in (("job_detect", 3), ("job_track", 0), ("job_project", 0)):
            conn.execute(
                "INSERT INTO inference_jobs (job_id, status, params_json, updated_at)"
                " VALUES (?, 'complete', ?, ?)",
                (job_id, dumps({"total_detections": detections}), now),
            )
        for job_id in ("job_track", "job_project"):
            conn.execute(
                "INSERT INTO tracks (track_id, job_id, updated_at) VALUES (?, ?, ?)",
                (f"{job_id}_1", job_id, now),
            )
        conn.execute(
            "INSERT INTO track_points"
            " (track_id, frame_index, video_ts, bbox_json, field_x, field_y, confidence)"
            " VALUES ('job_track_1', 0, 0, '[0,0,1,1]', NULL, NULL, 0.9),"
            "        ('job_project_1', 0, 0, '[0,0,1,1]', 0.2, 0.3, 0.9)"
        )

    jobs = {job["job_id"]: job for job in _build_offline_snapshot()["jobs"]}
    assert (jobs["job_detect"]["has_tracks"], jobs["job_detect"]["has_projection"]) == (0, 0)
    assert (jobs["job_track"]["has_tracks"], jobs["job_track"]["has_projection"]) == (1, 0)
    assert (jobs["job_project"]["has_tracks"], jobs["job_project"]["has_projection"]) == (1, 1)
