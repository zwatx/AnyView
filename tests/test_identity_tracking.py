import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server.app.model_adapter import Detection
from server.app.tracking import ByteTrackLayer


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
