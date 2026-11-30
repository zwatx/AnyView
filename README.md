# AnyView

**Turn FRC match video into top-down robot tracks, auto paths, and heatmaps.**

AnyView detects every robot in a broadcast or recording, maps each one onto the
field using AprilTag camera calibration, keeps the six identities straight
across the match, and lets you review it all against the source video.

![Match video and field replay playing in sync](docs/media/replay.gif)

![Match review workspace](docs/media/replay.png)

![Match heatmap by alliance](docs/media/heatmap.png)

## How it works

```mermaid
flowchart LR
    V[Match video<br/>upload · YouTube · live stream] --> D[Detect<br/>ONNX bumper model]
    C[AprilTag<br/>camera calibration] --> P
    D --> P[Project<br/>pixels → field meters]
    P --> T[Track<br/>6 robot slots]
    TBA[The Blue Alliance<br/>schedule + lineups] --> I
    T --> I[Identify<br/>lineup + bumper digits]
    I --> R[Review<br/>replay · auto paths · heatmaps]
```

- **Detect**: a local ONNX model finds red and blue bumpers. Overlapping crops
  recover robots the full frame misses.
- **Project**: AprilTags in the footage fit lens distortion and camera pose, so
  boxes land in real field coordinates. Split-screen side views fill gaps.
- **Track**: a ByteTrack-style tracker holds six robot slots through
  occlusion, collisions, and broadcast cutaways.
- **Identify**: the TBA lineup and optional bumper-number reads suggest team
  identities. You confirm the lineup, and manual picks always win.
- **Watch**: live-stream bots start on the scoreboard, record the match, and
  refine the results once it ends.

## Quick start

```sh
# backend (Python 3.11+)
uv venv && uv pip install -r requirements.txt
npm run server        # FastAPI on :8000

# frontend
npm install
npm run dev           # Vite on :5173, proxies /api → :8000
```

Add a TBA read key under **Settings → The Blue Alliance**, sync an event, then
start an analysis from **Analysis**. Optional extras:

- **Team 2102 models**: put the exported ONNX detector at
  `data/models/team2102-offpalette.onnx`. Export the digit reader with
  `scripts/export_team2102_digits.py`. Without them, AnyView uses the bundled
  `server/best.onnx`.
- **`tesseract`** on `PATH` reads the 2026 scoreboard clock for hub order.

## Stack

React 19 + Vite ([src/](src/)) · FastAPI + SQLite ([server/app/](server/app/)) ·
ONNX Runtime + OpenCV. Everything mutable (database, uploads, outputs, models)
lives in the gitignored `data/` directory.

```sh
npm run lint && npm run build   # frontend
uv pip install pytest && pytest tests   # backend
```
