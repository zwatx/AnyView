from __future__ import annotations

from pydantic import BaseModel


class TbaSettingsIn(BaseModel):
    auth_key: str


class TbaSyncIn(BaseModel):
    year: int = 2026
    include_details: bool = True
    detail_limit: int = 20
    event_keys: list[str] | str | None = None


class TbaTestIn(BaseModel):
    auth_key: str | None = None


class AppSettingsIn(BaseModel):
    tba: dict | None = None
    tba_event_keys: list[str] | str | None = None
    inference: dict | None = None


class CalibrationIn(BaseModel):
    calibration_id: str | None = None
    event_key: str | None = None
    camera_label: str = "default"
    image_points: list[list[float]] = []
    field_points: list[list[float]] = []
    section_of_interest: dict | None = None
    source_video_path: str | None = None
    source_video_time: float | None = None


class JobRequestIn(BaseModel):
    source_type: str = "upload"
    event_key: str | None = None
    match_key: str | None = None
    source_url: str | None = None
    upload_path: str | None = None
    calibration_id: str | None = None
    model_id: str | None = None
    params: dict = {}


class LocalVideoInferenceIn(BaseModel):
    video_path: str
    model_id: str | None = None
    model_path: str | None = None
    event_key: str | None = None
    match_key: str | None = None
    calibration_id: str | None = None
    confidence: float = 0.35
    iou_threshold: float = 0.45
    frame_stride: int = 1
    max_fps: float | None = None
    max_width: int | None = None
    max_frames: int | None = None
    tracker: str | None = None
    detect_match_bounds: bool = False
    match_duration_seconds: float | None = None


class WatchBotIn(BaseModel):
    name: str
    stream_url: str
    event_key: str | None = None
    auto_track: bool = True
    settings: dict = {}


class TrackAssignmentIn(BaseModel):
    team_number: int | None = None
    team_key: str | None = None
