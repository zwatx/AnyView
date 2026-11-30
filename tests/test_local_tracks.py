from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from server.app import local_tracks
from server.app.db import tx


def _box(slot, x, confidence):
    return {
        "track_id": slot, "bbox": [x, 24, x + 24, 48], "label": "blue",
        "confidence": confidence, "field_x": x / 200, "field_y": 0.5,
    }


@pytest.mark.parametrize("blocker", [None, "no_texture", "occupied", "outside_track", "strong_box"])
def test_fading_box_needs_shared_pixel_motion_and_an_existing_slot(blocker):
    texture = np.random.default_rng(17).integers(0, 256, (24, 24), dtype=np.uint8)
    images = []
    for i in range(5):
        image = np.zeros((80, 200), dtype=np.uint8)
        x = 34 + 2 * i
        if i < 4 or blocker != "no_texture":
            image[24:48, x:x + 24] = texture
        images.append(cv2.cvtColor(image, cv2.COLOR_GRAY2BGR))
    frames = [
        {"frame_index": i * 2, "video_ts": 21 + i * 0.2, "match_ts": 20 + i * 0.2,
         "detections": [_box(4, 94, .8), _box(6, 154, .8)]}
        for i in range(3)
    ]
    frames[0]["detections"].append(_box(5, 34, .8))
    frames[1]["detections"].append(_box(5, 38, .7 if blocker == "strong_box" else .3))
    if blocker == "occupied":
        frames[2]["detections"].append(_box(5, 42, .8))

    def project(det, width, height):
        det.field_x = det.bbox[0] / width
        det.field_y = det.bbox[1] / height
        return True

    pipeline = SimpleNamespace(
        track_data={5: {"end_frame": 2 if blocker == "outside_track" else 6}},
        static_bumpers=(), _project=project,
    )
    recovered = local_tracks.recover_fading_boxes(pipeline, frames, images.__getitem__)
    if blocker:
        assert recovered == []
        return
    (slot, point), = recovered
    assert slot == 5
    assert point["bbox"] == pytest.approx([42, 24, 66, 48], abs=.15)
    assert point["frame_index"] == 4
    assert point["optical_flow"]


@pytest.mark.parametrize("blocker", [None, "crossing", "no_closing_boundary", "changed_incumbent"])
def test_local_identity_votes_preserve_team_labels_outside_a_verified_crossing(monkeypatch, blocker):
    incumbent = {1: "frc100", 2: "frc200"}
    tracks = {
        slot: [{"frame_index": frame, "confidence": .9, "segment_id": f"{slot}-{frame}",
                "team_key": "frc300" if frame == 180 and blocker == "changed_incumbent" else team}
               for frame in (114, 120, 150, 180)]
        for slot, team in incumbent.items()
    }
    monkeypatch.setattr(local_tracks, "_observes_through_boundary",
                        lambda rows, edge, fps, reader: blocker != "crossing" and
                        (edge == 150 or blocker == "no_closing_boundary"))
    votes, end = local_tracks._local_votes((1, 2), 1, tracks, [150, 180], 120, incumbent, 30, None)
    if blocker:
        assert votes == {}
        assert end is None
        return
    assert end == 180
    assert {segment: name for segment, (name, _) in votes.items()} == {
        "1-114": "frc100", "1-120": "frc200", "1-150": "frc200", "1-180": "frc100",
        "2-114": "frc200", "2-120": "frc100", "2-150": "frc100", "2-180": "frc200",
    }


@pytest.mark.parametrize("outside_change", [False, True])
def test_local_identity_rolls_back_votes_if_solver_changes_another_segment(temp_db, monkeypatch, outside_change):
    original = {"inside": "frc100", "outside": "frc200"}

    def solve(job_id, *, conn):
        conn.execute("UPDATE track_segments SET team_key='frc200' WHERE segment_id='inside'")
        if outside_change:
            conn.execute("UPDATE track_segments SET team_key='frc100' WHERE segment_id='outside'")

    monkeypatch.setattr(local_tracks, "solve_job", solve)
    with tx() as conn:
        for sid, team in original.items():
            conn.execute(
                "INSERT INTO track_segments (segment_id,job_id,track_id,team_key,updated_at) VALUES (?,?,?,?,?)",
                (sid, "job", "track", team, "now"),
            )
        pending = [("vote", "job", "inside", "frc200", "reference_detector", .65, "{}", "now")]
        count = local_tracks._store_local_identity(conn, "job", pending, {"inside": "frc200"}, original)
        assert count == (0 if outside_change else 1)
        expected = original if outside_change else {**original, "inside": "frc200"}
        assert {r["segment_id"]: r["team_key"] for r in conn.execute("SELECT * FROM track_segments")} == expected
        assert len(conn.execute("SELECT 1 FROM identity_evidence").fetchall()) == count


@pytest.mark.parametrize("blocker", [None, "missing_color", "stationary", "occupied"])
def test_detector_gap_recovery_requires_visible_alliance_color_and_pixel_motion(blocker):
    texture = np.random.default_rng(59).integers(100, 256, (20, 24), dtype=np.uint8)
    images = []
    frames = []
    for i in range(23):
        x = 22 if blocker == "stationary" else 22 + 2 * i
        image = np.zeros((80, 240, 3), dtype=np.uint8)
        image[24:44, x:x + 24, 2] = texture
        if blocker == "missing_color":
            image[24:44, x:x + 24, :2] = 70
            image[24:44, x:x + 24, 2] = 70
        images.append(image)
        if i % 2:
            continue
        step = i // 2
        detections = [{**_box(slot, p, .9), "label": "red"} for slot, p in ((2, 156), (3, 192))]
        if step in (0, 1, 10, 11) or blocker == "occupied" and step == 4:
            detections.append({**_box(1, x, .9), "bbox": [x, 24, x + 24, 44], "label": "red", "field_x": x / 240})
        frames.append({"frame_index": i, "video_ts": 22 + step * .2, "match_ts": 20 + step * .2,
                       "detections": detections})

    def project(det, width, height):
        det.field_x = det.bbox[0] / width
        det.field_y = .5
        return True

    pipeline = SimpleNamespace(track_data={1: {"end_frame": 22}}, static_bumpers=(), _project=project)
    points = local_tracks.recover_occluded_boxes(pipeline, frames, images.__getitem__)
    recovered = {point["frame_index"]: point for slot, point in points if slot == 1}
    if blocker:
        assert 8 not in recovered
        if blocker != "occupied":
            assert not recovered
        return
    assert recovered[4]["bbox"] == pytest.approx([30, 24, 54, 44], abs=.2)
    assert recovered[8]["bbox"] == pytest.approx([38, 24, 62, 44], abs=.2)
    assert recovered[8]["optical_flow"]


@pytest.mark.parametrize("blocker", [None, "stationary", "missing_color", "neighbor", "small_neighbor", "centered"])
def test_split_bumper_restores_moving_pixels_without_creating_another_track(blocker):
    texture = np.random.default_rng(3128).integers(105, 255, (32, 100), dtype=np.uint8)
    images, frames = [], []
    for i in range(13):
        left = 100 + (0 if blocker == "stationary" else i * 2)
        image = np.zeros((80, 500, 3), dtype=np.uint8)
        image[24:56, left:left + 100, 0] = texture
        if i == 12 and blocker == "missing_color":
            original = image[24:56, left:left + 50, 0].copy()
            image[24:56, left:left + 50, :] = original[:, :, None]
        images.append(image)
        if i % 6:
            continue
        short = left + (25 if blocker == "centered" else 50)
        a, b = (left, left + 100) if i < 12 else (short, short + 50)
        boxes = [{**_box(5, a, .85), "bbox": [a, 24, b, 56], "field_x": (a + b) / 1000}]
        if i == 12 and blocker == "neighbor":
            boxes.append({**_box(4, left, .9), "bbox": [left, 24, left + 50, 56]})
        if i == 12 and blocker == "small_neighbor":
            boxes.append({**_box(4, left + 6, .9), "bbox": [left + 6, 27, left + 26, 49]})
        frames.append({"frame_index": i, "video_ts": 24 + i / 30, "match_ts": 23 + i / 30, "detections": boxes})

    def project(det, width, height, *, excluded):
        assert not excluded
        det.field_x = (det.bbox[0] + det.bbox[2]) / (2 * width)
        det.field_y = .5
        return True

    before = frames[-1]["detections"][0].copy()
    points = [{**row["detections"][0], "frame_index": row["frame_index"]} for row in frames]
    pipeline = SimpleNamespace(track_data={5: {"points": points}}, _project=project, _visible_static_bumpers=lambda _: ())
    count = local_tracks.restore_split_bumpers(pipeline, frames, images.__getitem__, 500, 80)

    assert count == (0 if blocker else 1)
    final = frames[-1]["detections"][0]
    if blocker:
        assert final == before
    else:
        assert final["bbox"] == pytest.approx([124, 24, 224, 56], abs=.2)
        assert final["bumper_extent"] and final["optical_flow"]
        assert points[-1]["bbox"] == final["bbox"]
        assert points[-1]["field_x"] == final["field_x"]
        assert final["confidence"] == before["confidence"]
        assert final["track_id"] == before["track_id"]


def test_crossed_slot_recovery_demands_both_paths_support_the_exchange():
    def point(x):
        return {"field_x": x, "field_y": .5}

    first = {1: point(.1), 3: point(.2)}
    assert local_tracks._crossed_recovery((1, 3), first, {1: point(.198), 3: point(.102)})
    assert not local_tracks._crossed_recovery((1, 3), first, {1: point(.198), 3: point(.163)})
    assert not local_tracks._crossed_recovery((1, 3), first, {1: point(.102), 3: point(.198)})


@pytest.mark.parametrize("contradiction", [None, "3/inside", "1/after"])
def test_crossed_identity_abstains_when_any_bumper_read_contradicts_the_swap(contradiction):
    reads = {
        "blue/405/1/inside": {"team_key": "frc200", "video_ts": 14.0},
        "blue/405/3/after": {"team_key": "frc200", "video_ts": 15.5},
    }
    if contradiction:
        reads[f"blue/405/{contradiction}"] = {"team_key": "frc200", "video_ts": 15.0}
    anchor = local_tracks._crossed_anchor(reads, "blue", (1, 3), 405, {1: "frc100", 3: "frc200"})
    assert anchor == (None if contradiction else 14.0)
