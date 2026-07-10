import subprocess

import pytest

from server.app import watchbot
from server.app.config import settings


class _BlockedDownload:
    returncode = None

    def __init__(self):
        self.terminated = False

    def communicate(self, timeout=None):
        if not self.terminated:
            raise subprocess.TimeoutExpired("yt-dlp", timeout)
        self.returncode = -15
        return "", ""

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.terminated = True


def test_download_video_terminates_when_cancelled(tmp_path, monkeypatch):
    process = _BlockedDownload()
    monkeypatch.setattr(settings, "upload_dir", tmp_path)
    monkeypatch.setattr(watchbot, "_yt_dlp_cmd", lambda: ["yt-dlp"])
    monkeypatch.setattr(watchbot.subprocess, "Popen", lambda *args, **kwargs: process)

    with pytest.raises(InterruptedError, match="cancelled"):
        watchbot.download_video("https://example.test/video", "job", lambda: True)

    assert process.terminated is True
