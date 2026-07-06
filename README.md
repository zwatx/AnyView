# FRC Strategy Scout (AnyView)

Match-video scouting for FRC: pull event schedules and scores from The Blue
Alliance, run robot detection over match video with a local ONNX model, and
review the results as overlaid video, top-down field tracking, and heatmaps.

## Pipeline

Every video job runs the same per-frame pipeline (`server/app/inference.py`):

1. **Detect** — ONNX model finds robots (`robot` / `red` / `blue`).
2. **Project** — if a calibration is attached, the bbox bottom-center is
   pushed through the homography into normalized field coordinates.
3. **Track** — a ByteTrack-style layer assigns stable IDs 1–6 (1–3 red,
   4–6 blue) and pairs them with teams from the TBA schedule by station.
4. **Persist** — detections JSON to `data/outputs/`, tracks + points to
   SQLite. The player, top-down replay, heatmaps, and team movement stats
   all read from these.

## Watch bots (live streams)

Give a stream URL (Twitch/YouTube page URLs resolve via `yt-dlp`; direct
HLS/RTSP/RTMP/file URLs open as-is) and a local watch bot:

- samples the stream a few times a second until it sees a match start
  (≥4 robots on the field over consecutive samples),
- then records every frame to `data/uploads/` **while** a worker thread runs
  the inference pipeline on sampled frames as they arrive,
- ends the capture when the field goes quiet (or at the max match length),
  finalizing a normal tracking job — auto-paired to the TBA schedule by
  wall-clock time when the bot has an event attached,
- then **refines** the job in the background: the full recording is re-run
  through the pipeline at upload-grade sampling (`refine_fps`, default 20),
  replacing the live detections and tracks. Live results are provisional;
  the refined pass is what the review workspace and heatmaps end up reading,
  so frames dropped under live load cost nothing in the final data.

Deploy from **Tracking jobs → Stream watchers** (or the "Watch a stream"
source in the new-job form). YouTube VOD jobs are downloaded with `yt-dlp`
and processed like uploads.

When a calibration carries a **section of interest**, detection (live,
refinement, and uploads) is restricted to that crop — picture-in-picture
panels in broadcast layouts stop stealing track IDs, and the smaller frame
is cheaper to infer.

## Architecture

- **Frontend** — React 19 + Vite single-page app ([src/](src/)). A small
  hand-rolled history-API router (`src/router.jsx`) gives every view a real
  URL (`/matches/:key`, `/teams/:num/autos`, `/plan?red=…`, …) with filters
  in the query string, so refresh/back/share always restore state. Data
  comes from a context provider (`src/store.jsx`) that polls the backend
  snapshot every 2 s and only re-renders when the payload actually changed;
  mutations call `refresh()` instead of reloading the page.
- **Backend** — FastAPI + SQLite ([server/app/](server/app/)). Owns the TBA
  cache, inference jobs, calibrations, and file storage under `data/`.
- **Model** — local ONNX model at `server/best.onnx` (configurable via
  `Settings.model_path`), run with onnxruntime + OpenCV.

Track-point timestamps are match-relative (`t = 0` at match start); each
track also carries a `video_offset` so the review workspace can drive the
source video and the top-down field from one shared timeline.

```
src/
  main.jsx          entry point (loads Geist fonts + styles)
  App.jsx           route table, shell, sidebar, command palette (⌘K)
  router.jsx        history-API router: RouterProvider, useRoute, Link
  store.jsx         DataProvider context: snapshot → app model + hooks
  api.js            fetch helpers with uniform error extraction
  appearance.js     theme preference (localStorage)
  icons.jsx         inline SVG icon set
  primitives.jsx    Status, Section, Segmented, Meter, … shared components
  field.jsx         2026 field schematic, robot pips, auto paths, heatmap layer
  util.js           formatting helpers
  views/            one file per route group (review, plan, teams, jobs, …)

server/app/
  main.py           FastAPI routes
  db.py             SQLite schema + helpers
  tba.py            The Blue Alliance sync
  inference.py      DetectionPipeline (detect → project → track) + video job runner
  watchbot.py       live-stream watchers: match-start detection + concurrent inference
  tracking.py       ByteTrack-style ID assignment (6 robots, red 1-3 / blue 4-6)
  homography.py     calibration fitting (camera pixels → field coords)
  model_adapter.py  ONNX model wrapper
  sync.py, outbox.py  local-first sync scaffolding (cloud sync not implemented)
```

## Getting started

```bash
# backend (Python 3.11+)
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
npm run server          # uvicorn on :8000

# frontend
npm install
npm run dev             # vite on :5173, proxies /api → :8000
```

Then open the app, go to **Settings → The Blue Alliance**, paste a TBA read
API key (from thebluealliance.com/account), and **Resync now** to pull the
season's events. Open an event and **Re-sync schedule** to pull its teams and
matches.

## Scripts

| command           | what it does                          |
| ----------------- | ------------------------------------- |
| `npm run dev`     | frontend dev server                   |
| `npm run server`  | backend dev server (reload)           |
| `npm run build`   | production frontend build to `dist/`  |
| `npm run lint`    | ESLint over the frontend              |

## Data layout

Everything mutable lives under `data/` (gitignored): `app.sqlite3` (cache +
jobs), `uploads/` (raw video), `work/` (per-job scratch), `outputs/`
(trimmed video + detections JSON). Sizes are visible — and cleanable — from
**Settings → Storage**.
