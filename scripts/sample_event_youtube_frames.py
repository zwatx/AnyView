#!/usr/bin/env python3
"""Sample random still images from YouTube videos for a specified event.

Examples:
    .venv311/bin/python scripts/sample_event_youtube_frames.py \
        --event "2026 FRC Midwest Regional" \
        --max-videos 20 \
        --frames-per-video 15

    .venv311/bin/python scripts/sample_event_youtube_frames.py \
        --tba-event 2026mimil \
        --roboflow-project vigil-dataset-26s5n \
        --roboflow-batch "2026 Midwest youtube samples" \
        --match-level all \
        --upload
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import httpx


YOUTUBE_WATCH_URL = "https://www.youtube.com/watch?v={video_id}"
ROBOFLOW_UPLOAD_URL = "https://api.roboflow.com/dataset/{project}/upload"
TBA_BASE_URL = "https://www.thebluealliance.com/api/v3"
DEFAULT_ROBOFLOW_PROJECT = "vigil-dataset-26s5n"
MATCH_LEVEL_ORDER = {
    "qm": 0,
    "ef": 1,
    "qf": 2,
    "sf": 3,
    "f": 4,
}


def load_dotenv(dotenv_path: Path = Path(".env")) -> None:
    if not dotenv_path.exists():
        return
    for raw_line in dotenv_path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_dotenv()


@dataclass(frozen=True)
class VideoInfo:
    video_id: str
    title: str
    webpage_url: str
    duration: float | None


def slugify(value: str, max_length: int = 80) -> str:
    value = value.lower().strip()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    value = re.sub(r"-+", "-", value).strip("-")
    return (value or "event")[:max_length].strip("-")


def run_yt_dlp(args: list[str]) -> str:
    command = [sys.executable, "-m", "yt_dlp", *args]
    try:
        result = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        raise SystemExit(
            "Python is not available for launching yt-dlp. Install requirements first."
        ) from None
    except subprocess.CalledProcessError as exc:
        print(exc.stderr.strip(), file=sys.stderr)
        raise SystemExit(f"yt-dlp failed with exit code {exc.returncode}") from exc
    return result.stdout


def search_youtube(event: str, max_videos: int, extra_query: str) -> list[VideoInfo]:
    query = " ".join(part for part in [event, extra_query] if part).strip()
    search_target = f"ytsearch{max_videos}:{query}"
    output = run_yt_dlp(
        [
            "--dump-json",
            "--flat-playlist",
            "--ignore-errors",
            search_target,
        ]
    )

    videos: list[VideoInfo] = []
    seen_ids: set[str] = set()
    for line in output.splitlines():
        if not line.strip():
            continue
        item: dict[str, Any] = json.loads(line)
        video_id = item.get("id")
        if not video_id or video_id in seen_ids:
            continue
        seen_ids.add(video_id)
        videos.append(
            VideoInfo(
                video_id=video_id,
                title=item.get("title") or video_id,
                webpage_url=item.get("url") or YOUTUBE_WATCH_URL.format(video_id=video_id),
                duration=item.get("duration"),
            )
        )
    return videos


def youtube_video_from_tba(value: dict[str, Any]) -> VideoInfo | None:
    if value.get("type") != "youtube":
        return None
    video_id = value.get("key")
    if not video_id:
        return None
    return VideoInfo(
        video_id=video_id,
        title=f"TBA video {video_id}",
        webpage_url=YOUTUBE_WATCH_URL.format(video_id=video_id),
        duration=None,
    )


def get_tba_auth_key() -> str | None:
    return (
        os.getenv("TBA_AUTH_KEY")
        or os.getenv("THE_BLUE_ALLIANCE_API_KEY")
        or os.getenv("BLUE_ALLIANCE_API_KEY")
    )


def tba_match_sort_key(match: dict[str, Any]) -> tuple[int, int, int, str]:
    comp_level = str(match.get("comp_level") or "")
    return (
        MATCH_LEVEL_ORDER.get(comp_level, 99),
        int(match.get("set_number") or 0),
        int(match.get("match_number") or 0),
        str(match.get("key") or ""),
    )


def videos_for_tba_event(
    event_key: str,
    max_videos: int,
    auth_key: str | None,
    match_level: str,
) -> list[VideoInfo]:
    if not auth_key:
        raise SystemExit(
            "--tba-event requires a TBA auth key in .env as TBA_AUTH_KEY "
            "or THE_BLUE_ALLIANCE_API_KEY."
        )

    response = httpx.get(
        f"{TBA_BASE_URL}/event/{event_key.lower()}/matches",
        headers={"X-TBA-Auth-Key": auth_key},
        timeout=20,
    )
    if response.status_code == 404:
        raise SystemExit(f"TBA event not found: {event_key}")
    response.raise_for_status()

    matches = sorted(response.json(), key=tba_match_sort_key)
    if match_level != "all":
        matches = [match for match in matches if match.get("comp_level") == match_level]

    videos: list[VideoInfo] = []
    seen_ids: set[str] = set()
    for match in matches:
        match_key = match.get("key") or "unknown match"
        match_video: VideoInfo | None = None
        for video_data in match.get("videos") or []:
            video = youtube_video_from_tba(video_data)
            if not video or video.video_id in seen_ids:
                continue
            match_video = video
            break
        if not match_video:
            continue
        seen_ids.add(match_video.video_id)
        videos.append(
            VideoInfo(
                video_id=match_video.video_id,
                title=f"{match_key} - {match_video.video_id}",
                webpage_url=match_video.webpage_url,
                duration=match_video.duration,
            )
        )
        if len(videos) >= max_videos:
            return videos
    return videos


def normalize_roboflow_project(project: str | None) -> str | None:
    if not project:
        model_id = os.getenv("ROBOFLOW_MODEL_ID", "")
        return model_id.split("/", 1)[0] if "/" in model_id else model_id or DEFAULT_ROBOFLOW_PROJECT

    value = project.strip()
    if "app.roboflow.com/" not in value:
        return value.strip("/")

    match = re.search(r"app\.roboflow\.com/[^/]+/([^/?#]+)", value)
    return match.group(1) if match else value.strip("/")


def resolve_stream_url(video: VideoInfo, format_selector: str) -> tuple[str, float | None]:
    watch_url = (
        video.webpage_url
        if video.webpage_url.startswith("http")
        else YOUTUBE_WATCH_URL.format(video_id=video.video_id)
    )
    output = run_yt_dlp(
        [
            "--dump-single-json",
            "--no-playlist",
            "--format",
            format_selector,
            watch_url,
        ]
    )
    info = json.loads(output)
    stream_url = info.get("url")
    duration = info.get("duration") or video.duration
    if not stream_url:
        raise RuntimeError(f"No playable stream URL found for {video.video_id}")
    return stream_url, duration


def sample_frame_times(
    duration: float,
    count: int,
    clip_count: int,
    clip_length: float,
    edge_buffer: float,
    rng: random.Random,
) -> list[float]:
    start = min(edge_buffer, max(duration / 4, 0))
    end = max(start, duration - edge_buffer)
    if end <= start:
        return []

    clips = max(1, min(clip_count, count))
    frames_per_clip = max(1, count // clips)
    extra_frames = count % clips
    times: list[float] = []

    for clip_index in range(clips):
        latest_clip_start = max(start, end - clip_length)
        clip_start = rng.uniform(start, latest_clip_start) if latest_clip_start > start else start
        this_clip_count = frames_per_clip + (1 if clip_index < extra_frames else 0)
        for _ in range(this_clip_count):
            times.append(rng.uniform(clip_start, min(clip_start + clip_length, end)))

    rng.shuffle(times)
    return times[:count]


def read_frame_at(capture: cv2.VideoCapture, timestamp: float) -> Any | None:
    capture.set(cv2.CAP_PROP_POS_MSEC, timestamp * 1000)
    ok, frame = capture.read()
    if not ok:
        return None
    return frame


def sample_video_frames(
    video: VideoInfo,
    output_dir: Path,
    frames_per_video: int,
    clip_count: int,
    clip_length: float,
    edge_buffer: float,
    jpeg_quality: int,
    format_selector: str,
    rng: random.Random,
) -> list[Path]:
    print(f"Resolving stream: {video.title}")
    stream_url, duration = resolve_stream_url(video, format_selector)
    if not duration or duration <= 1:
        print(f"Skipping {video.video_id}: unknown or too-short duration")
        return []

    capture = cv2.VideoCapture(stream_url)
    if not capture.isOpened():
        print(f"Skipping {video.video_id}: OpenCV could not open stream")
        return []

    event_dir = output_dir / video.video_id
    event_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    frame_times = sample_frame_times(
        duration=duration,
        count=frames_per_video,
        clip_count=clip_count,
        clip_length=clip_length,
        edge_buffer=edge_buffer,
        rng=rng,
    )

    for index, timestamp in enumerate(frame_times, start=1):
        frame = read_frame_at(capture, timestamp)
        if frame is None:
            print(f"  missed frame at {timestamp:.1f}s")
            continue
        filename = f"{video.video_id}_{index:03d}_{int(timestamp * 1000):010d}.jpg"
        frame_path = event_dir / filename
        ok = cv2.imwrite(
            str(frame_path),
            frame,
            [int(cv2.IMWRITE_JPEG_QUALITY), jpeg_quality],
        )
        if ok:
            saved.append(frame_path)

    capture.release()
    print(f"  saved {len(saved)} frames from {video.video_id}")
    return saved


def upload_to_roboflow(
    image_path: Path,
    project: str,
    api_key: str,
    split: str,
    batch_name: str | None,
    tags: list[str],
    retries: int,
) -> None:
    params: dict[str, str] = {
        "api_key": api_key,
        "name": image_path.name,
        "split": split,
    }
    if batch_name:
        params["batch"] = batch_name
    if tags:
        params["tag"] = ",".join(tags)

    url = ROBOFLOW_UPLOAD_URL.format(project=project)
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            with image_path.open("rb") as image_file:
                response = httpx.post(
                    url,
                    params=params,
                    files={"file": (image_path.name, image_file, "image/jpeg")},
                    timeout=60,
                )
            response.raise_for_status()
            return
        except (httpx.HTTPError, OSError) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(2 * attempt)

    raise RuntimeError(f"Upload failed for {image_path}: {last_error}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Find YouTube videos for an event, sample random frames, and optionally upload to Roboflow."
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--event", help="Event name to search for on YouTube.")
    source.add_argument(
        "--tba-event",
        help="The Blue Alliance event key, like 2026mimil. Uses official match videos from TBA.",
    )
    parser.add_argument(
        "--query-extra",
        default="FRC robotics match",
        help="Extra YouTube search terms appended to the event name.",
    )
    parser.add_argument("--max-videos", type=int, default=25)
    parser.add_argument(
        "--match-level",
        default="all",
        choices=["all", "qm", "ef", "qf", "sf", "f"],
        help="For --tba-event, choose all matches or only a TBA comp_level.",
    )
    parser.add_argument("--frames-per-video", type=int, default=12)
    parser.add_argument("--clip-count", type=int, default=4)
    parser.add_argument("--clip-length", type=float, default=8.0)
    parser.add_argument("--edge-buffer", type=float, default=20.0)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--jpeg-quality", type=int, default=92)
    parser.add_argument(
        "--format",
        default="best[height<=720][ext=mp4]/best[height<=720]/best",
        help="yt-dlp format selector. Lower height is faster; higher height gives better frames.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/youtube-frame-samples"),
        help="Directory where sampled images are written.",
    )
    parser.add_argument(
        "--upload",
        action="store_true",
        help="Upload sampled images to Roboflow after saving them locally.",
    )
    parser.add_argument(
        "--list-only",
        action="store_true",
        help="Print selected candidate videos without sampling frames or uploading.",
    )
    parser.add_argument(
        "--roboflow-project",
        default=normalize_roboflow_project(os.getenv("ROBOFLOW_PROJECT")),
        help="Roboflow project slug/dataset name or app.roboflow.com project/model URL. Can also use ROBOFLOW_PROJECT.",
    )
    parser.add_argument(
        "--roboflow-api-key",
        default=os.getenv("ROBOFLOW_API_KEY"),
        help="Roboflow private API key. Can also use ROBOFLOW_API_KEY.",
    )
    parser.add_argument(
        "--roboflow-split",
        default=os.getenv("ROBOFLOW_SPLIT", "train"),
        choices=["train", "valid", "test"],
    )
    parser.add_argument(
        "--roboflow-batch",
        default=None,
        help="Optional Roboflow batch name for grouping uploads.",
    )
    parser.add_argument(
        "--roboflow-tags",
        default="youtube,event-sample",
        help="Comma-separated Roboflow tags to attach when uploading.",
    )
    parser.add_argument("--upload-retries", type=int, default=3)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    args.roboflow_project = normalize_roboflow_project(args.roboflow_project)
    if args.upload and (not args.roboflow_project or not args.roboflow_api_key):
        raise SystemExit(
            "--upload requires --roboflow-project and --roboflow-api-key, "
            "or ROBOFLOW_PROJECT and ROBOFLOW_API_KEY."
        )

    source_label = args.tba_event or args.event
    event_slug = slugify(source_label)
    output_dir = args.output_dir / event_slug
    output_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)

    if args.tba_event:
        print(f"Loading YouTube match videos from TBA event: {args.tba_event}")
        videos = videos_for_tba_event(
            args.tba_event,
            args.max_videos,
            get_tba_auth_key(),
            args.match_level,
        )
    else:
        print(f"Searching YouTube for: {args.event} {args.query_extra}".strip())
        videos = search_youtube(args.event, args.max_videos, args.query_extra)
    print(f"Found {len(videos)} candidate videos")
    if not videos:
        return 1
    if args.list_only:
        for index, video in enumerate(videos, start=1):
            print(f"{index:03d}. {video.title} ({video.webpage_url})")
        return 0

    all_images: list[Path] = []
    for video in videos:
        try:
            all_images.extend(
                sample_video_frames(
                    video=video,
                    output_dir=output_dir,
                    frames_per_video=args.frames_per_video,
                    clip_count=args.clip_count,
                    clip_length=args.clip_length,
                    edge_buffer=args.edge_buffer,
                    jpeg_quality=args.jpeg_quality,
                    format_selector=args.format,
                    rng=rng,
                )
            )
        except Exception as exc:
            print(f"Skipping {video.video_id}: {exc}", file=sys.stderr)

    print(f"Saved {len(all_images)} total images under {output_dir}")

    if args.upload:
        tags = [tag.strip() for tag in args.roboflow_tags.split(",") if tag.strip()]
        print(f"Uploading {len(all_images)} images to Roboflow project {args.roboflow_project}")
        for index, image_path in enumerate(all_images, start=1):
            upload_to_roboflow(
                image_path=image_path,
                project=args.roboflow_project,
                api_key=args.roboflow_api_key,
                split=args.roboflow_split,
                batch_name=args.roboflow_batch,
                tags=tags,
                retries=args.upload_retries,
            )
            print(f"  uploaded {index}/{len(all_images)}: {image_path.name}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
