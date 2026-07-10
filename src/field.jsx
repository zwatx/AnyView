// src/field.jsx — 2026 field rendered from official assets
// Coordinate system: 0..1 in x and y mapped to the playing surface (black
// perimeter), so detections stay correct. The alliance stations / loading
// stations bleed outside the perimeter and are part of the image asset.

import React from "react";

// Image is 7992 × 3240. Playing surface (perimeter) bounds within the image:
const FIELD_IMG_W = 7992;
const FIELD_IMG_H = 3240;
const FIELD_BOUNDS = { x0: 818, y0: 60, x1: 7218, y1: 3100 };

export function FieldSchematic({ children, showLabels = true, summary }) {
  const [theme, setTheme] = React.useState(document.body.dataset.theme || "dark");
  const summaryId = React.useId();
  React.useEffect(() => {
    const obs = new MutationObserver(() => setTheme(document.body.dataset.theme || "dark"));
    obs.observe(document.body, { attributes: true, attributeFilter: ["data-theme"] });
    return () => obs.disconnect();
  }, []);
  const src = theme === "light" ? "/assets/field-2026-light.png" : "/assets/field-2026-dark.png";

  return (
    <div
      className="field-wrap"
      role="img"
      aria-describedby={summaryId}
      style={{ position: "relative", width: "100%", aspectRatio: `${FIELD_IMG_W} / ${FIELD_IMG_H}` }}
    >
      <span id={summaryId} className="sr-only">
        {summary || "Top-down 2026 FRC field visualization."}
      </span>
      <svg viewBox={`0 0 ${FIELD_IMG_W} ${FIELD_IMG_H}`} className="field-svg" preserveAspectRatio="xMidYMid meet"
           aria-hidden="true" focusable="false"
           style={{ background: "var(--field-carpet)", borderRadius: 6, border: "1px solid var(--border)" }}>
        <defs>
          <pattern id="carpet" width="60" height="60" patternUnits="userSpaceOnUse">
            <rect width="60" height="60" fill="var(--field-carpet)"/>
            <circle cx="10" cy="10" r="2" fill="oklch(1 0 0 / 0.025)"/>
            <circle cx="40" cy="40" r="2" fill="oklch(0 0 0 / 0.05)"/>
          </pattern>
        </defs>
        <rect x={FIELD_BOUNDS.x0} y={FIELD_BOUNDS.y0}
              width={FIELD_BOUNDS.x1 - FIELD_BOUNDS.x0}
              height={FIELD_BOUNDS.y1 - FIELD_BOUNDS.y0}
              fill="url(#carpet)"/>

        <image href={src} x="0" y="0" width={FIELD_IMG_W} height={FIELD_IMG_H} preserveAspectRatio="xMidYMid meet"/>

        {showLabels && (
          <g fontFamily="Geist Mono" fontSize="46" fill="var(--field-line)" opacity="0.55">
            <text x={FIELD_BOUNDS.x0 + 40} y={FIELD_BOUNDS.y0 + 64}>RED</text>
            <text x={FIELD_BOUNDS.x1 - 40} y={FIELD_BOUNDS.y0 + 64} textAnchor="end">BLUE</text>
          </g>
        )}

        {children}
      </svg>
    </div>
  );
}

// Convert normalized 0..1 field coords to image pixel coords
export function fcoord(x, y) {
  return {
    cx: FIELD_BOUNDS.x0 + x * (FIELD_BOUNDS.x1 - FIELD_BOUNDS.x0),
    cy: FIELD_BOUNDS.y0 + y * (FIELD_BOUNDS.y1 - FIELD_BOUNDS.y0),
  };
}

// Robot pip rendered as an SVG group, positioned by normalized coords.
// `size` is the pip size in image-space units (the SVG viewBox).
export function RobotPip({ x, y, team, alliance, heading = 0, trail = [], faded = false, size = 110, showLabel = true }) {
  const { cx, cy } = fcoord(x, y);
  const color = alliance === "red" ? "var(--red)" : alliance === "blue" ? "var(--blue)" : "var(--accent)";
  return (
    <g opacity={faded ? 0.35 : 1} style={{ transition: "opacity 200ms" }}>
      {trail.length > 1 && (
        <polyline
          points={trail.map((p) => { const c = fcoord(p.x, p.y); return `${c.cx},${c.cy}`; }).join(" ")}
          fill="none" stroke={color} strokeWidth={size * 0.10} strokeOpacity="0.55"
          strokeLinecap="round" strokeLinejoin="round"/>
      )}
      <g transform={`translate(${cx} ${cy})`}>
        <rect x={-size/2} y={-size/2} width={size} height={size} rx={size * 0.14}
              fill={color} stroke="white" strokeOpacity="0.85" strokeWidth={size * 0.07}/>
        <line x1="0" y1="0" x2={size*0.55*Math.cos(heading)} y2={size*0.55*Math.sin(heading)}
              stroke="white" strokeWidth={size * 0.08} strokeOpacity="0.9"/>
        {showLabel && (
          <text x="0" y={size * 0.18} textAnchor="middle"
                fontSize={size * 0.46} fontFamily="Geist Mono"
                fontWeight="600" fill="white">{team}</text>
        )}
      </g>
    </g>
  );
}

// A single robot path drawn as a polyline with a start dot and end square.
// Used for auto-path galleries and overlays; `color` overrides alliance color.
export function AutoPath({ path, alliance, color, width = 26, opacity = 0.9 }) {
  if (!path || path.length === 0) return null;
  const stroke = color || (alliance === "red" ? "var(--red)" : alliance === "blue" ? "var(--blue)" : "var(--accent)");
  const start = fcoord(path[0].x, path[0].y);
  const end = fcoord(path[path.length - 1].x, path[path.length - 1].y);
  return (
    <g opacity={opacity}>
      {path.length > 1 && (
        <polyline
          points={path.map((p) => { const c = fcoord(p.x, p.y); return `${c.cx},${c.cy}`; }).join(" ")}
          fill="none" stroke={stroke} strokeWidth={width}
          strokeLinecap="round" strokeLinejoin="round"/>
      )}
      <circle cx={start.cx} cy={start.cy} r={width * 1.4} fill={stroke} stroke="white" strokeOpacity="0.8" strokeWidth={width * 0.35}/>
      <rect x={end.cx - width * 1.5} y={end.cy - width * 1.5} width={width * 3} height={width * 3} rx={width * 0.5}
            fill={stroke} stroke="white" strokeOpacity="0.9" strokeWidth={width * 0.4}/>
    </g>
  );
}

function heatBuckets(points, resolution) {
  const aspect = (FIELD_BOUNDS.x1 - FIELD_BOUNDS.x0) / (FIELD_BOUNDS.y1 - FIELD_BOUNDS.y0);
  const w = resolution, h = Math.max(8, Math.round(resolution / aspect));
  const arr = new Float32Array(w * h);
  let max = 0.0001;
  for (const p of points) {
    const ix = Math.min(w - 1, Math.max(0, Math.floor(p.x * w)));
    const iy = Math.min(h - 1, Math.max(0, Math.floor(p.y * h)));
    const v = (p.w ?? 1);
    for (let dy = -2; dy <= 2; dy++) for (let dx = -2; dx <= 2; dx++) {
      const x = ix + dx, y = iy + dy; if (x < 0 || y < 0 || x >= w || y >= h) continue;
      const k = Math.exp(-(dx*dx + dy*dy) / 2.5);
      arr[y*w + x] += v * k;
    }
  }
  for (let i = 0; i < arr.length; i++) if (arr[i] > max) max = arr[i];
  return { arr, w, h, max };
}

export function heatmapPeak(points, resolution = 50) {
  return heatBuckets(points, resolution).max;
}

// Heatmap layer — bucket normalized points across the field bounds
export function HeatmapLayer({ points, alliance = null, resolution = 50, intensity = 1, domainMax = null }) {
  const buckets = React.useMemo(() => heatBuckets(points, resolution), [points, resolution]);

  const fieldW = FIELD_BOUNDS.x1 - FIELD_BOUNDS.x0;
  const fieldH = FIELD_BOUNDS.y1 - FIELD_BOUNDS.y0;
  const cellW = fieldW / buckets.w;
  const cellH = fieldH / buckets.h;
  const color = alliance === "red" ? [255, 80, 80] : alliance === "blue" ? [80, 130, 255] : [110, 220, 255];
  const cells = [];
  for (let y = 0; y < buckets.h; y++) {
    for (let x = 0; x < buckets.w; x++) {
      const v = buckets.arr[y*buckets.w + x] / Math.max(domainMax ?? buckets.max, 0.0001);
      if (v < 0.02) continue;
      const a = Math.min(1, Math.pow(v, 0.6) * intensity);
      cells.push(
        <rect key={`${x}-${y}`}
              x={FIELD_BOUNDS.x0 + x*cellW}
              y={FIELD_BOUNDS.y0 + y*cellH}
              width={cellW} height={cellH}
              fill={`rgb(${color[0]} ${color[1]} ${color[2]} / ${a})`}/>
      );
    }
  }
  // screen brightens into dark carpet; multiply darkens into the light one
  return <g className="heat-layer">{cells}</g>;
}
