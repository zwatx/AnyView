"""Corroborate a recorded analysis using another detector on the same video."""
from collections import Counter, defaultdict
import json
import logging
import math
from pathlib import Path

from .config import settings
from .db import dumps, loads, rows, tx, utcnow
from .identity import OPENING_LINEUP_SECONDS, REFERENCE_EVIDENCE, _load_teams, solve_job
from .tracking import _iou

def load_reference(match_key, model_id, source, frames):
    """Require the same stored recording and sampled timeline."""
    if not match_key or not frames:
        return None
    for job in rows(
        "SELECT job_id, params_json FROM inference_jobs WHERE match_key = ? AND model_id = ?"
        " AND status = 'complete' ORDER BY completed_at DESC, job_id DESC",
        (match_key, model_id),
    ):
        params = loads(job["params_json"], {}) or {}
        if not params.get("source_video_path"):
            continue
        try:
            if not source.samefile(params["source_video_path"]):
                continue
            path = settings.output_dir / f"{job['job_id']}_detections.json"
            reference = json.loads(path.read_text())["frames"]
            if len(frames) == len(reference) and all(
                a["frame_index"] == b["frame_index"]
                and abs(a["video_ts"] - b["video_ts"]) < 0.001
                and a["match_ts"] is not None and b["match_ts"] is not None
                and abs(a["match_ts"] - b["match_ts"]) < 0.001
                for a, b in zip(frames, reference)
            ):
                return job["job_id"], reference
        except (OSError, KeyError, TypeError, ValueError):
            continue
    return None


def _matches(primary, reference, threshold):
    """Match only boxes that identify one another unambiguously."""
    candidates = [
        (a, b) for a, box in primary.items() for b, other in reference.items()
        if _iou(box["bbox"], other["bbox"]) >= threshold
    ]
    primary_counts = Counter(a for a, _ in candidates)
    reference_counts = Counter(b for _, b in candidates)
    return {a: b for a, b in candidates if primary_counts[a] == reference_counts[b] == 1}


def complementary_boxes(
    frames, reference, minimum, affected_alliances, faint_candidates=None, *, use_verified_peer=False,
):
    """Use a peer's third observation only when both other slots agree nearby."""
    for alliance, slots in (("red", {1, 2, 3}), ("blue", {4, 5, 6})):
        if alliance not in affected_alliances:
            continue
        def projected_tracks(frame, *, donor=False):
            return {
                d["track_id"]: d for d in frame["detections"]
                if d["track_id"] in slots and d["label"] == alliance and not d.get("view_id")
                and d["field_x"] is not None and d["field_y"] is not None
                and (not donor or not d.get("optical_flow"))
                and (not donor or not use_verified_peer or not d.get("reference_detector") or d.get("reference_faint"))
            }

        main = [projected_tracks(row) for row in frames]
        peer = [projected_tracks(row, donor=True) for row in reference]
        shared = [_matches(a, b, 0.55) for a, b in zip(main, peer)]
        for i in range(2, len(frames) - 2):
            row = frames[i]
            if row["match_ts"] < OPENING_LINEUP_SECONDS or len(main[i]) != 2 or len(shared[i]) != 2:
                continue
            target, = slots - main[i].keys()
            if any(d["track_id"] == target for d in row["detections"]):
                continue
            near = [
                j for j in (i - 2, i - 1, i + 1, i + 2)
                if abs(frames[j]["video_ts"] - row["video_ts"]) <= 0.45
            ]
            if len(peer[i]) == 2:
                # A measured two-crop detection can fill a single-sample gap
                # if both other robots agree and the two models also saw all
                # three together before the gap.
                faint = (faint_candidates or {}).get((row["frame_index"], target))
                if (faint is not None and i - 1 in near and i + 1 in near
                        and len(shared[i - 1]) == 3 and target in main[i + 1]
                        and all(
                            shared[i - 1].get(a) == shared[i + 1].get(a) == b
                            for a, b in shared[i].items()
                        )):
                    yield row, target, faint
                continue
            if len(peer[i]) != 3:
                continue
            alternate, = peer[i].keys() - set(shared[i].values())
            candidate = peer[i][alternate]
            verified = use_verified_peer and candidate.get("reference_faint")
            if candidate["confidence"] < minimum or any(
                d["track_id"] is not None and not d.get("view_id") and _iou(d["bbox"], candidate["bbox"]) >= 0.35
                for d in row["detections"]
            ):
                continue
            if any(target in main[j] and shared[j].get(target) != alternate for j in near):
                continue
            if verified:
                # A weak box measured on two crops still needs both temporal
                # neighbors and an earlier match to the actual target slot.
                if all(
                    j in near and alternate in peer[j] and peer[j][alternate]["confidence"] >= 0.18
                    and all(shared[j].get(a) == b for a, b in shared[i].items())
                    for j in (i - 1, i + 1)
                ) and shared[i - 1].get(target) == alternate:
                    yield row, target, candidate
                continue
            support = sum(
                alternate in peer[j] and peer[j][alternate]["confidence"] >= 0.50
                and all(shared[j].get(a) == b for a, b in shared[i].items())
                for j in near
            )
            if support >= 2:
                yield row, target, candidate


def _observations(conn, job_id, main_boxes):
    by_frame = defaultdict(dict)
    sizes = Counter()
    for point in conn.execute(
        "SELECT p.frame_index, p.video_ts, p.match_ts, p.bbox_json, p.confidence, p.field_x, p.field_y,"
        " s.segment_id, s.team_key, t.station, t.alliance"
        " FROM track_points p JOIN tracks t USING (track_id) JOIN track_segments s"
        " ON s.track_id = t.track_id AND p.frame_index BETWEEN s.start_frame AND s.end_frame"
        " WHERE t.job_id = ? AND t.ignored = 0",
        (job_id,),
    ):
        # File IDs are provisional and can be permuted when tracks are saved.
        # Match the stored point by bbox to exclude side and recovered boxes.
        point_key = (point["frame_index"], point["alliance"], tuple(loads(point["bbox_json"], [])))
        if point_key not in main_boxes:
            continue
        by_frame[point["frame_index"], point["alliance"]][point["station"]] = {
            **point, "bbox": point_key[2],
        }
        sizes[point["segment_id"]] += 1
    return by_frame, sizes


def _handoff_plans(conn, job_id, primary, peer, alliances, fps):
    """Find an unaffected participant the peer follows across a large re-link."""
    plans = set()
    for event in conn.execute(
        "SELECT frame_start, track_ids_json, details_json FROM track_events"
        " WHERE job_id = ? AND event_type = 'recovery' AND status IN ('auto', 'needs_review')",
        (job_id,),
    ):
        tids = loads(event["track_ids_json"], [])
        details = loads(event["details_json"], {})
        if len(set(tids)) != 2 or details.get("recovered") not in tids or (details.get("jump") or 0) < 0.14:
            continue
        stable, = set(tids) - {details["recovered"]}
        alliance = "red" if stable <= 3 else "blue"
        if alliance not in alliances:
            continue
        station = (stable - 1) % 3 + 1
        boundary = event["frame_start"]
        pairs = []
        for frame, color in peer:
            if color != alliance or not boundary - 2 * fps <= frame <= boundary + 0.4 * fps:
                continue
            ours, theirs = primary.get((frame, color), {}), peer[frame, color]
            paired = _matches(ours, theirs, 0.58).get(station)
            if paired is not None and (ours[station]["confidence"] or 0) >= 0.65:
                pairs.append((frame, paired, ours[station]))
        before = [pair for pair in pairs if pair[0] < boundary]
        after = [pair for pair in pairs if pair[0] >= boundary]
        if not before or not after:
            continue
        start, peer_station, pre = max(before, key=lambda pair: pair[0])
        end, post_station, post = min(after, key=lambda pair: pair[0])
        if (peer_station != post_station or end - start > 1.5 * fps
                or pre["segment_id"] == post["segment_id"]):
            continue
        bridge = [
            peer[frame, alliance].get(peer_station)
            for frame, color in sorted(peer) if color == alliance and start <= frame <= end
        ]
        if len(bridge) < 3 or any(
            not p or (p["confidence"] or 0) < 0.5 or None in (p["field_x"], p["field_y"]) for p in bridge
        ):
            continue
        peer_segment = bridge[0]["segment_id"]
        if any(point["segment_id"] != peer_segment for point in bridge):
            continue
        if any(
            b["frame_index"] - a["frame_index"] > 0.3 * fps
            or math.dist((a["field_x"], a["field_y"]), (b["field_x"], b["field_y"])) > 0.09
            or _iou(a["bbox"], b["bbox"]) < 0.35
            for a, b in zip(bridge, bridge[1:])
        ):
            continue
        for frame, matched, point in before:
            if (matched == peer_station and point["segment_id"] == pre["segment_id"]
                    and peer[frame, alliance][matched]["segment_id"] == peer_segment
                    and (point["match_ts"] or 0) >= OPENING_LINEUP_SECONDS):
                plans.add((frame, alliance, pre["segment_id"], post["segment_id"], tuple(point["bbox"])))
    return sorted(plans)


def _read_handoff_faces(plans, path, fps, teams):
    """Read individual bumper faces using independently decoded adjacent frames."""
    import cv2

    from .bumper_digits import _read_consensus, valid_roster
    from .evidence import _ForwardReader

    model = settings.bumper_digit_model_path
    if not plans or not path or not model.is_file() or set(teams) != {"red", "blue"} or not valid_roster(teams):
        return {}
    cap = cv2.VideoCapture(str(path))
    reader = _ForwardReader(cap, fps)
    evidence = defaultdict(lambda: defaultdict(set))
    try:
        for frame, alliance, segment, next_segment, box in plans:
            first = reader.read_at(frame)
            if first is None:
                continue
            a, b, c, d = box
            width, height = c - a, d - b
            if width < 20 or height < 8:
                continue

            def crops(image, time):
                y1, y2 = max(0, round(b - 0.1 * height)), min(image.shape[0], round(d + 0.1 * height))
                return [
                    (str(i), alliance, time, image[
                        y1:y2, max(0, round(a + lo * width)):min(image.shape[1], round(a + hi * width)),
                    ])
                    for i, (lo, hi) in enumerate(((0.0, 0.75), (0.25, 1.0)))
                ]

            views = [view for view in crops(first, frame / fps) if min(view[3].shape[:2]) >= 5]
            hints = _read_consensus(model, teams, views)
            if not hints:
                continue
            second = reader.read_at(frame + 1)
            if second is None:
                continue
            originals = {key: image for key, _, _, image in views}
            views.extend(
                view for view in crops(second, (frame + 1) / fps)
                if view[0] in originals and cv2.norm(originals[view[0]], view[3], cv2.NORM_L1) > 0
            )
            accepted = _read_consensus(model, teams, views, min_reads=2)
            for reading in accepted.values():
                evidence[segment, next_segment][reading["team_key"]].add(frame)
    finally:
        cap.release()
    return {
        pair: next(iter(found.items()))
        for pair, found in evidence.items() if len(found) == 1
    }


def _local_recovery_votes(primary, peer, recovery_frames, peer_reads, protected):
    """Transfer a nearby permutation only when two donor bumpers were read directly."""
    supported = defaultdict(list)
    for frame in recovery_frames:
        ours, theirs = primary.get(frame, {}), peer.get(frame, {})
        matches = _matches(ours, theirs, 0.58)
        if len(matches) != 3:
            continue
        paired = [(ours[station], theirs[donor]) for station, donor in matches.items()]
        if (len({donor["team_key"] for _, donor in paired}) != 3
                or any(not donor["team_key"] for _, donor in paired)):
            continue
        direct = sum(
            (donor["segment_id"], donor["team_key"]) in peer_reads for _, donor in paired
        )
        if direct < 2:
            continue
        identities = tuple(sorted((point["segment_id"], donor["team_key"]) for point, donor in paired))
        supported[identities].append(paired[0][0]["video_ts"])
    by_segment = defaultdict(set)
    for identities, times in supported.items():
        times.sort()
        if not any(0 < b - a <= 0.5 for a, b in zip(times, times[1:])):
            continue
        for segment, team in identities:
            if segment not in protected:
                by_segment[segment].add(team)
    return {segment: next(iter(teams)) for segment, teams in by_segment.items() if len(teams) == 1}


def _bounded_handoff_votes(primary, peer, face_reads, protected, pinned):
    """Transfer an anchored swap only between intervals where both runs agree."""
    observations = defaultdict(list)
    for key, boxes in primary.items():
        if key[1] in pinned:
            continue
        theirs = peer.get(key, {})
        for a, b in _matches(boxes, theirs, 0.58).items():
            ours, donor = boxes[a], theirs[b]
            if (min(ours["confidence"], donor["confidence"]) >= 0.48
                    and ours["team_key"] and donor["team_key"]):
                observations[key[1]].append((ours, donor))

    votes = defaultdict(set)
    for segment, team, anchors in face_reads:
        for samples in observations.values():
            seeds = [
                (ours, donor) for ours, donor in samples
                if donor["segment_id"] == segment and donor["team_key"] == team
                and donor["frame_index"] in anchors and ours["team_key"] != team
            ]
            if not seeds:
                continue
            first, _ = min(seeds, key=lambda pair: pair[0]["video_ts"])
            start = first["video_ts"]
            pair = {team, first["team_key"]}
            nearby = [
                (ours, donor) for ours, donor in samples
                if ours["team_key"] in pair and donor["team_key"] in pair
                and abs(ours["video_ts"] - start) <= 16
            ]
            before, after = {}, {}
            for ours, donor in nearby:
                if ours["team_key"] != donor["team_key"]:
                    continue
                time = ours["video_ts"]
                if time < start:
                    before[ours["team_key"]] = max(before.get(ours["team_key"], -math.inf), time)
                elif time > start:
                    after[ours["team_key"]] = min(after.get(ours["team_key"], math.inf), time)
            if set(before) != pair or set(after) != pair:
                continue
            low, high = max(before.values()), min(after.values())
            changed = defaultdict(list)
            for ours, donor in nearby:
                if low < ours["video_ts"] < high and ours["team_key"] != donor["team_key"]:
                    changed[ours["segment_id"], donor["team_key"]].append(ours["video_ts"])
            supported = {
                (sid, name) for (sid, name), times in changed.items()
                if len(times) >= 4 and max(times) - min(times) >= 0.6
            }
            if {name for _, name in supported} != pair:
                continue
            # Support both borders of the disagreement so a local read cannot
            # rotate the initial lineup or carry the swap to the rest of the match.
            for ours, donor in nearby:
                if (ours["team_key"] == donor["team_key"]
                        and ours["video_ts"] in (before[ours["team_key"]], after[ours["team_key"]])):
                    supported.add((ours["segment_id"], donor["team_key"]))
            for sid, name in supported:
                if sid not in protected:
                    votes[sid].add(name)
    return {sid: next(iter(teams)) for sid, teams in votes.items() if len(teams) == 1}


def apply_reference_identity(job_id, reference_job_id, frames, reference, affected_alliances, *, reverse=False):
    """Add provisional, segment-level votes rather than copying a peer lineup."""
    def native_boxes(video, *, allow_local_recoveries=False):
        return {
            (row["frame_index"], box["label"], tuple(box["bbox"]))
            for row in video for box in row["detections"]
            if box["track_id"] is not None and not box.get("view_id")
            and not box.get("optical_flow")
            and (not box.get("reference_detector")
                 or (allow_local_recoveries and box["label"] not in affected_alliances))
        }

    recovered = {
        (row["frame_index"], box["label"])
        for row in frames for box in row["detections"]
        if box.get("reference_detector") and box["label"] not in affected_alliances
    }
    if not affected_alliances and not recovered and not reverse:
        return 0
    with tx() as conn:
        if not conn.execute(
            "SELECT 1 FROM inference_jobs WHERE job_id = ? AND status = 'complete'", (reference_job_id,),
        ).fetchone():
            return 0
        primary, sizes = _observations(conn, job_id, native_boxes(frames, allow_local_recoveries=True))
        peer, _ = _observations(conn, reference_job_id, native_boxes(reference))
        # A pin constrains the entire alliance permutation, so even a
        # different segment could carry the result of a manual assignment.
        pinned_alliances = _pinned_alliances(conn, reference_job_id)
        recovery_frames = {frame for frame in recovered if frame[1] not in pinned_alliances}
        if not affected_alliances - pinned_alliances and not recovery_frames and not reverse:
            return 0
        protected = _protected_segments(conn, job_id)
        votes = defaultdict(lambda: defaultdict(list))
        for frame, boxes in primary.items():
            if frame[1] not in affected_alliances or frame[1] in pinned_alliances:
                continue
            alternate = peer.get(frame, {})
            for a, b in _matches(boxes, alternate, 0.58).items():
                point, other = boxes[a], alternate[b]
                segment, team = point["segment_id"], other["team_key"]
                if segment not in protected and team:
                    votes[segment][team].append(point["video_ts"])
        new_rows = {}
        now = utcnow()
        for segment, teams in votes.items():
            team, times = max(teams.items(), key=lambda item: len(item[1]))
            if len(times) >= 8 and len(times) >= math.ceil(0.8 * sizes[segment]) and max(times) - min(times) >= 1.2:
                new_rows[segment] = (team, 0.5, {"overlap_samples": len(times)})
        peer_reads = _direct_bumper_reads(conn, reference_job_id)
        for segment, team in _local_recovery_votes(primary, peer, recovery_frames, peer_reads, protected).items():
            new_rows[segment] = (team, 0.5, {"method": "recovered_lineup"})
        donor_faces = _donor_face_reads(conn, reference_job_id) if reverse else []
        for segment, team in _bounded_handoff_votes(primary, peer, donor_faces, protected, pinned_alliances).items():
            new_rows[segment] = (team, 0.65, {"method": "bounded_handoff"})
        job = conn.execute("SELECT params_json FROM inference_jobs WHERE job_id = ?", (job_id,)).fetchone()
        params = (loads(job["params_json"], {}) or {}) if job else {}
        path = params.get("source_video_path")
        fps = params.get("source_fps") or 30.0
        plans = _handoff_plans(conn, job_id, primary, peer, affected_alliances - pinned_alliances, fps)
        rosters = _load_teams(conn, job_id)
        generation = _point_generation(conn, job_id)
        reference_generation = _point_generation(conn, reference_job_id)
    try:
        faces = _read_handoff_faces(plans, Path(path) if path else None, fps, rosters)
    except Exception:
        logging.getLogger(__name__).warning("Could not read bumper faces for %s", job_id, exc_info=True)
        faces = {}
    face_votes = defaultdict(list)
    for (before, after), (team, measured_frames) in faces.items():
        face_votes[before].append((team, 3.0, measured_frames))
        face_votes[after].append((team, 1.0, measured_frames))
    for segment, readings in face_votes.items():
        if segment in protected or len({team for team, _, _ in readings}) != 1:
            continue
        team, weight, _ = max(readings, key=lambda row: row[1])
        new_rows[segment] = (team, weight, {
            "method": "bumper_face_handoff",
            "anchor_frames": sorted(set().union(*(frames for _, _, frames in readings))),
        })
    with tx() as conn:
        if (generation != _point_generation(conn, job_id)
                or reference_generation != _point_generation(conn, reference_job_id)
                or pinned_alliances != _pinned_alliances(conn, reference_job_id)
                or peer_reads != _direct_bumper_reads(conn, reference_job_id)
                or (reverse and donor_faces != _donor_face_reads(conn, reference_job_id))
                or protected != _protected_segments(conn, job_id)):
            return 0
        if new_rows:
            conn.executemany(
                "INSERT INTO identity_evidence"
                " (evidence_id, job_id, segment_id, team_key, source, weight, details_json, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [(f"{segment}_reference", job_id, segment, team, REFERENCE_EVIDENCE, weight,
                  dumps({"reference_job_id": reference_job_id, **details}), now)
                 for segment, (team, weight, details) in new_rows.items()],
            )
            solve_job(job_id, conn=conn)
        return len(new_rows)


def _point_generation(conn, job_id):
    return conn.execute(
        "SELECT MAX(p.id) AS generation FROM track_points p JOIN tracks t USING (track_id) WHERE t.job_id = ?",
        (job_id,),
    ).fetchone()["generation"]


def _pinned_alliances(conn, job_id):
    return {
        row["alliance"] for row in conn.execute(
            "SELECT DISTINCT t.alliance FROM identity_evidence e"
            " JOIN track_segments s ON s.segment_id = e.segment_id"
            " JOIN tracks t ON t.track_id = s.track_id"
            " WHERE e.job_id = ? AND e.source = 'manual'",
            (job_id,),
        )
    }


def _protected_segments(conn, job_id):
    return {
        row["segment_id"] for row in conn.execute(
            "SELECT segment_id, source, details_json FROM identity_evidence"
            " WHERE job_id = ? AND source IN ('manual', 'bumper')",
            (job_id,),
        )
        if row["source"] == "manual" or not (loads(row["details_json"], {}) or {}).get("contrast")
    }


def _direct_bumper_reads(conn, job_id):
    return {
        (row["segment_id"], row["team_key"]) for row in conn.execute(
            "SELECT segment_id, team_key, details_json FROM identity_evidence"
            " WHERE job_id = ? AND source = 'bumper'",
            (job_id,),
        )
        if not (loads(row["details_json"], {}) or {}).get("contrast")
    }


def _donor_face_reads(conn, job_id):
    evidence = []
    for row in conn.execute(
        "SELECT segment_id, team_key, details_json FROM identity_evidence"
        " WHERE job_id = ? AND source = ? AND weight >= 3 ORDER BY segment_id",
        (job_id, REFERENCE_EVIDENCE),
    ):
        details = loads(row["details_json"], {}) or {}
        if details.get("method") == "bumper_face_handoff" and details.get("anchor_frames"):
            evidence.append((row["segment_id"], row["team_key"], set(details["anchor_frames"])))
    return evidence
