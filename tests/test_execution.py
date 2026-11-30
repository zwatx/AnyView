import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.app.execution import BoundedExecutor
from server.app import inference
from server.app.model_adapter import BumperOnnxModelAdapter, Detection, OnnxModelAdapter


def test_executor_enforces_capacity_and_cancels_queued_work():
    executor = BoundedExecutor(max_workers=1, max_queue=1, name="test-inference")
    started = threading.Event()
    release = threading.Event()
    ran_queued = threading.Event()

    def blocking():
        started.set()
        release.wait(timeout=2)

    assert executor.submit("running", blocking) is True
    assert started.wait(timeout=1)
    assert executor.submit("queued", ran_queued.set) is True
    assert executor.submit("rejected", lambda: None) is False
    assert executor.snapshot() == {
        "max_workers": 1,
        "max_queue": 1,
        "running": 1,
        "queued": 1,
        "available": 0,
    }

    assert executor.cancel("queued") is True
    release.set()
    deadline = time.monotonic() + 2
    while executor.state("running") is not None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert executor.state("running") is None
    assert ran_queued.is_set() is False


def test_model_adapter_is_reused_per_model_configuration(monkeypatch, tmp_path):
    created = []

    class DummyAdapter:
        def __init__(self, model_path, labels=None):
            created.append((model_path, labels))

    monkeypatch.setattr(inference, "OnnxModelAdapter", DummyAdapter)
    inference._MODEL_ADAPTERS.clear()
    model = tmp_path / "model.onnx"

    first = inference.get_model_adapter(model, ["blue", "red"])
    second = inference.get_model_adapter(model, ["blue", "red"])
    other = inference.get_model_adapter(model, ["robot"])

    assert first is second
    assert other is not first
    assert len(created) == 2


@pytest.mark.parametrize("corroborated", [True, False])
def test_reference_box_needs_two_fresh_crops(monkeypatch, corroborated):
    pipe = inference.DetectionPipeline(None, confidence=0.5)
    frame = np.zeros((100, 100, 3), dtype=np.uint8)
    frame[:, :, 0] = np.arange(100)
    calls = []

    def detect(image, *_args):
        flipped = image[0, 0, 0] > image[0, -1, 0]
        calls.append((image.shape, flipped))
        if flipped:
            return [Detection((15, 17, 37, 35), 0.75, 0, "blue")] if corroborated else []
        return [Detection((27, 27, 49, 45), 0.8, 0, "blue")]

    monkeypatch.setattr(pipe, "_detect", detect)
    picked = pipe._corroborate_reference_box(frame, {"bbox": [40, 40, 62, 58], "label": "blue"})
    assert len(calls) == 2 and calls[0][1] != calls[1][1]
    if corroborated:
        assert picked.bbox == (41, 39, 63, 57)
    else:
        assert picked is None


def test_onnx_adapter_converts_opencv_bgr_to_rgb():
    adapter = OnnxModelAdapter.__new__(OnnxModelAdapter)
    adapter.input_height = adapter.input_width = 2
    frame = np.array([[[0, 0, 255], [255, 0, 0]]], dtype=np.uint8)

    blob, *_ = adapter._preprocess(frame)

    np.testing.assert_array_equal(blob[0, :, 0, 0], [1, 0, 0])
    np.testing.assert_array_equal(blob[0, :, 0, 1], [0, 0, 1])


def test_bumper_model_removes_centered_padding_from_boxes():
    adapter = BumperOnnxModelAdapter.__new__(BumperOnnxModelAdapter)
    adapter.input_height = adapter.input_width = 4
    adapter.labels = ["blue", "red"]
    frame = np.zeros((2, 4, 3), dtype=np.uint8)

    blob, *scale_and_padding = adapter._preprocess(frame)
    output = np.zeros((1, 6, 8), dtype=np.float32)
    output[0, :, 0] = [2, 2, 2, 2, 0, 1]
    det, = adapter._postprocess(output, *scale_and_padding, 0.5, 0.55)

    assert scale_and_padding == [1, 1, 0, 1]
    np.testing.assert_array_equal(blob[0, :, 1:3, :], 0)
    assert det.bbox == (1, 0, 3, 2)
    assert det.label == "red"


@pytest.mark.parametrize("adapter_type", [OnnxModelAdapter, BumperOnnxModelAdapter])
def test_contiguous_model_input_preserves_pixel_values_and_letterbox(adapter_type):
    adapter = adapter_type.__new__(adapter_type)
    adapter.input_width, adapter.input_height = 48, 64
    frame = np.random.default_rng(7).integers(0, 256, (17, 38, 3), dtype=np.uint8)

    blob, scale, _, x, y = adapter._preprocess(frame)
    w, h = int(frame.shape[1] * scale), int(frame.shape[0] * scale)
    padded = np.full((64, 48, 3), 114, dtype=np.uint8)
    padded[y:y+h, x:x+w] = cv2.resize(frame, (w, h), interpolation=cv2.INTER_LINEAR)
    expected = (padded[:, :, ::-1].astype(np.float32) / 255.0).transpose(2, 0, 1)[None]

    assert blob.flags.c_contiguous
    np.testing.assert_array_equal(blob, expected)


def test_side_fusion_keeps_main_duplicates_and_preserves_tracks_across_camera_changes():
    class SplitViewAdapter:
        def predict(self, image, confidence, iou_threshold):
            match image[0, 0, 0]:
                case 0:
                    return [Detection((70, 52, 90, 72), .8, 1, "red")]
                case 1:
                    return [Detection((30, 52, 50, 72), .95, 1, "red"),
                            Detection((90, 52, 110, 72), .7, 1, "red")]
                case 2:
                    return [Detection((90, 52, 110, 72), .9, 1, "red"),
                            Detection((140, 52, 160, 72), .85, 0, "blue")]
                case 3:
                    return [Detection((70, 52, 90, 72), .8, 1, "red"),
                            Detection((190, 52, 210, 72), .8, 1, "red")]
            raise AssertionError("unexpected crop")

    left = inference.SideView("left", np.array([[2, 0, 0], [0, 1, -.5], [0, 0, 1.0]]), (0, .5, .5, 1))
    right = inference.SideView("right", np.array([[2, 0, -1], [0, 1, -.5], [0, 0, 1.0]]), (.5, .5, 1, 1))
    pipeline = inference.DetectionPipeline(
        SplitViewAdapter(), homography=np.eye(3), section=(0, 0, 1, .5), side_views=(left, right),
    )
    frame = np.zeros((240, 400, 3), dtype=np.uint8)
    frame[120:, :200] = 1
    frame[120:, 200:] = 2
    first = pipeline.process(frame, 0, 0)
    assert {(d["label"], d["field_x"], d.get("view_id")) for d in first} == {
        ("red", .2, None), ("red", .5, "right"), ("blue", .75, "right"),
    }
    assert pipeline.side_fusion == {"frames": 1, "candidates": 4, "added": 2, "duplicates": 2}
    from_side = next(d for d in first if d["label"] == "red" and d.get("view_id"))
    assert from_side["bbox"] == [290, 172, 310, 192]
    frame[:120] = 3
    second = pipeline.process(frame, 1, 1 / 30)
    in_main = next(d for d in second if d["track_id"] == from_side["track_id"])
    assert in_main["bbox"] == [190, 52, 210, 72]
    assert "view_id" not in in_main


def test_side_assignments_leave_main_slots_and_motion_unchanged(monkeypatch):
    class MainAdapter:
        def predict(self, image, confidence, iou_threshold):
            a = box(60, 30)
            b = box(320, 54)
            c = box(140, 78)
            match image[0, 0, 0]:
                case 0:
                    return [a, b]
                case 1:
                    return [a, b, c]
                case 2:
                    return [a, c]
                case 3:
                    return [a, box(328, 54, .25), c]
            raise AssertionError("unexpected frame")

    def box(x, y, confidence=.9):
        return Detection((x - 10, y - 20, x + 10, y), confidence, 1, "red")

    options = {"homography": np.eye(3), "section": (0, 0, 1, .5)}
    main_only = inference.DetectionPipeline(MainAdapter(), **options)
    side = inference.SideView("inset", np.eye(3), (0, .5, 1, 1))
    fused = inference.DetectionPipeline(MainAdapter(), side_views=(side,), **options)
    frame = np.zeros((240, 400, 3), dtype=np.uint8)

    def add_side(view, detections, max_width):
        phantom = view[0, 0, 0] < 2
        candidate = box(240, 170)
        candidate.field_x = .60 if phantom else .80
        candidate.field_y = .325 if phantom else .225
        candidate.view_id = "inset"
        detections.append(candidate)
        fused.side_fusion["added"] += 1

    monkeypatch.setattr(fused, "_fuse_side_views", add_side)
    expected_side_slots = [[3], [None], [2], []]
    for at, expected in enumerate(expected_side_slots):
        frame[0, 0, 0] = at
        ordinary = main_only.process(frame, at * 3, at * .1)
        enhanced = fused.process(frame, at * 3, at * .1)
        assert [d for d in enhanced if "view_id" not in d] == ordinary
        assert [d["track_id"] for d in enhanced if "view_id" in d] == expected

    assert fused.tracker.events == main_only.tracker.events
    assert [(event["frame_start"], event["track_ids"]) for event in fused.side_assignments.events] == [(3, [3])]
    assert fused._station_assignment() == main_only._station_assignment()


def test_side_fusion_drops_nearby_duplicates_of_current_main_tracks():
    class SplitViewAdapter:
        def predict(self, image, confidence, iou_threshold):
            if image[0, 0, 0] == 1:
                return [
                    Detection((86, 52, 106, 72), .9, 1, "red"),
                    Detection((102, 52, 122, 72), .8, 1, "red"),
                    Detection((86, 52, 106, 72), .9, 0, "blue"),
                ]
            if image[0, 0, 0] == 0:
                return [Detection((70, 52, 90, 72), .9, 1, "red")]
            return []

    section = (0, 0, 1, .5)
    side = inference.SideView("side", np.array([[1, 0, 0], [0, 1, -.5], [0, 0, 1.0]]), (0, .5, 1, 1))
    pipeline = inference.DetectionPipeline(
        SplitViewAdapter(), homography=np.eye(3), section=section, side_views=(side,),
    )
    frame = np.zeros((240, 400, 3), dtype=np.uint8)
    frame[120:] = 1
    detections = pipeline.process(frame, 0, 0)
    # The red inset box 0.66 m from the red main track is removed. The
    # distinct red neighbor and the blue observation still get slots.
    assert {(d["label"], d["field_x"], d.get("view_id")) for d in detections} == {
        ("red", .20, None), ("red", .28, "side"), ("blue", .24, "side"),
    }
    assert all(d["track_id"] is not None for d in detections)
    assert pipeline.side_fusion == {"frames": 1, "candidates": 3, "added": 2, "duplicates": 1}

    # Once the main observation disappears, its prediction shouldn't
    # suppress the inset candidate that can now fill that gap.
    frame[:120] = 2
    next_detections = pipeline.process(frame, 3, .1)
    assert any(d["label"] == "red" and d["field_x"] == .24 and d["track_id"] == 1 for d in next_detections)


def test_marked_calibration_error_affects_only_nearby_same_alliance_matches():
    adapter = BumperOnnxModelAdapter.__new__(BumperOnnxModelAdapter)
    view = inference.SideView("side", np.eye(3), (0, 0, 1, 1), calibration_error=(.003, .002))
    pipeline = inference.DetectionPipeline(adapter, side_views=(view,))

    def box(x, y, color="red", view_id="side"):
        return Detection((x*400-5, y*240-5, x*400+5, y*240+5), .9, 1, color, x, y, view_id)

    anchor = box(.2, .3, view_id=None)
    along_x = box(.245, .3)
    along_y = box(.2, .392)
    outside_tolerance = box(.26, .3)
    other_alliance = box(.245, .3, color="blue")
    assert pipeline._distinct_from_main_tracks(
        [along_x, along_y, outside_tolerance, other_alliance], {1: anchor}, 400, 240,
    ) == [along_y, outside_tolerance, other_alliance]


def test_side_fusion_accounts_for_anchor_error_without_merging_every_nearby_robot():
    class SideAdapter(BumperOnnxModelAdapter):
        def __init__(self):
            self.centers = []

        def predict(self, image, confidence, iou_threshold):
            return [
                Detection((x - 16, y - 15, x + 16, y + 15), .9, 1, "red")
                for x, y in self.centers
            ]

    side = inference.SideView(
        "left", np.array([[0, 3, -1.7], [-8, 0, 5.85], [0, 0, 1.0]]), (0, .5, .75, 1),
    )
    adapter = SideAdapter()
    pipeline = inference.DetectionPipeline(adapter, homography=np.eye(3), side_views=(side,))
    frame = np.zeros((240, 400, 3), dtype=np.uint8)
    main = Detection((0, 0, 20, 20), .8, 1, "red", .49, .25)

    def fuse(centers):
        adapter.centers = centers
        detections = [main]
        pipeline._fuse_side_views(frame, detections, None)
        return detections[1:]

    # A box near the panel edge can be 1.49 m off along the sensitive axis.
    assert fuse([(280, 48)]) == []
    assert pipeline.side_fusion["duplicates"] == 1
    # A similarly near detection across the sightline can be a separate robot.
    across, = fuse([(276, 48)])
    assert across.view_id == "left"
    assert np.isclose(across.field_y, .33)
    # When the main robot has a tight mate, leave the second side robot alone.
    neighbor, = fuse([(280, 55.2), (280, 48)])
    assert np.isclose(neighbor.field_x, .4)
    # Away from the edge, the normal duplicate radius still applies.
    main.field_y = .41
    assert len(fuse([(272, 48)])) == 1
    # The extension still has a fixed field-space limit.
    main.field_y = .25
    main.field_x = .53
    assert len(fuse([(280, 48)])) == 1
    # A weak main box can't suppress a side observation at the expanded gate.
    main.field_x = .49
    main.confidence = .2
    assert len(fuse([(280, 48)])) == 1


def test_bumper_recovery_projects_tiles_and_deduplicates_overlapping_views():
    class TileAdapter(BumperOnnxModelAdapter):
        def __init__(self):
            self.calls = []

        def predict(self, image, confidence, iou_threshold):
            self.calls.append((image.shape[:2], confidence))

            def tile_box(box):
                return tuple(value * 160 / 182 for value in box)

            match len(self.calls):
                case 1:
                    return [
                        Detection((25, 25, 35, 35), 0.8, 1, "red"),
                        Detection((26, 26, 36, 36), 0.12, 1, "red"),
                    ]
                case 2:
                    return [
                        Detection(tile_box((50, 50, 70, 70)), 0.7, 1, "red"),
                        Detection(tile_box((155, 30, 175, 50)), 0.8, 0, "blue"),
                    ]
                case 3:
                    return [
                        Detection(tile_box((17, 30, 37, 50)), 0.7, 0, "blue"),
                        Detection(tile_box((100, 80, 120, 100)), 0.9, 1, "red"),
                        Detection(tile_box((280, 30, 300, 50)), 0.95, 1, "red"),  # outside the field margin
                    ]
            raise AssertionError("unexpected extra inference")

    adapter = TileAdapter()
    pipeline = inference.DetectionPipeline(
        adapter, confidence=0.5, homography=np.eye(3), section=(0.1, 0.125, 0.9, 0.875),
    )
    result = pipeline.process(np.zeros((240, 400, 3), dtype=np.uint8), 0, 0.0, max_width=160)

    assert adapter.calls == [((90, 160), 0.1), ((158, 160), 0.23), ((158, 160), 0.23)]
    assert {(det["label"], tuple(det["bbox"])) for det in result} == {
        ("red", (90, 80, 110, 100)),
        ("blue", (195, 60, 215, 80)),
        ("red", (278, 110, 298, 130)),
    }
    assert all(det["track_id"] is not None for det in result)
    assert pipeline.bumper_recovery == {"frames": 1, "candidates": 5, "added": 2, "duplicates": 1}


def test_bumper_recovery_skips_the_extra_views_when_every_slot_is_detected():
    class FullViewAdapter(BumperOnnxModelAdapter):
        def __init__(self):
            pass

        def predict(self, image, confidence, iou_threshold):
            assert image.shape[:2] == (240, 400)
            return [
                Detection((x, y, x + 20, y + 20), 0.8, index, label)
                for index, (label, y) in enumerate((("blue", 100), ("red", 40)))
                for x in (50, 150, 250)
            ]

    for homography in (np.eye(3), None):
        pipeline = inference.DetectionPipeline(FullViewAdapter(), homography=homography)
        assert len(pipeline.process(np.zeros((240, 400, 3), dtype=np.uint8), 0, 0.0)) == 6


def test_focused_bumper_crop_only_recovers_an_established_track():
    class FocusedAdapter(BumperOnnxModelAdapter):
        def __init__(self):
            self.full_calls = 0

        def predict(self, image, confidence, iou_threshold):
            if image.shape[1] == 168:
                return [Detection((34, 54, 54, 74), 0.36, 1, "red")]
            if image.shape[1] != 400:
                return []
            self.full_calls += 1
            omit = (set(), {150}, {150}, {150}, {150, 260}, {150, 260})[self.full_calls - 1]
            return [
                Detection((x, y, x + 20, y + 20), 0.8, index, label)
                for index, (label, y) in enumerate((("blue", 40), ("red", 150)))
                for x in (150, 260, 350) if label == "blue" or x not in omit
            ]

    pipeline = inference.DetectionPipeline(FocusedAdapter(), confidence=0.5, homography=np.eye(3))
    frame = np.zeros((240, 400, 3), dtype=np.uint8)
    opening = pipeline.process(frame, 0, 0.0)
    tracked = next(det for det in opening if det["label"] == "red" and det["bbox"][0] == 150)
    for frame_index in (6, 12):
        brief_gap = pipeline.process(frame, frame_index, frame_index / 30)
        assert len(brief_gap) == 5
    recovered = pipeline.process(frame, 18, 0.6)
    assert len(recovered) == 6
    assert next(det for det in recovered if det["confidence"] == 0.36)["track_id"] == tracked["track_id"]
    pipeline.process(frame, 30, 1.0)
    ambiguous = pipeline.process(frame, 36, 1.2)
    assert len(ambiguous) == 4
    assert all(det["confidence"] == 0.8 for det in ambiguous)


@pytest.mark.parametrize("ambiguous", [False, True])
def test_bracketed_recovery_requires_a_measured_box_with_one_owner(ambiguous):
    class GapAdapter(BumperOnnxModelAdapter):
        def __init__(self):
            pass

        def predict(self, image, confidence, iou_threshold):
            # The crop can resolve a box slightly to the right of the
            # interpolated center. The output must use the measured box.
            return [Detection((62, 62, 86, 82), 0.78, 1, "red")]

    def detection(slot, box):
        return {"track_id": slot, "label": "red", "bbox": box, "confidence": 0.8}

    first = [detection(1, [80, 80, 104, 100])]
    last = [detection(1, [96, 80, 120, 100])]
    if ambiguous:
        first.append(detection(2, [82, 80, 106, 100]))
        last.append(detection(2, [98, 80, 122, 100]))
    frames = [
        {"frame_index": 600 + i * 6, "video_ts": 20 + i / 5, "match_ts": 20 + i / 5, "detections": items}
        for i, items in enumerate((first, [], last))
    ]
    pipeline = inference.DetectionPipeline(GapAdapter(), confidence=0.5, homography=np.eye(3))
    image = np.zeros((200, 400, 3), dtype=np.uint8)
    reads = []

    def read_frame(index):
        reads.append(index)
        return image

    result = pipeline.recover_bracketed_bumpers(frames, read_frame, lambda: None)
    assert reads == [606]
    if ambiguous:
        assert not result
        assert not frames[1]["detections"]
    else:
        (tid, point), = result
        assert tid == 1
        assert point["bbox"] == [90, 80, 114, 100]
        assert frames[1]["detections"][0]["bbox"] == point["bbox"]
    assert frames[0]["detections"] == first
    assert frames[2]["detections"] == last


@pytest.mark.parametrize(
    ("strong_endpoints", "corroboration", "ambiguous_return", "detected"),
    [(True, False, False, True), (False, True, False, True), (False, False, False, False),
     (False, True, True, True)],
)
def test_mirrored_recovery_needs_strong_anchors_or_a_second_view(
    strong_endpoints, corroboration, ambiguous_return, detected,
):
    class MirrorAdapter(BumperOnnxModelAdapter):
        def __init__(self):
            pass

        def predict(self, image, confidence, iou_threshold):
            if image.shape[1] == 400:
                return [Detection((290, 80, 314, 100), 0.49, 1, "red")]
            if image.shape[1] == 228 and corroboration:
                return [Detection((118, 80, 142, 100), 0.26, 1, "red")]
            return []

    anchor = {"track_id": 1, "label": "red", "field_x": 0.25, "field_y": 0.45,
              "bbox": [88, 80, 112, 100], "confidence": 0.8 if strong_endpoints else 0.34}
    frames = [
        {"frame_index": 600 + i * 6, "video_ts": 20 + i / 5, "match_ts": 20 + i / 5,
         "detections": [] if i == 1 else [anchor]}
        for i in range(3)
    ]
    pipeline = inference.DetectionPipeline(MirrorAdapter(), confidence=0.5, homography=np.eye(3))
    if ambiguous_return:
        pipeline.tracker.events.append({
            "event_type": "recovery", "frame_start": 612,
            "components": {"recovered": 1, "n_candidates": 2},
        })
    image = np.zeros((200, 400, 3), dtype=np.uint8)
    points = pipeline.recover_bracketed_bumpers(frames, lambda _: image, lambda: None)
    if detected:
        detection, = frames[1]["detections"]
        assert detection["bbox"] == [86, 80, 110, 100]
        assert detection["confidence"] == 0.49
        assert detection["track_id"] == (None if ambiguous_return else 1)
    else:
        assert not frames[1]["detections"]
    if detected and not ambiguous_return:
        (tid, point), = points
        assert tid == 1
        assert point["bbox"] == [86, 80, 110, 100]
    else:
        assert not points


@pytest.mark.parametrize("corroborated", [True, False])
def test_mirrored_crops_can_recover_a_bumper_missing_from_the_wide_view(corroborated):
    class TileMirrorAdapter(BumperOnnxModelAdapter):
        def __init__(self):
            pass

        def predict(self, image, confidence, iou_threshold):
            if image.shape[1] == 228:
                return [Detection((118, 80, 142, 100), 0.42, 1, "red")]
            if image.shape[1] == 208 and corroborated:
                return [Detection((94, 82, 118, 102), 0.41, 1, "red")]
            return []

    anchor = {"track_id": 1, "label": "red", "field_x": 0.25, "field_y": 0.45,
              "bbox": [88, 80, 112, 100], "confidence": 0.8}
    frames = [
        {"frame_index": 600 + i * 6, "video_ts": 20 + i / 5, "match_ts": 20 + i / 5,
         "detections": [] if i == 1 else [anchor]}
        for i in range(3)
    ]
    pipeline = inference.DetectionPipeline(TileMirrorAdapter(), confidence=0.5, homography=np.eye(3))
    image = np.zeros((200, 400, 3), dtype=np.uint8)
    points = pipeline.recover_bracketed_bumpers(frames, lambda _: image, lambda: None)
    if corroborated:
        (tid, point), = points
        assert tid == 1
        assert point["bbox"] == [90, 82, 114, 102]
        assert point["confidence"] == 0.41
    else:
        assert not points
        assert not frames[1]["detections"]


@pytest.mark.parametrize("corroborated, ambiguous", [(True, False), (False, False), (True, True)])
def test_longer_gap_recovery_only_checks_the_confirmed_return(corroborated, ambiguous):
    class ReturnAdapter(BumperOnnxModelAdapter):
        def __init__(self):
            pass

        def predict(self, image, confidence, iou_threshold):
            if image.shape[1] == 228:
                return [Detection((102, 80, 126, 100), 0.25, 1, "red")]
            if image.shape[1] == 192 and corroborated:
                return [Detection((84, 80, 108, 100), 0.29, 1, "red")]
            return []

    anchor = {"track_id": 1, "label": "red", "field_x": 0.5, "field_y": 0.45,
              "bbox": [188, 80, 212, 100], "confidence": 0.8}
    frames = [
        {"frame_index": 600 + i * 6, "video_ts": 20 + i / 5, "match_ts": 20 + i / 5,
         "detections": [anchor] if i in (0, 9) else []}
        for i in range(10)
    ]
    pipeline = inference.DetectionPipeline(ReturnAdapter(), confidence=0.5, homography=np.eye(3))
    if ambiguous:
        pipeline.tracker.events.append({
            "event_type": "recovery", "frame_start": 654,
            "components": {"recovered": 1, "n_candidates": 2},
        })
    image = np.zeros((200, 400, 3), dtype=np.uint8)
    reads = []

    def read_frame(index):
        reads.append(index)
        return image

    points = pipeline.recover_bracketed_bumpers(frames, read_frame, lambda: None)
    assert reads == ([] if ambiguous else [648])
    assert all(not row["detections"] for row in frames[1:8])
    if corroborated and not ambiguous:
        (tid, point), = points
        assert tid == 1
        assert point["frame_index"] == 648
        assert point["bbox"] == [188, 80, 212, 100]
        assert point["confidence"] == 0.29
    else:
        assert not points
        assert not frames[8]["detections"]


def test_bumper_merge_removes_nested_wide_view_boxes_of_the_same_alliance():
    class ViewAdapter(BumperOnnxModelAdapter):
        def __init__(self):
            self.calls = 0

        def predict(self, image, confidence, iou_threshold):
            self.calls += 1
            match self.calls:
                case 1:
                    return [
                        Detection((30, 40, 140, 80), 0.90, 1, "red"),
                        Detection((32, 41, 48, 53), 0.85, 1, "red"),  # nested, low IoU
                        Detection((221, 90, 237, 100), 0.82, 0, "blue"),
                        Detection((200, 102, 220, 112), 0.76, 1, "red"),
                        Detection((33, 43, 47, 51), 0.78, 0, "blue"),  # nested in a different alliance's box
                    ]
                case 2:
                    # Close-up recovery still uses the existing overlap rule.
                    return [Detection((102, 62, 120, 77), 0.80, 1, "red")]
                case 3:
                    return [Detection((49, 90, 65, 100), 0.97, 1, "red")]  # overlaps a wide blue box
            raise AssertionError("unexpected extra inference")

    pipeline = inference.DetectionPipeline(ViewAdapter(), confidence=0.5, homography=np.eye(3))
    result = pipeline.process(np.zeros((240, 400, 3), dtype=np.uint8), 0, 0.0)

    assert {(det["label"], tuple(det["bbox"])) for det in result} == {
        ("red", (30, 40, 140, 80)),
        ("blue", (221, 90, 237, 100)),
        ("blue", (33, 43, 47, 51)),
        ("red", (200, 102, 220, 112)),
        ("red", (102, 62, 120, 77)),
    }
    assert all(det["track_id"] is not None for det in result)
    assert pipeline.bumper_recovery == {"frames": 1, "candidates": 2, "added": 1, "duplicates": 1}


def test_executor_signals_running_work_to_cancel():
    executor = BoundedExecutor(max_workers=1, max_queue=0, name="test-cancel")
    started = threading.Event()
    observed = threading.Event()

    def running():
        started.set()
        while not executor.is_cancel_requested("running"):
            time.sleep(0.005)
        observed.set()

    assert executor.submit("running", running) is True
    assert started.wait(timeout=1)
    assert executor.request_cancel("running") is True
    assert observed.wait(timeout=1)
    executor.shutdown()


@pytest.mark.parametrize(
    "corroborated, other_peer, clipped",
    [(True, True, False), (False, True, False), (True, False, False), (True, True, True)],
)
def test_faint_bumper_recovery_needs_distinct_crops_and_both_alliance_peers(corroborated, other_peer, clipped):
    class FaintBumperAdapter(BumperOnnxModelAdapter):
        def __init__(self):
            pass

        def predict(self, image, confidence, iou_threshold):
            assert image[0, 0, 0] > 64
            if image.shape[0] == 120 and not corroborated:
                return []
            top = (image.shape[0] - 20) / 2
            return [Detection((154, top + 2, 174, top + 22), 0.31, 1, "red")]

    height = 80 if clipped else 200
    top = height // 2 - 10
    before = {"track_id": 1, "label": "red", "field_x": 0.5, "field_y": 0.5,
              "bbox": [190, top, 210, top + 20], "confidence": 0.20}
    after = {**before, "confidence": 0.49}
    peers = [{**after, "track_id": 2, "confidence": 0.8, "field_x": 0.25, "bbox": [90, top, 110, top + 20]}]
    if other_peer:
        peers.append({**peers[0], "track_id": 3, "field_x": 0.75, "bbox": [290, top, 310, top + 20]})
    frames = [
        {"frame_index": 600 + i * 6, "video_ts": 20 + i / 5, "match_ts": 20 + i / 5, "detections": items}
        for i, items in enumerate(([before], peers[:], [after]))
    ]
    pipeline = inference.DetectionPipeline(FaintBumperAdapter(), confidence=0.5, homography=np.eye(3))
    image = np.full((height, 400, 3), 64, dtype=np.uint8)

    points = pipeline.recover_bracketed_bumpers(frames, lambda _: image, lambda: None, max_width=960)

    assert not points
    if corroborated and other_peer and not clipped:
        assert frames[1]["detections"][:-1] == peers
        recovered = frames[1]["detections"][-1]
        assert recovered["bbox"] == [194, 92, 214, 112]
        assert recovered["track_id"] is None
    else:
        assert frames[1]["detections"] == peers


@pytest.mark.parametrize("blocker", [None, "box", "return", "folded_return", "first_observation"])
def test_backward_continuity_attaches_only_unique_measured_bumpers(blocker):
    class UnusedAdapter(BumperOnnxModelAdapter):
        def __init__(self):
            pass

    def observation(slot, x):
        return {
            "track_id": slot, "label": "red", "bbox": [x - 12, 92, x + 12, 108],
            "confidence": 0.8, "field_x": x / 400, "field_y": 0.5,
        }

    existing = [observation(2, 75), observation(3, 325)]
    frames = [
        {"frame_index": 600 + i * 6, "video_ts": 20 + i / 5, "match_ts": 20 + i / 5,
         "detections": [*existing, observation(None if 0 < i < 4 else 1, 176 + 8 * i)]}
        for i in range(6)
    ]
    if blocker == "box":
        frames[2]["detections"].append(observation(None, 190))
    if blocker == "first_observation":
        frames[0]["detections"].pop()
    original = [[d.copy() for d in f["detections"]] for f in frames]
    pipeline = inference.DetectionPipeline(UnusedAdapter(), confidence=0.5, homography=np.eye(3))
    if blocker in ("return", "folded_return"):
        recovery = {"recovered": 1, "n_candidates": 1}
        pipeline.tracker.events.append({
            "event_type": "recovery" if blocker == "return" else "conflict",
            "frame_start": 624 if blocker == "return" else 618, "frame_end": 624,
            "components": recovery if blocker == "return" else {"recoveries": [recovery]},
        })

    points = pipeline.recover_unassigned_runs(frames)

    if blocker:
        assert points == []
        assert [f["detections"] for f in frames] == original
    else:
        assert [tid for tid, _ in points] == [1, 1, 1]
        assert [p["frame_index"] for _, p in points] == [606, 612, 618]
        for index, row in enumerate(frames[1:4], 1):
            assert row["detections"][:2] == existing
            assert row["detections"][2] == {**original[index][2], "track_id": 1}
        assert frames[0]["detections"] == original[0]
        assert [f["detections"] for f in frames[4:]] == original[4:]


@pytest.mark.parametrize("blocker", [None, "visible_peer", "overlapping_event", "competing_box"])
def test_early_return_places_a_corroborated_box_on_the_return_side_of_the_identity_cut(blocker):
    class UnusedAdapter(BumperOnnxModelAdapter):
        def __init__(self):
            pass

    candidate = {"track_id": None, "label": "blue", "bbox": [185, 88, 213, 110],
                 "confidence": 0.48, "field_x": 0.5, "field_y": 0.5}
    after = {**candidate, "track_id": 6, "confidence": 0.74}
    sequence = [
        [{**after, "bbox": [150, 85, 178, 107], "field_x": 0.41}],
        [] if blocker != "visible_peer" else [{**after, "track_id": 5}],
        [candidate.copy()],
        [{**after, "confidence": 0.27}],
        [after],
    ]
    if blocker == "competing_box":
        sequence[2].append({**candidate, "bbox": [187, 88, 214, 111]})
    previous = [det.copy() for det in sequence[2]]
    frames = [
        {"frame_index": 600 + i * 6, "video_ts": 20 + i / 5, "match_ts": 20 + i / 5, "detections": items}
        for i, items in enumerate(sequence)
    ]
    pipeline = inference.DetectionPipeline(UnusedAdapter(), confidence=0.5, homography=np.eye(3))
    recovery = {
        "event_type": "recovery", "frame_start": 618, "frame_end": 618, "track_ids": [4, 5, 6],
        "components": {"recovered": 6, "n_candidates": 2},
    }
    pipeline.tracker.events.append(recovery)
    if blocker == "overlapping_event":
        pipeline.tracker.events.append({
            "event_type": "conflict", "frame_start": 612, "frame_end": 618,
            "track_ids": [4, 5], "components": {},
        })
    points = pipeline.recover_early_returns(frames)

    if blocker:
        assert not points
        assert recovery["frame_start"] == recovery["frame_end"] == 618
        assert frames[2]["detections"] == previous
    else:
        (tid, observation), = points
        assert tid == 6 and observation["frame_index"] == 612
        assert frames[2]["detections"] == [{**candidate, "track_id": 6}]
        assert recovery["frame_start"] == recovery["frame_end"] == 612
        assert recovery["components"]["original_return_frame"] == 618


@pytest.mark.parametrize("extra_background", [True, False])
def test_static_bumper_exclusion_preserves_a_stationary_robot_and_camera_changes(extra_background):
    anchor_box = (190, 80, 216, 102)

    class StaticFieldAdapter(BumperOnnxModelAdapter):
        def __init__(self):
            pass

        def predict(self, image, confidence, iou_threshold):
            if image.shape[:2] != (200, 400):
                return []
            age = image[0, 0, 0]
            centers = (60, 275, 355) if age < 30 else (125, 218, 290) if age < 60 else (79, 164, 329)
            count = 3 if extra_background else 2
            return [Detection(anchor_box, 0.75, 0, "blue"), *[
                Detection((x - 10, 144, x + 10, 164), 0.8, 0, "blue") for x in centers[:count]
            ]]

    def read(frame_index):
        frame = np.full((200, 400, 3), 65, dtype=np.uint8)
        frame[0, 0] = frame_index // 30
        frame[80:102, 190:216] = np.arange(26, dtype=np.uint8)[None, :, None] * 7
        return frame

    pipeline = inference.DetectionPipeline(StaticFieldAdapter(), confidence=0.5, homography=np.eye(3))
    pipeline.scan_static_bumpers(read, 0, 80 * 30, lambda: None)
    assert len(pipeline.static_bumpers) == int(extra_background)
    unchanged = pipeline.process(read(0), 0, 0)
    assert any(d["bbox"] == list(anchor_box) for d in unchanged) is not extra_background
    partly_occluded = read(1)
    partly_occluded[84:95, 200:207] = (0, 225, 255)
    partial = pipeline.process(partly_occluded, 1, 1 / 30)
    assert any(d["bbox"] == list(anchor_box) for d in partial) is not extra_background
    replacement = read(1)
    replacement[80:102, 190:216] = replacement[80:102, 190:216][:, ::-1]
    new = pipeline.process(replacement, 2, 2 / 30)
    assert any(d["bbox"] == list(anchor_box) for d in new)
