# React + TypeScript + Vite

## YouTube Dataset Frame Sampler

Use `scripts/sample_event_youtube_frames.py` to search YouTube for an event, grab
random short clips from the matching videos, and save still images for dataset
expansion.

```bash
.venv311/bin/python scripts/sample_event_youtube_frames.py \
  --event "2026 FRC Midwest Regional" \
  --max-videos 20 \
  --frames-per-video 15
```

Images are written to `data/youtube-frame-samples/<event-slug>/`. To upload the
sampled images into an existing Roboflow project, put `ROBOFLOW_API_KEY` in
`.env` and pass either the dataset slug or a Roboflow project/model URL:

```bash
.venv311/bin/python scripts/sample_event_youtube_frames.py \
  --event "2026 FRC Midwest Regional" \
  --max-videos 20 \
  --frames-per-video 15 \
  --roboflow-batch "2026 Midwest youtube samples" \
  --upload
```

By default, uploads go to the existing `vigil-dataset-26s5n` project. You can
override that with either a slug or a URL, for example:
`--roboflow-project "https://app.roboflow.com/zawatx/vigil-dataset-26s5n/models/vigil-dataset-26s5n/10"`.

To use a specific The Blue Alliance event instead of YouTube search, add a TBA
auth key to `.env` as `TBA_AUTH_KEY` or `THE_BLUE_ALLIANCE_API_KEY`, then run:

```bash
.venv311/bin/python scripts/sample_event_youtube_frames.py \
  --tba-event 2026mimil \
  --roboflow-project vigil-dataset-26s5n \
  --match-level all \
  --frames-per-video 15 \
  --roboflow-batch "2026 Midwest youtube samples" \
  --upload
```

Useful knobs:

- `--query-extra` adds terms to the YouTube search. Defaults to
  `FRC robotics match`.
- `--tba-event` uses official YouTube videos attached to matches in TBA for an
  event key like `2026mimil`. TBA mode samples one YouTube video per match,
  sorted from qualification matches through playoffs.
- `--match-level` can limit TBA mode to `qm`, `ef`, `qf`, `sf`, or `f`; the
  default is `all`.
- `--list-only` previews the selected videos without downloading frames or
  uploading anything.
- `--clip-count` controls how many random clip windows are sampled per video.
- `--clip-length` controls the length, in seconds, of each sampled clip window.
- `--format` is passed to `yt-dlp`; lowering the max height is faster, raising it
  gives sharper stills.
- `--roboflow-split` can be `train`, `valid`, or `test`.

## Local RF-DETR Auto-Labeling

After sampling frames, bootstrap annotations with the local RF-DETR large
checkpoint:

```bash
.venv311/bin/python scripts/autolabel_rfdetr_frames.py \
  --images data/youtube-frame-samples/2026txdri \
  --output-dir data/autolabeled/2026txdri \
  --model-path server/rfdetr-large.pth \
  --confidence 0.5
```

This writes a YOLO-format dataset:

```text
data/autolabeled/2026txdri/
  data.yaml
  images/train/*.jpg
  labels/train/*.txt
```

Class `0` is `red`; class `1` is `blue`. Treat these as prediction labels:
review/fix them before training so the next model does not learn old mistakes.

This template provides a minimal setup to get React working in Vite with HMR and some ESLint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the ESLint configuration

If you are developing a production application, we recommend updating the configuration to enable type-aware lint rules:

```js
export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      // Other configs...

      // Remove tseslint.configs.recommended and replace with this
      tseslint.configs.recommendedTypeChecked,
      // Alternatively, use this for stricter rules
      tseslint.configs.strictTypeChecked,
      // Optionally, add this for stylistic rules
      tseslint.configs.stylisticTypeChecked,

      // Other configs...
    ],
    languageOptions: {
      parserOptions: {
        project: ['./tsconfig.node.json', './tsconfig.app.json'],
        tsconfigRootDir: import.meta.dirname,
      },
      // other options...
    },
  },
])
```

You can also install [eslint-plugin-react-x](https://github.com/Rel1cx/eslint-react/tree/main/packages/plugins/eslint-plugin-react-x) and [eslint-plugin-react-dom](https://github.com/Rel1cx/eslint-react/tree/main/packages/plugins/eslint-plugin-react-dom) for React-specific lint rules:

```js
// eslint.config.js
import reactX from 'eslint-plugin-react-x'
import reactDom from 'eslint-plugin-react-dom'

export default defineConfig([
  globalIgnores(['dist']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      // Other configs...
      // Enable lint rules for React
      reactX.configs['recommended-typescript'],
      // Enable lint rules for React DOM
      reactDom.configs.recommended,
    ],
    languageOptions: {
      parserOptions: {
        project: ['./tsconfig.node.json', './tsconfig.app.json'],
        tsconfigRootDir: import.meta.dirname,
      },
      // other options...
    },
  },
])
```
