from __future__ import annotations

from dataclasses import dataclass, field
from math import hypot
from typing import Iterable

import numpy as np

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


def _bbox_center_y(det: Detection) -> float:
    return (det.bbox[1] + det.bbox[3]) / 2.0


class _BoxKalman:
    """Constant-velocity Kalman filter over bbox [cx, cy, w, h].

    Noise scales with box height (ByteTrack convention) so far-away robots
    get proportionally tighter filtering. dt is measured in source-frame
    indices, which keeps behavior consistent across frame sampling rates.
    """

    _STD_POS = 1.0 / 20.0
    _STD_VEL = 1.0 / 160.0
    # velocity decay per source frame while coasting without measurements;
    # keeps short occlusion prediction useful without long-gap runaway
    _COAST_DECAY = 0.98

    def __init__(self, bbox: tuple[float, float, float, float]) -> None:
        cx, cy, w, h = self._to_cxcywh(bbox)
        self.x = np.array([cx, cy, w, h, 0.0, 0.0, 0.0, 0.0], dtype=np.float64)
        std = [
            2 * self._STD_POS * h, 2 * self._STD_POS * h,
            2 * self._STD_POS * h, 2 * self._STD_POS * h,
            10 * self._STD_VEL * h, 10 * self._STD_VEL * h,
            10 * self._STD_VEL * h, 10 * self._STD_VEL * h,
        ]
        self.P = np.diag(np.square(std))

    @staticmethod
    def _to_cxcywh(bbox: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
        x1, y1, x2, y2 = bbox
        return (x1 + x2) / 2.0, (y1 + y2) / 2.0, max(1.0, x2 - x1), max(1.0, y2 - y1)

    def predict(self, dt: float, coasting: bool = False) -> None:
        if dt <= 0:
            return
        if coasting:
            decay = self._COAST_DECAY ** dt
            self.x[4:] *= decay
        F = np.eye(8)
        for i in range(4):
            F[i, i + 4] = dt
        h = max(1.0, self.x[3])
        q_pos = (self._STD_POS * h) ** 2 * dt
        q_vel = (self._STD_VEL * h) ** 2 * dt
        Q = np.diag([q_pos] * 4 + [q_vel] * 4)
        self.x = F @ self.x
        self.P = F @ self.P @ F.T + Q
        self.x[2] = max(1.0, self.x[2])
        self.x[3] = max(1.0, self.x[3])

    def update(self, bbox: tuple[float, float, float, float]) -> None:
        z = np.array(self._to_cxcywh(bbox), dtype=np.float64)
        H = np.zeros((4, 8))
        H[:4, :4] = np.eye(4)
        h = max(1.0, self.x[3])
        R = np.diag([(self._STD_POS * h) ** 2] * 4)
        y = z - H @ self.x
        S = H @ self.P @ H.T + R
        K = self.P @ H.T @ np.linalg.inv(S)
        self.x = self.x + K @ y
        self.P = (np.eye(8) - K @ H) @ self.P
        self.x[2] = max(1.0, self.x[2])
        self.x[3] = max(1.0, self.x[3])

    def bbox(self) -> tuple[float, float, float, float]:
        cx, cy, w, h = self.x[:4]
        return (cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0)


class _FieldKalman:
    """Constant-velocity Kalman filter over normalized field position."""

    _STD_POS = 0.008     # homography + bbox noise, in field units (0..1)
    _STD_VEL = 0.002     # per source frame
    _COAST_DECAY = 0.98

    def __init__(self, fx: float, fy: float) -> None:
        self.x = np.array([fx, fy, 0.0, 0.0], dtype=np.float64)
        self.P = np.diag([self._STD_POS ** 2 * 4] * 2 + [self._STD_VEL ** 2 * 100] * 2)

    def predict(self, dt: float, coasting: bool = False) -> None:
        if dt <= 0:
            return
        if coasting:
            self.x[2:] *= self._COAST_DECAY ** dt
        F = np.eye(4)
        F[0, 2] = F[1, 3] = dt
        Q = np.diag([self._STD_POS ** 2 * dt] * 2 + [self._STD_VEL ** 2 * dt] * 2)
        self.x = F @ self.x
        self.P = F @ self.P @ F.T + Q

    def update(self, fx: float, fy: float) -> None:
        z = np.array([fx, fy], dtype=np.float64)
        H = np.zeros((2, 4))
        H[:2, :2] = np.eye(2)
        R = np.diag([self._STD_POS ** 2] * 2)
        y = z - H @ self.x
        S = H @ self.P @ H.T + R
        K = self.P @ H.T @ np.linalg.inv(S)
        self.x = self.x + K @ y
        self.P = (np.eye(4) - K @ H) @ self.P

    def pos(self) -> tuple[float, float]:
        return float(self.x[0]), float(self.x[1])


@dataclass
class Track:
    track_id: int
    detection: Detection
    last_frame: int
    lost_frames: int = 0
    reacquired_count: int = 0
    ignored: bool = False
    history: list[tuple[int, Detection]] = field(default_factory=list)
    kf: _BoxKalman | None = None
    fkf: _FieldKalman | None = None

    def predicted_bbox(self) -> tuple[float, float, float, float]:
        return self.kf.bbox() if self.kf is not None else self.detection.bbox

    def predicted_field(self) -> tuple[float, float] | None:
        if self.fkf is not None:
            return self.fkf.pos()
        if self.detection.field_x is not None and self.detection.field_y is not None:
            return self.detection.field_x, self.detection.field_y
        return None


class ByteTrackLayer:
    """ByteTrack-style association layer with Kalman motion models.

    Caps at 6 simultaneous robots (IDs 1-6). IDs 1-3 are reserved for red,
    4-6 for blue. Initial IDs are assigned by alliance and vertical position:
    red robots sorted highest-on-screen first get 1-3, blue robots sorted
    lowest-on-screen first get 4-6.

    Each track carries a constant-velocity Kalman filter in bbox space and
    (when a homography is active) in field space. Association is scored
    against the *predicted* state, so tracks follow robots through
    occlusions instead of waiting at the last seen box. Matched detections
    are overwritten with the filtered state, which smooths the boxes and
    field positions the rest of the app consumes.
    """

    MAX_ROBOTS = 6

    # conflict episode hysteresis: enter a same-color proximity episode when
    # predicted positions come within CONFLICT_ENTER of each other, close it
    # once they separate past CONFLICT_EXIT (field units), or an IoU fallback
    # when field coords are unavailable.
    CONFLICT_ENTER = 0.10
    CONFLICT_EXIT = 0.16
    CONFLICT_IOU_ENTER = 0.3
    CONFLICT_IOU_EXIT = 0.15
    WEAK_RECOVERY_MIN_CONFIDENCE = 0.23
    RECENT_RECOVERY_MAX_SECONDS = 0.35
    RECENT_RECOVERY_FIELD_GATE = 0.18
    UNCLAIMED_RECOVERY_MIN_CONFIDENCE = 0.60
    UNCLAIMED_RECOVERY_PEER_SECONDS = 0.5
    UNCLAIMED_RECOVERY_LOST_SECONDS = 0.6
    UNCLAIMED_RECOVERY_CONFIRM_SECONDS = 0.3
    UNCLAIMED_RECOVERY_MIN_SEPARATION = 0.09

    def __init__(
        self,
        high_confidence: float = 0.5,
        low_confidence: float = 0.1,
        iou_threshold: float = 0.2,
        field_gate: float = 0.12,
        max_lost_frames: int = 30,
        fps: float = 30.0,
        max_lost_seconds: float = 4.0,
        recovery_field_gate: float = 0.5,
        recovery_iou_threshold: float = 0.08,
        prediction_horizon_seconds: float | None = None,
        weak_recovery_field_gate: float | None = None,
    ) -> None:
        self.high_confidence = high_confidence
        self.low_confidence = low_confidence
        self.iou_threshold = iou_threshold
        self.field_gate = field_gate
        self.fps = fps or 30.0
        self.max_lost_frames = max(max_lost_frames, int(fps * max_lost_seconds))
        self.recovery_field_gate = recovery_field_gate
        self.recovery_iou_threshold = recovery_iou_threshold
        self.weak_recovery_field_gate = weak_recovery_field_gate
        self._prediction_horizon_frames = (
            self.fps * prediction_horizon_seconds if prediction_horizon_seconds is not None else None
        )
        self._red_ids: list[int] = [3, 2, 1]
        self._blue_ids: list[int] = [6, 5, 4]
        self.tracks: dict[int, Track] = {}
        self._kf_frame: dict[int, int] = {}  # track_id → frame the KF was last advanced to
        # Unmatched observations held while confirming that a long-lost slot
        # is the only identity that can own them.
        self._unclaimed: dict[int, tuple[int, int, tuple[float, float]]] = {}
        # identity-risk instrumentation (pure bookkeeping, no image ops)
        self.events: list[dict] = []
        self._released_ids: set[int] = set()  # ids freed mid-match → spawn risk
        self._open_conflicts: dict[frozenset[int], dict] = {}  # active episodes

    def _assign_id(self, alliance: str) -> int | None:
        if alliance == "red":
            return self._red_ids.pop() if self._red_ids else None
        if alliance == "blue":
            return self._blue_ids.pop() if self._blue_ids else None
        if self._red_ids:
            return self._red_ids.pop()
        if self._blue_ids:
            return self._blue_ids.pop()
        return None

    def _release_id(self, track_id: int) -> None:
        pool = self._red_ids if track_id <= 3 else self._blue_ids
        if track_id not in pool:
            pool.append(track_id)
            pool.sort(reverse=True)
        self._released_ids.add(track_id)

    def ignore_track(self, track_id: int) -> bool:
        if track_id in self.tracks:
            self.tracks[track_id].ignored = True
            del self.tracks[track_id]
            self._kf_frame.pop(track_id, None)
            self._release_id(track_id)
            return True
        return False

    def _score(
        self, track: Track, det: Detection, field_gate: float, iou_gate: float
    ) -> float | None:
        """Score a track/detection pair against the track's predicted state."""
        # alliance gate: IDs 1-3 are red, 4-6 blue; a robot never changes color
        label = det.label.lower()
        if label in ("red", "blue"):
            track_alliance = "red" if track.track_id <= 3 else "blue"
            if label != track_alliance:
                return None
        pred_field = track.predicted_field()
        same_view = track.detection.view_id == det.view_id
        if not same_view:
            field_gate = min(field_gate, self.field_gate)
        if pred_field is not None and det.field_x is not None and det.field_y is not None:
            dist = ((pred_field[0] - det.field_x) ** 2 + (pred_field[1] - det.field_y) ** 2) ** 0.5
            if dist <= field_gate:
                return 2.0 - dist
        if not same_view:
            return None
        iou = _iou(track.predicted_bbox(), det.bbox)
        if iou < iou_gate:
            return None
        return iou

    def _apply_match(self, track: Track, det: Detection, frame_index: int) -> None:
        if track.lost_frames:
            track.reacquired_count += 1
        if track.kf is None or track.detection.view_id != det.view_id:
            track.kf = _BoxKalman(det.bbox)
        else:
            track.kf.update(det.bbox)
            det.bbox = track.kf.bbox()  # smoothed box replaces the raw one
        if det.field_x is not None and det.field_y is not None:
            if track.fkf is None:
                track.fkf = _FieldKalman(det.field_x, det.field_y)
            else:
                track.fkf.update(det.field_x, det.field_y)
                fx, fy = track.fkf.pos()
                det.field_x = float(min(1.0, max(0.0, fx)))
                det.field_y = float(min(1.0, max(0.0, fy)))
        track.detection = det
        track.last_frame = frame_index
        track.lost_frames = 0
        track.history.append((frame_index, det))

    def _associate(
        self,
        candidates: list[Detection],
        track_ids: set[int],
        matched_dets: set[int],
        frame_index: int,
        field_gate: float,
        iou_gate: float,
    ) -> None:
        """Greedy globally-best-first assignment between candidates and tracks."""
        pairs: list[tuple[float, int, int]] = []
        for det_idx, det in enumerate(candidates):
            if id(det) in matched_dets:
                continue
            for track_id in track_ids:
                score = self._score(self.tracks[track_id], det, field_gate, iou_gate)
                if score is not None:
                    pairs.append((score, track_id, det_idx))
        pairs.sort(reverse=True)
        used_dets: set[int] = set()
        for score, track_id, det_idx in pairs:
            if track_id not in track_ids or det_idx in used_dets:
                continue
            det = candidates[det_idx]
            self._apply_match(self.tracks[track_id], det, frame_index)
            track_ids.discard(track_id)
            used_dets.add(det_idx)
            matched_dets.add(id(det))

    def _recover_unclaimed(self, detections: list[Detection], matched: set[int], frame: int) -> None:
        """Recover the sole missing robot when repeated observations are unclaimed."""
        previous, self._unclaimed = self._unclaimed, {}
        peer_window = self.fps * self.UNCLAIMED_RECOVERY_PEER_SECONDS
        lost_window = self.fps * self.UNCLAIMED_RECOVERY_LOST_SECONDS
        minimum = max(self.high_confidence, self.UNCLAIMED_RECOVERY_MIN_CONFIDENCE)
        for color, ids in (("red", (1, 2, 3)), ("blue", (4, 5, 6))):
            if not all(tid in self.tracks for tid in ids):
                continue
            tracks = [self.tracks[tid] for tid in ids]
            peers = [track for track in tracks if frame - track.last_frame <= peer_window]
            missing = [track for track in tracks if frame - track.last_frame >= lost_window]
            if len(peers) != 2 or len(missing) != 1 or not any(t.last_frame == frame for t in peers):
                continue
            positions = [track.predicted_field() for track in peers]
            if any(pos is None for pos in positions):
                continue
            candidates = [
                det for det in detections
                if id(det) not in matched and det.label == color and det.confidence >= minimum
                and det.field_x is not None and det.field_y is not None
                and all(hypot(det.field_x - pos[0], det.field_y - pos[1]) >= self.UNCLAIMED_RECOVERY_MIN_SEPARATION
                        for pos in positions)
            ]
            if len(candidates) != 1:
                continue
            det, = candidates
            track, = missing
            xy = (det.field_x, det.field_y)
            first, last, prev = previous.get(track.track_id, (frame, frame, xy))
            if frame - last > peer_window or hypot(xy[0] - prev[0], xy[1] - prev[1]) > self.field_gate:
                first = frame
            if frame - first < self.fps * self.UNCLAIMED_RECOVERY_CONFIRM_SECONDS:
                self._unclaimed[track.track_id] = (first, frame, xy)
                continue
            # The old filters are several robot lengths away. Initialize them
            # from the observed return so this frame doesn't publish a stale box.
            track.kf = track.fkf = None
            self._apply_match(track, det, frame)
            matched.add(id(det))

    def _recover_recent(
        self, detections: list[Detection], unmatched: set[int], matched: set[int], frame: int,
    ) -> None:
        """Give a recently seen track a slightly wider gate for a unique bumper."""
        gate = min(self.RECENT_RECOVERY_FIELD_GATE, self.weak_recovery_field_gate)
        max_age = self.fps * self.RECENT_RECOVERY_MAX_SECONDS
        eligible = {
            tid for tid in unmatched
            if not self.tracks[tid].lost_frames
            and frame - self.tracks[tid].last_frame <= max_age
            and self.tracks[tid].detection.confidence >= self.high_confidence
        }
        self._recover_unique(detections, eligible, unmatched, matched, frame, gate)

    def _recover_unique(
        self, detections: Iterable[Detection], eligible: set[int], unmatched: set[int],
        matched: set[int], frame: int, gate: float,
    ) -> None:
        """Recover the only missing alliance slot from an unambiguous projection."""
        if not eligible:
            return
        visible = {"red": 0, "blue": 0}
        for track in self.tracks.values():
            if track.last_frame == frame:
                visible[self._alliance_of(track.track_id)] += 1

        candidates: dict[int, list[Detection]] = {}
        for det in detections:
            if (id(det) in matched or det.field_x is None or det.field_y is None
                    or det.confidence < self.WEAK_RECOVERY_MIN_CONFIDENCE):
                continue
            plausible = [track for track in self.tracks.values()
                         if self._score(track, det, gate, float("inf")) is not None]
            if len(plausible) != 1:
                continue
            track, = plausible
            if track.track_id in eligible and visible[self._alliance_of(track.track_id)] == 2:
                candidates.setdefault(track.track_id, []).append(det)
        for tid, options in candidates.items():
            if len(options) == 1:
                det, = options
                self._apply_match(self.tracks[tid], det, frame)
                unmatched.remove(tid)
                matched.add(id(det))

    @staticmethod
    def _alliance_of(track_id: int) -> str:
        return "red" if track_id <= 3 else "blue"

    def _emit(self, event_type: str, frame_start: int, frame_end: int,
              track_ids: list[int], risk: float, components: dict) -> None:
        """Record one identity-risk event. Pure bookkeeping."""
        self.events.append({
            "event_type": event_type,
            "frame_start": frame_start,
            "frame_end": frame_end,
            "track_ids": sorted(track_ids),
            "risk": round(float(max(0.0, min(1.0, risk))), 4),
            "components": components,
        })

    def _record_recovery(self, track_id: int, frame_index: int, gap_frames: int,
                         candidates: list[int],
                         pred: tuple[float, float] | None = None) -> None:
        """A lost track re-matched (any pass) — a possible identity swap.

        With NO same-color candidates there was nothing to swap with, so the
        identity cannot have changed: we emit nothing. (The detector drops
        robots for single samples constantly; on real footage these zero-
        candidate blips are the overwhelming majority of recoveries and only
        fragment segments for no benefit.) Otherwise risk grows with the number
        of simultaneous candidates, the lost gap (seconds), and the jump
        distance. `pred` is the pre-match predicted field position (before the
        matched detection overwrote it), for an honest jump measurement.
        """
        if not candidates:
            return
        track = self.tracks[track_id]
        det = track.detection
        jump = None
        if pred is not None and det.field_x is not None and det.field_y is not None:
            jump = ((pred[0] - det.field_x) ** 2 + (pred[1] - det.field_y) ** 2) ** 0.5
        gap_seconds = gap_frames / self.fps if self.fps else float(gap_frames)
        # more simultaneous same-color candidates + longer gap + bigger jump
        # ⇒ more ambiguous. Monotonic, tunable, bounded 0..1.
        cand_term = min(1.0, 0.4 + 0.2 * len(candidates))
        gap_term = min(1.0, gap_seconds / 4.0)
        jump_term = min(1.0, jump / self.recovery_field_gate) if jump is not None else 0.5
        risk = cand_term * (0.4 + 0.3 * gap_term + 0.3 * jump_term)

        # Fold into an open same-scuffle conflict episode instead of emitting a
        # separate event: a recovery mid-scuffle is churn inside the same physical
        # tangle, and a stand-alone recovery event just fragments segments and
        # spams the queue. We fold when an open episode already involves the
        # recovered track AND either its participant pair covers the recovery's
        # same-color participants, or the recovery lands inside the episode's span.
        fold_key = self._foldable_episode(track_id, candidates, frame_index)
        if fold_key is not None:
            ep = self._open_conflicts[fold_key]
            ep["frame_end"] = max(ep["frame_end"], frame_index)
            ep["risk_floor"] = max(ep.get("risk_floor", 0.0), risk)
            ep.setdefault("participants", set(fold_key)).update({track_id, *candidates})
            ep.setdefault("folded", []).append({
                "recovered": track_id,
                "gap_frames": gap_frames,
                "gap_seconds": round(gap_seconds, 3),
                "jump": round(jump, 4) if jump is not None else None,
                "candidates": sorted(candidates),
                "n_candidates": len(candidates),
            })
            return

        # participants = everyone whose identity is in question: the recovered
        # track AND its same-color candidates. The solver only lets listed slots
        # change at an event, and a permutation can never change a single slot
        # alone — so a multi-participant recovery is exactly what lets the solver
        # swap identities here (and margin-flag the boundary when it is close).
        self._emit(
            "recovery", frame_index, frame_index, sorted({track_id, *candidates}), risk,
            {
                "recovered": track_id,
                "gap_frames": gap_frames,
                "gap_seconds": round(gap_seconds, 3),
                "jump": round(jump, 4) if jump is not None else None,
                "candidates": sorted(candidates),
                "n_candidates": len(candidates),
            },
        )

    def _foldable_episode(
        self, track_id: int, candidates: list[int], frame_index: int
    ) -> frozenset[int] | None:
        """Find an open conflict episode this recovery belongs to, or None.

        Only same-color episodes involving the recovered track qualify (conflict
        episodes are same-color pairs, and `candidates` are already same-color, so
        the same-alliance restriction is automatic). Fold when the pair covers the
        recovery's participants OR the recovery frame falls inside the open span.
        """
        part = {track_id, *candidates}
        for key, ep in self._open_conflicts.items():
            if track_id not in key:
                continue
            if part <= set(key) or ep["frame_start"] <= frame_index <= ep["frame_end"]:
                return key
        return None

    def _update_conflicts(self, frame_index: int) -> None:
        """Open/close same-color proximity episodes with hysteresis.

        Compares predicted field positions (fallback: predicted-bbox IoU) of
        every same-color track pair. One episode per pair spans the frames they
        stay close; it closes when they separate or either goes lost.
        """
        by_color: dict[str, list[int]] = {"red": [], "blue": []}
        for tid, track in self.tracks.items():
            if track.lost_frames == 0:
                by_color[self._alliance_of(tid)].append(tid)

        seen: set[frozenset[int]] = set()
        for tids in by_color.values():
            for i in range(len(tids)):
                for j in range(i + 1, len(tids)):
                    a, b = tids[i], tids[j]
                    key = frozenset((a, b))
                    seen.add(key)
                    sep, use_iou = self._separation(self.tracks[a], self.tracks[b])
                    enter = self.CONFLICT_IOU_ENTER if use_iou else self.CONFLICT_ENTER
                    exit_ = self.CONFLICT_IOU_EXIT if use_iou else self.CONFLICT_EXIT
                    # for IoU higher = closer; for field distance lower = closer
                    is_close = sep >= enter if use_iou else sep <= enter
                    is_far = sep < exit_ if use_iou else sep > exit_
                    episode = self._open_conflicts.get(key)
                    if episode is None:
                        if is_close:
                            self._open_conflicts[key] = {
                                "frame_start": frame_index, "frame_end": frame_index,
                                "min_sep": sep, "use_iou": use_iou,
                            }
                    else:
                        episode["frame_end"] = frame_index
                        if use_iou:
                            episode["min_sep"] = max(episode["min_sep"], sep)
                        else:
                            episode["min_sep"] = min(episode["min_sep"], sep)
                        if is_far:
                            self._close_conflict(key)
        # close episodes whose pair is no longer both active (one went lost)
        for key in list(self._open_conflicts):
            if key not in seen:
                self._close_conflict(key)

    def _separation(self, a: Track, b: Track) -> tuple[float, bool]:
        """Return (separation, use_iou). Field distance when both have field
        positions, else predicted-bbox IoU (use_iou=True)."""
        pa, pb = a.predicted_field(), b.predicted_field()
        if pa is not None and pb is not None:
            return ((pa[0] - pb[0]) ** 2 + (pa[1] - pb[1]) ** 2) ** 0.5, False
        if a.detection.view_id != b.detection.view_id:
            return 0.0, True
        return _iou(a.predicted_bbox(), b.predicted_bbox()), True

    def _close_conflict(self, key: frozenset[int]) -> None:
        episode = self._open_conflicts.pop(key, None)
        if episode is None:
            return
        min_sep = episode["min_sep"]
        if episode["use_iou"]:
            # IoU 0.3..1.0 → risk 0.3..1.0-ish (closer overlap = more crossable)
            risk = min(1.0, min_sep)
        else:
            # separation 0..CONFLICT_ENTER → risk 1..0 (touching = max risk)
            risk = max(0.0, 1.0 - min_sep / self.CONFLICT_ENTER)
        # a folded recovery raises the episode's risk to at least its own — the
        # scuffle is at least as ambiguous as any swap that happened inside it
        risk = max(risk, episode.get("risk_floor", 0.0))
        components = {
            "min_sep": round(min_sep, 4),
            "metric": "iou" if episode["use_iou"] else "field",
        }
        folded = episode.get("folded")
        if folded:
            components["recoveries"] = folded
        # participants include any tracks pulled in by folded recoveries so the
        # solver still sees every slot whose identity the scuffle put in question
        participants = sorted(episode.get("participants", set(key)))
        self._emit(
            "conflict", episode["frame_start"], episode["frame_end"],
            participants, risk, components,
        )

    def finalize_events(self, frame_index: int) -> None:
        """Flush any conflict episodes still open at end of processing."""
        for key in list(self._open_conflicts):
            self._open_conflicts[key]["frame_end"] = frame_index
            self._close_conflict(key)

    def update(
        self, frame_index: int, detections: Iterable[Detection], *, fallback: Iterable[Detection] = (),
    ) -> list[Track]:
        # advance every track's motion model to this frame
        for track_id, track in self.tracks.items():
            last = self._kf_frame.get(track_id, track.last_frame)
            dt = frame_index - last
            coasting = track.lost_frames > 0
            if (coasting and self._prediction_horizon_frames is not None
                    and frame_index - track.last_frame >= self._prediction_horizon_frames):
                # A long occlusion makes extrapolated motion unreliable. Use the
                # last observation for association and restart the filters on return.
                track.kf = None
                track.fkf = None
            if track.kf is not None:
                track.kf.predict(dt, coasting=coasting)
            if track.fkf is not None:
                track.fkf.predict(dt, coasting=coasting)
            self._kf_frame[track_id] = frame_index

        usable = [d for d in detections if d.confidence >= self.low_confidence]
        high = [d for d in usable if d.confidence >= self.high_confidence]
        low = [d for d in usable if d.confidence < self.high_confidence]
        unmatched_tracks = set(self.tracks.keys())
        matched_dets: set[int] = set()

        # snapshot lost tracks + gaps BEFORE any association, so a reacquisition
        # (in the normal OR recovery pass) can be attributed and scored against
        # who else was simultaneously ambiguous. A lost track re-matching is a
        # possible identity swap regardless of which pass caught it.
        lost_before = {
            tid: self.tracks[tid].lost_frames
            for tid in unmatched_tracks
            if self.tracks[tid].lost_frames > 0
        }
        # predicted field pos before matching overwrites it (for jump distance)
        pred_before = {tid: self.tracks[tid].predicted_field() for tid in lost_before}

        self._associate(high, unmatched_tracks, matched_dets, frame_index,
                        self.field_gate, self.iou_threshold)
        self._associate(low, unmatched_tracks, matched_dets, frame_index,
                        self.field_gate, self.iou_threshold)

        # recovery pass: lost tracks still unmatched get wider gates
        lost_track_ids = {tid for tid in unmatched_tracks if self.tracks[tid].lost_frames > 0}
        if lost_track_ids:
            self._associate(high, lost_track_ids, matched_dets, frame_index,
                            self.recovery_field_gate, self.recovery_iou_threshold)
            if lost_track_ids and self.weak_recovery_field_gate is not None:
                # Trust a weaker observation for a lost slot only with nearby
                # field support, after stronger detections have had first pick.
                projected_tracks = {
                    tid for tid in lost_track_ids if self.tracks[tid].predicted_field() is not None
                }
                medium = [
                    d for d in low if d.confidence >= self.WEAK_RECOVERY_MIN_CONFIDENCE
                    and d.label in ("red", "blue") and d.field_x is not None and d.field_y is not None
                ]
                self._associate(medium, projected_tracks, matched_dets, frame_index,
                                self.weak_recovery_field_gate, float("inf"))
            # anything matched in recovery has last_frame == frame_index now
            unmatched_tracks = {
                tid for tid in unmatched_tracks if self.tracks[tid].last_frame != frame_index
            }

        if self.weak_recovery_field_gate is not None:
            self._recover_recent(usable, unmatched_tracks, matched_dets, frame_index)
            self._recover_unclaimed(usable, matched_dets, frame_index)
            if fallback:
                # A brief dropout still has a trustworthy motion prediction.
                # Use the focused view only after the wide views miss several
                # observations, and before the last position becomes stale.
                eligible = {
                    tid for tid in unmatched_tracks
                    if self.fps * 0.5 <= frame_index - self.tracks[tid].last_frame <= self.fps * 2.5
                }
                self._recover_unique(
                    fallback, eligible, unmatched_tracks, matched_dets, frame_index,
                    self.weak_recovery_field_gate,
                )

        # emit a recovery event for every lost track reacquired this frame
        for tid, gap in lost_before.items():
            if self.tracks[tid].last_frame == frame_index:
                color = self._alliance_of(tid)
                candidates = [
                    other for other in lost_before
                    if other != tid and self._alliance_of(other) == color
                ]
                self._record_recovery(tid, frame_index, gap, candidates, pred_before[tid])

        new_dets = [d for d in high if id(d) not in matched_dets]
        if new_dets and (self._red_ids or self._blue_ids):
            red_dets = sorted(
                [d for d in new_dets if d.label.lower() == "red"],
                key=_bbox_center_y,
            )
            blue_dets = sorted(
                [d for d in new_dets if d.label.lower() == "blue"],
                key=lambda d: -_bbox_center_y(d),
            )
            other_dets = [d for d in new_dets if d.label.lower() not in ("red", "blue")]
            for det in red_dets + blue_dets + other_dets:
                tid = self._assign_id(det.label.lower())
                if tid is None:
                    continue  # The other alliance may still have open slots.
                if tid in self._released_ids:
                    # re-created after being freed mid-match: identity is a pure
                    # guess (vertical-order prior no longer applies), so high risk
                    self._emit("spawn", frame_index, frame_index, [tid], 0.85,
                               {"reason": "respawn_after_release"})
                    self._released_ids.discard(tid)
                track = Track(
                    track_id=tid,
                    detection=det,
                    last_frame=frame_index,
                    history=[(frame_index, det)],
                    kf=_BoxKalman(det.bbox),
                )
                if det.field_x is not None and det.field_y is not None:
                    track.fkf = _FieldKalman(det.field_x, det.field_y)
                self.tracks[tid] = track
                self._kf_frame[tid] = frame_index

        for track_id in list(unmatched_tracks):
            track = self.tracks[track_id]
            track.lost_frames = frame_index - track.last_frame
            if track.lost_frames > self.max_lost_frames:
                del self.tracks[track_id]
                self._kf_frame.pop(track_id, None)
                self._release_id(track_id)

        self._update_conflicts(frame_index)
        return list(self.tracks.values())


class SideTrackAssignments:
    """Fill gaps in the main track output without updating its filters or slots."""

    def __init__(self) -> None:
        self._last: dict[int, tuple[int, Detection]] = {}
        self.events: list[dict] = []

    def assign(
        self, frame_index: int, main: ByteTrackLayer, candidates: list[Detection],
    ) -> dict[int, Detection]:
        """Assign projected inset candidates to slots with no current main observation."""
        anchors = {}
        free = []
        for tid in range(1, main.MAX_ROBOTS + 1):
            track = main.tracks.get(tid)
            previous = self._last.get(tid)
            if track is not None and track.last_frame == frame_index:
                if previous is not None:
                    old_frame, old = self._last.pop(tid)
                    if len(track.history) == 1 and (
                        frame_index - old_frame > main.fps
                        or track.detection.field_x is None or track.detection.field_y is None
                        or hypot(old.field_x - track.detection.field_x,
                                 old.field_y - track.detection.field_y) > main.field_gate
                    ):
                        # The main tracker can claim a slot previously shown
                        # from the inset. Review it if continuity is unclear.
                        self.events.append({
                            "event_type": "spawn", "frame_start": frame_index, "frame_end": frame_index,
                            "track_ids": [tid], "risk": 0.85, "components": {"reason": "side_slot_handoff"},
                        })
                continue
            recent = previous is not None and frame_index - previous[0] <= main.fps
            if previous is not None and (track is None or recent):
                det = previous[1]
                anchors[tid] = (det.field_x, det.field_y)
            elif track is not None:
                position = track.predicted_field()
                if position is not None:
                    anchors[tid] = position
            # A stale provisional slot can still match a nearby observation,
            # but it must not block a returning robot elsewhere in the inset.
            if track is None and not recent:
                free.append(tid)

        pairs = []
        for index, det in enumerate(candidates):
            for tid, (x, y) in anchors.items():
                if det.label == main._alliance_of(tid):
                    distance = hypot(det.field_x - x, det.field_y - y)
                    if distance <= main.field_gate:
                        pairs.append((distance, -det.confidence, tid, index))

        assigned = {}
        used = set()
        for _, _, tid, index in sorted(pairs):
            if tid not in assigned and index not in used:
                assigned[tid] = candidates[index]
                used.add(index)
        # Inset-only slots are provisional. The main tracker can still create
        # a track in any of its unused slots on a future frame.
        for index, det in enumerate(candidates):
            if index in used:
                continue
            tid = next((tid for tid in free if tid not in assigned and main._alliance_of(tid) == det.label), None)
            if tid is not None:
                if tid in self._last:
                    self.events.append({
                        "event_type": "spawn", "frame_start": frame_index, "frame_end": frame_index,
                        "track_ids": [tid], "risk": 0.85, "components": {"reason": "side_slot_reused"},
                    })
                assigned[tid] = det

        self._last.update((tid, (frame_index, det)) for tid, det in assigned.items())
        return assigned


# The newer diagnostics tracker is isolated from the persisted ByteTrack implementation.
from .hybrid_tracking import HybridRobotTracker  # noqa: E402, F401
