"""Pixel-based continuity for an isolated recording."""
from collections import defaultdict
import math
from pathlib import Path

import cv2
import numpy as np

from .db import dumps, loads, tx, utcnow
from .config import settings
from .identity import OPENING_LINEUP_SECONDS, REFERENCE_EVIDENCE, _load_teams, solve_job
from .model_adapter import Detection
from .reference_tracks import _observations, _pinned_alliances, _point_generation, _protected_segments, _read_handoff_faces
from .tracking import _iou
from .tracking_quality import _intersection_over_min_area


def _gray_window(reader, start, end):
    frames = {}
    for index in range(start, end + 1):
        image = reader(index)
        if image is None:
            return {}
        frames[index] = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return frames


def _follow(frames, start, end, bbox, padding=0.0):
    a, b, c, d = bbox
    width, height = c - a, d - b
    if width <= 0 or height <= 0:
        return None
    image = frames[start]
    x = max(0, round(a - padding * width))
    y = max(0, round(b - padding * height))
    right = max(0, round(c + padding * width))
    bottom = max(0, round(d + padding * height / 4))
    region = image[y:bottom, x:right]
    if min(region.shape) < 5:
        return None
    points = cv2.goodFeaturesToTrack(region, 70, 0.007, 2)
    if points is None:
        return None
    points += np.array([x, y], dtype=np.float32)
    seeds = points.copy()
    direction = 1 if end >= start else -1
    for index in range(start, end, direction):
        src, dst = frames[index], frames[index + direction]
        moved, forward, errors = cv2.calcOpticalFlowPyrLK(src, dst, points, None, winSize=(15, 15), maxLevel=2)
        if moved is None:
            return None
        returned, backward, _ = cv2.calcOpticalFlowPyrLK(dst, src, moved, None, winSize=(15, 15), maxLevel=2)
        if returned is None:
            return None
        keep = (
            (forward[:, 0] == 1) & (backward[:, 0] == 1)
            & (errors[:, 0] < 25)
            & (np.linalg.norm((points - returned)[:, 0], axis=1) < 0.9)
        )
        seeds, points = seeds[keep], moved[keep]
        if len(points) < 7:
            return None
    motion = (points - seeds)[:, 0]
    displacement = np.median(motion, axis=0)
    scatter = np.median(np.linalg.norm(motion - displacement, axis=1))
    if scatter > max(2.0, width * 0.15):
        return None
    dx, dy = displacement
    return (float(a + dx), float(b + dy), float(c + dx), float(d + dy))


def recover_fading_boxes(pipeline, frames, reader):
    """Measure one fading-frame location from two separate bumper observations."""
    added = []
    for earlier, previous, current in zip(frames, frames[1:], frames[2:]):
        if (current["match_ts"] is None or current["match_ts"] < OPENING_LINEUP_SECONDS
                or current["video_ts"] - earlier["video_ts"] > 0.51):
            continue

        def observed(row):
            return {
                box["track_id"]: box for box in row["detections"]
                if box["track_id"] is not None and box["field_x"] is not None and not box.get("view_id")
                and not box.get("optical_flow")
            }

        old, recent, present = map(observed, (earlier, previous, current))
        occupied = {box["track_id"] for box in current["detections"]}
        for slot, last in recent.items():
            first = old.get(slot)
            if (slot in occupied or not first or first["confidence"] < 0.65
                    or not 0.2 <= last["confidence"] < 0.5 or first["label"] != last["label"]
                    or slot not in pipeline.track_data
                    or current["frame_index"] > pipeline.track_data[slot]["end_frame"]):
                continue
            teammates = {tid for tid, box in present.items() if box["label"] == last["label"]
                         and box["confidence"] >= 0.55}
            if len(teammates) != 2 or not teammates <= old.keys() & recent.keys():
                continue
            if any(old[tid]["confidence"] < 0.5 or recent[tid]["confidence"] < 0.5 for tid in teammates):
                continue
            lo, mid, hi = (row["frame_index"] for row in (earlier, previous, current))
            images = _gray_window(reader, lo, hi)
            if not images:
                continue
            a = _follow(images, lo, hi, first["bbox"])
            b = _follow(images, mid, hi, last["bbox"])
            if a is None or b is None or _iou(a, b) < 0.55:
                continue
            if math.dist(((a[0]+a[2])/2, (a[1]+a[3])/2),
                         ((b[0]+b[2])/2, (b[1]+b[3])/2)) > max(3, (a[2]-a[0]) * 0.17):
                continue
            if math.dist(a[:2], first["bbox"][:2]) < 2:
                continue
            if any(_iou(a, box["bbox"]) >= 0.35 for box in current["detections"]):
                continue
            if any(last["label"] == anchor.label and _iou(a, anchor.bbox) >= 0.55
                   for anchor in pipeline.static_bumpers):
                continue
            confidence = min(first["confidence"], last["confidence"])
            det = Detection(a, confidence, 0, label=last["label"])
            height, width = images[hi].shape
            if not pipeline._project(det, width, height) or det.field_x is None:
                continue
            box = {
                "bbox": [round(v, 1) for v in a], "confidence": confidence, "label": last["label"],
                "field_x": round(det.field_x, 4), "field_y": round(det.field_y, 4),
                "match_ts": current["match_ts"], "track_id": slot, "optical_flow": True,
            }
            current["detections"].append(box)
            added.append((slot, {**box, "frame_index": hi, "video_ts": current["video_ts"]}))
    return added


def _visible_bumper(image, bbox, alliance):
    a, b, c, d = (max(0, round(v)) for v in bbox)
    crop = image[b:d, a:c]
    if min(crop.shape[:2]) < 5:
        return False
    hue, saturation, value = cv2.split(cv2.cvtColor(crop, cv2.COLOR_BGR2HSV))
    color = (hue <= 17) | (hue >= 161) if alliance == "red" else (hue >= 88) & (hue <= 137)
    return np.mean(color & (saturation >= 80) & (value >= 50)) >= 0.18


def _missing_bumper_half(images, start, target, prior, current):
    """Follow each half independently and locate the one outside the detection."""
    left, top, right, bottom = prior
    width = right - left
    middle = (left + right) / 2
    halves = ((left, top, middle, bottom), (middle, top, right, bottom))
    shifted = [_follow(images, start, target, half) for half in halves]
    if any(box is None for box in shifted):
        return None
    a, b = (np.subtract(box[:2], origin[:2]) for box, origin in zip(shifted, halves))
    if min(np.linalg.norm(a), np.linalg.norm(b)) < 4 or np.linalg.norm(a - b) > width * .15:
        return None
    overlaps = [_iou(box, current) for box in shifted]
    visible = 0 if overlaps[0] > overlaps[1] else 1
    missing = 1 - visible
    if overlaps[visible] < .35 or overlaps[missing] > .15:
        return None
    extension = shifted[missing]
    gap = current[0] - extension[2] if missing == 0 else extension[0] - current[2]
    if gap > .7 * (current[2] - current[0]):
        return None
    return missing, extension


def _off_center_shrink(first, second, short, intervals):
    # Cheap motion estimate before decoding a native-frame window. Require
    # the short box to be well inside one side of the projected wide box.
    dx, dy = ((second[i] + second[i + 2] - first[i] - first[i + 2]) * intervals / 2 for i in (0, 1))
    projected = (second[0] + dx, second[1] + dy, second[2] + dx, second[3] + dy)
    offset = abs((short[0] + short[2] - projected[0] - projected[2]) / 2)
    return offset >= .23 * (second[2] - second[0]) and _intersection_over_min_area(short, projected) >= .55


def restore_split_bumpers(pipeline, frames, reader, width, height):
    """Restore a still-visible bumper half after an abrupt one-sided box shrink."""
    def observations(row):
        return {box["track_id"]: box for box in row["detections"] if box["track_id"] is not None
                and box["field_x"] is not None and box["field_y"] is not None
                and box["confidence"] >= .55 and not box.get("view_id")
                and not box.get("optical_flow") and not box.get("reference_detector")}

    native = [observations(row) for row in frames]
    corrected = {}
    for i in range(2, len(frames)):
        early, last, row = frames[i - 2:i + 1]
        if (row["match_ts"] is None or row["match_ts"] < OPENING_LINEUP_SECONDS
                or row["video_ts"] - early["video_ts"] > .45
                or not early["video_ts"] < last["video_ts"] < row["video_ts"]):
            continue
        intervals = (row["video_ts"] - last["video_ts"]) / (last["video_ts"] - early["video_ts"])
        preceding, previous, current = native[i - 2:i + 1]
        for tid in sorted(preceding.keys() & previous.keys() & current.keys()):
            first, second, observed = preceding[tid], previous[tid], current[tid]
            if (min(first["confidence"], second["confidence"]) < .65
                    or first["label"] != observed["label"] or second["label"] != observed["label"]):
                continue
            first_box, second_box, short = (item["bbox"] for item in (first, second, observed))
            a, b, c = (box[2] - box[0] for box in (first_box, second_box, short))
            previous_height = second_box[3] - second_box[1]
            if (min(a, b) < 80 or min(a, b) < .8 * max(a, b) or c > .55 * min(a, b)
                    or not .65 * previous_height <= short[3] - short[1] <= 1.35 * previous_height
                    or not _off_center_shrink(first_box, second_box, short, intervals)):
                continue
            start, middle, target = (record["frame_index"] for record in (early, last, row))
            images = _gray_window(reader, start, target - 1)
            pixels = reader(target) if images else None
            if pixels is None:
                continue
            images[target] = cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY)
            one = _missing_bumper_half(images, start, target, first_box, short)
            two = _missing_bumper_half(images, middle, target, second_box, short)
            if not one or not two or one[0] != two[0] or _iou(one[1], two[1]) < .65:
                continue
            extension = np.mean([one[1], two[1]], axis=0)
            if not _visible_bumper(pixels, extension, observed["label"]):
                continue
            bbox = (min(extension[0], short[0]), min(extension[1], short[1]),
                    max(extension[2], short[2]), max(extension[3], short[3]))
            if (not 0 <= bbox[0] < bbox[2] <= width or not 0 <= bbox[1] < bbox[3] <= height
                    or any(other["track_id"] != tid and (_iou(bbox, other["bbox"]) >= .20
                           or _intersection_over_min_area(extension, other["bbox"]) >= .60)
                           for other in row["detections"])):
                continue
            det = Detection(bbox, observed["confidence"], 0, label=observed["label"])
            if (not pipeline._project(det, width, height, excluded=pipeline._visible_static_bumpers(pixels))
                    or det.field_x is None or math.dist((det.field_x, det.field_y),
                                                       (observed["field_x"], observed["field_y"])) > .065):
                continue
            corrected[tid, target] = {"bbox": [round(float(value), 1) for value in bbox],
                                      "field_x": round(det.field_x, 4), "field_y": round(det.field_y, 4)}
            observed.update({**corrected[tid, target], "bumper_extent": True, "optical_flow": True})
            # A restored extent is never used as an independent optical anchor.
            current.pop(tid)

    for tid, track in pipeline.track_data.items():
        for point in track["points"]:
            if fields := corrected.get((tid, point["frame_index"])):
                point.update(fields)
    return len(corrected)


def recover_occluded_boxes(pipeline, frames, reader):
    """Use two nearby native observations to locate a still-visible bumper in a detector gap."""
    native = [{b["track_id"]: b for b in row["detections"] if b["track_id"] is not None
               and b["field_x"] is not None and not b.get("view_id") and not b.get("optical_flow")}
              for row in frames]
    added = []
    for slot, track in pipeline.track_data.items():
        indices = [i for i, boxes in enumerate(native) if slot in boxes]
        for j in range(1, len(indices) - 1):
            left, right = indices[j:j + 2]
            if right - left < 3:
                continue
            interval = frames[right]["video_ts"] - frames[left]["video_ts"]
            for backwards in (False, True):
                if backwards:
                    if interval > 2.8 or j + 2 >= len(indices) or indices[j + 2] != right + 1:
                        continue
                    anchors = (right, right + 1)
                    candidates = range(right - 1, left, -1)
                    limit = 1.41
                else:
                    if indices[j - 1] != left - 1:
                        continue
                    anchors = (left, left - 1)
                    candidates = range(left + 1, right)
                    limit = 0.41
                first, second = (native[i][slot] for i in anchors)
                if min(first["confidence"], second["confidence"]) < 0.68:
                    continue
                a, b, c, d = first["bbox"]
                if not (12 <= c - a <= 48 and 8 <= d - b <= 26):
                    continue
                fixed = frames[anchors[0]]["video_ts"]
                for i in candidates:
                    row = frames[i]
                    if abs(row["video_ts"] - fixed) > limit:
                        break
                    if (row["match_ts"] is None or row["match_ts"] < OPENING_LINEUP_SECONDS
                            or row["frame_index"] > track["end_frame"]
                            or any(b["track_id"] == slot for b in row["detections"])):
                        continue
                    allies = [b for b in native[i].values() if b["label"] == first["label"] and b["confidence"] >= .24]
                    if len(allies) < (2 if backwards else 1):
                        continue
                    start, alternate = (frames[k]["frame_index"] for k in anchors)
                    target = row["frame_index"]
                    pixels = reader(target)
                    if pixels is None:
                        continue
                    images = _gray_window(reader, min(start, alternate, target), max(start, alternate, target))
                    if not images:
                        continue
                    bbox = _follow(images, start, target, first["bbox"], .25)
                    corroboration = _follow(images, alternate, target, second["bbox"], .15 if backwards else .25)
                    if bbox is None or corroboration is None or _iou(bbox, corroboration) < .60:
                        continue
                    if math.dist(bbox[:2], first["bbox"][:2]) < 2 or not _visible_bumper(pixels, bbox, first["label"]):
                        continue
                    adjacent = frames[i + 1 if backwards else i - 1]["frame_index"]
                    motion = _follow(images, target, adjacent, bbox, .25)
                    if motion is None or math.dist(bbox[:2], motion[:2]) < 3:
                        continue
                    if not backwards:
                        restored = _follow(images, target, start, bbox, .25)
                        if restored is None or _iou(restored, first["bbox"]) < .65:
                            continue
                    if any(_iou(bbox, box["bbox"]) >= .3 for box in row["detections"]):
                        continue
                    if any(_iou(bbox, anchor.bbox) >= .55 for anchor in pipeline.static_bumpers):
                        continue
                    det = Detection(bbox, .25, 0, label=first["label"])
                    h, w = pixels.shape[:2]
                    if not pipeline._project(det, w, h) or det.field_x is None:
                        continue
                    other_end = native[left if backwards else right][slot]
                    if backwards and math.hypot((det.field_x - other_end["field_x"]) * 16.54,
                                                (det.field_y - other_end["field_y"]) * 8.07) > 2.4:
                        continue
                    estimate = {"bbox": [round(v, 1) for v in bbox], "confidence": det.confidence, "label": det.label,
                                "field_x": round(det.field_x, 4), "field_y": round(det.field_y, 4),
                                "match_ts": row["match_ts"], "track_id": slot, "optical_flow": True}
                    row["detections"].append(estimate)
                    added.append((slot, {**estimate, "frame_index": target, "video_ts": row["video_ts"]}))
    return added


def _observes_through_boundary(rows, boundary, fps, read_frame):
    left = [p for p in rows if 0 < boundary - p["frame_index"] <= 0.45 * fps and p["confidence"] >= 0.5]
    right = [p for p in rows if 0 <= p["frame_index"] - boundary <= 0.45 * fps and p["confidence"] >= 0.5]
    if not left or not right:
        return False
    pre = left[-1]
    start = pre["frame_index"]
    nearby = right[:2]
    images = _gray_window(read_frame, start, nearby[-1]["frame_index"])
    if not images:
        return False
    for post in nearby:
        end = post["frame_index"]
        a = _follow(images, start, end, pre["bbox"], 0.3)
        b = _follow(images, end, start, post["bbox"], 0.3)
        if a and b and _iou(a, post["bbox"]) >= 0.55 and _iou(b, pre["bbox"]) >= 0.55:
            return True
    return False


def _local_votes(pair, carrier, tracks, boundaries, start, incumbent, fps, reader):
    """Support the swap only up to the first boundary it cannot be traced across."""
    end = next((edge for edge in boundaries if not _observes_through_boundary(tracks[carrier], edge, fps, reader)), None)
    if end is None or end == boundaries[0]:
        return {}, None
    proposals = _bounded_swap(pair, tracks, start, end, incumbent, fps)
    return proposals, end if proposals else None


def _bounded_swap(pair, tracks, start, end, incumbent, fps):
    proposals = {}
    for slot in pair:
        rows = tracks[slot]
        before = next((row for row in reversed(rows) if 0 < start - row["frame_index"] <= 1.3 * fps
                       and row["confidence"] >= 0.48), None)
        after = next((row for row in rows if 0 <= row["frame_index"] - end <= 1.3 * fps
                      and row["confidence"] >= 0.48), None)
        if not before or not after or before["team_key"] != after["team_key"] or before["team_key"] != incumbent[slot]:
            return {}
        # These two votes stabilize the existing assignment at the bounds.
        # Neither one contributes a new team reading outside the traced run.
        for row in (before, after):
            proposals[row["segment_id"]] = (row["team_key"], 0.65)
        counterpart, = set(pair) - {slot}
        wanted = incumbent[counterpart]
        if not wanted:
            return {}
        for row in rows:
            if start <= row["frame_index"] < end and row["confidence"] >= 0.48:
                proposals.setdefault(row["segment_id"], (wanted, 0.65))
    return proposals


def _crossed_recovery(pair, before, after):
    """Require both calibrated paths to favor the exchanged slots."""
    def distance(a, b):
        return math.hypot((a["field_x"] - b["field_x"]) * 16.54, (a["field_y"] - b["field_y"]) * 8.07)

    a, b = pair
    swapped = (distance(before[a], after[b]), distance(before[b], after[a]))
    unchanged = (distance(before[a], after[a]), distance(before[b], after[b]))
    return max(swapped) <= .75 and all(new + .35 <= old for new, old in zip(swapped, unchanged))


def _crossed_reads(path, fps, teams, samples):
    """Read both row phases independently to handle interlaced and motion-combed footage."""
    from .bumper_digits import _read_consensus
    from .evidence import _ForwardReader

    if not samples:
        return {}
    cap = cv2.VideoCapture(str(path))
    reader = _ForwardReader(cap, fps)
    choices = ([], [])
    image = None
    last_frame = -1
    try:
        for frame, alliance, key, bbox in sorted(samples):
            if frame != last_frame:
                image, last_frame = reader.read_at(frame), frame
            if image is None:
                continue
            a, b, c, d = bbox
            width, height = c - a, d - b
            if width < 24 or height < 16:
                continue
            for lo, hi in ((0, 1), (0, .69), (.27, 1)):
                crop = image[max(0, round(b)):round(d + .12 * height), max(0, round(a + width * lo)):round(a + width * hi)]
                if min(crop.shape[:2]) < 8:
                    continue
                for phase in (0, 1):
                    detail = cv2.resize(crop[phase::2], (crop.shape[1], crop.shape[0]), interpolation=cv2.INTER_LINEAR)
                    choices[phase].append((key, alliance, frame / fps, detail))
    finally:
        cap.release()
    first, second = (_read_consensus(settings.bumper_digit_model_path, teams, crops, min_reads=2, min_span=.15)
                     for crops in choices)
    return {key: result for key, result in first.items()
            if key in second and result["team_key"] == second[key]["team_key"]}


def _crossed_conflict_plans(conflicts, recoveries, tracks, pinned, fps):
    plans, episodes = [], []
    for alliance, pair, start in conflicts:
        if alliance in pinned:
            continue
        end = next((frame for color, participants, frame in recoveries
                    if color == alliance and frame > start and set(pair) <= set(participants)), None)
        if end is None or not .6 <= (end - start) / fps <= 2.2:
            continue
        inside, outside = {}, {}
        for slot in pair:
            qualifying = [p for p in tracks[alliance][slot] if p["confidence"] >= .60 and p["field_x"] is not None
                          and p["field_y"] is not None and (p["match_ts"] or 0) >= OPENING_LINEUP_SECONDS]
            inside[slot] = [p for p in qualifying if start <= p["frame_index"] < end]
            outside[slot] = [p for p in qualifying if end <= p["frame_index"] <= end + .81 * fps]
        if any(len(rows[slot]) < 2 for rows in (inside, outside) for slot in pair):
            continue
        if not _crossed_recovery(pair, {k: v[-1] for k, v in inside.items()}, {k: v[0] for k, v in outside.items()}):
            continue
        incumbent = {k: v[0]["team_key"] for k, v in inside.items()}
        if None in incumbent.values() or len(set(incumbent.values())) != len(pair):
            continue
        proposals = _bounded_swap(pair, tracks[alliance], start, end, incumbent, fps)
        if not proposals:
            continue
        for tag, observations in (("inside", inside), ("after", outside)):
            for slot, rows in observations.items():
                key = f"{alliance}/{start}/{slot}/{tag}"
                plans.extend((p["frame_index"], alliance, key, p["bbox"]) for p in rows)
        episodes.append((alliance, pair, start, end, incumbent, proposals))
    return plans, episodes


def _crossed_anchor(reads, alliance, pair, start, incumbent):
    a, b = pair
    during = [reads.get(f"{alliance}/{start}/{slot}/inside") for slot in pair]
    after = [reads.get(f"{alliance}/{start}/{slot}/after") for slot in pair]
    for observations, expected in ((during, (incumbent[b], incumbent[a])), (after, (incumbent[a], incumbent[b]))):
        if any(read and read["team_key"] != team for read, team in zip(observations, expected)):
            return None
    return min((before["video_ts"] for before, following in zip(during, reversed(after)) if before and following),
               default=None)


def _store_local_identity(conn, job_id, pending, allowed, before):
    """Roll back evidence and solver output if a proposal affects any other segment."""
    conn.execute("SAVEPOINT local_identity")
    conn.executemany(
        "INSERT OR REPLACE INTO identity_evidence (evidence_id,job_id,segment_id,team_key,source,weight,"
        "details_json,created_at) VALUES (?,?,?,?,?,?,?,?)", pending,
    )
    solve_job(job_id, conn=conn)
    after = {row["segment_id"]: row["team_key"] for row in conn.execute(
        "SELECT segment_id, team_key FROM track_segments WHERE job_id=?", (job_id,),
    )}
    changed = {sid: team for sid, team in after.items() if team != before.get(sid)}
    accepted = before.keys() == after.keys() and all(sid in allowed and team == allowed[sid] for sid, team in changed.items())
    if not accepted:
        conn.execute("ROLLBACK TO local_identity")
    conn.execute("RELEASE local_identity")
    return len(pending) if accepted else 0


def apply_local_identity(job_id, detections):
    """Resolve a bounded re-link using a direct bumper read and optical continuity."""
    from .bumper_digits import valid_roster
    from .evidence import _ForwardReader

    if not settings.bumper_digit_model_path.is_file():
        return 0
    native = {(row["frame_index"], box["label"], tuple(box["bbox"])) for row in detections
              for box in row["detections"] if box["track_id"] is not None and not box.get("view_id")
              and not box.get("optical_flow")}
    with tx() as conn:
        points, _ = _observations(conn, job_id, native)
        teams = _load_teams(conn, job_id)
        if set(teams) != {"red", "blue"} or not valid_roster(teams):
            return 0
        pinned = _pinned_alliances(conn, job_id)
        protected = _protected_segments(conn, job_id)
        generation = _point_generation(conn, job_id)
        result = conn.execute("SELECT params_json FROM inference_jobs WHERE job_id = ?", (job_id,)).fetchone()
        if not result:
            return 0
        params = loads(result["params_json"], {}) or {}
        groups = defaultdict(dict)
        conflicts, recoveries = [], []
        for row in conn.execute(
            "SELECT frame_start, event_type, track_ids_json, details_json FROM track_events"
            " WHERE job_id = ? AND event_type IN ('conflict', 'recovery')"
            " AND status = 'needs_review' ORDER BY frame_start",
            (job_id,),
        ):
            tids = loads(row["track_ids_json"], [])
            if len(tids) < 2:
                continue
            alliance = "red" if max(tids) <= 3 else "blue"
            pair = tuple(sorted((tid - 1) % 3 + 1 for tid in tids))
            edge = row["frame_start"]
            if row["event_type"] == "conflict":
                if len(pair) == 2:
                    conflicts.append((alliance, pair, edge))
                continue
            recoveries.append((alliance, pair, edge))
            if len(pair) != 2:
                continue
            gap = (loads(row["details_json"], {}) or {}).get("gap_seconds", 0) or 0
            groups[alliance, pair][edge] = max(gap, groups[alliance, pair].get(edge, 0))
    if not params.get("source_video_path") or not params.get("source_fps"):
        return 0
    path, fps = Path(params["source_video_path"]), params["source_fps"]
    plans, episodes = [], {}
    tracks = defaultdict(lambda: defaultdict(list))
    for (_, alliance), boxes in sorted(points.items()):
        for slot, point in boxes.items():
            tracks[alliance][slot].append(point)
    cap = cv2.VideoCapture(str(path))
    reader = _ForwardReader(cap, fps)
    try:
        for (alliance, pair), gaps in groups.items():
            if alliance in pinned:
                continue
            edges = list(gaps)
            for start in edges:
                later = [edge for edge in edges if start < edge <= start + 19 * fps]
                if gaps[start] < 0.35 or len(later) < 2:
                    continue
                initial = {tid: [p for p in tracks[alliance][tid] if start <= p["frame_index"] < later[0]]
                           for tid in pair}
                if not all(initial.values()):
                    continue
                incumbent = {tid: points[0]["team_key"] for tid, points in initial.items()}
                if None in incumbent.values() or len(set(incumbent.values())) != len(pair):
                    continue
                for slot, observations in initial.items():
                    observed = [p for p in observations if p["confidence"] >= 0.65
                                and (p["match_ts"] or 0) >= OPENING_LINEUP_SECONDS]
                    if not observed:
                        continue
                    # Confirm that a local vote is possible before asking OCR to read each frame.
                    proposals, end = _local_votes(pair, slot, tracks[alliance], later, start, incumbent, fps, reader.read_at)
                    if end is None:
                        continue
                    key = f"{alliance}/{start}/{slot}"
                    for p in observed[::max(1, len(observed)//32)]:
                        plans.append((p["frame_index"], alliance, key, key, p["bbox"]))
                    episodes[key] = (alliance, pair, slot, start, end, incumbent, proposals)
    finally:
        cap.release()
    reads = _read_handoff_faces(sorted(set(plans)), path, fps, teams)
    votes = defaultdict(set)
    ranges = defaultdict(list)

    def add_proposal(alliance, pair, start, end, incumbent, proposals, anchor, method):
        a, b = pair
        for tid, name in ((a, incumbent[b]), (b, incumbent[a])):
            ranges[alliance, tid].append((start, end, name))
        for segment, (name, weight) in proposals.items():
            if segment not in protected:
                votes[segment].add((name, weight, anchor, method))

    for (key, _), (team, anchors) in reads.items():
        alliance, pair, carrier, start, end, incumbent, proposals = episodes[key]
        other, = set(pair) - {carrier}
        if team != incumbent[other]:
            continue
        add_proposal(alliance, pair, start, end, incumbent, proposals, min(anchors), "video_handoff")
    crossed_plans, crossed_episodes = _crossed_conflict_plans(conflicts, recoveries, tracks, pinned, fps)
    crossed = _crossed_reads(path, fps, teams, crossed_plans)
    for alliance, pair, start, end, incumbent, proposals in crossed_episodes:
        anchor = _crossed_anchor(crossed, alliance, pair, start, incumbent)
        if anchor is not None:
            add_proposal(alliance, pair, start, end, incumbent, proposals, round(anchor * fps), "crossed_recovery")
    pending = [
        (f"{segment}_local", job_id, segment, team, REFERENCE_EVIDENCE, weight,
         dumps({"method": method, "anchor_frame": anchor}), utcnow())
        for segment, options in votes.items() if len({team for team, _, _, _ in options}) == 1
        for team, weight, anchor, method in [min(options)]
    ]
    with tx() as conn:
        if (generation != _point_generation(conn, job_id) or protected != _protected_segments(conn, job_id)
                or pinned != _pinned_alliances(conn, job_id) or teams != _load_teams(conn, job_id)):
            return 0
        if not pending:
            return 0
        before, allowed = {}, {}
        for row in conn.execute(
            "SELECT s.segment_id, s.team_key, s.start_frame, s.end_frame, t.alliance, t.station"
            " FROM track_segments s JOIN tracks t USING (track_id) WHERE s.job_id=?", (job_id,),
        ):
            sid = row["segment_id"]
            before[sid] = row["team_key"]
            options = {name for start, end, name in ranges[row["alliance"], row["station"]]
                       if start <= row["start_frame"] <= row["end_frame"] < end}
            if len(options) == 1 and sid not in protected:
                allowed[sid] = options.pop()
        return _store_local_identity(conn, job_id, pending, allowed, before)
