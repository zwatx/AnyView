from __future__ import annotations

from uuid import uuid4

import httpx

from .config import settings
from .db import dumps, loads, one, rows, tx, utcnow


def get_tba_settings() -> dict[str, object]:
    auth_row = one("SELECT value_json FROM app_settings WHERE key = 'tba.auth_key'")
    options_row = one("SELECT value_json FROM app_settings WHERE key = 'tba.options'")
    event_keys_row = one("SELECT value_json FROM app_settings WHERE key = 'tba.configured_event_keys'")
    last_test_row = one("SELECT value_json FROM app_settings WHERE key = 'tba.last_test'")
    last_sync_row = one("SELECT value_json FROM app_settings WHERE key = 'tba.last_sync'")
    return {
        "auth_key": loads(auth_row["value_json"]) if auth_row else None,
        "options": loads(options_row["value_json"], {}) if options_row else {},
        "configured_event_keys": loads(event_keys_row["value_json"], []) if event_keys_row else [],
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


def normalize_event_keys(event_keys: object, year: int | None = None) -> list[str]:
    if isinstance(event_keys, str):
        raw_keys = event_keys.replace(",", "\n").splitlines()
    elif isinstance(event_keys, list):
        raw_keys = event_keys
    else:
        raw_keys = []

    normalized: list[str] = []
    seen = set()
    for value in raw_keys:
        key = str(value or "").strip().lower()
        if not key:
            continue
        if year and not key[:4].isdigit():
            key = f"{year}{key}"
        if key not in seen:
            normalized.append(key)
            seen.add(key)
    return normalized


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


def sync_tba_events(
    year: int = 2026,
    include_details: bool = True,
    detail_limit: int = 20,
    event_keys: object = None,
) -> dict[str, object]:
    tba = get_tba_settings()
    auth_key = tba.get("auth_key")
    if not auth_key:
        return {"ok": False, "message": "No TBA auth key configured"}
    configured_event_keys = normalize_event_keys(event_keys if event_keys is not None else tba.get("configured_event_keys"), year)
    if not configured_event_keys:
        return {"ok": False, "message": "Configure at least one TBA event key before syncing"}
    set_setting("tba.configured_event_keys", configured_event_keys)
    try:
        resp = _tba_get(f"/events/{year}/simple", auth_key)
        if resp.status_code != 200:
            return {"ok": False, "message": f"TBA returned {resp.status_code}"}
        events_data = resp.json()
        configured_set = set(configured_event_keys)
        selected_events = [ev for ev in events_data if ev.get("key") in configured_set]
        missing_event_keys = [key for key in configured_event_keys if not any(ev.get("key") == key for ev in selected_events)]
        now = utcnow()
        with tx() as conn:
            for ev in selected_events:
                conn.execute(
                    """
                    INSERT INTO events (event_key, name, city, venue, start_date, end_date, status, official, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(event_key) DO UPDATE SET
                      name=excluded.name, city=excluded.city, venue=excluded.venue,
                      start_date=excluded.start_date, end_date=excluded.end_date,
                      status=excluded.status, updated_at=excluded.updated_at
                    """,
                    (
                        ev["key"], ev.get("name", ""), ev.get("city"), ev.get("venue"),
                        ev.get("start_date"), ev.get("end_date"),
                        "unknown", 1, now,
                    ),
                )
        detail_results = []
        if include_details:
            # The yearly event list only contains event metadata. Hydrate only
            # configured events so the app stays focused on the user's schedule.
            candidates = rows(
                """
                SELECT e.event_key, e.start_date
                FROM events e
                WHERE e.event_key IN ({placeholders})
                  AND (
                    NOT EXISTS (SELECT 1 FROM matches m WHERE m.event_key = e.event_key)
                    OR NOT EXISTS (SELECT 1 FROM event_teams et WHERE et.event_key = e.event_key)
                  )
                ORDER BY COALESCE(e.start_date, '') DESC
                LIMIT ?
                """.format(placeholders=",".join("?" for _ in configured_event_keys)),
                (*configured_event_keys, max(1, min(int(detail_limit or 20), 100))),
            )
            for event in candidates:
                detail = sync_tba_event_detail(event["event_key"])
                detail_results.append(detail)
        result = {
            "ok": True,
            "events": len(selected_events),
            "available_events": len(events_data),
            "configured_events": len(configured_event_keys),
            "missing_event_keys": missing_event_keys,
            "year": year,
            "details_synced": sum(1 for item in detail_results if item.get("ok")),
            "teams": sum(int(item.get("teams") or 0) for item in detail_results if item.get("ok")),
            "matches": sum(int(item.get("matches") or 0) for item in detail_results if item.get("ok")),
            "synced_at": now,
        }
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
    try:
        teams_resp = _tba_get(f"/event/{event_key}/teams/simple", auth_key)
        matches_resp = _tba_get(f"/event/{event_key}/matches/simple", auth_key)
        teams_data = teams_resp.json() if teams_resp.status_code == 200 else []
        matches_data = matches_resp.json() if matches_resp.status_code == 200 else []

        with tx() as conn:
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
                scheduled_time = match.get("time") or match.get("predicted_time")
                red_score = alliances.get("red", {}).get("score")
                blue_score = alliances.get("blue", {}).get("score")
                played = red_score is not None and red_score >= 0
                conn.execute(
                    """
                    INSERT INTO matches
                      (match_key, event_key, comp_level, set_number, match_number,
                       scheduled_time, actual_time, red_score, blue_score, status, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(match_key) DO UPDATE SET
                      red_score=excluded.red_score, blue_score=excluded.blue_score,
                      actual_time=excluded.actual_time, status=excluded.status, updated_at=excluded.updated_at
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
                        now,
                    ),
                )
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
