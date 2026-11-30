from __future__ import annotations

from datetime import date

import httpx

from .config import settings
from .db import dumps, loads, one, tx, utcnow


def get_tba_settings() -> dict[str, object]:
    auth_row = one("SELECT value_json FROM app_settings WHERE key = 'tba.auth_key'")
    options_row = one("SELECT value_json FROM app_settings WHERE key = 'tba.options'")
    last_test_row = one("SELECT value_json FROM app_settings WHERE key = 'tba.last_test'")
    last_sync_row = one("SELECT value_json FROM app_settings WHERE key = 'tba.last_sync'")
    return {
        "auth_key": loads(auth_row["value_json"]) if auth_row else None,
        "options": loads(options_row["value_json"], {}) if options_row else {},
        "last_test": loads(last_test_row["value_json"]) if last_test_row else None,
        "last_sync": loads(last_sync_row["value_json"]) if last_sync_row else None,
    }


def set_setting(key: str, value: object) -> None:
    now = utcnow()
    with tx() as conn:
        conn.execute(
            """
            INSERT INTO app_settings (key, value_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
            """,
            (key, dumps(value), now),
        )


def _tba_get(path: str, auth_key: str) -> httpx.Response:
    return httpx.get(
        f"{settings.tba_base_url}{path}",
        headers={"X-TBA-Auth-Key": auth_key},
        timeout=15.0,
    )


def _event_status(start_date: str | None, end_date: str | None, today: date | None = None) -> str:
    current = today or date.today()
    try:
        starts = date.fromisoformat(start_date) if start_date else None
        ends = date.fromisoformat(end_date) if end_date else starts
    except ValueError:
        return "unknown"
    if starts and current < starts:
        return "upcoming"
    if ends and current > ends:
        return "complete"
    if starts and ends and starts <= current <= ends:
        return "live"
    return "unknown"


def match_auto_summary(match: dict[str, object]) -> dict[str, object]:
    """Extract the 2026 autonomous result without substituting final score."""
    breakdown = match.get("score_breakdown")
    if not isinstance(breakdown, dict):
        return {"auto_red_score": None, "auto_blue_score": None, "auto_winner": None, "auto_tied": False}

    def score(alliance: str) -> int | float | None:
        details = breakdown.get(alliance)
        if not isinstance(details, dict):
            return None
        value = details.get("totalAutoPoints")
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    red = score("red")
    blue = score("blue")
    if red is None or blue is None:
        winner = None
        tied = False
    elif red == blue:
        winner = None
        tied = True
    else:
        winner = "red" if red > blue else "blue"
        tied = False
    return {"auto_red_score": red, "auto_blue_score": blue, "auto_winner": winner, "auto_tied": tied}


def test_tba_connection(auth_key: str | None = None) -> dict[str, object]:
    if not auth_key:
        tba = get_tba_settings()
        auth_key = tba.get("auth_key")
    if not auth_key:
        return {"ok": False, "message": "No TBA auth key configured"}
    try:
        resp = _tba_get("/status", auth_key)
        data = resp.json()
        result = {
            "ok": resp.status_code == 200,
            "status_code": resp.status_code,
            "message": "Connected to The Blue Alliance" if resp.status_code == 200 else f"TBA returned {resp.status_code}",
            "current_season": data.get("current_season"),
            "max_season": data.get("max_season"),
            "is_datafeed_down": data.get("is_datafeed_down"),
            "tested_at": utcnow(),
        }
        set_setting("tba.last_test", result)
        return result
    except Exception as exc:
        return {"ok": False, "message": str(exc)}


def sync_tba_events(year: int = 2026) -> dict[str, object]:
    tba = get_tba_settings()
    auth_key = tba.get("auth_key")
    if not auth_key:
        return {"ok": False, "message": "No TBA auth key configured"}
    try:
        resp = _tba_get(f"/events/{year}/simple", auth_key)
        if resp.status_code != 200:
            return {"ok": False, "message": f"TBA returned {resp.status_code}"}
        events_data = resp.json()
        now = utcnow()
        with tx() as conn:
            for ev in events_data:
                conn.execute(
                    """
                    INSERT INTO events
                      (event_key, name, city, venue, start_date, end_date, status,
                       official, raw_tba_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(event_key) DO UPDATE SET
                      name=excluded.name, city=excluded.city, venue=excluded.venue,
                      start_date=excluded.start_date, end_date=excluded.end_date,
                      status=excluded.status, raw_tba_json=excluded.raw_tba_json,
                      updated_at=excluded.updated_at
                    """,
                    (
                        ev["key"], ev.get("name", ""), ev.get("city"), ev.get("venue"),
                        ev.get("start_date"), ev.get("end_date"),
                        _event_status(ev.get("start_date"), ev.get("end_date")), 1, dumps(ev), now,
                    ),
                )
        result = {"ok": True, "events": len(events_data), "year": year, "synced_at": now}
        set_setting("tba.last_sync", result)
        return result
    except Exception as exc:
        return {"ok": False, "message": str(exc)}


def sync_tba_event_detail(event_key: str) -> dict[str, object]:
    tba = get_tba_settings()
    auth_key = tba.get("auth_key")
    if not auth_key:
        return {"ok": False, "message": "No TBA auth key configured"}
    now = utcnow()
    # The full matches payload carries both score_breakdown and videos. The
    # score breakdown is required even when video URL syncing is disabled.
    pull_videos = bool((tba.get("options") or {}).get("pull_youtube_urls", True))
    try:
        teams_resp = _tba_get(f"/event/{event_key}/teams/simple", auth_key)
        matches_resp = _tba_get(f"/event/{event_key}/matches", auth_key)
        if teams_resp.status_code != 200 or matches_resp.status_code != 200:
            failed = []
            if teams_resp.status_code != 200:
                failed.append(f"teams ({teams_resp.status_code})")
            if matches_resp.status_code != 200:
                failed.append(f"matches ({matches_resp.status_code})")
            return {"ok": False, "message": f"TBA request failed: {', '.join(failed)}"}
        teams_data = teams_resp.json()
        matches_data = matches_resp.json()

        with tx() as conn:
            conn.execute("DELETE FROM event_teams WHERE event_key = ?", (event_key,))
            for team in teams_data:
                team_key = team.get("key", "")
                conn.execute(
                    """
                    INSERT INTO teams (team_key, team_number, nickname, city, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(team_key) DO UPDATE SET
                      nickname=excluded.nickname, city=excluded.city, updated_at=excluded.updated_at
                    """,
                    (team_key, team.get("team_number", 0), team.get("nickname"), team.get("city"), now),
                )
                conn.execute(
                    "INSERT OR IGNORE INTO event_teams (event_key, team_key) VALUES (?, ?)",
                    (event_key, team_key),
                )

            for match in matches_data:
                match_key = match.get("key", "")
                alliances = match.get("alliances", {})
                actual_time = match.get("actual_time")
                scheduled_time = match.get("predicted_time") or match.get("time")
                red_score = alliances.get("red", {}).get("score")
                blue_score = alliances.get("blue", {}).get("score")
                played = red_score is not None and red_score >= 0
                conn.execute(
                    """
                    INSERT INTO matches
                      (match_key, event_key, comp_level, set_number, match_number,
                       scheduled_time, actual_time, red_score, blue_score, status,
                       raw_tba_json, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(match_key) DO UPDATE SET
                      event_key=excluded.event_key, comp_level=excluded.comp_level,
                      set_number=excluded.set_number, match_number=excluded.match_number,
                      scheduled_time=excluded.scheduled_time,
                      red_score=excluded.red_score, blue_score=excluded.blue_score,
                      actual_time=excluded.actual_time, status=excluded.status,
                      raw_tba_json=excluded.raw_tba_json, updated_at=excluded.updated_at
                    """,
                    (
                        match_key, event_key,
                        match.get("comp_level", "qm"),
                        match.get("set_number", 1),
                        match.get("match_number", 0),
                        str(scheduled_time) if scheduled_time else None,
                        str(actual_time) if actual_time else None,
                        red_score, blue_score,
                        "played" if played else "scheduled",
                        dumps(match),
                        now,
                    ),
                )
                conn.execute("DELETE FROM match_alliances WHERE match_key = ?", (match_key,))
                for alliance in ("red", "blue"):
                    team_keys = alliances.get(alliance, {}).get("team_keys") or []
                    for station, tk in enumerate(team_keys, start=1):
                        conn.execute(
                            """
                            INSERT OR REPLACE INTO match_alliances (match_key, alliance, station, team_key)
                            VALUES (?, ?, ?, ?)
                            """,
                            (match_key, alliance, station, tk),
                        )
                for vid in (match.get("videos") or []) if pull_videos else []:
                    if vid.get("type") == "youtube" and vid.get("key"):
                        conn.execute(
                            """
                            INSERT INTO match_videos (id, match_key, source_type, url, tba_video_key, updated_at)
                            VALUES (?, ?, 'youtube', ?, ?, ?)
                            ON CONFLICT(id) DO UPDATE SET url=excluded.url, updated_at=excluded.updated_at
                            """,
                            (
                                f"{match_key}_yt_{vid['key']}", match_key,
                                f"https://www.youtube.com/watch?v={vid['key']}",
                                vid["key"], now,
                            ),
                        )

        result = {
            "ok": True,
            "event_key": event_key,
            "teams": len(teams_data),
            "matches": len(matches_data),
            "synced_at": now,
        }
        set_setting(f"tba.event_sync.{event_key}", result)
        return result
    except Exception as exc:
        return {"ok": False, "message": str(exc)}
