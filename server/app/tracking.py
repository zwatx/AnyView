from __future__ import annotations

from copy import copy
from dataclasses import dataclass, field
from itertools import combinations, permutations
from typing import Iterable

from .model_adapter import Detection


def _iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union else 0.0


def _field_distance(a: Detection, b: Detection) -> float | None:
    if a.field_x is None or a.field_y is None or b.field_x is None or b.field_y is None:
        return None
    return ((a.field_x - b.field_x) ** 2 + (a.field_y - b.field_y) ** 2) ** 0.5


def _bbox_center_y(det: Detection) -> float:
    return (det.bbox[1] + det.bbox[3]) / 2.0


def _alliance(label: str | None) -> str | None:
    value = (label or "").strip().lower()
    if "red" in value:
        return "red"
    if "blue" in value:
        return "blue"
    return None


@dataclass
class Track:
    track_id: int
    detection: Detection
    last_frame: int
    lost_frames: int = 0
    reacquired_count: int = 0
    ignored: bool = False
    vx: float = 0.0
    vy: float = 0.0
    history: list[tuple[int, Detection]] = field(default_factory=list)
    state: str = "active"
    anchor_field_x: float | None = None
    anchor_field_y: float | None = None
    field_vx: float = 0.0
    field_vy: float = 0.0


@dataclass
class TentativeDetection:
    detection: Detection
    reason: str


class HybridRobotTracker:
    """Conservative FRC tracker that prefers lost IDs over risky jumps.

    The tracker remembers each robot's last trusted field position for a long
    time. Long-lost tracks may only reacquire near that anchor, which prevents a
    missing robot's ID from jumping across the field when detections stutter.
    """

    MAX_ROBOTS = 6

    def __init__(
        self,
        high_confidence: float = 0.5,
        low_confidence: float = 0.1,
        iou_threshold: float = 0.2,
        fps: float = 30.0,
        coast_seconds: float = 0.75,
        reacquire_seconds: float = 4.0,
        long_lost_seconds: float = 30.0,
        active_field_gate: float = 0.12,
        reacquire_field_gate: float = 0.2,
        long_lost_anchor_gate: float = 0.16,
        max_field_speed_per_second: float = 0.65,
        active_field_jitter: float = 0.035,
        no_cross_field_gate: float = 0.18,
        assignment_margin: float = 0.35,
        lost_competitor_margin: float = 0.035,
        bbox_motion_weight: float = 0.002,
        active_bbox_jitter: float = 24.0,
        max_bbox_speed_per_second: float = 650.0,
        coast_prediction_seconds: float = 0.1,
    ) -> None:
        self.high_confidence = high_confidence
        self.low_confidence = low_confidence
        self.iou_threshold = iou_threshold
        self.fps = max(1.0, fps or 30.0)
        self.coast_frames = max(1, int(self.fps * coast_seconds))
        self.reacquire_frames = max(self.coast_frames + 1, int(self.fps * reacquire_seconds))
        self.long_lost_frames = max(self.reacquire_frames + 1, int(self.fps * long_lost_seconds))
        self.active_field_gate = active_field_gate
        self.reacquire_field_gate = reacquire_field_gate
        self.long_lost_anchor_gate = long_lost_anchor_gate
        self.max_field_speed_per_second = max_field_speed_per_second
        self.active_field_jitter = active_field_jitter
        self.no_cross_field_gate = no_cross_field_gate
        self.assignment_margin = assignment_margin
        self.lost_competitor_margin = lost_competitor_margin
        self.bbox_motion_weight = bbox_motion_weight
        self.active_bbox_jitter = active_bbox_jitter
        self.max_bbox_speed_per_second = max_bbox_speed_per_second
        self.coast_prediction_seconds = max(0.0, coast_prediction_seconds)
        self._red_ids: list[int] = [3, 2, 1]
        self._blue_ids: list[int] = [6, 5, 4]
        self.tracks: dict[int, Track] = {}
        self.tentative_detections: list[TentativeDetection] = []
        self.events: list[dict[str, object]] = []
        # Historical per-robot-id counters that survive retirement and ID reuse,
        # unlike Track.lost_frames which only reflects the current gap.
        self.loss_stats: dict[int, dict[str, int]] = {}

    def _stats_for(self, track_id: int) -> dict[str, int]:
        return self.loss_stats.setdefault(track_id, {
            "total_lost_frames": 0,
            "lost_episodes": 0,
            "reacquired_count": 0,
        })

    def _assign_id(self, alliance: str | None) -> int | None:
        if alliance == "red":
            return self._red_ids.pop() if self._red_ids else None
        if alliance == "blue":
            return self._blue_ids.pop() if self._blue_ids else None
        return None

    def _release_id(self, track_id: int) -> None:
        pool = self._red_ids if track_id <= 3 else self._blue_ids
        if track_id not in pool:
            pool.append(track_id)
            pool.sort(reverse=True)

    @staticmethod
    def _bbox_center(det: Detection) -> tuple[float, float]:
        x1, y1, x2, y2 = det.bbox
        return ((x1 + x2) / 2.0, (y1 + y2) / 2.0)

    def _state_for(self, track: Track, frame_index: int) -> str:
        missing = frame_index - track.last_frame
        if missing <= 0:
            return "active"
        if missing <= self.coast_frames:
            return "coasting"
        if missing <= self.reacquire_frames:
            return "lost"
        if missing <= self.long_lost_frames:
            return "lost_anchor"
        return "retired"

    def _field_prediction(self, track: Track, frame_delta: int) -> tuple[float | None, float | None]:
        if track.detection.field_x is None or track.detection.field_y is None:
            return track.anchor_field_x, track.anchor_field_y
        if frame_delta > self.reacquire_frames:
            return track.anchor_field_x, track.anchor_field_y
        dt = max(0.0, frame_delta / self.fps)
        if frame_delta <= self.coast_frames:
            dt = min(dt, self.coast_prediction_seconds)
        return (
            max(0.0, min(1.0, track.detection.field_x + track.field_vx * dt)),
            max(0.0, min(1.0, track.detection.field_y + track.field_vy * dt)),
        )

    def _active_motion_gate(self, missing: int) -> float:
        dt = max(1 / self.fps, missing / self.fps)
        speed_gate = self.active_field_jitter + self.max_field_speed_per_second * dt
        return min(self.active_field_gate, speed_gate)

    def _active_bbox_motion_gate(self, missing: int) -> float:
        dt = max(1 / self.fps, missing / self.fps)
        return self.active_bbox_jitter + self.max_bbox_speed_per_second * dt

    def _candidate_score(self, track: Track, det: Detection, frame_index: int) -> tuple[float, str, float | None] | None:
        alliance = _alliance(det.label)
        if alliance == "red" and track.track_id > 3:
            return None
        if alliance == "blue" and track.track_id <= 3:
            return None
        if alliance is None:
            return None

        missing = max(0, frame_index - track.last_frame)
        state = self._state_for(track, frame_index)
        if state == "retired":
            return None

        field_dist = _field_distance(track.detection, det)
        pred_x, pred_y = self._field_prediction(track, missing)
        bbox_motion_penalty = 0.0
        predicted_bbox = self._predicted_bbox(track, missing)
        pred_cx, pred_cy = self._bbox_center(Detection(
            bbox=predicted_bbox,
            confidence=track.detection.confidence,
            class_id=track.detection.class_id,
            label=track.detection.label,
            field_x=track.detection.field_x,
            field_y=track.detection.field_y,
        ))
        det_cx, det_cy = self._bbox_center(det)
        bbox_motion_dist = ((pred_cx - det_cx) ** 2 + (pred_cy - det_cy) ** 2) ** 0.5
        if state in {"active", "coasting"} and bbox_motion_dist > self._active_bbox_motion_gate(missing):
            return None
        bbox_motion_penalty = bbox_motion_dist * self.bbox_motion_weight

        if pred_x is not None and pred_y is not None and det.field_x is not None and det.field_y is not None:
            field_dist = ((pred_x - det.field_x) ** 2 + (pred_y - det.field_y) ** 2) ** 0.5
            implied_speed = field_dist / max(1 / self.fps, missing / self.fps)
            if state in {"active", "coasting"}:
                gate = self._active_motion_gate(missing)
                if field_dist > gate or implied_speed > self.max_field_speed_per_second:
                    return None
            elif state == "lost":
                if field_dist > self.reacquire_field_gate:
                    return None
            else:
                anchor_x, anchor_y = track.anchor_field_x, track.anchor_field_y
                if anchor_x is None or anchor_y is None:
                    return None
                anchor_dist = ((anchor_x - det.field_x) ** 2 + (anchor_y - det.field_y) ** 2) ** 0.5
                if anchor_dist > self.long_lost_anchor_gate:
                    return None
                field_dist = anchor_dist
        else:
            iou = _iou(predicted_bbox, det.bbox)
            if state in {"lost", "lost_anchor"}:
                return None
            if iou < self.iou_threshold:
                old_cx, old_cy = self._bbox_center(track.detection)
                new_cx, new_cy = self._bbox_center(det)
                if ((old_cx - new_cx) ** 2 + (old_cy - new_cy) ** 2) ** 0.5 > 90:
                    return None
            field_dist = 1.0 - iou

        state_bonus = {"active": 3.0, "coasting": 2.5, "lost": 1.4, "lost_anchor": 0.4}.get(state, 0.0)
        confidence_bonus = det.confidence * 0.25
        return state_bonus + confidence_bonus - (field_dist or 0.0) * 5.0 - bbox_motion_penalty - missing / self.fps * 0.03, state, field_dist

    def _predicted_bbox(self, track: Track, frame_delta: int) -> tuple[float, float, float, float]:
        dx = track.vx * frame_delta
        dy = track.vy * frame_delta
        x1, y1, x2, y2 = track.detection.bbox
        return (x1 + dx, y1 + dy, x2 + dx, y2 + dy)

    def predicted_detection(self, track: Track, frame_index: int) -> Detection:
        frame_delta = max(0, frame_index - track.last_frame)
        det = copy(track.detection)
        det.bbox = self._predicted_bbox(track, frame_delta)
        pred_x, pred_y = self._field_prediction(track, frame_delta)
        det.field_x = pred_x
        det.field_y = pred_y
        det.confidence = min(det.confidence, 0.01)
        return det

    def _best_assignment(
        self,
        track_ids: list[int],
        dets: list[Detection],
        frame_index: int,
    ) -> tuple[list[tuple[int, int, str]], set[int]]:
        candidates: dict[tuple[int, int], tuple[float, str, float | None]] = {}
        for ti, track_id in enumerate(track_ids):
            track = self.tracks[track_id]
            for di, det in enumerate(dets):
                score = self._candidate_score(track, det, frame_index)
                if score is not None:
                    candidates[(ti, di)] = score

        for di in range(len(dets)):
            lost_claims = [
                (ti, value)
                for (ti, candidate_di), value in candidates.items()
                if candidate_di == di and value[1] in {"lost", "lost_anchor"} and value[2] is not None
            ]
            if len(lost_claims) < 2:
                continue
            distances = sorted(value[2] for _, value in lost_claims if value[2] is not None)
            if len(distances) >= 2 and distances[1] - distances[0] < self.lost_competitor_margin:
                for ti, _ in lost_claims:
                    del candidates[(ti, di)]
                self.tentative_detections.append(TentativeDetection(dets[di], "ambiguous_lost_anchor_assignment"))
                self.events.append({
                    "event_type": "blocked_lost_anchor_assignment",
                    "frame_index": frame_index,
                    "reason": "ambiguous_lost_anchor_assignment",
                })
                continue
            best_dist = distances[0]
            for ti, value in lost_claims:
                field_dist = value[2]
                if field_dist is not None and field_dist > best_dist + self.lost_competitor_margin:
                    del candidates[(ti, di)]

        best_score = float("-inf")
        best_pairs: list[tuple[int, int, str]] = []
        second_best_score = float("-inf")
        second_best_pairs: list[tuple[int, int, str]] = []
        track_indices = range(len(track_ids))
        det_indices = range(len(dets))

        def crosses_nearby_tracks(pairs: list[tuple[int, int, str]]) -> bool:
            for i, (track_a_id, det_a_idx, _) in enumerate(pairs):
                track_a = self.tracks[track_a_id]
                det_a = dets[det_a_idx]
                if track_a.detection.field_x is None or track_a.detection.field_y is None:
                    continue
                if det_a.field_x is None or det_a.field_y is None:
                    continue
                for track_b_id, det_b_idx, _ in pairs[i + 1:]:
                    track_b = self.tracks[track_b_id]
                    det_b = dets[det_b_idx]
                    if track_b.detection.field_x is None or track_b.detection.field_y is None:
                        continue
                    if det_b.field_x is None or det_b.field_y is None:
                        continue
                    prev_dx = track_a.detection.field_x - track_b.detection.field_x
                    prev_dy = track_a.detection.field_y - track_b.detection.field_y
                    prev_dist = (prev_dx ** 2 + prev_dy ** 2) ** 0.5
                    if prev_dist > self.no_cross_field_gate:
                        continue
                    next_dx = det_a.field_x - det_b.field_x
                    next_dy = det_a.field_y - det_b.field_y
                    if abs(prev_dx) >= abs(prev_dy):
                        if prev_dx * next_dx < 0:
                            return True
                    elif prev_dy * next_dy < 0:
                        return True
            return False

        def motion_model_disagrees(pairs: list[tuple[int, int, str]]) -> bool:
            active_pairs = {track_id: det_idx for track_id, det_idx, state in pairs if state in {"active", "coasting"}}
            if len(active_pairs) < 2:
                return False
            for track_id, det_idx in active_pairs.items():
                track = self.tracks[track_id]
                det = dets[det_idx]
                missing = max(0, frame_index - track.last_frame)
                own_bbox = self._predicted_bbox(track, missing)
                own_cx, own_cy = self._bbox_center(Detection(
                    bbox=own_bbox,
                    confidence=track.detection.confidence,
                    class_id=track.detection.class_id,
                    label=track.detection.label,
                    field_x=track.detection.field_x,
                    field_y=track.detection.field_y,
                ))
                det_cx, det_cy = self._bbox_center(det)
                own_bbox_dist = ((own_cx - det_cx) ** 2 + (own_cy - det_cy) ** 2) ** 0.5
                own_field_dist = None
                pred_x, pred_y = self._field_prediction(track, missing)
                if pred_x is not None and pred_y is not None and det.field_x is not None and det.field_y is not None:
                    own_field_dist = ((pred_x - det.field_x) ** 2 + (pred_y - det.field_y) ** 2) ** 0.5

                for other_id, other_det_idx in active_pairs.items():
                    if other_id == track_id or other_det_idx == det_idx:
                        continue
                    other = self.tracks[other_id]
                    other_missing = max(0, frame_index - other.last_frame)
                    other_bbox = self._predicted_bbox(other, other_missing)
                    other_cx, other_cy = self._bbox_center(Detection(
                        bbox=other_bbox,
                        confidence=other.detection.confidence,
                        class_id=other.detection.class_id,
                        label=other.detection.label,
                        field_x=other.detection.field_x,
                        field_y=other.detection.field_y,
                    ))
                    other_bbox_dist = ((other_cx - det_cx) ** 2 + (other_cy - det_cy) ** 2) ** 0.5
                    other_field_dist = None
                    other_pred_x, other_pred_y = self._field_prediction(other, other_missing)
                    if other_pred_x is not None and other_pred_y is not None and det.field_x is not None and det.field_y is not None:
                        other_field_dist = ((other_pred_x - det.field_x) ** 2 + (other_pred_y - det.field_y) ** 2) ** 0.5

                    bbox_prefers_other = other_bbox_dist + 12 < own_bbox_dist
                    field_prefers_other = (
                        own_field_dist is not None
                        and other_field_dist is not None
                        and other_field_dist + self.active_field_jitter < own_field_dist
                    )
                    if bbox_prefers_other and (field_prefers_other or own_field_dist is None):
                        return True
            return False

        for size in range(min(len(track_ids), len(dets)), 0, -1):
            for chosen_tracks in combinations(track_indices, size):
                for chosen_dets in permutations(det_indices, size):
                    total = 0.0
                    pairs: list[tuple[int, int, str]] = []
                    valid = True
                    for ti, di in zip(chosen_tracks, chosen_dets, strict=True):
                        candidate = candidates.get((ti, di))
                        if candidate is None:
                            valid = False
                            break
                        score, state, _ = candidate
                        total += score
                        pairs.append((track_ids[ti], di, state))
                    if not valid or crosses_nearby_tracks(pairs) or motion_model_disagrees(pairs):
                        continue
                    if total > best_score:
                        second_best_score = best_score
                        second_best_pairs = best_pairs
                        best_score = total
                        best_pairs = pairs
                    elif total > second_best_score:
                        second_best_score = total
                        second_best_pairs = pairs
            if best_pairs:
                break
        if len(best_pairs) > 1 and second_best_score > float("-inf") and best_score - second_best_score < self.assignment_margin:
            # Only block the pairings the top two assignments disagree on; pairings
            # they agree on are unambiguous and keeping them avoids coasting the
            # whole alliance every time two robots overlap.
            second_set = {(track_id, di) for track_id, di, _ in second_best_pairs}
            stable_pairs = [p for p in best_pairs if (p[0], p[1]) in second_set]
            ambiguous_pairs = [p for p in best_pairs if (p[0], p[1]) not in second_set]
            for _, di, _ in ambiguous_pairs:
                self.tentative_detections.append(TentativeDetection(dets[di], "ambiguous_overlap_assignment"))
            self.events.append({
                "event_type": "blocked_overlap_swap",
                "frame_index": frame_index,
                "reason": "ambiguous_overlap_assignment",
                "blocked_track_ids": [track_id for track_id, _, _ in ambiguous_pairs],
                "kept_track_ids": [track_id for track_id, _, _ in stable_pairs],
            })
            return stable_pairs, {di for _, di, _ in stable_pairs}
        return best_pairs, {di for _, di, _ in best_pairs}

    def _mark_unmatched_tracks(self, frame_index: int, unmatched_track_ids: set[int]) -> None:
        for track_id in list(unmatched_track_ids):
            track = self.tracks[track_id]
            previous_state = track.state
            previous_lost = track.lost_frames
            track.lost_frames = frame_index - track.last_frame
            stats = self._stats_for(track_id)
            stats["total_lost_frames"] += max(0, track.lost_frames - previous_lost)
            if previous_lost <= 0 and track.lost_frames > 0:
                stats["lost_episodes"] += 1
            track.state = self._state_for(track, frame_index)
            if track.state != previous_state and track.state in {"lost", "lost_anchor"}:
                self.events.append({"event_type": track.state, "track_id": track_id, "frame_index": frame_index})
            if track.state == "retired":
                del self.tracks[track_id]
                self._release_id(track_id)
                self.events.append({"event_type": "retired", "track_id": track_id, "frame_index": frame_index})

    def _update_track(self, track: Track, det: Detection, frame_index: int, state_before: str) -> None:
        previous = track.detection
        frame_delta = max(1, frame_index - track.last_frame)
        old_cx, old_cy = self._bbox_center(previous)
        new_cx, new_cy = self._bbox_center(det)
        track.vx = track.vx * 0.65 + ((new_cx - old_cx) / frame_delta) * 0.35
        track.vy = track.vy * 0.65 + ((new_cy - old_cy) / frame_delta) * 0.35
        if previous.field_x is not None and previous.field_y is not None and det.field_x is not None and det.field_y is not None:
            dt = max(1 / self.fps, frame_delta / self.fps)
            track.field_vx = track.field_vx * 0.65 + ((det.field_x - previous.field_x) / dt) * 0.35
            track.field_vy = track.field_vy * 0.65 + ((det.field_y - previous.field_y) / dt) * 0.35
            track.anchor_field_x = det.field_x
            track.anchor_field_y = det.field_y
        track.detection = det
        track.last_frame = frame_index
        track.lost_frames = 0
        track.state = "active"
        track.history.append((frame_index, det))
        if state_before in {"lost", "lost_anchor", "coasting"}:
            track.reacquired_count += 1
            self._stats_for(track.track_id)["reacquired_count"] += 1
            self.events.append({"event_type": "reacquired_near_anchor", "track_id": track.track_id, "frame_index": frame_index})

    def update(self, frame_index: int, detections: Iterable[Detection], frame: object | None = None) -> list[Track]:
        self.tentative_detections = []
        usable = [d for d in detections if d.confidence >= self.low_confidence and _alliance(d.label) is not None]
        high = [d for d in usable if d.confidence >= self.high_confidence]

        matched_track_ids: set[int] = set()
        matched_det_ids: set[int] = set()

        for alliance, ids in (("red", [1, 2, 3]), ("blue", [4, 5, 6])):
            alliance_dets = [d for d in usable if _alliance(d.label) == alliance]
            alliance_track_ids = [tid for tid in ids if tid in self.tracks]
            pairs, used_indices = self._best_assignment(alliance_track_ids, alliance_dets, frame_index)
            for track_id, det_idx, state_before in pairs:
                det = alliance_dets[det_idx]
                self._update_track(self.tracks[track_id], det, frame_index, state_before)
                matched_track_ids.add(track_id)
                matched_det_ids.add(id(det))

            new_dets = [d for i, d in enumerate(alliance_dets) if i not in used_indices and d.confidence >= self.high_confidence]
            reserved_unmatched_ids = [
                tid
                for tid in alliance_track_ids
                if tid not in matched_track_ids and self._state_for(self.tracks[tid], frame_index) != "retired"
            ]
            for det in new_dets:
                if reserved_unmatched_ids:
                    self.tentative_detections.append(TentativeDetection(det, "reserved_lost_anchor_blocks_new_id"))
                    self.events.append({
                        "event_type": "blocked_long_jump",
                        "frame_index": frame_index,
                        "reason": "reserved_lost_anchor_blocks_new_id",
                        "reserved_track_ids": reserved_unmatched_ids,
                    })
                    continue
                tid = self._assign_id(alliance)
                if tid is None:
                    self.tentative_detections.append(TentativeDetection(det, "no_safe_slot_available"))
                    self.events.append({"event_type": "tentative_unassigned", "frame_index": frame_index, "reason": "no_safe_slot_available"})
                    continue
                self.tracks[tid] = Track(
                    track_id=tid,
                    detection=det,
                    last_frame=frame_index,
                    history=[(frame_index, det)],
                    anchor_field_x=det.field_x,
                    anchor_field_y=det.field_y,
                    state="active",
                )
                matched_track_ids.add(tid)
                matched_det_ids.add(id(det))

        for det in usable:
            if id(det) not in matched_det_ids and det.confidence >= self.high_confidence:
                self.tentative_detections.append(TentativeDetection(det, "blocked_long_jump_or_ambiguous"))
                self.events.append({"event_type": "blocked_long_jump", "frame_index": frame_index, "reason": "blocked_long_jump_or_ambiguous"})

        self._mark_unmatched_tracks(frame_index, set(self.tracks) - matched_track_ids)
        return [track for track in self.tracks.values() if track.state in {"active", "coasting"}]


class ByteTrackLayer:
    """ByteTrack-style association layer for post-homography robot tracks.

    Caps at 6 simultaneous robots (IDs 1-6). IDs 1-3 are reserved for red,
    4-6 for blue. Initial IDs are assigned by alliance and vertical position:
    red robots sorted highest-on-screen first get 1-3, blue robots sorted
    lowest-on-screen first get 4-6.
    """

    MAX_ROBOTS = 6

    def __init__(
        self,
        high_confidence: float = 0.5,
        low_confidence: float = 0.1,
        iou_threshold: float = 0.2,
        field_gate: float = 0.2,
        max_lost_frames: int = 30,
        fps: float = 30.0,
        max_lost_seconds: float | None = 0.45,
        recovery_field_gate: float = 0.28,
        recovery_iou_threshold: float = 0.4,
    ) -> None:
        self.high_confidence = high_confidence
        self.low_confidence = low_confidence
        self.iou_threshold = iou_threshold
        self.field_gate = field_gate
        self.max_lost_frames = max(1, int(fps * max_lost_seconds)) if max_lost_seconds is not None else max_lost_frames
        self.recovery_field_gate = recovery_field_gate
        self.recovery_iou_threshold = recovery_iou_threshold
        self._red_ids: list[int] = [3, 2, 1]
        self._blue_ids: list[int] = [6, 5, 4]
        self.tracks: dict[int, Track] = {}
        self.loss_stats: dict[int, dict[str, int]] = {}

    def _stats_for(self, track_id: int) -> dict[str, int]:
        return self.loss_stats.setdefault(track_id, {
            "total_lost_frames": 0,
            "lost_episodes": 0,
            "reacquired_count": 0,
        })

    def _assign_id(self, alliance: str | None) -> int | None:
        if alliance == "red":
            return self._red_ids.pop() if self._red_ids else None
        if alliance == "blue":
            return self._blue_ids.pop() if self._blue_ids else None
        return None

    def _release_id(self, track_id: int) -> None:
        pool = self._red_ids if track_id <= 3 else self._blue_ids
        if track_id not in pool:
            pool.append(track_id)
            pool.sort(reverse=True)

    def ignore_track(self, track_id: int) -> bool:
        if track_id in self.tracks:
            self.tracks[track_id].ignored = True
            del self.tracks[track_id]
            self._release_id(track_id)
            return True
        return False

    def update(self, frame_index: int, detections: Iterable[Detection], frame: object | None = None) -> list[Track]:
        usable = [d for d in detections if d.confidence >= self.low_confidence]
        high = [d for d in usable if d.confidence >= self.high_confidence]
        low = [d for d in usable if d.confidence < self.high_confidence]
        unmatched_tracks = set(self.tracks.keys())
        matched_dets: set[int] = set()

        def predicted_bbox(track: Track) -> tuple[float, float, float, float]:
            if track.lost_frames <= 0:
                return track.detection.bbox
            dx = track.vx * track.lost_frames
            dy = track.vy * track.lost_frames
            x1, y1, x2, y2 = track.detection.bbox
            return (x1 + dx, y1 + dy, x2 + dx, y2 + dy)

        def associate(candidates: list[Detection]) -> None:
            nonlocal unmatched_tracks
            for det_idx, det in enumerate(candidates):
                best_track_id = None
                best_score = -1.0
                for track_id in list(unmatched_tracks):
                    track = self.tracks[track_id]
                    if track.lost_frames > 0:
                        continue
                    alliance = _alliance(det.label)
                    if alliance == "red" and track_id > 3:
                        continue
                    if alliance == "blue" and track_id <= 3:
                        continue
                    if alliance is None:
                        continue
                    dist = _field_distance(track.detection, det)
                    if dist is not None and dist <= self.field_gate:
                        score = 2.0 - dist
                    else:
                        iou = _iou(track.detection.bbox, det.bbox)
                        if iou < self.iou_threshold:
                            continue
                        score = iou
                    if score > best_score:
                        best_score = score
                        best_track_id = track_id
                if best_track_id:
                    track = self.tracks[best_track_id]
                    if track.lost_frames:
                        track.reacquired_count += 1
                        self._stats_for(best_track_id)["reacquired_count"] += 1
                    previous = track.detection
                    frame_delta = max(1, frame_index - track.last_frame)
                    track.detection = det
                    track.last_frame = frame_index
                    track.lost_frames = 0
                    old_cx = (previous.bbox[0] + previous.bbox[2]) / 2
                    old_cy = (previous.bbox[1] + previous.bbox[3]) / 2
                    new_cx = (det.bbox[0] + det.bbox[2]) / 2
                    new_cy = (det.bbox[1] + det.bbox[3]) / 2
                    track.vx = (track.vx * 0.55) + (((new_cx - old_cx) / frame_delta) * 0.45)
                    track.vy = (track.vy * 0.55) + (((new_cy - old_cy) / frame_delta) * 0.45)
                    track.history.append((frame_index, det))
                    unmatched_tracks.remove(best_track_id)
                    matched_dets.add(id(det))

        associate(high)
        associate(low)

        lost_track_ids = {tid for tid in unmatched_tracks if self.tracks[tid].lost_frames > 0}
        if lost_track_ids:
            for det in high:
                if id(det) in matched_dets:
                    continue
                best_track_id = None
                best_score = -1.0
                for track_id in list(lost_track_ids):
                    track = self.tracks[track_id]
                    alliance = _alliance(det.label)
                    if alliance == "red" and track_id > 3:
                        continue
                    if alliance == "blue" and track_id <= 3:
                        continue
                    if alliance is None:
                        continue
                    dist = _field_distance(track.detection, det)
                    predicted = predicted_bbox(track)
                    iou = _iou(predicted, det.bbox)
                    if dist is not None:
                        if dist > self.recovery_field_gate or iou < self.iou_threshold:
                            continue
                        score = 2.0 - dist
                    else:
                        if iou < self.recovery_iou_threshold:
                            continue
                        score = iou - (track.lost_frames * 0.05)
                    if score > best_score:
                        best_score = score
                        best_track_id = track_id
                if best_track_id:
                    track = self.tracks[best_track_id]
                    track.reacquired_count += 1
                    self._stats_for(best_track_id)["reacquired_count"] += 1
                    previous = track.detection
                    frame_delta = max(1, frame_index - track.last_frame)
                    track.detection = det
                    track.last_frame = frame_index
                    track.lost_frames = 0
                    old_cx = (previous.bbox[0] + previous.bbox[2]) / 2
                    old_cy = (previous.bbox[1] + previous.bbox[3]) / 2
                    new_cx = (det.bbox[0] + det.bbox[2]) / 2
                    new_cy = (det.bbox[1] + det.bbox[3]) / 2
                    track.vx = (track.vx * 0.4) + (((new_cx - old_cx) / frame_delta) * 0.6)
                    track.vy = (track.vy * 0.4) + (((new_cy - old_cy) / frame_delta) * 0.6)
                    track.history.append((frame_index, det))
                    unmatched_tracks.remove(best_track_id)
                    lost_track_ids.discard(best_track_id)
                    matched_dets.add(id(det))

        new_dets = [d for d in high if id(d) not in matched_dets]
        if new_dets and (self._red_ids or self._blue_ids):
            red_dets = sorted(
                [d for d in new_dets if _alliance(d.label) == "red"],
                key=_bbox_center_y,
            )
            blue_dets = sorted(
                [d for d in new_dets if _alliance(d.label) == "blue"],
                key=lambda d: -_bbox_center_y(d),
            )
            for det in red_dets + blue_dets:
                tid = self._assign_id(_alliance(det.label))
                if tid is None:
                    break
                self.tracks[tid] = Track(
                    track_id=tid,
                    detection=det,
                    last_frame=frame_index,
                    history=[(frame_index, det)],
                )

        for track_id in list(unmatched_tracks):
            track = self.tracks[track_id]
            previous_lost = track.lost_frames
            track.lost_frames = frame_index - track.last_frame
            stats = self._stats_for(track_id)
            stats["total_lost_frames"] += max(0, track.lost_frames - previous_lost)
            if previous_lost <= 0 and track.lost_frames > 0:
                stats["lost_episodes"] += 1
            if track.lost_frames > self.max_lost_frames:
                del self.tracks[track_id]
                self._release_id(track_id)

        return list(self.tracks.values())
