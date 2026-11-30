from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from server.app import scoreboard


def native_frame(alliance='blue'):
    frame = np.zeros((1080, 1920, 3), np.uint8)
    frame[70:120, 790:890] = (200, 90, 0)
    frame[70:120, 1030:1130] = (0, 0, 200)
    x = 302 if alliance == 'blue' else 1573
    cv2.rectangle(frame, (x, 67), (x + 45, 112), (0, 255, 255), -1)
    left = alliance == 'blue'
    cv2.arrowedLine(frame, (x + (36 if left else 9), 90),
                   (x + (10 if left else 35), 90), (0, 0, 0), 3, tipLength=.48)
    return frame


def test_reads_arrow_with_alliance_and_ocr_phase_clock():
    for alliance in ['red', 'blue']:
        with patch.object(scoreboard, '_ocr', side_effect=['2 / 6', '1:52']):
            sample = scoreboard.read_frame(native_frame(alliance), 'tesseract')
        assert sample['inferred_first_active'] == alliance
    with patch.object(scoreboard, '_ocr', side_effect=['3 / 6', '1:30']):
        sample = scoreboard.read_frame(native_frame('red'), 'tesseract')
    assert sample['inferred_first_active'] == 'blue'


def test_rejects_both_arrows_absent_context_and_incompatible_clock():
    frame = native_frame('red') | native_frame('blue')
    assert scoreboard.read_frame(frame, 'tesseract') is None
    assert scoreboard.read_frame(np.zeros_like(frame), 'tesseract') is None
    for phase, clock in [('1/6', '2:15'), ('2/6', '0:40'), ('2/5', '1:52'), ('2/6', 'bad')]:
        with patch.object(scoreboard, '_ocr', side_effect=[phase, clock]):
            assert scoreboard.read_frame(native_frame(), 'tesseract') is None


def test_summary_requires_steady_consistent_samples():
    samples = [{'video_ts': t, 'inferred_first_active': 'red'} for t in [40, 48, 56]]
    assert scoreboard.summarize(samples)['first_active'] == 'red'
    assert scoreboard.summarize(samples[:2])['first_active'] is None
    assert scoreboard.summarize(samples + [{'video_ts': 64, 'inferred_first_active': 'blue'}])['reason'] == 'inconsistent'


def test_optional_ocr_source_and_year(tmp_path):
    assert scoreboard.read_shift_order(None, year=2025)['reason'] == 'unsupported_year'
    assert scoreboard.read_shift_order(None, year=2026)['reason'] == 'source_unavailable'
    path = tmp_path / 'video.mp4'
    path.touch()
    with patch.object(scoreboard.shutil, 'which', return_value=None):
        assert scoreboard.read_shift_order(path, year=2026)['reason'] == 'ocr_unavailable'


def test_endpoint_uses_owned_source_and_persisted_offset():
    from server.app import main
    job = {'match_key': '2026hop_qm45', 'params_json': '{"match_start_video_ts": 9.5}'}
    with patch.object(main, 'one', return_value=job), patch.object(main, '_job_video_source', return_value=Path('/owned/video.mp4')), patch.object(scoreboard, 'read_shift_order', return_value={'first_active': 'blue'}) as reader:
        assert main.get_job_shift_order('example')['first_active'] == 'blue'
        reader.assert_called_once_with(Path('/owned/video.mp4'), year=2026, start=9.5)


def test_ocr_failure_is_unknown_and_arrow_direction_matters():
    import subprocess

    with patch.object(scoreboard.subprocess, 'run', side_effect=subprocess.TimeoutExpired('tesseract', 3)):
        assert scoreboard._ocr(np.zeros((20, 20, 3), np.uint8), 'tesseract') == ''
    frame = native_frame('blue')
    frame[67:113, 302:348] = (0, 255, 255)
    cv2.arrowedLine(frame, (311, 90), (338, 90), (0, 0, 0), 3, tipLength=.48)
    with patch.object(scoreboard, '_ocr', side_effect=['2/6', '1:52']):
        assert scoreboard.read_frame(frame, 'tesseract') is None


def test_autonomous_clock_refines_preroll_only_with_coherent_countdown():
    from unittest.mock import MagicMock

    capture = MagicMock()
    capture.read.return_value = True, native_frame()
    # The scoreboard appears at 3.5 but the first live second ends at 7.5.
    clock = ['0:20'] * 16 + ['0:19'] * 4 + ['0:18'] * 4 + ['0:17'] * 5
    with patch.object(scoreboard.shutil, 'which', return_value='tesseract'), \
         patch.object(scoreboard.cv2, 'VideoCapture', return_value=capture), \
         patch.object(scoreboard, '_ocr', side_effect=clock):
        assert scoreboard.refine_autonomous_start(Path('match.mp4'), 3.5, lambda: None) == 6.375
    with patch.object(scoreboard.shutil, 'which', return_value='tesseract'), \
         patch.object(scoreboard.cv2, 'VideoCapture', return_value=capture), \
         patch.object(scoreboard, '_ocr', return_value='0:20'):
        assert scoreboard.refine_autonomous_start(Path('match.mp4'), 3.5, lambda: None) is None
    assert capture.release.call_count == 2
