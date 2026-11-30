"""Phase-1 robot-identity solver.

Track identity today is a per-track guess from the initial vertical-order prior.
Identity SWITCHES (recovery re-matches, same-color crossings, respawns) are real
but invisible. This module treats each alliance's three track slots as a small
constraint problem: cut every track at the events that touch it, gather weighted
evidence per segment, and run a Viterbi max over the sequence of events to pick
the most-supported assignment of slots to teams — allowing identity to *flip* at
a boundary only when the evidence justifies paying that boundary's risk cost.

State space per alliance: permutations mapping the 3 slots (stations 1..3) to the
3 team keys. With <=6 states and a few dozen events, everything is milliseconds.

Scoring is deliberately simple, monotonic, and tunable rather than a calibrated
probability model:
  * Evidence: a state earns +weight once for each evidence row whose team
    matches its assignment at that segment's midpoint.
  * Transitions: staying identity-stable across an event scores a bonus that
    shrinks linearly toward ~0 as risk rises; flipping the event's participants
    scores 0. So a flip NEVER wins on risk alone — it needs evidence — but a
    high-risk boundary needs only a sliver of it (and its small margin still
    lands it in needs_review).
"""
from __future__ import annotations

import math
from bisect import bisect_right
from itertools import permutations

from .db import dumps, loads, tx, utcnow

OPENING_LINEUP_SECONDS = 15.0


def opening_lineup(conn, job_id: str) -> list[dict]:
    """Return the first segment of each physical track observed during the opening."""
    return conn.execute(
        """
        SELECT s.segment_id, t.track_id, t.alliance, t.station, s.team_key,
               s.start_frame, s.end_frame, MIN(p.video_ts) AS video_ts,
               e.team_key AS manual_team_key
        FROM tracks t
        JOIN track_segments s ON s.segment_id = (
            SELECT segment_id FROM track_segments
            WHERE track_id = t.track_id ORDER BY start_frame, segment_id LIMIT 1
        )
        JOIN track_points p ON p.track_id = t.track_id
          AND p.frame_index BETWEEN s.start_frame AND s.end_frame
        LEFT JOIN identity_evidence e ON e.job_id = t.job_id
          AND e.segment_id = s.segment_id AND e.source = 'manual'
        WHERE t.job_id = ? AND t.ignored = 0
          AND COALESCE(p.match_ts, p.video_ts) >= 0
          AND COALESCE(p.match_ts, p.video_ts) < ?
        GROUP BY s.segment_id
        ORDER BY t.alliance DESC, t.station
        """,
        (job_id, OPENING_LINEUP_SECONDS),
    ).fetchall()

# Below this per-event flip margin (best path minus best alternative-choice path),
# the assignment at that event is ambiguous and gets flagged for human review.
MARGIN_THRESHOLD = 2.0

# stability bonus for a zero-risk boundary; keeps transition scores on a
# comparable scale to evidence weights (prior ~0.5, manual ~50).
_STABLE_BONUS = 1.0
# risk is clamped below 1 in transition scoring so staying always strictly
# beats flipping when evidence is tied — the tracker's association remains
# the best guess absent evidence, even at a maximum-risk boundary.
_MAX_EFFECTIVE_RISK = 0.99

# Slot labels are ALWAYS within-alliance stations 1..3 (tids 1-6 normalize via
# _slot_of), for both alliances: events' `slots` from _load_events, evidence
# map_json slots, and the solver's state keys all live in this one slot space.
# Alliances are separated by their `alliance` field, never by slot value.
_SLOTS = [1, 2, 3]

# Review clustering: raw events within this time gap (per alliance) are ONE
# physical scuffle and collapse into a single review cluster. Measured on real
# footage: 57 needs_review events → ~14 clusters at a 2.5s gap.
CLUSTER_GAP_SECONDS = 2.5
# A segment is a "strong anchor" (bounds a cluster's downstream impact) when a
# human pinned it or the solver is already confident. Matches evidence.py's
# _TRUSTED_CONF so impact and template-trust agree on what "settled" means.
_ANCHOR_CONF = 0.75


def _slot_of(tid: int) -> int:
    return ((tid - 1) % 3) + 1


def _tid_from_full(full_id: str) -> int:
    return int(full_id.rsplit("_", 1)[1])


def _transition_bonus(risk: float, changed: bool) -> float:
    """Score for crossing an event boundary.

    Flipping never beats staying on its own: risk only LOWERS the cost of a
    flip, it can't make one preferable with zero supporting evidence. The
    stable bonus shrinks linearly toward ~0 as risk → 1 (clamped just below,
    see _MAX_EFFECTIVE_RISK), so a max-risk boundary needs only a sliver of
    evidence to flip — and its margin stays small, keeping it in needs_review.
    """
    if changed:
        return 0.0
    risk = max(0.0, min(_MAX_EFFECTIVE_RISK, risk))
    return _STABLE_BONUS * (1.0 - risk)


def _changed_slots(a: tuple, b: tuple, slots: list[int]) -> set[int]:
    return {slots[i] for i in range(len(slots)) if a[i] != b[i]}


REFERENCE_EVIDENCE = "reference_detector"


def solve_job(job_id: str, *, conn=None) -> dict:
    """Solve identity for a job and persist segment teams + event margins.

    Returns a summary dict. No-op-friendly: if a job has no team list for an
    alliance, that alliance's segments are left unassigned.
    """
    if conn is None:
        with tx() as transaction:
            return solve_job(job_id, conn=transaction)

    now = utcnow()
    summary = {"segments_assigned": 0, "events_flagged": 0, "alliances": []}
    teams_by_alliance = _load_teams(conn, job_id)
    segments = _load_segments(conn, job_id)
    events = _load_events(conn, job_id)
    evidence = _load_evidence(conn, job_id)
    event_evidence = _load_event_evidence(conn, job_id)

    for alliance in ("red", "blue"):
        teams = teams_by_alliance.get(alliance, [])
        segs = [s for s in segments if s["alliance"] == alliance]
        evs = [e for e in events if e["alliance"] == alliance]
        # evidence rows only score against this alliance's states, so filter
        # here rather than relying on slot values (identical for both).
        evd = [
            r for r in evidence
            if r["_seg"] is not None
            and ("red" if r["_seg"]["tid"] <= 3 else "blue") == alliance
        ]
        if not teams or not segs:
            continue
        pins = {row["segment_id"]: row["team_key"] for row in evd
                if row["source"] == "manual" and row["team_key"] in teams}
        if pins:
            evd = [row for row in evd if row["source"] != REFERENCE_EVIDENCE]
        evd = [row for row in evd if row["source"] != "bumper" or row["segment_id"] not in pins]
        result = _solve_alliance(_SLOTS, teams, segs, evs, _weight_bumper_evidence(evd, teams), event_evidence)
        # Other segments can still pull a pinned assignment off its team.
        if any(row["source"] == "bumper" for row in evd) and any(
            result["seg_team"][segment][0] != team for segment, team in pins.items()
        ):
            without_bumpers = [row for row in evd if row["source"] != "bumper"]
            result = _solve_alliance(_SLOTS, teams, segs, evs, without_bumpers, event_evidence)
        summary["alliances"].append(alliance)
        for seg in segs:
            team, conf = result["seg_team"].get(seg["segment_id"], (None, None))
            conn.execute(
                "UPDATE track_segments SET team_key = ?, confidence = ?, updated_at = ? WHERE segment_id = ?",
                (team, conf, now, seg["segment_id"]),
            )
            if team is not None:
                summary["segments_assigned"] += 1
        for ev in evs:
            margin = result["event_margin"].get(ev["event_id"])
            chosen = result["event_chosen"].get(ev["event_id"])
            status = ev["status"]
            if status in ("auto", "needs_review") and margin is not None:
                status = "needs_review" if margin < MARGIN_THRESHOLD else "auto"
                if status == "needs_review":
                    summary["events_flagged"] += 1
            conn.execute(
                "UPDATE track_events SET margin = ?, chosen_json = ?, status = ?, updated_at = ? WHERE event_id = ?",
                (margin, dumps(chosen) if chosen is not None else None, status, now, ev["event_id"]),
            )

    _update_track_majority(conn, job_id, now)
    _build_clusters(conn, job_id, now)
    return summary


def _weight_bumper_evidence(evidence: list[dict], teams: list[str]) -> list[dict]:
    """Keep short bursts of blurry reads from outweighing sustained evidence."""
    bumpers = [row for row in evidence if row["source"] == "bumper" and row["team_key"] in teams]
    if not any(row["contrast"] for row in bumpers):
        return evidence

    # With evidence for two different teams, the remaining roster spot can
    # be inferred. Station order is too speculative to steer that inference.
    ignore_stations = len({row["team_key"] for row in bumpers}) >= 2
    weighted = []
    for row in evidence:
        if row["source"] == "prior" and ignore_stations:
            continue
        if row["source"] == "bumper" and row["contrast"]:
            # Nearby frames often repeat the same optical error. Taper short
            # spans, and cap fallback votes below a regular clear read (4).
            span = min(row["span_seconds"], 15)
            weight = min(row["weight"], 1.0, max(0.15, 0.5 * (span / 10) ** 2))
            row = {**row, "weight": weight}
        weighted.append(row)
    return weighted


def _event_evidence_bonus(prev_state, post_state, ev_rows) -> float:
    """Extra transition score from event-linked pairing evidence.

    Each row's map is {post_slot: pre_slot}; the state pair earns the row's
    weight when the transition realizes exactly that pairing — i.e. the identity
    now occupying each post-slot is the one that occupied the mapped pre-slot.
    An identity map (post==pre) therefore rewards staying stable; a swap map
    rewards the corresponding swap. Only added to transitions the participation
    constraint already allows, so it never conjures an impossible flip.
    """
    if not ev_rows:
        return 0.0
    total = 0.0
    for row in ev_rows:
        m = row["map"]
        if m and all(post_state.get(k) == prev_state.get(v) for k, v in m.items()):
            total += row["weight"]
    return total


def _solve_alliance(slots, teams, segments, events, evidence, event_evidence=None):
    """Viterbi over an alliance's event timeline.

    States are permutations assigning teams to slots (padded with None when
    fewer than 3 teams). Nodes of the trellis are the spans between consecutive
    events; evidence accrues within a span, transition bonuses at each boundary.
    """
    event_evidence = event_evidence or {}
    states = _states(slots, teams)  # list of dict slot->team
    n_states = len(states)
    events = sorted(events, key=lambda e: (e["frame_start"], e["event_id"]))

    boundaries = [e["frame_start"] for e in events]
    segment_span = {
        seg["segment_id"]: bisect_right(boundaries, (seg["start_frame"] + seg["end_frame"]) / 2)
        for seg in segments
    }
    span_scores = [[0.0] * n_states for _ in range(len(events) + 1)]
    for row in evidence:
        span = segment_span.get(row["segment_id"])
        if span is None:
            continue
        slot = _slot_of(row["_seg"]["tid"])
        # An unrelated event must not duplicate the evidence on this slot.
        for s, state in enumerate(states):
            if state[slot] == row["team_key"]:
                span_scores[span][s] += row["weight"]

    state_values = [_tup(state, slots) for state in states]
    changes = [[_changed_slots(before, after, slots) for after in state_values] for before in state_values]
    transitions = []
    for event in events:
        participants = set(event["slots"])
        rows = event_evidence.get(event["event_id"], [])
        transitions.append([
            [(_transition_bonus(event["risk"], bool(changes[p][s])), _event_evidence_bonus(states[p], states[s], rows))
             if changes[p][s] <= participants else (-math.inf, 0.0) for s in range(n_states)]
            for p in range(n_states)
        ])

    # forward Viterbi
    # score[i][s] = best total up to and including span i in state s
    score = [[0.0] * n_states for _ in span_scores]
    back = [[0] * n_states for _ in span_scores]
    score[0] = span_scores[0].copy()
    for i in range(1, len(span_scores)):
        transition = transitions[i - 1]
        for s in range(n_states):
            best_prev, best_val = 0, -math.inf
            for p in range(n_states):
                continuity, pairing = transition[p][s]
                val = score[i - 1][p] + continuity + pairing
                if val > best_val:
                    best_val, best_prev = val, p
            score[i][s] = (best_val if best_val > -math.inf else 0.0) + span_scores[i][s]
            back[i][s] = best_prev

    # best final state → backtrack the path
    last = len(span_scores) - 1
    best_final = max(range(n_states), key=lambda s: score[last][s])
    best_score = score[last][best_final]
    path = [0] * len(span_scores)
    path[last] = best_final
    for i in range(last, 0, -1):
        path[i - 1] = back[i][path[i]]

    # The best path through any given state is its best prefix plus its best
    # suffix. Reuse that result across all constrained event-margin queries.
    suffix = [[0.0] * n_states for _ in span_scores]
    for i in range(last - 1, -1, -1):
        future = [weight + remaining for weight, remaining in zip(span_scores[i + 1], suffix[i + 1])]
        suffix[i] = [max(continuity + pairing + value for (continuity, pairing), value in zip(row, future))
                     for row in transitions[i]]

    # per-segment team from the span its midpoint falls in
    seg_team = {}
    for seg in segments:
        idx = segment_span[seg["segment_id"]]
        team = states[path[idx]].get(_slot_of(seg["tid"]))
        seg_team[seg["segment_id"]] = (team, None)

    # per-event margin: best_score minus the best path forced to assign the
    # event's participating slots DIFFERENTLY than the chosen path does just
    # after the event. A small margin ⇒ the flip/no-flip decision was close.
    #
    # Single-participant events (zero-candidate recoveries; spawns while the
    # other two slots are live) intentionally get margin=None and stay 'auto':
    # a permutation can never change one slot alone, so no flip can land at the
    # boundary — the assignment there is forced by exclusivity and there is
    # genuinely nothing to review. (Without this skip, the constrained rerun
    # would still find a whole-path re-labeling and report its cost, wrongly
    # flagging unreviewable events.) Multi-robot ambiguity always arrives as a
    # multi-participant event: recoveries list their candidates.
    event_margin, event_chosen = {}, {}
    for k, ev in enumerate(events):
        i = k + 1  # span index after this event
        event_chosen[ev["event_id"]] = state_values[path[i]]
        if len(ev["slots"]) < 2:
            event_margin[ev["event_id"]] = None
            continue
        participants = set(ev["slots"])
        best_alt = max((score[i][s] + suffix[i][s] for s in range(n_states) if changes[path[i]][s] & participants),
                       default=-math.inf)
        event_margin[ev["event_id"]] = round(best_score - best_alt, 4) if best_alt > -math.inf else None

    # confidence: squashed margin of the segment's own ADJACENT boundaries only.
    #
    # A segment was cut out of its track at the events that touch it; _save_identity
    # cuts at each event's frame_start, so segment i spans [cut_i, cut_{i+1} - 1]
    # (the last segment ends at the track's end_frame). Hence an event bounds THIS
    # segment iff its frame_start equals the segment's start_frame (it opened the
    # segment) or its end_frame + 1 (it closed it). Only these adjacent boundaries
    # can flip the segment's identity, so only their margins should shape its
    # confidence — a distant same-slot event says nothing about this segment.
    #
    # Boundaries that cannot flip contribute nothing: margin=None events (single-
    # participant, where a permutation can't change one slot alone) and the track's
    # own start/end (no event there at all). A segment with no flippable adjacent
    # boundary is forced by exclusivity and is as good as the tracker's raw guess
    # over a clean run — confidence 0.95.
    for seg in segments:
        team, _ = seg_team[seg["segment_id"]]
        slot = _slot_of(seg["tid"])
        adjacent_margins = [
            event_margin[e["event_id"]]
            for e in events
            if slot in e["slots"]
            and (e["frame_start"] == seg["start_frame"] or e["frame_start"] == seg["end_frame"] + 1)
            and event_margin[e["event_id"]] is not None
        ]
        conf = _confidence(min(adjacent_margins)) if adjacent_margins else 0.95
        seg_team[seg["segment_id"]] = (team, conf)

    return {"seg_team": seg_team, "event_margin": event_margin, "event_chosen": event_chosen}


def _confidence(margin: float) -> float:
    """Squash a score margin into 0..1. Logistic, tunable."""
    return round(1.0 / (1.0 + math.exp(-(margin) / 4.0)), 4)


def _states(slots, teams):
    """Permutations assigning teams to slots (None-padded to slot count)."""
    padded = list(teams) + [None] * (len(slots) - len(teams))
    seen, out = set(), []
    for perm in permutations(padded, len(slots)):
        if perm in seen:
            continue
        seen.add(perm)
        out.append({slots[i]: perm[i] for i in range(len(slots))})
    return out


def _tup(state: dict, slots: list[int]) -> tuple:
    return tuple(state[s] for s in slots)


# ---- DB loaders ----------------------------------------------------------

def _load_teams(conn, job_id):
    row = conn.execute("SELECT match_key FROM inference_jobs WHERE job_id = ?", (job_id,)).fetchone()
    match_key = row["match_key"] if row else None
    if not match_key:
        # fall back to a match_key recorded on the job's tracks
        trow = conn.execute(
            "SELECT match_key FROM tracks WHERE job_id = ? AND match_key IS NOT NULL LIMIT 1", (job_id,)
        ).fetchone()
        match_key = trow["match_key"] if trow else None
    out: dict[str, list[str]] = {}
    if not match_key:
        return out
    for r in conn.execute(
        "SELECT alliance, station, team_key FROM match_alliances WHERE match_key = ? ORDER BY alliance, station",
        (match_key,),
    ).fetchall():
        out.setdefault(r["alliance"], []).append(r["team_key"])
    return out


def _load_segments(conn, job_id):
    out = []
    for r in conn.execute(
        "SELECT segment_id, track_id, start_frame, end_frame FROM track_segments WHERE job_id = ?", (job_id,)
    ).fetchall():
        tid = _tid_from_full(r["track_id"])
        out.append({
            **r,
            "tid": tid,
            "alliance": "red" if tid <= 3 else "blue",
        })
    return out


def _load_events(conn, job_id):
    out = []
    for r in conn.execute(
        "SELECT event_id, event_type, frame_start, frame_end, video_ts_start, video_ts_end,"
        " track_ids_json, risk, status"
        " FROM track_events WHERE job_id = ?",
        (job_id,),
    ).fetchall():
        tids = loads(r["track_ids_json"], []) or []
        alliance = "red" if tids and tids[0] <= 3 else "blue"
        frame_start = r["frame_start"] if r["frame_start"] is not None else 0
        out.append({
            "event_id": r["event_id"],
            "event_type": r["event_type"],
            "frame_start": frame_start,
            "frame_end": r["frame_end"] if r["frame_end"] is not None else frame_start,
            "video_ts_start": r["video_ts_start"],
            "video_ts_end": r["video_ts_end"],
            "track_ids": tids,
            "risk": r["risk"] or 0.0,
            "status": r["status"],
            "slots": sorted({_slot_of(t) for t in tids}),
            "alliance": alliance,
        })
    return out


def _load_evidence(conn, job_id):
    seg_by_id = {
        r["segment_id"]: {
            "segment_id": r["segment_id"], "track_id": r["track_id"],
            "start_frame": r["start_frame"], "end_frame": r["end_frame"],
            "tid": _tid_from_full(r["track_id"]),
        }
        for r in conn.execute(
            "SELECT segment_id, track_id, start_frame, end_frame FROM track_segments WHERE job_id = ?",
            (job_id,),
        ).fetchall()
    }
    out = []
    for r in conn.execute(
        "SELECT segment_id, team_key, source, weight, details_json FROM identity_evidence WHERE job_id = ?", (job_id,)
    ).fetchall():
        details = loads(r["details_json"], {}) if r["source"] == "bumper" else {}
        contrast = isinstance(details, dict) and details.get("contrast") is True
        span = details.get("span_seconds") if contrast else None
        out.append({
            "segment_id": r["segment_id"],
            "team_key": r["team_key"],
            "source": r["source"],
            "weight": r["weight"] or 0.0,
            "contrast": contrast,
            "span_seconds": span if isinstance(span, (int, float)) and math.isfinite(span) and span >= 0 else 0.0,
            "_seg": seg_by_id.get(r["segment_id"]),
        })
    return out


def _load_event_evidence(conn, job_id):
    """event_id -> list of {map: {post_slot:int -> pre_slot:int}, weight}."""
    out: dict[str, list[dict]] = {}
    for r in conn.execute(
        "SELECT event_id, map_json, weight FROM identity_event_evidence WHERE job_id = ?", (job_id,)
    ).fetchall():
        raw = loads(r["map_json"], {}) or {}
        try:
            m = {int(k): int(v) for k, v in raw.items()}
        except (TypeError, ValueError):
            continue
        out.setdefault(r["event_id"], []).append({"map": m, "weight": r["weight"] or 0.0})
    return out


def _job_fps(conn, job_id: str, fallback: float = 30.0) -> float:
    row = conn.execute(
        "SELECT params_json FROM inference_jobs WHERE job_id = ?", (job_id,)
    ).fetchone()
    params = loads(row["params_json"], {}) if row else {}
    fps = (params or {}).get("source_fps")
    try:
        fps = float(fps)
    except (TypeError, ValueError):
        fps = 0.0
    return fps if fps and fps > 0 else fallback


def _build_clusters(conn, job_id: str, now: str) -> None:
    """Group raw events into review clusters (delete+rebuild for this job).

    Raw events are untouched — they still define segment cuts and Viterbi
    boundaries. Clusters are the unit the review queue and review actions act on:
    per alliance, events sorted by time start a new cluster whenever the gap to
    the previous event exceeds CLUSTER_GAP_SECONDS. A tight scuffle that emitted
    many events becomes ONE cluster.

    Status: 'needs_review' if any member event needs review, else 'auto'. A
    cluster is 'resolved' once its members are settled (every flippable member's
    margin >= MARGIN_THRESHOLD, or every participant's post-cluster segment is
    manually pinned) — so a pin collapses its cluster naturally. Carry-over:
    terminal statuses ('resolved'/'dismissed') from a prior cluster whose
    event_ids overlap this one (same alliance) win, so a user's answer survives
    re-solves that otherwise recompute the cluster from scratch.

    Impact ranks the queue by how much downstream data hangs on the answer:
    seconds, summed over participants, from the cluster's end until each track's
    next strong anchor (a manually pinned or confidence>=_ANCHOR_CONF segment) or
    match end. rank orders needs_review clusters first, then by impact scaled up
    when the margin is thin (ambiguous + consequential = top of the queue).
    """
    fps = _job_fps(conn, job_id)

    prior = [
        {
            "alliance": r["alliance"],
            "status": r["status"],
            "event_ids": set(loads(r["event_ids_json"], []) or []),
        }
        for r in conn.execute(
            "SELECT alliance, status, event_ids_json FROM review_clusters WHERE job_id = ?",
            (job_id,),
        ).fetchall()
    ]
    conn.execute("DELETE FROM review_clusters WHERE job_id = ?", (job_id,))

    events = [
        {
            "event_id": r["event_id"],
            "frame_start": r["frame_start"] if r["frame_start"] is not None else 0,
            "frame_end": r["frame_end"] if r["frame_end"] is not None
            else (r["frame_start"] if r["frame_start"] is not None else 0),
            "video_ts_start": r["video_ts_start"],
            "video_ts_end": r["video_ts_end"],
            "track_ids": loads(r["track_ids_json"], []) or [],
            "risk": r["risk"] or 0.0,
            "margin": r["margin"],
            "status": r["status"],
        }
        for r in conn.execute(
            "SELECT event_id, frame_start, frame_end, video_ts_start, video_ts_end,"
            " track_ids_json, risk, margin, status FROM track_events WHERE job_id = ?",
            (job_id,),
        ).fetchall()
    ]
    if not events:
        return

    # segments per local track id, plus manual-pin and end-of-match anchors
    segs_by_tid: dict[int, list[dict]] = {}
    match_end = 0
    for r in conn.execute(
        "SELECT segment_id, track_id, start_frame, end_frame, confidence"
        " FROM track_segments WHERE job_id = ?",
        (job_id,),
    ).fetchall():
        tid = _tid_from_full(r["track_id"])
        segs_by_tid.setdefault(tid, []).append({
            "segment_id": r["segment_id"],
            "start_frame": r["start_frame"] if r["start_frame"] is not None else 0,
            "end_frame": r["end_frame"] if r["end_frame"] is not None else 0,
            "confidence": r["confidence"],
        })
        match_end = max(match_end, r["end_frame"] or 0)
    for tid in segs_by_tid:
        segs_by_tid[tid].sort(key=lambda s: s["start_frame"])
    match_end = max(match_end, max(e["frame_end"] for e in events))
    manual_segs = {
        r["segment_id"]
        for r in conn.execute(
            "SELECT DISTINCT segment_id FROM identity_evidence"
            " WHERE job_id = ? AND source = 'manual'",
            (job_id,),
        ).fetchall()
    }

    def ts_start(e):
        return e["video_ts_start"] if e["video_ts_start"] is not None else e["frame_start"] / fps

    def ts_end(e):
        return e["video_ts_end"] if e["video_ts_end"] is not None else e["frame_end"] / fps

    def alliance_of_event(e):
        t = e["track_ids"]
        return "red" if t and t[0] <= 3 else "blue"

    def is_strong(seg):
        return seg["segment_id"] in manual_segs or (
            seg["confidence"] is not None and seg["confidence"] >= _ANCHOR_CONF
        )

    def post_segment(tid, frame_end):
        """The segment a participant continues into after the cluster."""
        segs = segs_by_tid.get(tid, [])
        for seg in segs:
            if seg["end_frame"] >= frame_end:
                return seg
        return segs[-1] if segs else None

    def impact_seconds(track_ids, frame_end):
        total = 0.0
        for tid in track_ids:
            anchor = match_end
            for seg in segs_by_tid.get(tid, []):
                if seg["start_frame"] >= frame_end and is_strong(seg):
                    anchor = seg["start_frame"]
                    break
            total += max(0.0, (anchor - frame_end) / fps)
        return total

    # group per alliance, in time order
    built: list[dict] = []
    seq = 0
    for alliance in ("red", "blue"):
        evs = sorted(
            (e for e in events if alliance_of_event(e) == alliance),
            key=lambda e: (ts_start(e), e["frame_start"], e["event_id"]),
        )
        groups: list[list[dict]] = []
        for e in evs:
            if groups and ts_start(e) - ts_end(groups[-1][-1]) <= CLUSTER_GAP_SECONDS:
                groups[-1].append(e)
            else:
                groups.append([e])
        for group in groups:
            event_ids = [e["event_id"] for e in group]
            track_ids = sorted({t for e in group for t in e["track_ids"]})
            frame_start = min(e["frame_start"] for e in group)
            frame_end = max(e["frame_end"] for e in group)
            margins = [e["margin"] for e in group if e["margin"] is not None]
            margin = min(margins) if margins else None
            any_nr = any(e["status"] == "needs_review" for e in group)

            # resolution: all flippable members settled, or all post-segments pinned
            margin_ok = bool(margins) and all(m >= MARGIN_THRESHOLD for m in margins)
            manual_ok = bool(track_ids) and all(
                (ps := post_segment(t, frame_end)) is not None
                and ps["segment_id"] in manual_segs
                for t in track_ids
            )
            resolved = margin_ok or manual_ok

            # carry over a terminal status from the best-overlapping prior cluster
            eid_set = set(event_ids)
            prev = max(
                (p for p in prior if p["alliance"] == alliance and p["event_ids"] & eid_set),
                key=lambda p: len(p["event_ids"] & eid_set),
                default=None,
            )
            prev_status = prev["status"] if prev else None
            if prev_status == "dismissed":
                status = "dismissed"
            elif prev_status == "resolved":
                status = "resolved"
            elif resolved and (any_nr or prev_status == "needs_review"):
                status = "resolved"
            else:
                status = "needs_review" if any_nr else "auto"

            built.append({
                "cluster_id": f"{job_id}_cl{seq}",
                "alliance": alliance,
                "frame_start": frame_start,
                "frame_end": frame_end,
                "video_ts_start": min(
                    (e["video_ts_start"] for e in group if e["video_ts_start"] is not None),
                    default=None,
                ),
                "video_ts_end": max(
                    (e["video_ts_end"] for e in group if e["video_ts_end"] is not None),
                    default=None,
                ),
                "track_ids": track_ids,
                "risk": max(e["risk"] for e in group),
                "margin": margin,
                "impact": round(impact_seconds(track_ids, frame_end), 3),
                "status": status,
                "event_ids": event_ids,
            })
            seq += 1

    # rank the whole job's queue: needs_review first, then consequential-and-thin
    def rank_key(c):
        margin_norm = min(1.0, c["margin"] / MARGIN_THRESHOLD) if c["margin"] is not None else 0.0
        return (c["status"] == "needs_review", c["impact"] * max(0.05, 1.0 - margin_norm))

    for rank, c in enumerate(sorted(built, key=rank_key, reverse=True), start=1):
        conn.execute(
            """
            INSERT INTO review_clusters
              (cluster_id, job_id, alliance, frame_start, frame_end, video_ts_start,
               video_ts_end, track_ids_json, risk, margin, impact, rank, status,
               event_ids_json, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                c["cluster_id"], job_id, c["alliance"], c["frame_start"], c["frame_end"],
                c["video_ts_start"], c["video_ts_end"], dumps(c["track_ids"]), c["risk"],
                c["margin"], c["impact"], rank, c["status"], dumps(c["event_ids"]), now, now,
            ),
        )


def _update_track_majority(conn, job_id, now):
    """Backfill each track with the team covering most of its points."""
    counts = conn.execute(
        """
        SELECT s.track_id, s.team_key, COUNT(p.frame_index) AS point_count,
               MIN(s.start_frame) AS first_frame
        FROM track_segments s
        LEFT JOIN track_points p
          ON p.track_id = s.track_id
         AND p.frame_index BETWEEN s.start_frame AND s.end_frame
        WHERE s.job_id = ? AND s.team_key IS NOT NULL
        GROUP BY s.track_id, s.team_key
        ORDER BY s.track_id, point_count DESC, first_frame
        """,
        (job_id,),
    ).fetchall()
    majority_by_track = {}
    for count in counts:
        majority_by_track.setdefault(count["track_id"], count["team_key"])
    conn.executemany(
        "UPDATE tracks SET team_key = ?, updated_at = ? WHERE track_id = ?",
        [(team, now, track_id) for track_id, team in majority_by_track.items()],
    )
