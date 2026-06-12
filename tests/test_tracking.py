import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.app.model_adapter import Detection
from server.app.tracking import HybridRobotTracker


def det(label: str, x: float, y: float, conf: float = 0.9) -> Detection:
    px = x * 1000
    py = y * 1000
    return Detection(
        bbox=(px - 20, py - 20, px + 20, py + 20),
        confidence=conf,
        class_id=0 if label == "red" else 1,
        label=label,
        field_x=x,
        field_y=y,
    )


def det_with_bbox(label: str, x: float, y: float, bbox: tuple[float, float, float, float], conf: float = 0.9) -> Detection:
    return Detection(
        bbox=bbox,
        confidence=conf,
        class_id=0 if label == "red" else 1,
        label=label,
        field_x=x,
        field_y=y,
    )


def ids_by_position(tracks):
    return {(round(t.detection.field_x, 2), round(t.detection.field_y, 2)): t.track_id for t in tracks}


def test_long_lost_robot_reacquires_near_anchor_with_same_id():
    tracker = HybridRobotTracker(fps=1, long_lost_seconds=30, reacquire_seconds=4)

    first = tracker.update(0, [det("red", 0.1, 0.1)])
    track_id = first[0].track_id

    tracker.update(10, [])
    assert tracker.tracks[track_id].state == "lost_anchor"

    reacquired = tracker.update(20, [det("red", 0.13, 0.12)])

    assert reacquired[0].track_id == track_id
    assert tracker.tracks[track_id].state == "active"
    assert tracker.tracks[track_id].reacquired_count == 1


def test_long_lost_robot_does_not_jump_to_far_detection_when_slots_are_full():
    tracker = HybridRobotTracker(fps=1, long_lost_seconds=30, reacquire_seconds=4)

    initial = tracker.update(0, [
        det("red", 0.1, 0.1),
        det("red", 0.45, 0.45),
        det("red", 0.8, 0.8),
    ])
    start_ids = ids_by_position(initial)
    lost_id = start_ids[(0.1, 0.1)]

    tracker.update(10, [
        det("red", 0.45, 0.45),
        det("red", 0.8, 0.8),
        det("red", 0.75, 0.15),
    ])

    assert tracker.tracks[lost_id].state == "lost_anchor"
    assert tracker.tracks[lost_id].detection.field_x == 0.1
    assert tracker.tentative_detections
    assert tracker.tentative_detections[0].reason in {
        "no_safe_slot_available",
        "blocked_long_jump_or_ambiguous",
        "reserved_lost_anchor_blocks_new_id",
    }


def test_lost_anchor_blocks_far_new_id_even_when_alliance_slots_are_open():
    tracker = HybridRobotTracker(fps=1, long_lost_seconds=30, reacquire_seconds=4)

    first = tracker.update(0, [det("red", 0.1, 0.1)])
    lost_id = first[0].track_id

    tracker.update(10, [])
    assert tracker.tracks[lost_id].state == "lost_anchor"

    tracks = tracker.update(20, [det("red", 0.8, 0.8)])

    assert tracks == []
    assert tracker.tracks[lost_id].state == "lost_anchor"
    assert tracker.tracks[lost_id].detection.field_x == 0.1
    assert tracker.tentative_detections
    assert tracker.tentative_detections[0].reason == "reserved_lost_anchor_blocks_new_id"


def test_occluded_top_red_does_not_steal_lower_red_reacquisition():
    tracker = HybridRobotTracker(fps=20, long_lost_seconds=30, reacquire_seconds=4)

    tracker.update(108, [
        det("red", 0.2347, 0.552, 0.75),
        det("red", 0.4396, 0.1916, 0.69),
    ])
    tracker.update(109, [
        det("red", 0.2347, 0.552, 0.75),
        det("red", 0.3529, 0.7349, 0.77),
        det("red", 0.2177, 1.0, 0.55),
    ])
    tracker.update(110, [
        det("red", 0.2352, 0.5554, 0.75),
        det("red", 0.3545, 0.7321, 0.75),
        det("red", 0.2177, 1.0, 0.58),
    ])
    tracks = tracker.update(114, [
        det("red", 0.2351, 0.552, 0.76),
        det("red", 0.3694, 0.734, 0.83),
        det("red", 0.2174, 1.0, 0.63),
    ])

    by_id = {track.track_id: track for track in tracks}
    top_track = tracker.tracks[2]

    assert top_track.state == "coasting"
    assert round(top_track.detection.field_y, 3) == 0.192
    assert all(round(track.detection.field_y or 0, 3) != 0.734 for track in by_id.values())
    assert any(
        item.reason == "reserved_lost_anchor_blocks_new_id"
        and round(item.detection.field_y or 0, 3) == 0.734
        for item in tracker.tentative_detections
    )


def test_nearby_same_alliance_tracks_do_not_cross_ids_on_overlap_split():
    tracker = HybridRobotTracker(fps=20, no_cross_field_gate=0.2)

    first = tracker.update(0, [
        det("red", 0.50, 0.50),
        det("red", 0.56, 0.50),
    ])
    ids = ids_by_position(first)
    left_id = ids[(0.5, 0.5)]
    right_id = ids[(0.56, 0.5)]

    tracks = tracker.update(1, [
        det("red", 0.57, 0.50),
        det("red", 0.49, 0.50),
    ])

    by_id = {track.track_id: track for track in tracks}
    assert by_id[left_id].detection.field_x < by_id[right_id].detection.field_x


def test_active_track_cannot_teleport_across_close_neighbor():
    tracker = HybridRobotTracker(fps=20, max_field_speed_per_second=0.65)

    tracker.update(0, [
        det("red", 0.38, 0.50),
        det("red", 0.48, 0.50),
    ])
    first = tracker.update(1, [
        det("red", 0.40, 0.50),
        det("red", 0.50, 0.50),
    ])
    ids = ids_by_position(first)
    left_id = ids[(0.4, 0.5)]
    right_id = ids[(0.5, 0.5)]

    tracks = tracker.update(2, [
        det("red", 0.49, 0.50),
        det("red", 0.51, 0.50),
    ])

    by_id = {track.track_id: track for track in tracks}
    assert by_id[right_id].detection.field_x == 0.51
    assert tracker.tracks[left_id].detection.field_x == 0.40
    assert tracker.tracks[left_id].state == "coasting"


def test_active_track_cannot_jump_to_distant_bbox_when_field_position_is_clamped():
    tracker = HybridRobotTracker(fps=20)

    first = tracker.update(0, [
        det_with_bbox("red", 0.214, 1.0, (172.6, 956.5, 244.2, 1003.0)),
    ])
    track_id = first[0].track_id

    tracks = tracker.update(3, [
        det_with_bbox("red", 0.134, 1.0, (33.6, 891.0, 97.6, 926.0)),
    ])

    assert tracks
    assert tracker.tracks[track_id].state == "coasting"
    assert tracker.tracks[track_id].detection.field_x == 0.214
    assert tracker.tentative_detections
    assert tracker.tentative_detections[0].reason == "reserved_lost_anchor_blocks_new_id"


def test_coasting_track_exposes_motion_prediction():
    tracker = HybridRobotTracker(fps=20, coast_seconds=0.75)

    first = tracker.update(0, [det("red", 0.40, 0.50)])
    track_id = first[0].track_id
    tracker.update(1, [det("red", 0.42, 0.50)])

    tracks = tracker.update(2, [])
    track = next(track for track in tracks if track.track_id == track_id)
    predicted = tracker.predicted_detection(track, 2)

    assert track.state == "coasting"
    assert predicted.field_x > track.detection.field_x
    assert predicted.confidence == 0.01


def test_coasted_field_prediction_is_damped_to_avoid_visible_spikes():
    tracker = HybridRobotTracker(fps=20, coast_seconds=0.75, coast_prediction_seconds=0.1)

    first = tracker.update(0, [det("red", 0.40, 0.50)])
    track_id = first[0].track_id
    tracker.update(1, [det("red", 0.42, 0.50)])

    tracks = tracker.update(11, [])
    track = next(track for track in tracks if track.track_id == track_id)
    predicted = tracker.predicted_detection(track, 11)

    assert track.state == "coasting"
    assert round(predicted.field_x, 3) == 0.434


def test_raw_motion_must_agree_before_close_overlap_switch():
    tracker = HybridRobotTracker(fps=20, active_field_jitter=0.08)

    tracker.update(0, [
        det_with_bbox("red", 0.50, 0.50, (100, 100, 140, 140)),
        det_with_bbox("red", 0.54, 0.50, (300, 100, 340, 140)),
    ])
    first = tracker.update(1, [
        det_with_bbox("red", 0.51, 0.50, (110, 100, 150, 140)),
        det_with_bbox("red", 0.55, 0.50, (290, 100, 330, 140)),
    ])
    ids = ids_by_position(first)
    left_id = ids[(0.51, 0.5)]
    right_id = ids[(0.55, 0.5)]

    tracker.update(2, [
        det_with_bbox("red", 0.55, 0.50, (280, 100, 320, 140)),
        det_with_bbox("red", 0.52, 0.50, (120, 100, 160, 140)),
    ])

    assert tracker.tracks[left_id].detection.field_x == 0.52
    assert tracker.tracks[right_id].detection.field_x == 0.55


def test_two_lost_robots_reacquire_by_nearest_anchor_not_loss_order():
    tracker = HybridRobotTracker(fps=1, long_lost_seconds=30, reacquire_seconds=4)

    initial = tracker.update(0, [
        det("blue", 0.2, 0.2),
        det("blue", 0.8, 0.8),
    ])
    start_ids = ids_by_position(initial)
    near_high_id = start_ids[(0.8, 0.8)]

    tracker.update(10, [])
    reacquired = tracker.update(20, [det("blue", 0.78, 0.79)])

    assert reacquired[0].track_id == near_high_id


def test_two_recently_lost_robots_reacquire_single_return_by_position_not_loss_order():
    tracker = HybridRobotTracker(fps=20, coast_seconds=0.05, reacquire_seconds=4)

    initial = tracker.update(0, [
        det_with_bbox("blue", 0.20, 0.20, (100, 100, 140, 140)),
        det_with_bbox("blue", 0.80, 0.80, (700, 700, 740, 740)),
    ])
    start_ids = ids_by_position(initial)
    low_id = start_ids[(0.2, 0.2)]
    high_id = start_ids[(0.8, 0.8)]

    tracker.update(3, [])
    reacquired = tracker.update(4, [
        det_with_bbox("blue", 0.79, 0.80, (690, 700, 730, 740)),
    ])

    assert reacquired[0].track_id == high_id
    assert tracker.tracks[low_id].state == "lost"


def test_ambiguous_lost_anchor_reacquisition_stays_tentative():
    tracker = HybridRobotTracker(fps=20, coast_seconds=0.05, reacquire_seconds=4)

    initial = tracker.update(0, [
        det("red", 0.40, 0.50),
        det("red", 0.46, 0.50),
    ])
    start_ids = ids_by_position(initial)
    left_id = start_ids[(0.4, 0.5)]
    right_id = start_ids[(0.46, 0.5)]

    tracker.update(3, [])
    tracks = tracker.update(4, [det("red", 0.43, 0.50)])

    assert tracks == []
    assert tracker.tracks[left_id].state == "lost"
    assert tracker.tracks[right_id].state == "lost"
    assert tracker.tentative_detections
    assert tracker.tentative_detections[0].reason == "ambiguous_lost_anchor_assignment"


def test_missing_calibration_falls_back_to_raw_box_association_for_short_gaps():
    tracker = HybridRobotTracker(fps=10, coast_seconds=0.2, reacquire_seconds=4)

    first_det = Detection(bbox=(100, 100, 150, 150), confidence=0.9, class_id=0, label="red")
    first = tracker.update(0, [first_det])
    track_id = first[0].track_id

    next_det = Detection(bbox=(106, 102, 156, 152), confidence=0.9, class_id=0, label="red")
    second = tracker.update(1, [next_det])

    assert second[0].track_id == track_id


def test_loss_stats_accumulate_across_episodes():
    tracker = HybridRobotTracker(fps=1, coast_seconds=0.75, reacquire_seconds=4)

    first = tracker.update(0, [det("red", 0.1, 0.1)])
    track_id = first[0].track_id

    tracker.update(1, [])
    tracker.update(2, [])
    tracker.update(3, [])
    tracker.update(4, [det("red", 0.11, 0.1)])

    stats = tracker.loss_stats[track_id]
    assert stats["total_lost_frames"] == 3
    assert stats["lost_episodes"] == 1
    assert stats["reacquired_count"] == 1

    tracker.update(5, [])
    tracker.update(6, [])

    assert stats["total_lost_frames"] == 5
    assert stats["lost_episodes"] == 2


def test_loss_stats_survive_track_retirement():
    tracker = HybridRobotTracker(fps=1, reacquire_seconds=2, long_lost_seconds=5)

    first = tracker.update(0, [det("blue", 0.5, 0.5)])
    track_id = first[0].track_id

    tracker.update(6, [])

    assert track_id not in tracker.tracks
    stats = tracker.loss_stats[track_id]
    assert stats["total_lost_frames"] == 6
    assert stats["lost_episodes"] == 1


def test_ambiguous_overlap_keeps_unambiguous_third_robot():
    tracker = HybridRobotTracker()

    initial = tracker.update(0, [
        det("red", 0.40, 0.50),
        det("red", 0.42, 0.50),
        det("red", 0.90, 0.90),
    ])
    start_ids = ids_by_position(initial)
    far_id = start_ids[(0.9, 0.9)]
    left_id = start_ids[(0.4, 0.5)]
    right_id = start_ids[(0.42, 0.5)]

    tracks = tracker.update(1, [
        det("red", 0.41, 0.495),
        det("red", 0.41, 0.505),
        det("red", 0.90, 0.90),
    ])

    far_track = tracker.tracks[far_id]
    assert far_track.last_frame == 1
    assert far_track.state == "active"
    assert tracker.tracks[left_id].last_frame == 0
    assert tracker.tracks[right_id].last_frame == 0
    assert any(t.reason == "ambiguous_overlap_assignment" for t in tracker.tentative_detections)
    swap_events = [e for e in tracker.events if e["event_type"] == "blocked_overlap_swap"]
    assert swap_events and far_id in swap_events[-1]["kept_track_ids"]


if __name__ == "__main__":
    for name, value in sorted(globals().items()):
        if name.startswith("test_") and callable(value):
            value()
            print(f"ok {name}")
