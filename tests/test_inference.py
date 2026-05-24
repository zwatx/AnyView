import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np

from server.app.inference import (
    _find_cross_alliance_field_conflicts,
    _find_cross_alliance_overlap_suppressions,
    _find_same_alliance_output_conflicts,
    _project_detection_to_field,
    _repair_transient_field_jumps,
    _suppress_cross_alliance_duplicate_detections_by_track_support,
    _suppress_same_alliance_duplicate_detections,
)
from server.app.model_adapter import Detection


def det(label: str, bbox: tuple[float, float, float, float], conf: float = 0.9) -> Detection:
    return Detection(
        bbox=bbox,
        confidence=conf,
        class_id=0 if label == "red" else 1,
        label=label,
    )


def field_det(label: str, bbox: tuple[float, float, float, float], x: float, y: float, conf: float = 0.9) -> Detection:
    detection = det(label, bbox, conf)
    detection.field_x = x
    detection.field_y = y
    return detection


def test_untracked_opposite_alliance_detection_is_suppressed_when_it_overlaps_tracked_robot():
    tracked_red = det("red", (100, 100, 150, 150), 0.78)
    false_blue = det("blue", (102, 101, 149, 151), 0.82)

    suppressed = _find_cross_alliance_overlap_suppressions(
        [tracked_red, false_blue],
        {id(tracked_red): 2},
        [(tracked_red, 2, "tracked_detection")],
    )

    assert id(false_blue) in suppressed
    assert suppressed[id(false_blue)]["protected_track_id"] == 2
    assert suppressed[id(false_blue)]["protected_source"] == "tracked_detection"


def test_untracked_opposite_alliance_detection_is_suppressed_against_coasted_prediction():
    false_red = det("red", (300, 200, 352, 246), 0.61)
    coasted_blue = det("blue", (298, 198, 350, 247), 0.01)

    suppressed = _find_cross_alliance_overlap_suppressions(
        [false_red],
        {},
        [(coasted_blue, 6, "coasted_motion_prediction")],
    )

    assert id(false_red) in suppressed
    assert suppressed[id(false_red)]["protected_track_id"] == 6
    assert suppressed[id(false_red)]["protected_source"] == "coasted_motion_prediction"


def test_detection_is_not_suppressed_without_strong_overlap():
    tracked_red = det("red", (100, 100, 150, 150), 0.78)
    blue_elsewhere = det("blue", (165, 100, 215, 150), 0.82)

    suppressed = _find_cross_alliance_overlap_suppressions(
        [tracked_red, blue_elsewhere],
        {id(tracked_red): 2},
        [(tracked_red, 2, "tracked_detection")],
    )

    assert not suppressed


def test_same_alliance_duplicate_detection_is_suppressed_before_tracking():
    high_conf_red = det("red", (100, 100, 160, 160), 0.91)
    duplicate_red = det("red", (105, 104, 158, 158), 0.72)
    nearby_blue = det("blue", (106, 104, 158, 158), 0.8)
    separate_red = det("red", (300, 100, 360, 160), 0.7)

    kept = _suppress_same_alliance_duplicate_detections([
        duplicate_red,
        high_conf_red,
        nearby_blue,
        separate_red,
    ])

    assert high_conf_red in kept
    assert duplicate_red not in kept
    assert nearby_blue in kept
    assert separate_red in kept
    assert kept == [high_conf_red, nearby_blue, separate_red]


def test_same_alliance_duplicate_suppression_preserves_original_order_for_kept_detections():
    first_red = det("red", (300, 100, 360, 160), 0.7)
    duplicate_red = det("red", (103, 103, 157, 157), 0.8)
    high_conf_red = det("red", (100, 100, 160, 160), 0.91)
    blue = det("blue", (500, 100, 560, 160), 0.75)

    kept = _suppress_same_alliance_duplicate_detections([
        first_red,
        duplicate_red,
        high_conf_red,
        blue,
    ])

    assert duplicate_red not in kept
    assert kept == [first_red, high_conf_red, blue]


def test_cross_alliance_duplicate_near_blue_track_does_not_pull_red_track_to_blue_robot():
    false_red_on_blue = field_det("red", (300, 100, 360, 160), 0.22, 0.82, 0.93)
    real_blue = field_det("blue", (302, 102, 358, 158), 0.21, 0.81, 0.78)
    real_red = field_det("red", (700, 480, 760, 540), 0.75, 0.95, 0.72)
    previous_red = field_det("red", (700, 480, 760, 540), 0.74, 0.95, 0.01)
    previous_blue = field_det("blue", (300, 100, 360, 160), 0.20, 0.80, 0.01)

    kept = _suppress_cross_alliance_duplicate_detections_by_track_support(
        [false_red_on_blue, real_blue, real_red],
        [(previous_red, 1, "previous_track_prediction"), (previous_blue, 6, "previous_track_prediction")],
    )

    assert false_red_on_blue not in kept
    assert real_blue in kept
    assert real_red in kept


def test_cross_alliance_duplicate_is_not_suppressed_without_track_support():
    red = field_det("red", (300, 100, 360, 160), 0.22, 0.82, 0.93)
    blue = field_det("blue", (302, 102, 358, 158), 0.21, 0.81, 0.78)

    kept = _suppress_cross_alliance_duplicate_detections_by_track_support([red, blue], [])

    assert kept == [red, blue]


def test_projection_outside_field_is_rejected_instead_of_clamped_to_edge():
    detection = det("blue", (45, 45, 55, 55), 0.9)
    homography = np.array([
        [1.0, 0.0, -0.60],
        [0.0, 1.0, 0.10],
        [0.0, 0.0, 1.0],
    ])

    _project_detection_to_field(detection, homography, 100, 100)

    assert detection.field_x is None
    assert detection.field_y is None


def test_slightly_outside_projection_is_not_snapped_to_field_perimeter():
    detection = det("blue", (45, 45, 55, 55), 0.9)
    homography = np.array([
        [1.0, 0.0, -0.51],
        [0.0, 1.0, 0.10],
        [0.0, 0.0, 1.0],
    ])

    _project_detection_to_field(detection, homography, 100, 100)

    assert detection.field_x is None
    assert detection.field_y is None


def test_transient_field_jump_repair_updates_detection_and_track_point():
    frames = [
        {
            "frame_index": 10,
            "video_ts": 1.0,
            "detections": [{"track_id": "job_1", "field_x": 0.40, "field_y": 0.50, "tracking_debug": None}],
        },
        {
            "frame_index": 11,
            "video_ts": 1.05,
            "detections": [{"track_id": "job_1", "field_x": 0.80, "field_y": 0.20, "tracking_debug": None}],
        },
        {
            "frame_index": 12,
            "video_ts": 1.10,
            "detections": [{"track_id": "job_1", "field_x": 0.41, "field_y": 0.50, "tracking_debug": None}],
        },
    ]
    track_points = [
        {"track_id": "job_1", "frame_index": 10, "field_x": 0.40, "field_y": 0.50},
        {"track_id": "job_1", "frame_index": 11, "field_x": 0.80, "field_y": 0.20},
        {"track_id": "job_1", "frame_index": 12, "field_x": 0.41, "field_y": 0.50},
    ]

    repaired = _repair_transient_field_jumps(frames, track_points)

    assert repaired == 1
    assert frames[1]["detections"][0]["field_x"] == 0.405
    assert frames[1]["detections"][0]["field_y"] == 0.5
    assert frames[1]["detections"][0]["tracking_debug"]["repaired"] == "transient_field_jump"
    assert track_points[1]["field_x"] == 0.405
    assert track_points[1]["field_y"] == 0.5


def test_lower_confidence_cross_alliance_field_conflict_is_suppressed():
    frame_entries = [
        {
            "bbox": [100.0, 100.0, 150.0, 150.0],
            "confidence": 0.88,
            "label": "red",
            "robot_id": 1,
            "track_id": "job_1",
            "field_x": 0.2000,
            "field_y": 0.8000,
            "tracking_debug": None,
        },
        {
            "bbox": [300.0, 300.0, 350.0, 350.0],
            "confidence": 0.61,
            "label": "blue",
            "robot_id": 6,
            "track_id": "job_6",
            "field_x": 0.2090,
            "field_y": 0.8080,
            "tracking_debug": None,
        },
    ]

    suppressed = _find_cross_alliance_field_conflicts(frame_entries)

    assert suppressed == {
        1: {
            "reason": "suppressed_cross_alliance_field_conflict",
            "protected_track_id": 1,
            "protected_source": "tracked_detection",
            "field_distance": 0.012,
        }
    }


def test_coasted_prediction_loses_to_active_track_in_field_conflict():
    frame_entries = [
        {
            "bbox": [100.0, 100.0, 150.0, 150.0],
            "confidence": 0.0,
            "label": "blue",
            "robot_id": 6,
            "track_id": "job_6",
            "field_x": 0.5000,
            "field_y": 0.5000,
            "tracking_debug": {"reason": "coasted_motion_prediction"},
        },
        {
            "bbox": [200.0, 100.0, 250.0, 150.0],
            "confidence": 0.73,
            "label": "red",
            "robot_id": 2,
            "track_id": "job_2",
            "field_x": 0.5090,
            "field_y": 0.5090,
            "tracking_debug": None,
        },
    ]

    suppressed = _find_cross_alliance_field_conflicts(frame_entries)

    assert suppressed[0]["protected_track_id"] == 2
    assert suppressed[0]["protected_source"] == "tracked_detection"


def test_same_alliance_coasted_overlap_loses_to_active_detection():
    frame_entries = [
        {
            "bbox": [570.9, 196.0, 608.9, 217.4],
            "confidence": 0.0,
            "label": "red",
            "robot_id": 2,
            "track_id": "job_2",
            "field_x": 0.6756,
            "field_y": 0.1795,
            "tracking_debug": {"reason": "coasted_motion_prediction"},
        },
        {
            "bbox": [574.0, 197.2, 609.0, 214.6],
            "confidence": 0.5303,
            "label": "red",
            "robot_id": 3,
            "track_id": "job_3",
            "field_x": 0.6812,
            "field_y": 0.1442,
            "tracking_debug": None,
        },
    ]

    suppressed = _find_same_alliance_output_conflicts(frame_entries)

    assert suppressed[0]["protected_track_id"] == 3
    assert suppressed[0]["protected_source"] == "tracked_detection"
