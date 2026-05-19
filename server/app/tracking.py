from __future__ import annotations

from dataclasses import dataclass, field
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

    def update(self, frame_index: int, detections: Iterable[Detection]) -> list[Track]:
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
            track.lost_frames = frame_index - track.last_frame
            if track.lost_frames > self.max_lost_frames:
                del self.tracks[track_id]
                self._release_id(track_id)

        return list(self.tracks.values())
