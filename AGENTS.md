# AnyView / FRC strategy scout

This app turns FRC match video into robot tracks and field heatmaps using
local ONNX detections, a calibrated homography, and six persistent robot IDs.

## Layout

- `src/`: React/Vite UI; `router.jsx` implements History routing,
  `store.jsx` polls the server snapshot, and `api.js` owns HTTP access.
- `server/app/main.py`: FastAPI routes; `inference.py`, `homography.py`,
  `tracking.py`, and `watchbot.py`: analysis and live-watch pipeline.
- `tests/`: Python tests; `.github/workflows/`: frontend and backend checks.
- `data/`: ignored SQLite database, uploads, work files, and analysis outputs.

## Commands

The README documents Python 3.11+; backend CI uses Python 3.13 and frontend
CI uses Node 24. From the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci
```

With the Python environment activated, run `npm run server` for FastAPI on
port 8000 and `npm run dev` in another terminal for Vite.

Frontend checks: `npm run lint` and `npm run build`.
Backend CI installs `pytest` and `ruff` in addition to requirements, then runs
`python -m pip check`, `ruff check server tests`,
`python -m compileall -q server tests`, and `pytest -q`.

## Data contracts

Robot slots are `red1`–`red3` and `blue4`–`blue6`. Track timestamps are
match-relative; `video_offset` connects video time to match time. Keep those
conventions aligned between analysis, calibration, and replay. Live watcher
results are provisional until the refinement pass completes.

Use the single OpenCV distribution in `requirements.txt`
(`opencv-contrib-python-headless`); overlapping OpenCV wheels conflict.
Tests and fixture checks should not replace the user's database or video cache.
