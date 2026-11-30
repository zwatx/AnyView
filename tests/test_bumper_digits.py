import numpy as np

from server.app import bumper_digits


def test_bumper_reader_abstains_on_conflicts_and_duplicate_teams(tmp_path, monkeypatch):
    roster = {"red": ["frc1", "frc2", "frc3"], "blue": ["frc4", "frc5", "frc6"]}
    winners = iter([0, 0, 1, 2, 4, None, 3])

    class FakeSession:
        def run(self, _, inputs):
            assert inputs["crop"].shape == (1, 3, 32, 128)
            assert inputs["candidates"][0].tolist() == [11, 2, 0, 12, 12, 12, 12, 12]
            winner = next(winners)
            scores = np.zeros(6, dtype=np.float32)
            if winner is not None:
                scores.fill(-40)
                scores[winner] = 0
            return [scores]

    monkeypatch.setattr(bumper_digits, "_session", lambda *_args: FakeSession())
    model = tmp_path / "digits.onnx"
    model.touch()
    image = np.zeros((32, 100, 3), dtype=np.uint8)
    crops = [
        ("one", "red", 0.0, image), ("two", "red", 0.1, image),
        ("three", "red", 0.2, image), ("three", "red", 0.3, image),
        ("four", "blue", 0.4, image), ("five", "blue", 0.5, image),
        ("six", "red", 0.6, image),
    ]
    rejected = set()
    assert bumper_digits.read_opening_bumpers(model, roster, crops, rejected=rejected) == {
        "four": {"team_key": "frc5", "video_ts": 0.4, "reads": 1, "span_seconds": 0},
    }
    assert rejected == {"one", "two", "three"}


def test_segment_reader_requires_time_separated_agreement(tmp_path, monkeypatch):
    roster = {"red": ["frc1", "frc2", "frc3"], "blue": ["frc4", "frc5", "frc6"]}
    scores = np.array([0, -40, -40, -40, -40, -40], dtype=np.float32)

    class FakeSession:
        def run(self, _, _inputs):
            return [scores]

    monkeypatch.setattr(bumper_digits, "_session", lambda *_args: FakeSession())
    model = tmp_path / "digits.onnx"
    model.touch()
    image = np.zeros((32, 100, 3), dtype=np.uint8)
    crops = [(segment, "red", when, image)
             for segment, times in (("single", [0]), ("duplicate", [0, 0]), ("close", [0, 0.24]),
                                    ("first", [5, 5.5]), ("later", [10, 10.75]))
             for when in times]

    assert bumper_digits.read_bumper_segments(model, roster, crops) == {
        "first": {"team_key": "frc1", "video_ts": 5, "reads": 2, "span_seconds": 0.5},
        "later": {"team_key": "frc1", "video_ts": 10, "reads": 2, "span_seconds": 0.75},
    }


def test_bumper_reader_rejects_a_relative_winner_on_unreadable_frames(tmp_path, monkeypatch):
    roster = {"red": ["frc1234", "frc5678", "frc9012"], "blue": ["frc3", "frc4", "frc5"]}
    scores = iter([
        [-7, -16, -17, -13, -15, -14],
        [-8, -18, -16, -14, -13, -15],
        [-1, -13, -14, -12, -13, -12],
        [-2, -13, -14, -13, -13, -12],
        [-7, -16, -17, -13, -15, -14],
        [-7, -16, -17, -13, -15, -14],
        [-8, -18, -16, -14, -13, -15],
        [-8, -18, -16, -14, -13, -15],
    ])

    class FakeSession:
        def run(self, _, _inputs):
            return [np.asarray(next(scores))]

    monkeypatch.setattr(bumper_digits, "_session", lambda *_args: FakeSession())
    model = tmp_path / "digits.onnx"
    model.touch()
    image = np.zeros((32, 100, 3), dtype=np.uint8)
    crops = [(segment, "red", when, image)
             for segment, times in (("blurry", [0.0, 0.6]), ("readable", [4.0, 4.6]))
             for when in times]

    assert set(bumper_digits.read_bumper_segments(model, roster, crops)) == {"readable"}


def test_bumper_reader_can_use_detail_that_disappears_after_blurring(tmp_path, monkeypatch):
    roster = {"red": ["frc1234", "frc5678", "frc9012"], "blue": ["frc3", "frc4", "frc5"]}
    sharp = np.array([-7, -8, -18, -14, -13, -15])
    blurred = np.array([-7, -15, -18, -14, -13, -15])
    scores = iter([sharp, sharp, sharp, blurred, sharp, blurred])

    class FakeSession:
        def run(self, _, _inputs):
            return [next(scores)]

    monkeypatch.setattr(bumper_digits, "_session", lambda *_args: FakeSession())
    model = tmp_path / "digits.onnx"
    model.touch()
    image = np.zeros((32, 100, 3), dtype=np.uint8)
    result = bumper_digits.read_bumper_segments(
        model, roster, [("segment", "red", time, image) for time in (0.0, 0.6)],
    )

    assert result["segment"]["team_key"] == "frc5678"
    assert result["segment"]["contrast"] is True


def test_tight_crop_retries_only_missing_groups_with_time_separated_reads(tmp_path, monkeypatch):
    roster = {"red": ["frc1", "frc2", "frc3"], "blue": ["frc4", "frc5", "frc6"]}
    calls = []

    class ReadOne:
        def run(self, _, inputs):
            calls.append(inputs["crop"].shape)
            return [np.array([0, -20, -20, -20, -20, -20], np.float32)]

    monkeypatch.setattr(bumper_digits, "_session", lambda *_: ReadOne())
    model = tmp_path / "digits.onnx"
    model.touch()
    crop = np.zeros((48, 110, 3), dtype=np.uint8)
    inputs = [(key, "red", t, crop)
              for key, times in (("known", (0, .4, .8)), ("only_two", (0, .8)),
                                 ("too_close", (0, .1, .2)), ("confirmed", (0, .4, .8)))
              for t in times]

    found = bumper_digits.read_tight_bumpers(model, roster, inputs, {"known": {"team_key": "frc2"}})

    assert set(found) == {"confirmed"}
    assert found["confirmed"]["team_key"] == "frc1"
    assert len(calls) == 3
