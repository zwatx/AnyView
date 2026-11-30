"""Phase-3 evidence pass: appearance and motion cues for identity resolution.

The Phase-1 solver only ever saw the vertical-order prior plus any manual pins.
This module adds two cheap, image-derived evidence sources and re-solves:

  * Appearance (segment -> team): build one HSV colour template per team from
    its TRUSTED segments, then score each LOW-confidence segment against the
    same-alliance templates. A confident, well-separated match becomes a small
    `identity_evidence` row (source='appearance').
  * Motion (event -> pairing): for each flagged event, re-track the physical
    robots across the boundary with CSRT and record which pre-event slot each
    post-event slot actually continues — an `identity_event_evidence` map.
  * Bumper (segment -> team): for the optional bumper model, corroborate the
    team number across several crops of an interval.

Appearance, review crops and digits share a forward decode. Each has a crop
budget. Motion decoding uses bounded windows around flagged events.
"""
from __future__ import annotations

import re
import shutil
import sqlite3
import time
from collections import Counter, defaultdict
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np

from .bumper_digits import (
    MIN_CONSENSUS_SECONDS,
    read_bumper_segments,
    read_opening_bumpers,
    read_tight_bumpers,
    save_lineup_suggestions,
    valid_roster,
)
from .config import settings
from .db import dumps, loads, one, rows, tx, utcnow
from .identity import OPENING_LINEUP_SECONDS, opening_lineup, solve_job

# --- tunables ---------------------------------------------------------------
_TRUSTED_CONF = 0.75          # segment confidence at/above this is a template source
_LOWCONF = 0.6                # segment confidence below this gets appearance-scored
_MIN_SEG_SECONDS = 1.0        # skip appearance on segments shorter than this
                              # (also the floor for densified nr-cluster segments)
_MIN_TRUSTED_SECONDS = 3.0    # a team's trusted footage must total this to seed a template
_MIN_LONG_SEG_SECONDS = 8.0   # a single uninterrupted segment this long is trustworthy on its own
_TEMPLATE_CROPS = 12          # crops sampled per team template
_QUERY_CROPS = 5              # crops sampled per scored segment (compute-bounded)
_MIN_BOX = 24                 # px; skip bounding boxes smaller than this
_BODY_FRACTION = 0.70         # top fraction of the bbox (bumpers live at the bottom)
_APPEARANCE_MARGIN = 0.05     # min Bhattacharyya gap between best and 2nd-best team
# appearance weight = min(_APP_WEIGHT_CAP, _APP_WEIGHT_SCALE * margin); documented
# so a clear colour separation lands a few priors' worth of pull but never rivals
# a manual pin (weight 50). Cap stays 3.0: a 5.0 cap was measured on real footage
# and INCREASED within-alliance ambiguity (16 vs 14 needs_review clusters) —
# same-alliance robots share bumper colour, so HSV separation saturates and a
# heavier cap only amplifies template noise. Densification (which segments get
# scored) helps; heavier per-row weight does not.
_APP_WEIGHT_SCALE = 15.0
_APP_WEIGHT_CAP = 3.0

_MAX_MOTION_EVENTS = 12       # cap flagged events processed per job
_MOTION_STRIDE = 4            # CSRT update stride within a window (~15Hz at 60fps)
# CSRT compute (not decode) dominates the motion pass on 1080p60 footage
# (~26ms/update); running it on half-res frames is ~3-4x faster and the
# pairing is still gated by _MOTION_MIN_QUALITY, so unreliable re-tracks are
# dropped exactly as before.
_MOTION_SCALE = 0.5
_MOTION_MIN_QUALITY = 0.4     # below this, the pairing is untrustworthy — emit nothing
_RECOVERY_MAX_GAP_SECONDS = 5.0  # CSRT drifts over longer gaps — skip recovery events
# motion weight = round(_MOTION_WEIGHT_SCALE * quality, 2); quality in 0..1 so a
# perfect re-track is worth a strong (but not manual-dominating) push.
_MOTION_WEIGHT_SCALE = 4.0

_CSRT_INSTALL_HINT = (
    "OpenCV CSRT tracking is unavailable. Install the single declared "
    "opencv-contrib-python-headless package (and remove opencv-python)."
)

_HIST_BINS = [16, 8]          # H, S bins
_HIST_RANGES = [0, 180, 0, 256]

# --- crop-assisted review tunables ------------------------------------------
# Broadcast bumper digits are 12-26px — unreadable by OCR but easily legible to
# a human in a zoomed crop. The crop pass writes small JPEGs the review UI shows
# inline so a person answers each flagged event in ~2s instead of scrubbing.
_CROP_MARGIN = 0.15           # bbox padding on each side before clamping
_CROP_MIN_H = 140             # px; crops shorter than this are upscaled (no downscale)...
_CROP_UPSCALE = 2             # ...by this factor (cubic) so digits stay legible
_CROP_JPEG_QUALITY = 85       # higher fidelity than the old motion/appearance crops
_CROP_SIDE_SECONDS = 4.0      # per cluster participant: the window before frame_start
                              # and after frame_end to sample crops from
_CROPS_PER_SIDE = 3           # up to this many crops per participant per side, spread
                              # across the window (largest bbox per time bucket)
_LINEUP_MIN_CONF = 0.5        # prefer points at/above this confidence for the lineup
_MAX_CROPS = 600              # hard cap; over budget, needs_review clusters win (by rank)
_DIGIT_MIN_CONF = 0.5
_DIGIT_SEGMENTS = 100
_OPENING_DIGIT_SEGMENTS = 24
_DIGIT_CROPS_PER_SEGMENT = 5
_CONTRAST_MIN_CONF = 0.35
_CONTRAST_CROPS_PER_SEGMENT = 10
_DIGIT_WEIGHT = 4.0

# Filename convention (LOAD-BEARING — the classifier label export parses tid+frame
# out of these names; see export_labeled_crops). Cluster crops name their cluster,
# the participating track, the source frame, and whether the crop is from before
# the cluster start or after the cluster end. Lineup crops name the track and
# frame. `__` separates fields so a single-underscore cluster_id never collides
# with the delimiters.
_CLUSTER_CROP_RE = re.compile(r"^cl__(?P<cid>.+?)__t(?P<tid>\d+)__f(?P<frame>\d+)__(?P<pos>pre|post)\.jpg$")
_LINEUP_CROP_RE = re.compile(r"^lineup_t(?P<tid>\d+)_f(?P<frame>\d+)\.jpg$")


def _slot_of(tid: int) -> int:
    return ((tid - 1) % 3) + 1


def _alliance_of(tid: int) -> str:
    return "red" if tid <= 3 else "blue"


def _csrt_factory():
    """Return the CSRT constructor exposed by the installed contrib wheel.

    OpenCV has moved contrib trackers between the top-level and ``legacy``
    namespaces across releases. Supporting both keeps the evidence pass usable
    across the declared 4.x range, while returning ``None`` lets orchestration
    skip only motion evidence when an environment has the wrong wheel.
    """
    factory = getattr(cv2, "TrackerCSRT_create", None)
    if callable(factory):
        return factory
    legacy = getattr(cv2, "legacy", None)
    factory = getattr(legacy, "TrackerCSRT_create", None) if legacy is not None else None
    return factory if callable(factory) else None


def _new_csrt_tracker():
    factory = _csrt_factory()
    if factory is None:
        raise RuntimeError(_CSRT_INSTALL_HINT)
    return factory()


def _tid_from_full(full_id: str) -> int:
    return int(full_id.rsplit("_", 1)[1])


def _retry_locked(fn, attempts: int = 3, base_delay: float = 0.5):
    """Run fn(), retrying transient sqlite 'database is locked' errors.

    The evidence pass runs right after job finalize, when other writers (live
    capture, the API) may briefly hold the DB. Backoff 0.5/1/2s across up to
    `attempts` retries; a still-locked DB or any other OperationalError
    propagates normally.
    """
    for attempt in range(attempts + 1):
        try:
            return fn()
        except sqlite3.OperationalError as exc:
            if "locked" not in str(exc).lower() or attempt == attempts:
                raise
            time.sleep(base_delay * (2 ** attempt))


# --- image helpers ----------------------------------------------------------

def _body_crop(frame: np.ndarray, bbox) -> np.ndarray | None:
    """Return the top _BODY_FRACTION of a clamped bbox, or None if too small."""
    if frame is None or not bbox or len(bbox) != 4:
        return None
    h, w = frame.shape[:2]
    x1 = max(0, int(bbox[0]))
    y1 = max(0, int(bbox[1]))
    x2 = min(w, int(bbox[2]))
    y2 = min(h, int(bbox[3]))
    if x2 - x1 < _MIN_BOX or y2 - y1 < _MIN_BOX:
        return None
    box = frame[y1:y2, x1:x2]
    top = box[: max(1, int(_BODY_FRACTION * box.shape[0]))]
    return top if top.size else None


def _histogram(crop: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, _HIST_BINS, _HIST_RANGES)
    cv2.normalize(hist, hist, alpha=1.0, beta=0.0, norm_type=cv2.NORM_L1)
    return hist


def _read_frame(cap: cv2.VideoCapture, frame_index: int) -> np.ndarray | None:
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, frame_index))
    ok, frame = cap.read()
    return frame if ok else None


class _ForwardReader:
    """Sequential-forward frame access for scattered target frames.

    cap.set(CAP_PROP_POS_FRAMES) on H.264 re-decodes from the previous keyframe
    (~87ms per seek on 1080p60), so per-frame random seeks turn a few hundred
    crops into minutes. Instead: callers request frames in ASCENDING order and
    we grab() forward frame-by-frame (a grab decodes but skips the costly
    retrieve/convert), seeking only for large forward jumps where skipping past
    a keyframe is cheaper than grabbing through it. Break-even: one seek costs
    roughly a keyframe-gap of decode (~60 frames / ~1s on broadcast H.264), so
    jumps longer than ~1s seek and shorter ones grab through. `frames` counts
    every frame actually decoded (each grab and each read).
    """

    def __init__(self, cap: cv2.VideoCapture, fps: float, jump_seconds: float = 1.0) -> None:
        self.cap = cap
        self.jump = max(1, int((fps or 30.0) * jump_seconds))
        self.pos = -1  # index of the last decoded frame
        self.frames = 0

    def read_at(self, frame_index: int) -> np.ndarray | None:
        if frame_index <= self.pos or frame_index - self.pos > self.jump:
            # backwards (callers sort, so this is a safety net) or a long jump
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, frame_index))
            self.pos = frame_index - 1
        while self.pos < frame_index - 1:
            if not self.cap.grab():
                return None
            self.pos += 1
            self.frames += 1
        ok, frame = self.cap.read()
        if not ok:
            return None
        self.pos = frame_index
        self.frames += 1
        return frame


def _to_rect(bbox, shape) -> tuple[int, int, int, int] | None:
    """Convert an xyxy bbox to a clamped (x, y, w, h) CSRT init rect."""
    if not bbox or len(bbox) != 4:
        return None
    h, w = shape[:2]
    x1 = max(0, int(bbox[0]))
    y1 = max(0, int(bbox[1]))
    x2 = min(w, int(bbox[2]))
    y2 = min(h, int(bbox[3]))
    if x2 - x1 < 4 or y2 - y1 < 4:
        return None
    return (x1, y1, x2 - x1, y2 - y1)


def _rect_to_xyxy(rect) -> tuple[float, float, float, float]:
    x, y, w, h = rect
    return (x, y, x + w, y + h)


def _shrink(frame: np.ndarray) -> np.ndarray:
    """Downscale a frame for CSRT (see _MOTION_SCALE)."""
    if _MOTION_SCALE == 1.0:
        return frame
    return cv2.resize(frame, None, fx=_MOTION_SCALE, fy=_MOTION_SCALE, interpolation=cv2.INTER_AREA)


def _scale_bbox(bbox, s: float) -> list[float]:
    return [v * s for v in bbox]


def _iou(a, b) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    denom = area_a + area_b - inter
    return inter / denom if denom > 0 else 0.0


# --- data loading -----------------------------------------------------------

def _load_points(job_id: str) -> dict[str, list[tuple[int, list]]]:
    """full track_id -> [(frame_index, bbox_xyxy), ...] ordered by frame."""
    out: dict[str, list[tuple[int, list]]] = defaultdict(list)
    for r in rows(
        "SELECT tp.track_id AS track_id, tp.frame_index AS frame_index, tp.bbox_json AS bbox_json"
        " FROM track_points tp JOIN tracks t ON t.track_id = tp.track_id"
        " WHERE t.job_id = ? ORDER BY tp.frame_index",
        (job_id,),
    ):
        out[r["track_id"]].append((r["frame_index"], loads(r["bbox_json"], []) or []))
    return out


def _bbox_before(points: list[tuple[int, list]], frame: int) -> list | None:
    """Last recorded bbox at or before `frame`."""
    best = None
    for fi, bbox in points:
        if fi <= frame:
            best = bbox
        else:
            break
    return best


def _bbox_near(points: list[tuple[int, list]], frame: int) -> list | None:
    """bbox of the point nearest `frame`."""
    if not points:
        return None
    return min(points, key=lambda p: abs(p[0] - frame))[1]


def _sample(items: list, limit: int) -> list:
    if len(items) <= limit:
        return items
    step = len(items) / limit
    return [items[int(i * step)] for i in range(limit)]


# --- appearance pass --------------------------------------------------------
# Split into plan (pick templates/queries, collect wanted frames) and finish
# (score histograms, write rows) so the DECODE lives in the shared sweep
# (_decode_sweep) alongside the review-crop writes — one traversal serves both.

def _appearance_plan(
    job_id, segments, points_by_track, manual_segs, fps, densify_tids=None, *, manual_templates_only=False,
) -> dict | None:
    """Decide templates/queries and collect frame->crop requests for the shared
    sweep. Returns None when there is nothing to score (no decode needed).

    Query segments (the ones scored against team templates) are the union of:
      * low-confidence segments (confidence < _LOWCONF) — the original set; and
      * DENSIFICATION: any segment >= _MIN_SEG_SECONDS whose track participates in
        a needs_review cluster (`densify_tids`), regardless of confidence, so a
        clear colour separation can auto-resolve a flagged cluster.
    Manually pinned segments are always skipped — their identity is already
    ground truth, so scoring them wastes decode budget.

    For bumper jobs, seed templates only from manual pins so an initial
    assignment cannot generate its own evidence against the digit reader.
    """
    densify_tids = densify_tids or set()
    min_len = _MIN_SEG_SECONDS * fps
    trusted_by_team: dict[str, list[dict]] = defaultdict(list)
    all_by_team: dict[str, list[dict]] = defaultdict(list)
    team_alliance: dict[str, str] = {}
    lowconf: list[dict] = []
    for seg in segments:
        conf = seg["confidence"]
        team = seg["team_key"]
        tid = _tid_from_full(seg["track_id"])
        if team:
            all_by_team[team].append(seg)
            team_alliance[team] = _alliance_of(tid)
        is_trusted = seg["segment_id"] in manual_segs or (
            not manual_templates_only and conf is not None and conf >= _TRUSTED_CONF
        )
        if is_trusted and team:
            trusted_by_team[team].append(seg)
        if seg["segment_id"] in manual_segs:
            continue
        long_enough = (seg["end_frame"] - seg["start_frame"]) >= min_len
        is_low = conf is not None and conf < _LOWCONF and long_enough
        is_densify = long_enough and tid in densify_tids
        if is_low or is_densify:
            lowconf.append(seg)

    def _seg_seconds(seg) -> float:
        return (seg["end_frame"] - seg["start_frame"]) / fps if fps else 0.0

    # Pick the template source segments per team.
    #   * Trusted route: segments at/above _TRUSTED_CONF (or manually pinned) are
    #     reliable identity anchors, but only worth a template if they total
    #     enough footage — a fraction of a second of "trusted" frames is too
    #     little colour to build a stable HSV template from.
    #   * Fallback: when a team has NO trusted segment at all (the evidence-
    #     starvation case), one long uninterrupted track is its own trust signal
    #     — the tracker held a single identity for >= _MIN_LONG_SEG_SECONDS with
    #     no risk event cutting it, strong evidence it is one robot. A team with
    #     some-but-too-little trusted footage does NOT fall back: its short
    #     trusted spans are the best we have, and they didn't clear the bar.
    template_segs: dict[str, list[dict]] = {}
    for team in team_alliance:
        trusted = trusted_by_team.get(team, [])
        if trusted:
            if sum(_seg_seconds(s) for s in trusted) >= _MIN_TRUSTED_SECONDS:
                template_segs[team] = trusted
        elif not manual_templates_only:
            longest = max(all_by_team[team], key=_seg_seconds, default=None)
            if longest is not None and _seg_seconds(longest) >= _MIN_LONG_SEG_SECONDS:
                template_segs[team] = [longest]

    if not lowconf or len(template_segs) < 2:
        return None

    def seg_points(seg):
        return [
            (fi, bbox)
            for (fi, bbox) in points_by_track.get(seg["track_id"], [])
            if seg["start_frame"] <= fi <= seg["end_frame"]
        ]

    # a query segment is only worth decoding when its alliance can field >= 2
    # candidate templates (template validity is confirmed after decode)
    tmpl_teams: dict[str, list[str]] = defaultdict(list)
    for team in template_segs:
        tmpl_teams[team_alliance[team]].append(team)

    # collect EVERY wanted crop (templates + queries) up front, then decode in
    # ONE forward pass sorted by frame — see _ForwardReader for why.
    requests: dict[int, list[tuple[tuple, list]]] = defaultdict(list)
    for team, segs in template_segs.items():
        pts = [pt for seg in segs for pt in seg_points(seg)]
        for fi, bbox in _sample(pts, _TEMPLATE_CROPS):
            requests[fi].append((("tmpl", team), bbox))
    queries: list[dict] = []
    for seg in lowconf:
        alliance = _alliance_of(_tid_from_full(seg["track_id"]))
        if len(tmpl_teams.get(alliance, [])) < 2:
            continue
        for fi, bbox in _sample(seg_points(seg), _QUERY_CROPS):
            requests[fi].append((("query", seg["segment_id"]), bbox))
        queries.append(seg)

    if not queries:
        return None

    return {"requests": requests, "queries": queries,
            "template_segs": template_segs, "team_alliance": team_alliance}


def _appearance_finish(plan, hists, job_id, now) -> int:
    """Score the sweep's histograms against team templates and write
    identity_evidence rows. Returns rows written."""
    template_segs = plan["template_segs"]
    team_alliance = plan["team_alliance"]
    queries = plan["queries"]

    def mean_hist(key):
        h = hists.get(key)
        return np.mean(h, axis=0) if h else None

    templates: dict[str, np.ndarray] = {}
    for team in template_segs:
        tmpl = mean_hist(("tmpl", team))
        if tmpl is not None:
            templates[team] = tmpl

    if len(templates) < 2:
        return 0

    out_rows = []
    for seg in queries:
        alliance = _alliance_of(_tid_from_full(seg["track_id"]))
        cand = [t for t in templates if team_alliance.get(t) == alliance]
        if len(cand) < 2:
            continue
        query = mean_hist(("query", seg["segment_id"]))
        if query is None:
            continue
        dists = {
            t: float(cv2.compareHist(query, templates[t], cv2.HISTCMP_BHATTACHARYYA))
            for t in cand
        }
        ordered = sorted(dists.items(), key=lambda kv: kv[1])
        best_team, best = ordered[0]
        margin = ordered[1][1] - best
        if margin < _APPEARANCE_MARGIN:
            continue  # "can't tell" is a valid answer
        weight = round(min(_APP_WEIGHT_CAP, _APP_WEIGHT_SCALE * margin), 2)
        out_rows.append((
            f"{job_id}_app_{uuid4().hex[:8]}", job_id, seg["segment_id"], best_team, weight,
            dumps({"distances": {t: round(d, 4) for t, d in dists.items()},
                   "best": best_team, "margin": round(margin, 4)}),
            now,
        ))

    if out_rows:
        def _write():
            with tx() as conn:
                conn.executemany(
                    "INSERT INTO identity_evidence"
                    " (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)"
                    " VALUES (?, ?, ?, ?, 'appearance', ?, ?, ?)",
                    out_rows,
                )
        _retry_locked(_write)
    return len(out_rows)


# --- motion pass ------------------------------------------------------------

def _conflict_pairing(cap, job_id, ev, points_by_track, fps) -> dict:
    """Return {'map': {post_slot: pre_slot} | None, 'frames': N, ...}.

    map is None when the re-track is unreliable (a tracker lost lock, the final
    match is not a clean bijection, or quality < threshold); 'frames' always
    reports how many frames this window actually decoded.
    """
    fps_i = max(1, int(round(fps)))
    ws = max(0, ev["frame_start"] - fps_i)
    we = ev["frame_end"] + fps_i
    tids = [t for t in ev["track_ids"] if f"{job_id}_{t}" in points_by_track]
    if len(tids) < 2:
        return {"map": None, "frames": 0}

    frame = _read_frame(cap, ws)
    if frame is None:
        return {"map": None, "frames": 0}
    frames = 1
    small = _shrink(frame)  # CSRT state lives in downscaled space

    trackers: dict[int, dict] = {}
    for tid in tids:
        bbox = _bbox_before(points_by_track[f"{job_id}_{tid}"], ws)
        rect = _to_rect(_scale_bbox(bbox, _MOTION_SCALE) if bbox else None, small.shape)
        if rect is None:
            return {"map": None, "frames": frames}
        tr = _new_csrt_tracker()
        tr.init(small, rect)
        trackers[tid] = {"tr": tr, "box": _rect_to_xyxy(rect), "updates": 0, "ok": 0}

    fi = ws
    while fi < we:
        if not cap.grab():  # grab decodes; retrieve/convert only on stride frames
            break
        fi += 1
        frames += 1
        if (fi - ws) % _MOTION_STRIDE != 0:
            continue
        ok, frame = cap.retrieve()
        if not ok:
            break
        small = _shrink(frame)
        for st in trackers.values():
            st["updates"] += 1
            ok2, rect = st["tr"].update(small)
            if not ok2:
                # A failed re-track cannot supply a bijection. The next
                # event seeks independently, so this window can end here.
                return {"map": None, "frames": frames}
            st["ok"] += 1
            st["box"] = _rect_to_xyxy(rect)

    # match each CSRT box (pre identity, scaled back to full-res) to whichever
    # participant track it landed on
    post_boxes = {tid: _bbox_near(points_by_track[f"{job_id}_{tid}"], we) for tid in tids}
    mapping: dict[int, int] = {}          # post_slot -> pre_slot
    ious: dict[str, float] = {}
    used_post: set[int] = set()
    for src in tids:
        src_box = _scale_bbox(trackers[src]["box"], 1.0 / _MOTION_SCALE)
        best_dst, best_iou = None, 0.0
        for dst in tids:
            if dst in used_post:
                continue
            box = post_boxes.get(dst)
            if not box:
                continue
            iou = _iou(src_box, box)
            if iou > best_iou:
                best_iou, best_dst = iou, dst
        if best_dst is None or best_iou <= 0:
            return {"map": None, "frames": frames}
        used_post.add(best_dst)
        mapping[_slot_of(best_dst)] = _slot_of(src)
        ious[f"{src}->{best_dst}"] = round(best_iou, 3)

    if len(mapping) != len(tids):  # not a clean bijection
        return {"map": None, "frames": frames}
    total_updates = sum(st["updates"] for st in trackers.values())
    total_ok = sum(st["ok"] for st in trackers.values())
    track_frac = (total_ok / total_updates) if total_updates else 0.0
    mean_iou = float(np.mean(list(ious.values()))) if ious else 0.0
    quality = track_frac * mean_iou
    if quality < _MOTION_MIN_QUALITY:
        return {"map": None, "frames": frames}
    return {"map": mapping, "quality": round(quality, 3),
            "details": {"ious": ious, "track_frac": round(track_frac, 3)}, "frames": frames}


def _recovery_pairing(cap, job_id, ev, points_by_track, fps) -> dict:
    """Return {'map': ... | None, 'frames': N, ...}; see _conflict_pairing."""
    details = ev["details"]
    gap = int(details.get("gap_frames") or 0)
    if fps and gap > _RECOVERY_MAX_GAP_SECONDS * fps:
        return {"map": None, "frames": 0}  # CSRT drifts over long gaps
    if not ev["track_ids"]:
        return {"map": None, "frames": 0}
    # track_ids lists ALL participants (recovered + same-color candidates); the
    # recovered track itself is named in details. Fall back to the sole
    # participant for legacy single-participant rows.
    rec_tid = details.get("recovered") or ev["track_ids"][0]
    rec_full = f"{job_id}_{rec_tid}"
    if rec_full not in points_by_track:
        return {"map": None, "frames": 0}
    candidates = [c for c in (details.get("candidates") or []) if f"{job_id}_{c}" in points_by_track]
    fps_i = max(1, int(round(fps)))
    ws = max(0, ev["frame_start"] - gap - fps_i // 2)
    we = ev["frame_start"] + fps_i // 2

    frame = _read_frame(cap, ws)
    if frame is None:
        return {"map": None, "frames": 0}
    frames = 1
    small = _shrink(frame)  # CSRT state lives in downscaled space
    pre_bbox = _bbox_before(points_by_track[rec_full], ws)
    rect = _to_rect(_scale_bbox(pre_bbox, _MOTION_SCALE) if pre_bbox else None, small.shape)
    if rect is None:
        return {"map": None, "frames": frames}
    tr = _new_csrt_tracker()
    tr.init(small, rect)
    box = _rect_to_xyxy(rect)
    updates = ok = 0

    fi = ws
    while fi < we:
        if not cap.grab():  # grab decodes; retrieve/convert only on stride frames
            break
        fi += 1
        frames += 1
        if (fi - ws) % _MOTION_STRIDE != 0:
            continue
        ok_read, frame = cap.retrieve()
        if not ok_read:
            break
        updates += 1
        ok2, rect = tr.update(_shrink(frame))
        if not ok2:
            return {"map": None, "frames": frames}
        ok += 1
        box = _rect_to_xyxy(rect)

    # who did the pre-gap identity actually land on at the re-match frame?
    box = _scale_bbox(box, 1.0 / _MOTION_SCALE)  # back to full-res for IoU
    landing = [rec_tid] + candidates
    rematch = ev["frame_start"]
    ious = {}
    best_tid, best_iou = None, 0.0
    for tid in landing:
        cand_box = _bbox_near(points_by_track[f"{job_id}_{tid}"], rematch)
        if not cand_box:
            continue
        iou = _iou(box, cand_box)
        ious[tid] = round(iou, 3)
        if iou > best_iou:
            best_iou, best_tid = iou, tid
    if best_tid is None or best_iou <= 0:
        return {"map": None, "frames": frames}
    track_frac = (ok / updates) if updates else 0.0
    quality = track_frac * best_iou
    if quality < _MOTION_MIN_QUALITY:
        return {"map": None, "frames": frames}

    if best_tid == rec_tid:
        mapping = {_slot_of(rec_tid): _slot_of(rec_tid)}  # tracker was right — no swap
    else:
        mapping = {_slot_of(best_tid): _slot_of(rec_tid), _slot_of(rec_tid): _slot_of(best_tid)}
    return {"map": mapping, "quality": round(quality, 3),
            "details": {"ious": {str(k): v for k, v in ious.items()},
                        "landed_on": best_tid, "track_frac": round(track_frac, 3)},
            "frames": frames}


def _motion_pass(cap, job_id, events, points_by_track, fps, now) -> dict:
    frames_read = 0
    processed = 0
    out_rows = []
    for ev in events:
        if ev["event_type"] == "conflict":
            result = _conflict_pairing(cap, job_id, ev, points_by_track, fps)
        elif ev["event_type"] == "recovery":
            result = _recovery_pairing(cap, job_id, ev, points_by_track, fps)
        else:
            continue  # spawn: nothing to track from
        processed += 1
        frames_read += result["frames"]
        if result["map"] is None:
            continue
        weight = round(_MOTION_WEIGHT_SCALE * result["quality"], 2)
        out_rows.append((
            f"{ev['event_id']}_motion", job_id, ev["event_id"], dumps(result["map"]), weight,
            dumps({"quality": result["quality"], **result["details"]}), now,
        ))
    # write AFTER all video work so the transaction is short, and retry it —
    # transient 'database is locked' from a concurrent writer must not void
    # minutes of re-tracking
    if out_rows:
        def _write():
            with tx() as conn:
                conn.executemany(
                    "INSERT INTO identity_event_evidence"
                    " (evidence_id, job_id, event_id, map_json, source, weight, details_json, created_at)"
                    " VALUES (?, ?, ?, ?, 'motion', ?, ?, ?)",
                    out_rows,
                )
        _retry_locked(_write)
    return {"written": len(out_rows), "frames": frames_read, "events": processed}


# --- crop pass --------------------------------------------------------------

def _crop_dir(job_id: str) -> Path:
    return settings.output_dir / f"{job_id}_crops"


def _padded_crop(frame: np.ndarray, bbox, margin: float) -> np.ndarray | None:
    if frame is None or not bbox or len(bbox) != 4:
        return None
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = bbox
    bw = x2 - x1
    bh = y2 - y1
    if bw <= 1 or bh <= 1:
        return None
    mx = bw * margin
    my = bh * margin
    cx1 = max(0, int(x1 - mx))
    cy1 = max(0, int(y1 - my))
    cx2 = min(w, int(x2 + mx))
    cy2 = min(h, int(y2 + my))
    if cx2 - cx1 < 2 or cy2 - cy1 < 2:
        return None
    return frame[cy1:cy2, cx1:cx2]


def _extract_crop(frame: np.ndarray, bbox) -> np.ndarray | None:
    """Encode a padded, clamped bbox crop to a JPEG buffer (upscaled if small)."""
    crop = _padded_crop(frame, bbox, _CROP_MARGIN)
    if crop is None:
        return None
    if crop.shape[0] < _CROP_MIN_H:
        crop = cv2.resize(crop, None, fx=_CROP_UPSCALE, fy=_CROP_UPSCALE, interpolation=cv2.INTER_CUBIC)
    ok, buf = cv2.imencode(".jpg", crop, [int(cv2.IMWRITE_JPEG_QUALITY), _CROP_JPEG_QUALITY])
    return buf if ok else None


def _tight_digit_crop(frame, bbox):
    if not bbox or len(bbox) != 4:
        return None
    x0, y0, x1, y1 = bbox
    a, b, c, d = (max(0, round(value)) for value in (x0, y0, x1, y1 + .12 * (y1 - y0)))
    crop = frame[b:d, a:c]
    return crop if crop.shape[0] >= 20 and crop.shape[1] >= 64 else None


def _spread_largest(points: list[tuple[int, list]], lo: int, hi: int, k: int):
    """Up to k (frame, bbox) picks spread across [lo, hi): the largest bbox in
    each of k equal time buckets. Empty buckets are skipped, so a robot only
    briefly present in the window yields fewer than k crops. Points are assumed
    sorted by frame."""
    if hi <= lo or k <= 0:
        return []
    span = (hi - lo) / k
    out = []
    for i in range(k):
        blo = lo + i * span
        bhi = (hi + 1) if i == k - 1 else lo + (i + 1) * span
        best = None
        best_area = -1.0
        for fi, bbox in points:
            if fi < blo:
                continue
            if fi >= bhi:
                break
            if not bbox or len(bbox) != 4:
                continue
            area = max(0.0, bbox[2] - bbox[0]) * max(0.0, bbox[3] - bbox[1])
            if area > best_area:
                best_area = area
                best = (fi, bbox)
        if best is not None:
            out.append(best)
    return out


def _crop_plan(job_id, clusters, points_by_track, fps, *, read_digits=False, reset_crops=True) -> dict:
    """Select and name robot crops for the review UI (no decoding here).

    Per review CLUSTER (statuses shift after pins, so all clusters, not just
    flagged) and each participating track, plan up to _CROPS_PER_SIDE crops in the
    _CROP_SIDE_SECONDS window BEFORE cluster start and up to _CROPS_PER_SIDE in the
    window AFTER cluster end (largest bbox per time bucket, absent robots skipped).
    Per track, also plan one starting-lineup crop from the opening seconds. The
    returned frame->writes map is merged into the appearance pass's forward sweep
    (_decode_sweep), so ONE traversal serves both consumers — no second sweep, no
    random per-crop seeks.

    Idempotent: the job's crop dir is cleared at the top. Over _MAX_CROPS,
    needs_review clusters are kept first (by rank); the rest are logged.
    """
    crop_dir = _crop_dir(job_id)
    if reset_crops and crop_dir.exists():
        shutil.rmtree(crop_dir, ignore_errors=True)
    crop_dir.mkdir(parents=True, exist_ok=True)

    side = max(1, int(round(_CROP_SIDE_SECONDS * fps)))
    requests: dict[int, list[tuple[str, list]]] = defaultdict(list)
    digit_requests = defaultdict(list)

    # lineup crops: largest confident box per track in the opening window
    lineup_pts: dict[int, list[tuple[int, list, float, float]]] = defaultdict(list)
    for r in rows(
        "SELECT tp.track_id AS track_id, tp.frame_index AS frame_index,"
        " tp.bbox_json AS bbox_json, tp.confidence AS confidence, tp.video_ts"
        " FROM track_points tp JOIN tracks t ON t.track_id = tp.track_id"
        " WHERE t.job_id = ? AND t.ignored = 0"
        " AND COALESCE(tp.match_ts, tp.video_ts) >= 0 AND COALESCE(tp.match_ts, tp.video_ts) < ?"
        " AND tp.frame_index <= COALESCE(("
        "   SELECT end_frame FROM track_segments s WHERE s.track_id = tp.track_id"
        "   ORDER BY s.start_frame, s.segment_id LIMIT 1"
        " ), tp.frame_index) ORDER BY tp.frame_index",
        (job_id, OPENING_LINEUP_SECONDS),
    ):
        tid = _tid_from_full(r["track_id"])
        bbox = loads(r["bbox_json"], []) or []
        if bbox and len(bbox) == 4:
            lineup_pts[tid].append((r["frame_index"], bbox, r["confidence"] or 0.0, r["video_ts"]))
    for tid, pts in lineup_pts.items():
        clear = [(f, b) for f, b, c, _ in pts if c >= _LINEUP_MIN_CONF]
        pool = clear or [(f, b) for f, b, _, _ in pts]
        if not pool:
            continue
        fi, bbox = max(pool, key=lambda p: (p[1][2] - p[1][0]) * (p[1][3] - p[1][1]))
        requests[fi].append((f"lineup_t{tid}_f{fi}.jpg", bbox))
        if read_digits:
            timestamps = {f: timestamp for f, _, _, timestamp in pts}
            # Up to one legible-looking crop per third of the opening track.
            picks = _spread_largest(pool, pool[0][0], pool[-1][0], 3) or [(fi, bbox)]
            for frame, box in picks:
                digit_requests[frame].append((f"{job_id}_{tid}", _alliance_of(tid), timestamps[frame], box))

    # cluster crops in priority order (needs_review first, then rank), budget-capped
    ordered = sorted(clusters, key=lambda c: (c["status"] != "needs_review", c.get("rank") or 1_000_000))
    planned = 0
    skipped_clusters = 0
    for cl in ordered:
        cid = cl["cluster_id"]
        fs = cl["frame_start"]
        fe = cl["frame_end"]
        cl_reqs: list[tuple[str, list]] = []
        for tid in cl["track_ids"]:
            pts = points_by_track.get(f"{job_id}_{tid}")
            if not pts:
                continue
            for pos, picks in (("pre", _spread_largest(pts, fs - side, fs, _CROPS_PER_SIDE)),
                               ("post", _spread_largest(pts, fe, fe + side, _CROPS_PER_SIDE))):
                for fi, bbox in picks:
                    cl_reqs.append((f"cl__{cid}__t{tid}__f{fi}__{pos}.jpg", bbox))
        if not cl_reqs:
            continue
        if planned + len(cl_reqs) > _MAX_CROPS:
            skipped_clusters += 1
            continue
        planned += len(cl_reqs)
        for fname, bbox in cl_reqs:
            # frame is the middle field: cl__{cid}__t{tid}__f{frame}__{pos}.jpg
            fi = int(fname.rsplit("__f", 1)[1].split("__", 1)[0])
            requests[fi].append((fname, bbox))

    if skipped_clusters:
        _log(job_id, "info", f"Evidence pass: crop budget {_MAX_CROPS} reached, skipped {skipped_clusters} clusters")

    return {"dir": crop_dir, "requests": requests, "digit_requests": digit_requests, "skipped": skipped_clusters}


def _latest_track_point(conn, job_id: str) -> int | None:
    return conn.execute(
        "SELECT MAX(p.id) AS latest FROM track_points p JOIN tracks t ON p.track_id = t.track_id"
        " WHERE t.job_id = ? AND t.ignored = 0",
        (job_id,),
    ).fetchone()["latest"]


def _segment_digit_plan(
    job_id: str, fps: float, *, contrast=False, opening_only=False, exclude=(),
) -> tuple[int | None, dict]:
    """Plan spread-out crops. The fallback also samples the opening segments."""
    with tx() as conn:
        generation = _latest_track_point(conn, job_id)
        opening = [] if contrast else [row["segment_id"] for row in opening_lineup(conn, job_id)]
        excluded = (*opening, *exclude) or ("",)
        placeholders = ", ".join("?" for _ in excluded)
        min_seconds = MIN_CONSENSUS_SECONDS if contrast else 0.7
        min_conf = _CONTRAST_MIN_CONF if contrast else _DIGIT_MIN_CONF
        points = conn.execute(
            f"""
            WITH opening_bounds AS (
                SELECT MAX(p.frame_index) AS end_frame
                FROM track_points p JOIN tracks t ON t.track_id = p.track_id
                WHERE t.job_id = ? AND t.ignored = 0
                  AND COALESCE(p.match_ts, p.video_ts) >= 0
                  AND COALESCE(p.match_ts, p.video_ts) < ?
            ), candidates AS (
                SELECT s.segment_id, s.track_id, s.start_frame, s.end_frame, t.alliance
                FROM track_segments s JOIN tracks t ON s.track_id = t.track_id
                WHERE s.job_id = ? AND t.ignored = 0 AND s.end_frame - s.start_frame >= ?
                  AND s.segment_id NOT IN ({placeholders})
                  AND (NOT ? OR s.start_frame <= (SELECT end_frame FROM opening_bounds))
                ORDER BY s.end_frame - s.start_frame DESC, s.segment_id
                LIMIT ?
            )
            SELECT s.segment_id, s.start_frame, s.end_frame, s.alliance,
                   p.frame_index, p.video_ts, p.bbox_json
            FROM candidates s JOIN track_points p ON s.track_id = p.track_id
                 AND p.frame_index BETWEEN s.start_frame AND s.end_frame
            WHERE p.confidence >= ?
              AND (NOT ? OR COALESCE(p.match_ts, p.video_ts) BETWEEN 0 AND ?)
            ORDER BY s.segment_id, p.frame_index
            """,
            (job_id, OPENING_LINEUP_SECONDS, job_id, round(fps * min_seconds),
             *excluded, opening_only, _OPENING_DIGIT_SEGMENTS if opening_only else _DIGIT_SEGMENTS,
             min_conf, opening_only, OPENING_LINEUP_SECONDS),
        ).fetchall()
    requests = defaultdict(list)
    by_segment = defaultdict(list)
    for point in points:
        if point["alliance"] in ("red", "blue"):
            by_segment[point["segment_id"]].append(point)
    for segment, samples in by_segment.items():
        interval = samples[0]
        boxes = [(p["frame_index"], loads(p["bbox_json"], [])) for p in samples]
        timestamps = {p["frame_index"]: p["video_ts"] for p in samples}
        seconds = (interval["end_frame"] - interval["start_frame"]) / fps
        count = (min(_CONTRAST_CROPS_PER_SEGMENT, max(_DIGIT_CROPS_PER_SEGMENT, round(seconds)))
                 if contrast else _DIGIT_CROPS_PER_SEGMENT)
        end_frame = boxes[-1][0] if opening_only else interval["end_frame"]
        for frame, box in _spread_largest(boxes, interval["start_frame"], end_frame, count):
            requests[frame].append((segment, interval["alliance"], timestamps[frame], box))
    return generation, requests


def _decode_sweep(cap, fps, app_requests, crop_plan, segment_requests, contrast_requests, opening_requests) -> dict:
    """Decode appearance, review images, and digit crops in source frame order."""
    hists: dict[tuple, list] = defaultdict(list)
    written = 0
    digit_crops = []
    segment_crops = []
    contrast_crops = []
    opening_crops = []
    tight_lineup = []
    tight_segments = []
    digit_requests = crop_plan["digit_requests"]
    wanted = sorted(set(app_requests) | set(crop_plan["requests"]) | set(digit_requests)
                    | set(segment_requests) | set(contrast_requests) | set(opening_requests))
    reader = _ForwardReader(cap, fps)
    crop_dir = crop_plan["dir"]
    for fi in wanted:
        frame = reader.read_at(fi)
        if frame is None:
            continue
        for key, bbox in app_requests.get(fi, ()):
            crop = _body_crop(frame, bbox)
            if crop is not None:
                hists[key].append(_histogram(crop))
        for fname, bbox in crop_plan["requests"].get(fi, ()):
            buf = _extract_crop(frame, bbox)
            if buf is None:
                continue
            try:
                (crop_dir / fname).write_bytes(buf.tobytes())
                written += 1
            except OSError:
                pass
        for requests, crops, margin in ((digit_requests, digit_crops, 0.25), (segment_requests, segment_crops, 0.25),
                                        (contrast_requests, contrast_crops, 0.15), (opening_requests, opening_crops, 0.25)):
            for key, alliance, timestamp, bbox in requests.get(fi, ()):
                crop = _padded_crop(frame, bbox, margin)
                if crop is not None:
                    crops.append((key, alliance, timestamp, crop.copy()))
        for requests, crops in ((digit_requests, tight_lineup), (segment_requests, tight_segments)):
            for key, alliance, timestamp, bbox in requests.get(fi, ()):
                tight = _tight_digit_crop(frame, bbox)
                if tight is not None:
                    crops.append((key, alliance, timestamp, tight.copy()))
    return {"hists": hists, "crops_written": written, "frames": reader.frames,
            "digit_crops": digit_crops, "segment_crops": segment_crops, "contrast_crops": contrast_crops,
            "opening_crops": opening_crops, "tight_lineup": tight_lineup, "tight_segments": tight_segments}


def _replace_bumper_evidence(
    job_id: str, generation: int | None, readings: dict, now: str, *,
    review_needed: bool, opening_hints: dict | None = None,
) -> int:
    suggestion_error = None
    with tx() as conn:
        # A retry or replacement can reuse segment ids. Point ids are
        # monotonic across track generations in the same database.
        if generation is not None and _latest_track_point(conn, job_id) != generation:
            if review_needed:
                solve_job(job_id, conn=conn)
            return 0
        if opening_hints is not None:
            try:
                save_lineup_suggestions(job_id, opening_hints)
            except OSError as error:
                suggestion_error = error
        if opening_hints:
            opening_reads = {}
            for row in opening_lineup(conn, job_id):
                hint = opening_hints.get(row["track_id"])
                segment = row["segment_id"]
                if (hint and hint["reads"] >= 2
                        and hint.get("span_seconds", 0) >= MIN_CONSENSUS_SECONDS
                        and (not hint.get("tight") or segment not in readings)):
                    opening_reads[segment] = {**hint, "opening": True}
            # A direct opening read is stronger than a contrast-only match.
            readings = {**opening_reads, **{segment: reading for segment, reading in readings.items()
                                           if segment not in opening_reads or not reading.get("contrast")}}
        removed = conn.execute(
            "DELETE FROM identity_evidence WHERE job_id = ? AND source = 'bumper'", (job_id,),
        ).rowcount
        conn.executemany(
            "INSERT INTO identity_evidence"
            " (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)"
            " VALUES (?, ?, ?, ?, 'bumper', ?, ?, ?)",
            [(f"{segment}_bumper", job_id, segment, reading["team_key"], _DIGIT_WEIGHT, dumps(reading), now)
             for segment, reading in readings.items()],
        )
        if readings or removed or review_needed:
            solve_job(job_id, conn=conn)
    if suggestion_error is not None:
        _log(job_id, "warn", f"Could not save lineup suggestions: {suggestion_error}")
    return len(readings)


def _parse_crop_name(name: str) -> tuple[int, int] | None:
    """Return (tid, frame) parsed from a crop filename, or None if it's neither
    a cluster nor a lineup crop."""
    m = _CLUSTER_CROP_RE.fullmatch(name) or _LINEUP_CROP_RE.fullmatch(name)
    if not m:
        return None
    return int(m.group("tid")), int(m.group("frame"))


def crops_payload(job_id: str) -> dict:
    """List the job's crop dir into the identity-view shape (one listdir).

    Returns {"clusters": {cluster_id: {tid: {"pre": [...], "post": [...]}}},
    "lineup": {tid: file}}. Missing dir → empty maps. Each pre/post list is
    ordered by source frame.
    """
    crop_dir = _crop_dir(job_id)
    if not crop_dir.exists():
        return {"clusters": {}, "lineup": {}}
    # cluster_id -> tid -> pos -> list of (frame, filename)
    by_cluster: dict[str, dict[str, dict[str, list[tuple[int, str]]]]] = {}
    lineup: dict[str, str] = {}
    for entry in crop_dir.iterdir():
        name = entry.name
        m = _CLUSTER_CROP_RE.fullmatch(name)
        if m:
            slot = by_cluster.setdefault(m.group("cid"), {}).setdefault(
                m.group("tid"), {"pre": [], "post": []}
            )
            slot[m.group("pos")].append((int(m.group("frame")), name))
            continue
        lm = _LINEUP_CROP_RE.fullmatch(name)
        if lm:
            lineup[lm.group("tid")] = name
    clusters = {
        cid: {
            tid: {pos: [n for _, n in sorted(items)] for pos, items in by_pos.items()}
            for tid, by_pos in by_tid.items()
        }
        for cid, by_tid in by_cluster.items()
    }
    return {"clusters": clusters, "lineup": lineup}


def export_labeled_crops(job_id: str) -> list[tuple[Path, str]]:
    """Executable label contract for a future bumper-number classifier.

    No new tables: the crop filename convention encodes (tid, frame), and a crop
    is a labeled training example exactly when its (tid, frame) lands inside a
    track segment the human manually pinned (an identity_evidence row
    source='manual'). The pin's team_key is the ground-truth label. Pure over the
    DB plus the crop-dir listing — the join IS the label store.
    """
    crop_dir = _crop_dir(job_id)
    if not crop_dir.exists():
        return []
    pinned: list[tuple[int, int, int, str]] = []
    for r in rows(
        "SELECT s.track_id AS track_id, s.start_frame AS start_frame,"
        " s.end_frame AS end_frame, e.team_key AS team_key"
        " FROM identity_evidence e JOIN track_segments s ON s.segment_id = e.segment_id"
        " WHERE e.job_id = ? AND e.source = 'manual' AND e.team_key IS NOT NULL",
        (job_id,),
    ):
        pinned.append((_tid_from_full(r["track_id"]), r["start_frame"], r["end_frame"], r["team_key"]))
    if not pinned:
        return []
    out: list[tuple[Path, str]] = []
    for entry in sorted(crop_dir.iterdir()):
        parsed = _parse_crop_name(entry.name)
        if parsed is None:
            continue
        tid, frame = parsed
        for ptid, start, end, team in pinned:
            if ptid == tid and start <= frame <= end:
                out.append((entry, team))
                break
    return out


# --- orchestration ----------------------------------------------------------

def _log(job_id: str, level: str, message: str) -> None:
    from .inference import append_log
    append_log(job_id, level, message)


def _resolve_video(job_id: str) -> Path | None:
    row = one("SELECT params_json FROM inference_jobs WHERE job_id = ?", (job_id,))
    if not row:
        return None
    params = loads(row["params_json"], {}) or {}
    for key in ("source_video_path", "video_path"):
        raw = params.get(key)
        if raw:
            p = Path(raw).expanduser()
            if p.exists():
                return p
    return None


def _job_fps(job_id: str, fallback: float = 30.0) -> float:
    row = one("SELECT params_json FROM inference_jobs WHERE job_id = ?", (job_id,))
    params = loads(row["params_json"], {}) if row else {}
    fps = (params or {}).get("source_fps")
    try:
        fps = float(fps)
    except (TypeError, ValueError):
        fps = 0.0
    return fps if fps and fps > 0 else fallback


def _digit_roster(job_id: str) -> dict[str, list[str]] | None:
    from .inference import BUMPER_DETECTORS

    if not settings.bumper_digit_model_path.is_file():
        return None
    teams = {"red": [], "blue": []}
    for row in rows(
        "SELECT ma.alliance, ma.team_key FROM inference_jobs j"
        " JOIN match_alliances ma ON j.match_key = ma.match_key"
        " WHERE j.job_id = ? AND j.model_id IN (?, ?) AND ma.alliance IN ('red', 'blue')"
        " ORDER BY ma.station",
        (job_id, *BUMPER_DETECTORS),
    ):
        teams[row["alliance"]].append(row["team_key"])
    return teams if valid_roster(teams) else None


def run_evidence_pass(job_id: str) -> dict:
    """Appearance + motion evidence pass, then re-solve. Compute-bounded; no-op
    fast when there is nothing to do. Returns and logs a one-line summary."""
    started = time.perf_counter()
    fps = _job_fps(job_id)
    min_len = _MIN_SEG_SECONDS * fps
    digit_roster = _digit_roster(job_id)
    if not digit_roster:
        save_lineup_suggestions(job_id, {})
    if not digit_roster and one(
        "SELECT 1 FROM identity_evidence WHERE job_id = ? AND source = 'bumper' LIMIT 1", (job_id,),
    ):
        # The reader was disabled or the roster is no longer complete. Prune
        # the old reads even if the original video is unavailable.
        _retry_locked(lambda: _replace_bumper_evidence(job_id, None, {}, utcnow(), review_needed=False))

    lowconf = one(
        "SELECT COUNT(*) AS c FROM track_segments WHERE job_id = ?"
        " AND confidence IS NOT NULL AND confidence < ? AND (end_frame - start_frame) >= ?",
        (job_id, _LOWCONF, min_len),
    )["c"]
    flagged = one(
        "SELECT COUNT(*) AS c FROM track_events WHERE job_id = ? AND status = 'needs_review'",
        (job_id,),
    )["c"]
    motion_available = _csrt_factory() is not None
    if flagged and not motion_available:
        _log(job_id, "warn", f"Motion evidence skipped: {_CSRT_INSTALL_HINT}")

    review_needed = bool(lowconf or flagged)
    if not review_needed and not digit_roster:
        summary = {"appearance": 0, "motion": 0, "crops": 0, "events": 0, "frames": 0,
                   "seconds": round(time.perf_counter() - started, 3), "skipped": "nothing to do"}
        _log(job_id, "ok", _summary_line(summary))
        return summary

    video = _resolve_video(job_id)
    if video is None:
        summary = {"appearance": 0, "motion": 0, "crops": 0, "events": 0, "frames": 0,
                   "seconds": round(time.perf_counter() - started, 3), "skipped": "no readable video"}
        _log(job_id, "warn", "Evidence pass skipped: source video not found for this job")
        return summary

    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        cap.release()
        summary = {"appearance": 0, "motion": 0, "crops": 0, "events": 0, "frames": 0,
                   "seconds": round(time.perf_counter() - started, 3), "skipped": "unreadable video"}
        _log(job_id, "warn", "Evidence pass skipped: could not open source video")
        return summary

    now = utcnow()

    # idempotent: drop this job's prior appearance/motion rows so re-runs replace
    def _clear_prior():
        with tx() as conn:
            conn.execute("DELETE FROM identity_evidence WHERE job_id = ? AND source = 'appearance'", (job_id,))
            conn.execute("DELETE FROM identity_event_evidence WHERE job_id = ? AND source = 'motion'", (job_id,))
    # review clusters are the crop + densification unit; they were rebuilt by the
    # solve that ran just before this pass. Tracks in a needs_review cluster get
    # their segments densely appearance-scored (see _appearance_plan).
    clusters = [
        {
            "cluster_id": r["cluster_id"],
            "frame_start": r["frame_start"] or 0,
            "frame_end": r["frame_end"] if r["frame_end"] is not None else (r["frame_start"] or 0),
            "track_ids": loads(r["track_ids_json"], []) or [],
            "status": r["status"],
            "rank": r["rank"],
        }
        for r in rows(
            "SELECT cluster_id, frame_start, frame_end, track_ids_json, status, rank"
            " FROM review_clusters WHERE job_id = ? ORDER BY rank",
            (job_id,),
        )
    ] if review_needed else []
    densify_tids = {
        tid for cl in clusters if cl["status"] == "needs_review" for tid in cl["track_ids"]
    }

    app_written = 0
    crops_written = 0
    digit_suggestions = 0
    hints = {}
    segment_readings = None
    digit_generation = None
    mot = {"written": 0, "frames": 0, "events": 0}
    try:
        if review_needed:
            _retry_locked(_clear_prior)
        points_by_track = _load_points(job_id) if review_needed else {}
        app_plan = None
        if lowconf or densify_tids:
            manual_segs = {
                r["segment_id"]
                for r in rows(
                    "SELECT DISTINCT segment_id FROM identity_evidence WHERE job_id = ? AND source = 'manual'",
                    (job_id,),
                )
            }
            if manual_segs or not digit_roster:
                segments = rows(
                    "SELECT segment_id, track_id, start_frame, end_frame, team_key, confidence"
                    " FROM track_segments WHERE job_id = ?",
                    (job_id,),
                )
                app_plan = _appearance_plan(
                    job_id, segments, points_by_track, manual_segs, fps, densify_tids,
                    manual_templates_only=bool(digit_roster),
                )

        segment_requests, contrast_requests, opening_requests = {}, {}, {}
        if digit_roster:
            digit_generation, segment_requests = _segment_digit_plan(job_id, fps)
            _, contrast_requests = _segment_digit_plan(job_id, fps, contrast=True)
            already_sampled = sorted({segment for crops in segment_requests.values() for segment, *_ in crops})
            _, opening_requests = _segment_digit_plan(
                job_id, fps, opening_only=True, exclude=already_sampled,
            )
        # Capture the track generation before selecting either set of digit crops.
        crop_plan = _crop_plan(job_id, clusters, points_by_track, fps,
                               read_digits=digit_roster is not None, reset_crops=review_needed)

        # ...then decode appearance histograms AND crop JPEGs in ONE shared
        # forward sweep over the union of both frame sets (motion windows below
        # keep their own bounded, per-event decoding).
        sweep = _decode_sweep(cap, fps, app_plan["requests"] if app_plan else {},
                              crop_plan, segment_requests, contrast_requests, opening_requests)
        crops_written = sweep["crops_written"]
        if app_plan:
            app_written = _appearance_finish(app_plan, sweep["hists"], job_id, now)
        if digit_roster:
            rejected_lineup: set[str] = set()
            model_path = settings.bumper_digit_model_path
            try:
                hints = read_opening_bumpers(model_path, digit_roster, sweep["digit_crops"], rejected=rejected_lineup)
                segment_readings = read_bumper_segments(
                    model_path, digit_roster, sweep["segment_crops"],
                    contrast_crops=sweep["contrast_crops"], opening_crops=sweep["opening_crops"],
                )
            except Exception as error:
                segment_readings = {}
                _log(job_id, "warn", f"Bumper digit reader skipped: {error}")
            else:
                confirmed = {track for track, hint in hints.items() if hint["reads"] >= 2
                             and hint.get("span_seconds", 0) >= MIN_CONSENSUS_SECONDS}
                try:
                    tight_lineup = read_tight_bumpers(
                        model_path, digit_roster, sweep["tight_lineup"], confirmed | rejected_lineup, opening=True,
                    )
                    tight_lineup = {track: hint for track, hint in tight_lineup.items()
                                    if track not in hints or hints[track]["team_key"] == hint["team_key"]}
                    teams_read = Counter(hint["team_key"] for hint in (hints | tight_lineup).values())
                    hints.update({track: {**hint, "tight": True} for track, hint in tight_lineup.items()
                                  if teams_read[hint["team_key"]] == 1})
                except Exception as error:
                    _log(job_id, "warn", f"Tight bumper lineup retry skipped: {error}")
                try:
                    extra_reads = read_tight_bumpers(model_path, digit_roster, sweep["tight_segments"], segment_readings)
                    segment_readings.update({segment: {**read, "tight": True} for segment, read in extra_reads.items()})
                except Exception as error:
                    _log(job_id, "warn", f"Tight bumper segment retry skipped: {error}")
            digit_suggestions = len(hints)

        skipped_events = 0
        if flagged and motion_available:
            events = []
            for r in rows(
                "SELECT event_id, event_type, frame_start, frame_end, track_ids_json, risk, details_json"
                " FROM track_events WHERE job_id = ? AND status = 'needs_review' ORDER BY frame_start",
                (job_id,),
            ):
                events.append({
                    "event_id": r["event_id"], "event_type": r["event_type"],
                    "frame_start": r["frame_start"] or 0, "frame_end": r["frame_end"] or 0,
                    "track_ids": loads(r["track_ids_json"], []) or [],
                    "details": loads(r["details_json"], {}) or {},
                    "risk": r["risk"] or 0.0,
                })
            # spend the bounded re-track budget on the most dangerous boundaries:
            # sort by descending risk BEFORE capping, so the riskiest events get a
            # motion pairing even when they land late in the video (frame order
            # alone starved exactly those).
            events.sort(key=lambda e: e["risk"], reverse=True)
            if len(events) > _MAX_MOTION_EVENTS:
                skipped_events = len(events) - _MAX_MOTION_EVENTS
                events = events[:_MAX_MOTION_EVENTS]
            # SELECTION above is by risk; the PROCESSING order is by frame so the
            # decoder moves forward through the file (window seeks stay local)
            events.sort(key=lambda e: e["frame_start"])
            mot = _motion_pass(cap, job_id, events, points_by_track, fps, now)
        if skipped_events:
            _log(job_id, "info", f"Evidence pass: capped motion at {_MAX_MOTION_EVENTS} events, skipped {skipped_events}")
    finally:
        cap.release()

    frames = sweep["frames"] + mot["frames"]
    # re-solve so the fresh evidence takes effect (retried: it writes too)
    bumper_written = 0
    if segment_readings is not None and digit_generation is not None:
        bumper_written = _retry_locked(lambda: _replace_bumper_evidence(
            job_id, digit_generation, segment_readings, now,
            review_needed=review_needed, opening_hints=hints,
        ))
    elif review_needed:
        _retry_locked(lambda: solve_job(job_id))

    summary = {
        "appearance": app_written,
        "motion": mot["written"],
        "crops": crops_written,
        "digit_suggestions": digit_suggestions,
        "bumper_evidence": bumper_written,
        "events": mot.get("events", 0),
        "frames": frames,
        "seconds": round(time.perf_counter() - started, 3),
    }
    if flagged and not motion_available:
        summary["motion_skipped"] = "csrt unavailable"
    _log(job_id, "ok", _summary_line(summary))
    return summary


def _summary_line(summary: dict) -> str:
    if summary.get("skipped"):
        return (
            f"Evidence pass: {summary['skipped']} "
            f"({summary['frames']} frames, {summary['events']} events, {summary['seconds']}s)"
        )
    return (
        f"Evidence pass: {summary['appearance']} appearance + {summary['motion']} motion rows, "
        f"{summary.get('crops', 0)} crops, {summary.get('digit_suggestions', 0)} opening reads, "
        f"{summary.get('bumper_evidence', 0)} bumper evidence rows; "
        f"{summary['frames']} frames decoded, {summary['events']} events, {summary['seconds']}s"
    )
