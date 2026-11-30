import json

import pytest

from server.app.config import settings
from server.app.db import dumps, tx, utcnow
from server.app.reference_tracks import (
    _bounded_handoff_votes, _handoff_plans, _local_recovery_votes, complementary_boxes, load_reference,
)


def _box(slot, x, *, projected=True, confidence=0.9):
    return {
        "track_id": slot, "bbox": [x, 20, x + 10, 28], "label": "blue",
        "confidence": confidence, "field_x": x / 100 if projected else None,
        "field_y": 0.5 if projected else None,
    }


def _frames(*, missing):
    return [
        {"frame_index": 600 + 6 * i, "match_ts": 20 + 0.2 * i, "video_ts": 21 + 0.2 * i,
         "detections": [_box(4, 10), _box(6, 70)] + ([] if i == 2 and missing else [_box(5, 40)])}
        for i in range(5)
    ]


@pytest.mark.parametrize("blocker", [None, "unprojected", "switch", "ambiguous", "wrong_alliance", "optical_flow"])
def test_reference_recovery_needs_two_unique_agreements_and_a_free_slot(blocker):
    frames = _frames(missing=True)
    peer = _frames(missing=False)
    if blocker == "unprojected":
        frames[2]["detections"].append(_box(5, 52, projected=False))
    elif blocker == "switch":
        peer[3]["detections"][1]["track_id"], peer[3]["detections"][2]["track_id"] = 5, 6
    elif blocker == "ambiguous":
        peer[2]["detections"][2]["bbox"] = [12, 20, 22, 28]
    elif blocker == "optical_flow":
        peer[2]["detections"][2]["optical_flow"] = True
    affected = {"red"} if blocker == "wrong_alliance" else {"blue"}
    recovered = list(complementary_boxes(frames, peer, 0.65, affected))
    if blocker is None:
        assert recovered == [(frames[2], 5, peer[2]["detections"][2])]
    else:
        assert recovered == []


def test_reference_requires_the_same_recording_and_timeline(temp_db, tmp_path):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video")
    recorded = tmp_path / "saved.mp4"
    recorded.hardlink_to(source)
    alternate = tmp_path / "other.mp4"
    alternate.write_bytes(b"video on another inode")
    now = utcnow()
    with tx() as conn:
        for job_id, recording in (("reference", recorded), ("other", alternate)):
            conn.execute(
                "INSERT INTO inference_jobs (job_id, status, model_id, match_key, params_json,"
                " started_at, updated_at, completed_at) VALUES (?, 'complete', 'alternate', 'match', ?, ?, ?, ?)",
                (job_id, dumps({"source_video_path": str(recording)}), now, now, now),
            )
    frames = _frames(missing=False)
    for job_id in ("reference", "other"):
        (settings.output_dir / f"{job_id}_detections.json").write_text(json.dumps({"frames": frames}))
    assert load_reference("match", "alternate", source, frames) == ("reference", frames)
    assert load_reference("other_match", "alternate", source, frames) is None
    shifted = [{**row, "match_ts": row["match_ts"] + 0.2} for row in frames]
    assert load_reference("match", "alternate", source, shifted) is None


def test_reference_links_two_crop_bumper_only_when_neighbors_agree():
    frames = _frames(missing=True)
    peer = _frames(missing=True)
    peer[3] = {**peer[3], "detections": peer[3]["detections"][:2]}
    faint = _box(None, 40, confidence=0.303)
    frames[2]["detections"].append(faint)
    candidates = {(frames[2]["frame_index"], 5): faint}
    assert list(complementary_boxes(frames, peer, 0.65, {"blue"}, candidates)) == [(frames[2], 5, faint)]
    peer[1]["detections"].pop()
    assert list(complementary_boxes(frames, peer, 0.65, {"blue"}, candidates)) == []


@pytest.mark.parametrize("blocker", [None, "borrowed", "missing_neighbor", "uncertain_slot"])
def test_verified_peer_recovery_requires_a_matching_slot_and_both_neighbors(blocker):
    frames = _frames(missing=True)
    peer = _frames(missing=False)
    faint = peer[2]["detections"][-1]
    faint.update(confidence=0.303, reference_detector=True)
    if blocker != "borrowed":
        faint["reference_faint"] = True
    for i in (1, 3):
        peer[i]["detections"][-1]["confidence"] = 0.24
    if blocker == "missing_neighbor":
        peer[3]["detections"].pop()
    if blocker == "uncertain_slot":
        frames[1]["detections"].pop()
    assert list(complementary_boxes(frames, peer, 0.3, {"blue"}, use_verified_peer=True)) == (
        [(frames[2], 5, faint)] if blocker is None else []
    )


@pytest.mark.parametrize("blocker", [None, "unanchored", "one_sided", "manual_pin"])
def test_reference_swap_only_carries_through_a_bounded_disagreement(blocker):
    primary, peer = {}, {}
    for i in range(9):
        frame = 600 + i * 6
        region = "before" if i < 2 else "after" if i > 6 else "swap"
        if blocker == "one_sided" and region == "after":
            continue
        primary[frame, "blue"], peer[frame, "blue"] = {}, {}
        for slot, team, opposite in ((4, "frc4", "frc5"), (5, "frc5", "frc4")):
            p = {**_box(slot, slot * 16), "video_ts": frame / 30, "frame_index": frame}
            primary[frame, "blue"][slot] = {**p, "segment_id": f"main-{region}-{slot}", "team_key": team}
            peer[frame, "blue"][slot] = {
                **p, "segment_id": f"peer-{region}-{slot}",
                "team_key": opposite if region == "swap" else team,
            }
    faces = [("peer-swap-4", "frc5", {624 if blocker != "unanchored" else 999})]
    votes = _bounded_handoff_votes(primary, peer, faces, set(), {"blue"} if blocker == "manual_pin" else set())
    assert votes == ({
        "main-before-4": "frc4", "main-before-5": "frc5",
        "main-swap-4": "frc5", "main-swap-5": "frc4",
        "main-after-4": "frc4", "main-after-5": "frc5",
    } if blocker is None else {})


@pytest.mark.parametrize("blocker", [None, "missing_point", "peer_handoff", "unknown_jump"])
def test_handoff_reads_only_the_robot_the_reference_follows_across_gap(temp_db, blocker):
    def point(frame, segment):
        return {**_box(4, 10), "frame_index": frame, "match_ts": 20., "segment_id": segment}

    primary = {(600, "blue"): {1: point(600, "pre")}, (618, "blue"): {1: point(618, "post")}}
    peer = {(frame, "blue"): {2: point(frame, "peer")} for frame in (600, 606, 612, 618)}
    if blocker == "missing_point":
        peer[606, "blue"].clear()
    if blocker == "peer_handoff":
        peer[618, "blue"][2]["segment_id"] = "other"

    with tx() as conn:
        conn.execute(
            "INSERT INTO track_events (event_id, job_id, event_type, frame_start, frame_end,"
            " track_ids_json, details_json, risk, status, created_at, updated_at)"
            " VALUES ('handoff', 'job', 'recovery', 612, 612, ?, ?, 0.5, 'auto', ?, ?)",
            (dumps([4, 5]), dumps({"recovered": 5, "jump": None if blocker == "unknown_jump" else 0.15}),
             utcnow(), utcnow()),
        )
        proposals = _handoff_plans(conn, "job", primary, peer, {"blue"}, 30.)
    assert proposals == ([] if blocker else [(600, "blue", "pre", "post", tuple(_box(4, 10)["bbox"]))])


@pytest.mark.parametrize("blocker", [None, "one_frame", "one_direct_read"])
def test_local_recovery_requires_two_observations_and_two_direct_reads(blocker):
    primary, peer = {}, {}
    for frame in (600, 612):
        primary[frame, "blue"] = {
            slot: {**_box(slot, slot * 16), "segment_id": f"main-{slot}", "video_ts": frame / 30}
            for slot in (4, 5, 6)
        }
        peer[frame, "blue"] = {
            slot: {**_box(slot, slot * 16), "segment_id": f"peer-{slot}", "team_key": f"frc{slot}"}
            for slot in (4, 5, 6)
        }
    frames = {(600, "blue")} if blocker == "one_frame" else set(primary)
    reads = {("peer-4", "frc4")}
    if blocker != "one_direct_read":
        reads.add(("peer-6", "frc6"))
    votes = _local_recovery_votes(primary, peer, frames, reads, {"main-6"})
    assert votes == ({} if blocker else {"main-4": "frc4", "main-5": "frc5"})
