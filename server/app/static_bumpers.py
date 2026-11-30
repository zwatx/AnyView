"""Confirm fixed false bumper detections on a recorded main camera."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
import math
from typing import Callable

import cv2
import numpy as np

from .model_adapter import Detection
from .tracking import _iou


def _patch(frame: np.ndarray, bbox: tuple[float, float, float, float]) -> np.ndarray | None:
    """Sample the body of the fixed box, away from the most variable edges."""
    height, width = frame.shape[:2]
    x1, y1, x2, y2 = bbox
    left, top = max(0, round(x1)), max(0, round(y1 + 0.2 * (y2 - y1)))
    right, bottom = min(width, round(x2)), min(height, round(y1 + 0.75 * (y2 - y1)))
    if min(right - left, bottom - top) < 6:
        return None
    return frame[top:bottom, left:right]


def _normalized_texture(patch: np.ndarray) -> np.ndarray | None:
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY).astype(np.float32)
    contrast = gray.std()
    if contrast < 8:
        return None
    return (gray - gray.mean()) / contrast


@dataclass(frozen=True)
class StaticBumper:
    label: str
    bbox: tuple[float, float, float, float]
    reference_patches: np.ndarray

    def visible(self, frame: np.ndarray) -> bool:
        patch = _patch(frame, self.bbox)
        if patch is None or patch.shape != self.reference_patches.shape[1:]:
            return False
        # Compare fixed pixels across corroborating samples. A brief occluder
        # can change a few pixels without replacing the structure.
        difference = np.abs(self.reference_patches - patch).max(axis=3).min(axis=0)
        return float((difference <= 25).mean()) >= 0.70


def find_static_bumpers(
    samples: list[tuple[int, list[Detection]]],
    read_frame: Callable[[int], np.ndarray | None],
    fps: float,
    peer_minimum: float,
) -> tuple[StaticBumper, ...]:
    """Require the full alliance at changing positions besides a repeatable fourth box."""
    groups = []
    for frame_index, detections in samples:
        for det in detections:
            if det.confidence < 0.30:
                continue
            group = next((items for items in groups if items[0][1].label == det.label
                          and _iou(items[0][1].bbox, det.bbox) >= 0.70), None)
            if group is None:
                group = []
                groups.append(group)
            group.append((frame_index, det, detections))

    confirmed = defaultdict(list)
    for group in groups:
        if len(group) < 12 or group[-1][0] - group[0][0] < 45 * fps:
            continue
        label = group[0][1].label
        proof = []
        for frame_index, anchor, detections in group:
            if proof and frame_index - proof[-1][0] < 10 * fps:
                continue
            peers = [
                (det.field_x, det.field_y) for det in detections
                if det.label == label and det is not anchor and det.confidence >= peer_minimum
            ]
            if len(peers) == 3 and all(math.dist(a, b) >= 0.06 for a, b in combinations(peers, 2)):
                proof.append((frame_index, peers))
        if len(proof) < 3 or any(
            all(any(math.dist(pos, other) < 0.06 for other in peers) for _, peers in proof[1:])
            for pos in proof[0][1]
        ):
            continue
        bbox = tuple(float(x) for x in np.median([det.bbox for _, det, _ in group], axis=0))
        reference_patches = []
        reference_texture = None
        for index, _ in proof:
            frame = read_frame(index)
            patch = _patch(frame, bbox) if frame is not None else None
            if patch is None:
                break
            texture = _normalized_texture(patch)
            if texture is None:
                break
            if reference_texture is None:
                reference_texture = texture
            elif texture.shape != reference_texture.shape or (texture * reference_texture).mean() < 0.92:
                break
            reference_patches.append(patch.astype(np.int16))
        else:
            confirmed[label].append(StaticBumper(label, bbox, np.stack(reference_patches)))

    # Neither static geometry alone nor excess detections at one moment can
    # identify which box is the field structure.
    return tuple(items[0] for items in confirmed.values() if len(items) == 1)
