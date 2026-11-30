import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.app.model_adapter import Detection
from server.app.tracking import ByteTrackLayer, SideTrackAssignments


def det(label: str, x: float, y: float, conf: float = 0.9) -> Detection:
    """A detection whose bbox tracks its field position (1000px field)."""
    px, py = x * 1000, y * 1000
    return Detection(
        bbox=(px - 20, py - 20, px + 20, py + 20),
        confidence=conf,
        class_id=0 if label == "red" else 1,
        label=label,
        field_x=x,
        field_y=y,
    )


def _new_tracker() -> ByteTrackLayer:
    # short lost horizon so recovery/respawn are exercised without huge gaps
    return ByteTrackLayer(fps=1.0, max_lost_seconds=30.0)


def _events(tracker, event_type):
    return [e for e in tracker.events if e["event_type"] == event_type]


def test_same_color_crossing_records_a_conflict_episode():
    t = _new_tracker()
    # two red robots start apart, converge to near-touching, then separate
    t.update(0, [det("red", 0.20, 0.5), det("red", 0.80, 0.5)])
    for frame, (a, b) in enumerate(
        [(0.30, 0.70), (0.40, 0.60), (0.48, 0.52), (0.60, 0.40), (0.70, 0.30)], start=1
    ):
        t.update(frame, [det("red", a, 0.5), det("red", b, 0.5)])
    t.finalize_events(5)

    conflicts = _events(t, "conflict")
    assert conflicts, "expected a same-color proximity episode"
    ep = conflicts[0]
    assert set(ep["track_ids"]) <= {1, 2, 3}  # both participants are red
    assert ep["frame_start"] <= ep["frame_end"]
    assert ep["risk"] > 0.0
    # merged into a single episode, not one-per-frame
    assert len(conflicts) == 1


def test_recovery_with_lost_same_color_peer_lists_the_candidate():
    t = _new_tracker()
    # three red robots established
    t.update(0, [det("red", 0.2, 0.2), det("red", 0.5, 0.5), det("red", 0.8, 0.8)])
    ids = {round(tr.detection.field_x, 1): tid for tid, tr in t.tracks.items()}
    a, b = ids[0.2], ids[0.5]

    # both A and B vanish for several frames while C stays visible
    for frame in range(1, 6):
        t.update(frame, [det("red", 0.8, 0.8)])
    assert t.tracks[a].lost_frames > 0 and t.tracks[b].lost_frames > 0

    # A reappears near its last spot → recovery with B as a same-color candidate
    t.update(6, [det("red", 0.22, 0.2), det("red", 0.8, 0.8)])

    recoveries = _events(t, "recovery")
    assert recoveries, "expected a recovery event"
    rec = recoveries[0]
    assert b in rec["components"]["candidates"]
    assert rec["components"]["n_candidates"] >= 1
    assert rec["risk"] > 0.0
    # participants = recovered track AND its candidates, so the solver may
    # swap identities at this boundary; the recovered track stays identifiable
    assert set(rec["track_ids"]) == {a, b}
    assert rec["components"]["recovered"] == a


def test_recovery_folds_into_open_conflict_episode():
    t = _new_tracker()
    # two red robots established (positions don't matter for the fold path here)
    t.update(0, [det("red", 0.30, 0.5), det("red", 0.70, 0.5)])
    a, b = sorted(t.tracks)

    # an open same-color conflict episode already spans this recovery's frame
    key = frozenset((a, b))
    t._open_conflicts[key] = {"frame_start": 3, "frame_end": 6, "min_sep": 0.02, "use_iou": False}

    n_events = len(t.events)
    # a recovers at frame 6 with b as a same-color candidate → folds, no new event
    t._record_recovery(a, 6, gap_frames=3, candidates=[b], pred=(0.30, 0.5))
    assert len(t.events) == n_events, "folded recovery must not emit a separate event"

    ep = t._open_conflicts[key]
    assert ep["risk_floor"] > 0.0                    # episode risk bumped to the recovery's
    assert ep["frame_end"] == 6
    assert ep["folded"] and ep["folded"][0]["recovered"] == a
    assert set(ep["participants"]) == {a, b}

    # closing the episode emits ONE conflict that carries the folded recovery
    t._close_conflict(key)
    conflicts = _events(t, "conflict")
    assert len(conflicts) == 1
    ev = conflicts[0]
    assert set(ev["track_ids"]) == {a, b}
    assert "recoveries" in ev["components"]
    assert ev["components"]["recoveries"][0]["recovered"] == a
    assert ev["risk"] >= ep["risk_floor"] - 1e-9     # risk floor applied at close


def test_recovery_with_no_same_color_peer_emits_nothing():
    t = _new_tracker()
    # one red, one blue: no same-color peer to swap with
    t.update(0, [det("red", 0.3, 0.3), det("blue", 0.7, 0.7)])
    red_id = next(tid for tid in t.tracks if tid <= 3)

    for frame in range(1, 6):
        t.update(frame, [det("blue", 0.7, 0.7)])
    assert t.tracks[red_id].lost_frames > 0

    t.update(6, [det("red", 0.31, 0.3), det("blue", 0.7, 0.7)])

    # nothing to swap with -> the identity cannot have changed, so no event is
    # emitted (these zero-candidate detector blips only fragment segments).
    assert _events(t, "recovery") == []


def test_extra_red_detection_does_not_block_a_blue_track():
    tracker = _new_tracker()
    red = [det("red", x, 0.25) for x in (0.2, 0.5, 0.8)]
    tracker.update(0, red)
    tracker.update(1, [*red, det("red", 0.5, 0.75), det("blue", 0.9, 0.8)])

    assert set(tracker.tracks) == {1, 2, 3, 4}
    assert tracker.tracks[4].detection.label == "blue"


def test_moderate_bumper_observation_recovers_only_a_nearby_lost_track():
    tracker = ByteTrackLayer(weak_recovery_field_gate=0.20)
    tracker.update(0, [det("red", 0.2, 0.5)])
    tracker.update(3, [])
    tracker.update(6, [det("red", 0.45, 0.5, 0.4), det("blue", 0.3, 0.5, 0.4)])
    assert set(tracker.tracks) == {1}
    assert tracker.tracks[1].last_frame == 0

    tracker.update(8, [det("red", 0.38, 0.5, 0.22)])
    assert tracker.tracks[1].last_frame == 0

    tracker.update(9, [det("red", 0.38, 0.5, 0.25)])
    assert tracker.tracks[1].last_frame == 9
    assert tracker.tracks[1].reacquired_count == 1


def test_strong_recovery_has_priority_over_moderate_observations():
    tracker = ByteTrackLayer(weak_recovery_field_gate=0.20)
    tracker.update(0, [det("blue", 0.2, 0.5)])
    tracker.update(3, [])
    tracker.update(6, [det("blue", 0.38, 0.5, 0.4), det("blue", 0.46, 0.5, 0.8)])

    assert tracker.tracks[4].last_frame == 6
    assert tracker.tracks[4].detection.confidence == 0.8


def test_recent_track_can_take_an_unambiguous_moderate_bumper_before_it_is_lost():
    tracker = ByteTrackLayer(fps=30, weak_recovery_field_gate=0.20)
    tracker.update(0, [det("red", 0.20, 0.25), det("red", 0.80, 0.80), det("red", 0.84, 0.64)])
    tracker.update(6, [det("red", 0.35, 0.25, 0.24), det("red", 0.81, 0.80), det("red", 0.84, 0.64)])
    assert all(track.last_frame == 6 for track in tracker.tracks.values())


def test_recent_recovery_leaves_two_plausible_bumpers_unassigned():
    tracker = ByteTrackLayer(fps=30, weak_recovery_field_gate=0.20)
    peers = (det("red", 0.80, 0.80), det("red", 0.84, 0.64))
    tracker.update(0, [det("red", 0.20, 0.25), *peers])
    tracker.update(6, [det("red", 0.34, 0.25, 0.40), det("red", 0.36, 0.25, 0.41), *peers])
    assert tracker.tracks[1].last_frame == 0


def test_recent_recovery_does_not_guess_between_two_missing_alliance_slots():
    tracker = ByteTrackLayer(fps=30, weak_recovery_field_gate=0.20)
    tracker.update(0, [det("red", 0.20, 0.25), det("red", 0.80, 0.80), det("red", 0.84, 0.64)])
    tracker.update(6, [det("red", 0.35, 0.25), det("red", 0.81, 0.80)])
    assert tracker.tracks[1].last_frame == 0


def test_sustained_unclaimed_observation_recovers_only_the_last_alliance_track():
    tracker = ByteTrackLayer(fps=30, weak_recovery_field_gate=0.20)

    def peers():
        return [det("red", 0.30, 0.22), det("red", 0.60, 0.25)]

    tracker.update(0, [det("red", 0.12, 0.10), *peers()])
    for frame in (6, 12, 18):
        tracker.update(frame, peers())
    returned = det("red", 0.72, 0.80)
    tracker.update(24, [*peers(), returned])
    assert tracker.tracks[1].last_frame == 0

    # Multiple strong unmatched observations are ambiguous and reset confirmation.
    tracker.update(30, [*peers(), det("red", 0.73, 0.80), det("red", 0.95, 0.80)])
    tracker.update(36, [*peers(), det("red", 0.74, 0.80)])
    tracker.update(42, [*peers(), det("red", 0.75, 0.80)])
    assert tracker.tracks[1].last_frame == 0
    tracker.update(48, [*peers(), det("red", 0.76, 0.80)])
    assert set(tracker.tracks) == {1, 2, 3}
    assert tracker.tracks[1].last_frame == 48
    assert tracker.tracks[1].predicted_field() == (0.76, 0.80)


def test_long_occlusion_recovers_at_last_observation_without_spending_a_new_slot():
    t = ByteTrackLayer(fps=30.0, max_lost_seconds=600, prediction_horizon_seconds=2.0)
    for i in range(7):
        t.update(i * 3, [det("blue", 0.2, 0.22 + i * 0.065)])
    track = t.tracks[4]
    last_observed = track.detection.field_y
    assert last_observed is not None

    for frame in range(21, 78, 3):
        t.update(frame, [])
    assert track.predicted_field()[1] > 1
    t.update(78, [])
    assert track.predicted_field() == (0.2, last_observed)

    returned = det("blue", 0.2, last_observed)
    t.update(81, [returned])
    assert set(t.tracks) == {4}
    assert track.last_frame == 81
    assert track.reacquired_count == 1
    assert track.kf is not None and track.fkf is not None


def test_expired_inset_only_claim_can_assign_a_returning_robot():
    main = ByteTrackLayer(fps=30.)
    side = SideTrackAssignments()
    for frame in (0, 15, 90, 93):
        main.update(frame, [det("red", .1, .2), det("red", .3, .3)])
        candidate = det("red", .56 if frame == 0 else .80, .6)
        candidate.view_id = "inset"
        assert side.assign(frame, main, [candidate]) == ({} if frame == 15 else {3: candidate})
        assert set(main.tracks) == {1, 2}
    assert [(event["frame_start"], event["components"]["reason"]) for event in side.events] == [
        (90, "side_slot_reused"),
    ]
