from __future__ import annotations

from pydantic import BaseModel


class TbaSettingsIn(BaseModel):
    auth_key: str


class TbaSyncIn(BaseModel):
    year: int = 2026


class TbaTestIn(BaseModel):
    auth_key: str | None = None


class EventFollowIn(BaseModel):
    followed: bool


class AppSettingsIn(BaseModel):
    # `tba` carries sync option flags (auto_create_match_slots, …);
    # the auth key itself is set via PUT /api/settings/tba.
    tba: dict | None = None
    inference_defaults: dict | None = None


class StorageCleanIn(BaseModel):
    confirm: str


class CalibrationIn(BaseModel):
    calibration_id: str | None = None
    event_key: str | None = None
    camera_label: str = "default"
    # Normalized 0..1 [x, y] pairs; image_size (frame px dimensions) scales
    # reprojection errors into pixels.
    image_points: list[list[float]] = []
    field_points: list[list[float]] = []
    image_size: list[float] | None = None
    # Normalized {"x1","y1","x2","y2"} crop marking the main field view in a
    # broadcast layout; None clears it. Omit the field to leave it unchanged.
    section_of_interest: dict | None = None


class MatchNotesIn(BaseModel):
    content: str = ""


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
    detect_match_bounds: bool = False
    match_duration_seconds: float | None = None


class WatchBotIn(BaseModel):
    name: str
    stream_url: str
    event_key: str | None = None
    auto_track: bool = True
    settings: dict = {}
    # deploy (start watching) immediately after creating
    start: bool = True


class IdentityEvidenceIn(BaseModel):
    segment_id: str
    team_key: str
    source: str = "manual"
