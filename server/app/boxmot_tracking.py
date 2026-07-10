from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Iterable

import numpy as np

from .model_adapter import Detection
from .tracking import Track


def _alliance(label: str | None) -> str | None:
    value = (label or "").strip().lower()
    if "red" in value:
        return "red"
    if "blue" in value:
        return "blue"
    return None


class BoxMOTLayer:
    """BoxMOT-backed tracker wrapped in the app's six-robot ID contract."""

    SUPPORTED_TRACKERS = {"bytetrack", "ocsort", "botsort", "deepocsort", "strongsort", "hybridsort", "boosttrack"}

    def __init__(
        self,
        tracker_name: str = "bytetrack",
        confidence: float = 0.35,
        fps: float = 30.0,
        max_lost_seconds: float = 0.45,
    ) -> None:
        self.tracker_name = tracker_name.removeprefix("boxmot-").lower()
        if self.tracker_name not in self.SUPPORTED_TRACKERS:
            raise ValueError(f"unsupported BoxMOT tracker: {tracker_name}")

        self.max_lost_frames = max(1, int(fps * max_lost_seconds))
        self._red_ids: list[int] = [3, 2, 1]
        self._blue_ids: list[int] = [6, 5, 4]
        self._boxmot_to_robot: dict[int, int] = {}
        self.tracks: dict[int, Track] = {}
        self.loss_stats: dict[int, dict[str, int]] = {}
        self._boxmot = self._create_boxmot_tracker(confidence, fps)

    def _stats_for(self, track_id: int) -> dict[str, int]:
        return self.loss_stats.setdefault(track_id, {
            "total_lost_frames": 0,
            "lost_episodes": 0,
            "reacquired_count": 0,
        })

    def _create_boxmot_tracker(self, confidence: float, fps: float):
        try:
            from boxmot import ByteTrack, OcSort
        except Exception as exc:
            raise RuntimeError("BoxMOT is not installed. Run `pip install -r requirements.txt` to enable boxmot-* trackers.") from exc

        frame_rate = max(1, int(round(fps or 30.0)))
        track_buffer = max(1, self.max_lost_frames)
        track_thresh = max(0.05, min(0.95, float(confidence)))

        if self.tracker_name == "bytetrack":
            return ByteTrack(
                min_conf=max(0.03, min(track_thresh * 0.5, 0.25)),
                track_thresh=track_thresh,
                match_thresh=0.82,
                track_buffer=track_buffer,
                frame_rate=frame_rate,
                per_class=True,
                nr_classes=2,
            )
        if self.tracker_name == "ocsort":
            return OcSort(
                det_thresh=track_thresh,
                max_age=track_buffer,
                min_hits=1,
                iou_threshold=0.25,
                per_class=True,
                nr_classes=2,
            )

        try:
            from boxmot import BotSort, BoostTrack, DeepOcSort, HybridSort, StrongSort
        except Exception as exc:
            raise RuntimeError(f"BoxMOT tracker {self.tracker_name} requires appearance-tracker dependencies.") from exc

        classes = {
            "botsort": BotSort,
            "boosttrack": BoostTrack,
            "deepocsort": DeepOcSort,
            "hybridsort": HybridSort,
            "strongsort": StrongSort,
        }
        try:
            import torch
        except Exception as exc:
            raise RuntimeError(f"BoxMOT tracker {self.tracker_name} requires PyTorch.") from exc

        reid_weights = Path("osnet_x0_25_msmt17.pt")
        if self.tracker_name == "botsort":
            return BotSort(
                reid_weights,
                torch.device("cpu"),
                False,
                track_high_thresh=track_thresh,
                track_low_thresh=max(0.03, min(track_thresh * 0.5, 0.25)),
                new_track_thresh=track_thresh,
                track_buffer=track_buffer,
                frame_rate=frame_rate,
                with_reid=False,
                per_class=True,
                nr_classes=2,
            )

        return classes[self.tracker_name](
            reid_weights,
            torch.device("cpu"),
            half=False,
            per_class=True,
            nr_classes=2,
        )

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

    def update(self, frame_index: int, detections: Iterable[Detection], frame: np.ndarray | None = None) -> list[Track]:
        if frame is None:
            raise RuntimeError("BoxMOT tracking requires the current video frame.")

        det_list = list(detections)
        det_rows = []
        for det in det_list:
            alliance = _alliance(det.label)
            if alliance is None:
                continue
            cls = 0 if alliance == "red" else 1
            det_rows.append([*det.bbox, det.confidence, cls])

        if det_rows:
            det_array = np.asarray(det_rows, dtype=np.float32)
        else:
            det_array = np.empty((0, 6), dtype=np.float32)

        output = self._boxmot.update(det_array, frame)
        active_robot_ids: set[int] = set()
        active_tracks: list[Track] = []
        det_candidates_by_class: dict[int, list[Detection]] = defaultdict(list)
        for det in det_list:
            alliance = _alliance(det.label)
            if alliance is not None:
                det_candidates_by_class[0 if alliance == "red" else 1].append(det)

        for row in np.asarray(output):
            if len(row) < 8:
                continue
            x1, y1, x2, y2, boxmot_id, conf, cls, det_ind = row[:8]
            boxmot_id = int(boxmot_id)
            cls = int(cls)
            det_ind = int(det_ind)
            source_det = None
            if 0 <= det_ind < len(det_rows):
                # det_ind is relative to the BoxMOT input, which excludes unknown-alliance detections.
                candidates = det_candidates_by_class.get(int(det_rows[det_ind][5]), [])
                seen_of_class = sum(1 for prior in det_rows[:det_ind] if int(prior[5]) == int(det_rows[det_ind][5]))
                if seen_of_class < len(candidates):
                    source_det = candidates[seen_of_class]
            if source_det is None:
                alliance = "red" if cls == 0 else "blue"
                source_det = Detection(
                    bbox=(float(x1), float(y1), float(x2), float(y2)),
                    confidence=float(conf),
                    class_id=cls,
                    label=alliance,
                )
            else:
                source_det.bbox = (float(x1), float(y1), float(x2), float(y2))
                source_det.confidence = float(conf)

            if boxmot_id not in self._boxmot_to_robot:
                robot_id = self._assign_id(_alliance(source_det.label))
                if robot_id is None:
                    continue
                self._boxmot_to_robot[boxmot_id] = robot_id
            robot_id = self._boxmot_to_robot[boxmot_id]
            active_robot_ids.add(robot_id)

            previous = self.tracks.get(robot_id)
            if previous:
                reacquired = previous.reacquired_count + (1 if previous.lost_frames else 0)
                if previous.lost_frames:
                    self._stats_for(robot_id)["reacquired_count"] += 1
                history = [*previous.history, (frame_index, source_det)]
            else:
                reacquired = 0
                history = [(frame_index, source_det)]
            track = Track(
                track_id=robot_id,
                detection=source_det,
                last_frame=frame_index,
                lost_frames=0,
                reacquired_count=reacquired,
                history=history,
            )
            self.tracks[robot_id] = track
            active_tracks.append(track)

        for robot_id in list(self.tracks):
            if robot_id in active_robot_ids:
                continue
            track = self.tracks[robot_id]
            previous_lost = track.lost_frames
            track.lost_frames = frame_index - track.last_frame
            stats = self._stats_for(robot_id)
            stats["total_lost_frames"] += max(0, track.lost_frames - previous_lost)
            if previous_lost <= 0 and track.lost_frames > 0:
                stats["lost_episodes"] += 1
            if track.lost_frames > self.max_lost_frames:
                del self.tracks[robot_id]
                self._release_id(robot_id)
                for raw_id, mapped_id in list(self._boxmot_to_robot.items()):
                    if mapped_id == robot_id:
                        del self._boxmot_to_robot[raw_id]

        return active_tracks
