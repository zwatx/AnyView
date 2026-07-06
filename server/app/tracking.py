from __future__ import annotations

from dataclasses import dataclass, field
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
    ) -> None:
        self.high_confidence = high_confidence
        self.low_confidence = low_confidence
        self.iou_threshold = iou_threshold
        self.field_gate = field_gate
        self.max_lost_frames = max(max_lost_frames, int(fps * max_lost_seconds))
        self.recovery_field_gate = recovery_field_gate
        self.recovery_iou_threshold = recovery_iou_threshold
        self._red_ids: list[int] = [3, 2, 1]
        self._blue_ids: list[int] = [6, 5, 4]
        self.tracks: dict[int, Track] = {}
        self._kf_frame: dict[int, int] = {}  # track_id → frame the KF was last advanced to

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
        if pred_field is not None and det.field_x is not None and det.field_y is not None:
            dist = ((pred_field[0] - det.field_x) ** 2 + (pred_field[1] - det.field_y) ** 2) ** 0.5
            if dist <= field_gate:
                return 2.0 - dist
        iou = _iou(track.predicted_bbox(), det.bbox)
        if iou < iou_gate:
            return None
        return iou

    def _apply_match(self, track: Track, det: Detection, frame_index: int) -> None:
        if track.lost_frames:
            track.reacquired_count += 1
        if track.kf is None:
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

    def update(self, frame_index: int, detections: Iterable[Detection]) -> list[Track]:
        # advance every track's motion model to this frame
        for track_id, track in self.tracks.items():
            last = self._kf_frame.get(track_id, track.last_frame)
            dt = frame_index - last
            coasting = track.lost_frames > 0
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

        self._associate(high, unmatched_tracks, matched_dets, frame_index,
                        self.field_gate, self.iou_threshold)
        self._associate(low, unmatched_tracks, matched_dets, frame_index,
                        self.field_gate, self.iou_threshold)

        # recovery pass: lost tracks get wider gates against high-conf dets
        lost_track_ids = {tid for tid in unmatched_tracks if self.tracks[tid].lost_frames > 0}
        if lost_track_ids:
            self._associate(high, lost_track_ids, matched_dets, frame_index,
                            self.recovery_field_gate, self.recovery_iou_threshold)
            # anything matched in recovery has last_frame == frame_index now
            unmatched_tracks = {
                tid for tid in unmatched_tracks if self.tracks[tid].last_frame != frame_index
            }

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
                    break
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

        return list(self.tracks.values())
