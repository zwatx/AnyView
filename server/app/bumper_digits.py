"""Read Team 2102's roster-constrained bumper model for lineup review."""
from __future__ import annotations

from collections import Counter, defaultdict
from functools import lru_cache
import json
import math
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

import cv2
import numpy as np
import onnxruntime as ort

from .config import settings

# The published s1_digits checkpoint's "colour" scoring rule and tokenizer.
_TEMPERATURE = 4.0
_OFF_ALLIANCE_PRIOR = 0.05
_ACCEPT_PROBABILITY = 0.7
# The roster softmax always chooses a favorite, even on an illegible crop.
# Require a geometric mean token likelihood of at least e^-1, including EOS.
_MIN_LOG_PROB_PER_TOKEN = -1.0
_MIN_CONTRAST_LOG_PROB_PER_TOKEN = -2.0
MIN_CONSENSUS_SECONDS = 0.25
_PAD_TOKEN = 12


def valid_roster(teams: dict[str, list[str]]) -> bool:
    red, blue = teams["red"], teams["blue"]
    roster = red + blue
    return (
        len(red) == len(blue) == 3
        and len(set(roster)) == 6
        and all(team.startswith("frc") and team[3:].isascii() and team[3:].isdigit()
                and len(team[3:]) <= 6 for team in roster)
    )


def _roster_tokens(teams: list[str]) -> np.ndarray:
    tokens = np.full((6, 8), _PAD_TOKEN, dtype=np.int64)
    for i, team in enumerate(teams):
        sequence = [11, *(int(char) + 1 for char in team[3:]), 0]
        tokens[i, :len(sequence)] = sequence
    return tokens


def _prepare(crop: np.ndarray) -> np.ndarray:
    # Training used a 25%-padded crop, trimmed by 10% and resized to 128×32.
    height, width = crop.shape[:2]
    dy, dx = height // 10, width // 10
    if height - 2 * dy >= 4 and width - 2 * dx >= 4:
        crop = crop[dy:height - dy, dx:width - dx]
    height, width = crop.shape[:2]
    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
    interpolation = cv2.INTER_AREA if width > 128 and height > 32 else cv2.INTER_CUBIC
    image = cv2.resize(rgb, (128, 32), interpolation=interpolation).astype(np.float32)
    return (image / 255.0 * 2 - 1).transpose(2, 0, 1)[None]


@lru_cache(maxsize=1)
def _session(path: Path, modified_ns: int) -> ort.InferenceSession:
    options = ort.SessionOptions()
    # Leave cores for video decode and the detector on machines that run both.
    options.intra_op_num_threads = max(1, min(6, (os.cpu_count() or 2) // 2))
    return ort.InferenceSession(str(path), sess_options=options, providers=["CPUExecutionProvider"])


def _read_consensus(
    model_path: Path,
    teams: dict[str, list[str]],
    crops: list[tuple[str, str, float, np.ndarray]],
    min_reads: int = 1,
    min_span: float = 0.0,
    *,
    compare_blur: bool = False,
    readable: set[str] | None = None,
    contradicted: set[str] | None = None,
) -> dict[str, dict]:
    if not crops or not valid_roster(teams):
        return {}
    roster = teams["red"] + teams["blue"]
    candidates = _roster_tokens(roster)
    output_lengths = np.count_nonzero(candidates[:, 1:] != _PAD_TOKEN, axis=1)
    priors = {
        alliance: np.array([0 if team in teams[alliance] else np.log(_OFF_ALLIANCE_PRIOR) for team in roster])
        for alliance in teams
    }
    session = _session(model_path, model_path.stat().st_mtime_ns)
    accepted = defaultdict(list)
    readable_frames = defaultdict(set)
    if contradicted is None:
        contradicted = set()

    def score(crop):
        [scores] = session.run(["log_probs"], {"crop": _prepare(crop), "candidates": candidates})
        if scores.shape != (6,) or not np.isfinite(scores).all():
            raise ValueError("invalid roster scores from the digit reader")
        return scores

    for key, alliance, video_ts, crop in crops:
        if key in contradicted:
            continue
        if compare_blur:
            # The tiny control image retains colors and broad shapes, but
            # removes character-level detail.
            scores = score(crop)
            blurred = score(cv2.resize(crop, (5, 2), interpolation=cv2.INTER_AREA))
            contrast = scores - blurred
            logits = np.where(priors[alliance] == 0, contrast / 3.0, -np.inf)
            probability_floor = 0.5
            likelihood_floor = _MIN_CONTRAST_LOG_PROB_PER_TOKEN
        else:
            scores = score(crop)
            logits = scores / _TEMPERATURE + priors[alliance]
            probability_floor = _ACCEPT_PROBABILITY
            likelihood_floor = -np.inf if readable is not None else _MIN_LOG_PROB_PER_TOKEN
        probabilities = np.exp(logits - logits.max())
        probabilities /= probabilities.sum()
        winner = int(probabilities.argmax())
        if (roster[winner] in teams[alliance]
                and probabilities[winner] >= probability_floor
                and scores[winner] >= likelihood_floor * output_lengths[winner]
                and (not compare_blur or contrast[winner] > 0)):
            team = roster[winner]
            if accepted[key] and accepted[key][0][0] != team:
                # A disagreement invalidates the whole group regardless of
                # what any remaining crops read.
                contradicted.add(key)
                del accepted[key]
                continue
            accepted[key].append((team, float(probabilities[winner]), video_ts))
            if readable is not None and scores[winner] >= _MIN_LOG_PROB_PER_TOKEN * output_lengths[winner]:
                readable_frames[key].add(video_ts)

    suggestions = {}
    for key, readings in accepted.items():
        timestamps = {timestamp for _, _, timestamp in readings}
        span = max(timestamps) - min(timestamps)
        if len(timestamps) < min_reads or span < min_span:
            continue
        team, _, timestamp = max(readings, key=lambda reading: reading[1])
        suggestions[key] = {
            "team_key": team, "video_ts": timestamp, "reads": len(timestamps), "span_seconds": span,
        }
        clear_frames = readable_frames.get(key)
        if readable is not None and clear_frames and len(clear_frames) >= min_reads:
            if max(clear_frames) - min(clear_frames) >= min_span:
                readable.add(key)
    return suggestions


def read_opening_bumpers(
    model_path: Path, teams: dict, crops: list, *, rejected: set[str] | None = None,
) -> dict[str, dict]:
    """Suggest one team per opening track when accepted crops agree and no track shares it."""
    suggestions = _read_consensus(model_path, teams, crops, contradicted=rejected)
    duplicates = Counter(reading["team_key"] for reading in suggestions.values())
    if rejected is not None:
        rejected.update(track for track, hint in suggestions.items() if duplicates[hint["team_key"]] > 1)
    return {track: hint for track, hint in suggestions.items() if duplicates[hint["team_key"]] == 1}


def read_tight_bumpers(model_path, teams, crops, excluded, *, opening=False):
    """Retry missing readings on the bumper itself when padding hid its text."""
    grouped = defaultdict(list)
    minimum = 2 if opening else 3
    for crop in crops:
        if crop[0] not in excluded:
            grouped[crop[0]].append(crop)
    eligible = []
    for group in grouped.values():
        times = {crop[2] for crop in group}
        if len(times) >= minimum and max(times) - min(times) >= .4:
            eligible.append(group)
    # Prefer the groups with the most detail and bound the additional model calls.
    eligible.sort(key=lambda g: max(crop[3].size for crop in g), reverse=True)
    samples = [crop for group in eligible[:24] for crop in group]
    return _read_consensus(model_path, teams, samples, min_reads=minimum, min_span=.4)


def read_bumper_segments(
    model_path: Path, teams: dict, crops: list, *, contrast_crops: list | None = None,
    opening_crops: tuple | list = (),
) -> dict[str, dict]:
    """Use repeated direct reads, with a contrast pass for underidentified alliances."""
    readable: set[str] = set()
    consensus = _read_consensus(
        model_path, teams, crops, min_reads=2, min_span=MIN_CONSENSUS_SECONDS, readable=readable,
    )
    found = {consensus[key]["team_key"] for key in readable}
    # Two distinct teams can anchor a three-team roster by elimination.
    sparse = {alliance for alliance, roster in teams.items() if len(found.intersection(roster)) < 2}
    sparse_teams = {team for alliance in sparse for team in teams[alliance]}
    # On weak footage, relative-only winners can reflect a number the model
    # favors on blank input. Keep clear consensus and rebuild the weak votes.
    consensus = {key: value for key, value in consensus.items()
                 if key in readable or value["team_key"] not in sparse_teams}
    remaining = [crop for crop in (crops if contrast_crops is None else contrast_crops)
                 if crop[0] not in consensus and crop[1] in sparse]
    contrast = _read_consensus(
        model_path, teams, remaining, min_reads=2, min_span=MIN_CONSENSUS_SECONDS, compare_blur=True,
    )
    # Supplemental opening crops must be independently readable. Keep weak
    # footage on the regular pipeline so blurry opening guesses cannot change
    # the roster anchors or crowd out longer segments.
    opening = _read_consensus(
        model_path, teams, opening_crops, min_reads=2, min_span=MIN_CONSENSUS_SECONDS,
    )
    return {**consensus, **{key: {**read, "contrast": True} for key, read in contrast.items()}, **opening}


def _suggestion_path(job_id: str) -> Path:
    # Keep suggestions with the crops so track replacement clears both.
    return settings.output_dir / f"{job_id}_crops" / "lineup_ocr.json"


def save_lineup_suggestions(job_id: str, suggestions: dict) -> None:
    target = _suggestion_path(job_id)
    if not suggestions:
        target.unlink(missing_ok=True)
        return
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", prefix=target.name, dir=target.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(suggestions, handle)
        temporary.replace(target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def lineup_suggestions(job_id: str) -> dict:
    try:
        suggestions = json.loads(_suggestion_path(job_id).read_text())
        if not isinstance(suggestions, dict):
            return {}
        return {
            track: read for track, read in suggestions.items()
            if isinstance(read, dict) and isinstance(read.get("team_key"), str)
            and isinstance(read.get("video_ts"), (int, float)) and math.isfinite(read["video_ts"])
        }
    except (OSError, ValueError):
        return {}
