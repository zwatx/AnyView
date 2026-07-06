// src/views/calibration.jsx — calibrations list + point-pair editor

import React from "react";
import { toast } from "sonner";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { apiPost } from "../api.js";
import { StatusOf, Empty, Segmented, Section } from "../primitives.jsx";
import { FieldSchematic, fcoord } from "../field.jsx";
import { useData } from "../store.jsx";
import { fmtTime } from "../util.js";

function formatCalTime(value) {
  if (!value || value === "local") return value || "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function rmsColor(rms) {
  return rms < 1 ? "var(--ok)" : rms < 2 ? "var(--warn)" : "var(--err)";
}

// Shared by the calibrations view and the event-detail tab.
export function CalibrationsTable({ rows }) {
  const data = useData();
  const { navigate } = useRoute();
  if (rows.length === 0) {
    return <div className="tbl-note">No calibrations yet. Create one from a job snapshot to unlock top-down replays and heatmaps.</div>;
  }
  return (
    <table className="tbl">
      <thead><tr>
        <th style={{ width: 190 }}>ID</th>
        <th>Camera</th>
        <th style={{ width: 90 }}>Event</th>
        <th style={{ width: 70 }}>Points</th>
        <th style={{ width: 90 }}>Fit error</th>
        <th style={{ width: 130 }}>Created</th>
        <th style={{ width: 100 }}>Status</th>
      </tr></thead>
      <tbody>
        {rows.map((c) => (
          <tr key={c.id} className="rowlink" onClick={() => navigate(`/calibrations/${c.id}`)}>
            <td><Link className="mono primary" to={`/calibrations/${c.id}`} onClick={(e) => e.stopPropagation()}>{c.id}</Link></td>
            <td className="muted">{c.camera}</td>
            <td><span className="mono muted">{data.getEvent(c.event_id)?.code || c.event_id || "—"}</span></td>
            <td><span className="mono">{c.points || "—"}</span></td>
            <td>
              {c.rms != null
                ? <span className="mono" style={{ color: rmsColor(c.rms) }}>{c.rms.toFixed(2)} px</span>
                : <span className="dash">—</span>}
            </td>
            <td><span className="mono muted">{formatCalTime(c.created)}</span></td>
            <td><StatusOf status={c.draft ? "draft" : c.verified ? "verified" : "unverified"} /></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function CalibrationsView() {
  const data = useData();
  return (
    <>
      <div className="view-head">
        <div>
          <h1>Calibrations</h1>
          <div className="lede">Maps camera pixels to field positions — set up once per camera angle, reused for every match</div>
        </div>
        <div className="tail">
          <Link className="btn primary" to="/calibrations/new">
            <Icon name="plus" size={12} /> New calibration
          </Link>
        </div>
      </div>
      <div className="view-body">
        <CalibrationsTable rows={data.calibrations} />
      </div>
    </>
  );
}

// ─── Editor ──────────────────────────────────────────────────

// Convert a mouse event inside an SVG to viewBox coordinates (handles the
// letterboxing from preserveAspectRatio="meet").
function svgEventPoint(e, svg) {
  const ctm = svg.getScreenCTM();
  if (!ctm) return null;
  return new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm.inverse());
}

function pairsFrom(cal) {
  if (!cal?.image_points?.length) return [];
  return cal.image_points.map((img, i) => {
    const field = cal.field_points?.[i];
    return field ? { img: { x: img[0], y: img[1] }, field: { x: field[0], y: field[1] } } : null;
  }).filter(Boolean);
}

const EMPTY_FIT = { homography: null, rms_error: null, point_errors: [], projected_field_points: [] };

// Debounced server-side homography fit for live RMS / per-point errors.
function useHomographyFit(pairs, imageSize) {
  const [fit, setFit] = React.useState(EMPTY_FIT);
  React.useEffect(() => {
    if (pairs.length < 4) return undefined;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      apiPost("/api/calibrations/preview", {
        image_points: pairs.map((p) => [p.img.x, p.img.y]),
        field_points: pairs.map((p) => [p.field.x, p.field.y]),
        image_size: imageSize,
      })
        .then((d) => { if (!cancelled) setFit(d); })
        .catch(() => { if (!cancelled) setFit(EMPTY_FIT); });
    }, 250);
    return () => { cancelled = true; window.clearTimeout(timer); };
  }, [pairs, imageSize]);
  return pairs.length < 4 ? EMPTY_FIT : fit;
}

export function CalibrationEditorView({ id }) {
  const data = useData();
  const { navigate } = useRoute();
  const isNew = id === "new";
  const cal = isNew ? null : data.calibrations.find((c) => c.id === id);

  const [pairs, setPairs] = React.useState(() => pairsFrom(cal));
  const [pending, setPending] = React.useState({ img: null, field: null });
  const [activeIdx, setActiveIdx] = React.useState(-1);
  const [mode, setMode] = React.useState("pick"); // pick | preview
  const [cameraLabel, setCameraLabel] = React.useState(cal?.camera || "");
  const [eventKey, setEventKey] = React.useState(cal?.event_id || "");
  const [saving, setSaving] = React.useState(false);
  const [loadedFrom, setLoadedFrom] = React.useState(cal ? cal.id : null);

  // Editing an existing calibration: the snapshot may land after mount.
  React.useEffect(() => {
    if (!isNew && cal && loadedFrom !== cal.id) {
      setPairs(pairsFrom(cal));
      setCameraLabel(cal.camera || "");
      setEventKey(cal.event_id || "");
      setLoadedFrom(cal.id);
    }
  }, [isNew, cal, loadedFrom]);

  // Frame source: a job whose source video we can grab a frame from.
  const videoJobs = data.jobs.filter((j) => j.status === "complete" || j.status === "processing");
  const [jobId, setJobId] = React.useState("");
  const effectiveJobId = jobId || videoJobs[0]?.id || "";
  const [frameTime, setFrameTime] = React.useState(2.0);
  const [scrubOpen, setScrubOpen] = React.useState(false);
  const [videoMeta, setVideoMeta] = React.useState({ width: 1280, height: 720, duration: 0 });
  const job = data.jobs.find((j) => j.id === effectiveJobId);

  // Until the user picks one explicitly, new calibrations inherit the selected job's event.
  const effectiveEventKey = eventKey || (isNew && job?.event) || "";

  const imageSize = React.useMemo(() => [videoMeta.width, videoMeta.height], [videoMeta.width, videoMeta.height]);
  const fit = useHomographyFit(pairs, imageSize);
  const rms = fit.rms_error;

  const commitPair = () => {
    if (!pending.img || !pending.field) return;
    setPairs((prev) => [...prev, { img: pending.img, field: pending.field }]);
    setPending({ img: null, field: null });
    setActiveIdx(pairs.length);
  };

  const removePair = (i) => {
    setPairs((prev) => prev.filter((_, idx) => idx !== i));
    setActiveIdx(-1);
  };

  const copyJson = async () => {
    const payload = {
      image_points: pairs.map((p) => [p.img.x, p.img.y]),
      field_points: pairs.map((p) => [p.field.x, p.field.y]),
    };
    try {
      await navigator.clipboard.writeText(JSON.stringify(payload, null, 2));
      toast.success("Point pairs copied as JSON");
    } catch {
      toast.error("Could not access the clipboard");
    }
  };

  const save = async () => {
    if (pairs.length < 4) {
      toast.error("A homography needs at least 4 point pairs");
      return;
    }
    setSaving(true);
    try {
      const res = await apiPost("/api/calibrations", {
        calibration_id: isNew ? undefined : id,
        event_key: effectiveEventKey || null,
        camera_label: cameraLabel.trim() || "default",
        image_points: pairs.map((p) => [p.img.x, p.img.y]),
        field_points: pairs.map((p) => [p.field.x, p.field.y]),
        image_size: imageSize,
      });
      toast.success(`Saved ${res.calibration_id}`, {
        description: res.rms_error != null ? `RMS ${res.rms_error.toFixed(2)} px over ${pairs.length} points` : `${pairs.length} point pairs`,
      });
      data.refresh();
      navigate("/calibrations");
    } catch (err) {
      toast.error("Could not save calibration", { description: err instanceof Error ? err.message : String(err) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <div className="view-head" style={{ paddingTop: 12, paddingBottom: 10 }}>
        <div>
          <h1>
            {isNew ? "New calibration" : id}
            <span className="sub">
              {cal ? `${cal.venue} · ${cal.camera}` : "Pair points between a video frame and the top-down field"}
            </span>
          </h1>
          <div className="lede">
            <span className="mono">{pairs.length}</span> point pairs (min 4)
            <span>·</span>
            <span>fit</span>
            {rms != null
              ? <span className="mono" style={{ color: rmsColor(rms) }}>{rms.toFixed(2)} px RMS</span>
              : <span className="muted">needs ≥ 4 points</span>}
          </div>
        </div>
        <div className="tail">
          <Segmented value={mode} onChange={setMode} items={[
            { id: "pick", label: "Pick points" },
            { id: "preview", label: "Preview fit" },
          ]} />
          <Link className="btn" to="/calibrations"><Icon name="x" size={12} /> Discard</Link>
          <button className="btn primary" disabled={saving || pairs.length < 4} onClick={save}>
            <Icon name="check" size={12} /> {saving ? "Saving…" : "Save calibration"}
          </button>
        </div>
      </div>

      <div className="filterbar">
        <span>Snapshot</span>
        <select className="input" style={{ height: 24, fontSize: 11, fontFamily: "var(--mono)", maxWidth: 260 }}
          value={effectiveJobId} onChange={(e) => setJobId(e.target.value)}>
          {videoJobs.length === 0 && <option value="">no jobs with video</option>}
          {videoJobs.map((j) => (
            <option key={j.id} value={j.id}>{j.id} · {j.match}</option>
          ))}
        </select>
        <span className="kbd mono">t = {frameTime.toFixed(1)}s</span>
        <button className={`btn sm ${scrubOpen ? "" : "ghost"}`} onClick={() => setScrubOpen((o) => !o)}>
          <Icon name="edit" size={11} /> Change frame
        </button>
        <span className="sep" />
        <span>Camera</span>
        <input className="input" style={{ height: 24, fontSize: 11, width: 130 }}
          placeholder="camera label" value={cameraLabel} onChange={(e) => setCameraLabel(e.target.value)} />
        <span>Event</span>
        <select className="input" style={{ height: 24, fontSize: 11, fontFamily: "var(--mono)" }}
          value={effectiveEventKey} onChange={(e) => setEventKey(e.target.value)}>
          <option value="">unassigned</option>
          {data.events.map((ev) => <option key={ev.id} value={ev.id}>{ev.code}</option>)}
        </select>
        <span className="grow" />
        <span style={{ fontSize: 11.5 }}>
          Click matching points on the snapshot and the field, then add the pair. <span className="kbd">Shift</span>+click a point to delete it.
        </span>
      </div>

      <div className="view-body">
        <div className="cal-grid">
          <div className="cal-pane">
            <div className="hd">
              <Icon name="play" size={12} />
              <span>{job ? `Snapshot from ${job.id}` : "Snapshot"}</span>
              <span className="tail">{job?.match || "—"} · {fmtTime(frameTime)}</span>
            </div>
            <div className="cal-canvas">
              <SnapshotCanvas
                jobId={effectiveJobId}
                frameTime={frameTime}
                pairs={pairs}
                pending={pending}
                activeIdx={activeIdx}
                pickEnabled={mode === "pick"}
                onPick={(pt) => setPending((prev) => ({ ...prev, img: pt }))}
                onSelect={setActiveIdx}
                onDelete={removePair}
                onMeta={setVideoMeta}
              />
            </div>
            {scrubOpen && (
              <div className="cal-scrub">
                <span>0:00</span>
                <input type="range" style={{ flex: 1 }} min={0} max={videoMeta.duration || 180} step={0.1}
                  value={frameTime} onChange={(e) => setFrameTime(+e.target.value)} />
                <span>{fmtTime(videoMeta.duration || 0)}</span>
              </div>
            )}
          </div>

          <div className="cal-pane">
            <div className="hd">
              <Icon name="topdown" size={12} />
              <span>Top-down reference</span>
              <span className="tail">2026 field schematic</span>
            </div>
            <div className="cal-canvas" style={{ background: "var(--bg)" }}>
              <FieldSchematic showLabels>
                <FieldClickLayer enabled={mode === "pick"} onPick={(pt) => setPending((prev) => ({ ...prev, field: pt }))} />
                {pairs.map((p, i) => {
                  const c = fcoord(p.field.x, p.field.y);
                  return (
                    <g key={i} style={{ cursor: "pointer" }}
                      onClick={(e) => { e.stopPropagation(); if (e.shiftKey) removePair(i); else setActiveIdx(i); }}>
                      <circle cx={c.cx} cy={c.cy} r={80}
                        fill="oklch(0.5 0 0 / 0.2)"
                        stroke={i === activeIdx ? "var(--accent)" : "var(--warn)"}
                        strokeWidth={i === activeIdx ? 14 : 9} />
                      <text x={c.cx} y={c.cy + 22} textAnchor="middle"
                        fontFamily="Geist Mono" fontSize="62" fontWeight="600" fill="white">{i + 1}</text>
                    </g>
                  );
                })}
                {pending.field && (() => {
                  const c = fcoord(pending.field.x, pending.field.y);
                  return (
                    <circle cx={c.cx} cy={c.cy} r={80} fill="none"
                      stroke="var(--accent)" strokeWidth={10} strokeDasharray="26 18" />
                  );
                })()}
                {/* real reprojections: image points mapped through the fitted homography */}
                {mode === "preview" && fit.homography && (
                  <g>
                    {fit.projected_field_points.map(([fx, fy], i) => {
                      const c = fcoord(fx, fy);
                      return <circle key={`rp${i}`} cx={c.cx} cy={c.cy} r={24} fill="var(--ok)" fillOpacity="0.7" />;
                    })}
                  </g>
                )}
              </FieldSchematic>
            </div>
          </div>
        </div>

        <Section
          title="Point pairs"
          tail={
            <>
              <button className="btn sm ghost" disabled={pairs.length === 0} onClick={copyJson}>
                <Icon name="copy" size={11} /> Copy as JSON
              </button>
              <button className="btn sm" disabled={!pending.img || !pending.field} onClick={commitPair}>
                <Icon name="plus" size={11} /> Add pair
              </button>
            </>
          }
        >
          <table className="tbl">
            <thead><tr>
              <th style={{ width: 34 }}>#</th>
              <th>Pair</th>
              <th style={{ width: 130 }}>Image (px)</th>
              <th style={{ width: 130 }}>Field (norm)</th>
              <th style={{ width: 100 }}>Reproj. error</th>
              <th style={{ width: 50 }} />
            </tr></thead>
            <tbody>
              {(pending.img || pending.field) && (
                <tr style={{ opacity: 0.7 }}>
                  <td><span className="mono">+</span></td>
                  <td className="muted">Pending — {!pending.img ? "click the snapshot" : !pending.field ? "click the field" : "ready to add"}</td>
                  <td><span className="mono muted">{pending.img ? `${Math.round(pending.img.x * videoMeta.width)}, ${Math.round(pending.img.y * videoMeta.height)}` : "—"}</span></td>
                  <td><span className="mono muted">{pending.field ? `${pending.field.x.toFixed(2)}, ${pending.field.y.toFixed(2)}` : "—"}</span></td>
                  <td><span className="dash">—</span></td>
                  <td className="r">
                    <button className="icon-btn" title="Clear pending" onClick={() => setPending({ img: null, field: null })}>
                      <Icon name="trash" size={11} />
                    </button>
                  </td>
                </tr>
              )}
              {pairs.length === 0 && !pending.img && !pending.field && (
                <tr><td colSpan={6} className="muted">
                  No point pairs yet. Click a landmark on the snapshot, click the same spot on the field, then add the pair.
                </td></tr>
              )}
              {pairs.map((p, i) => {
                const err = fit.point_errors[i];
                return (
                  <tr key={i} className={`rowlink ${i === activeIdx ? "selected" : ""}`} onClick={() => setActiveIdx(i)}>
                    <td><span className="mono">{i + 1}</span></td>
                    <td>Pair {i + 1}</td>
                    <td><span className="mono muted">{Math.round(p.img.x * videoMeta.width)}, {Math.round(p.img.y * videoMeta.height)}</span></td>
                    <td><span className="mono muted">{p.field.x.toFixed(2)}, {p.field.y.toFixed(2)}</span></td>
                    <td>
                      {err != null
                        ? <span className="mono" style={{ color: rmsColor(err) }}>{err.toFixed(2)} px</span>
                        : <span className="dash">—</span>}
                    </td>
                    <td className="r">
                      <button className="icon-btn" title="Delete pair"
                        onClick={(e) => { e.stopPropagation(); removePair(i); }}>
                        <Icon name="trash" size={11} />
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </Section>
      </div>
    </>
  );
}

// Transparent click target over the playing surface of the FieldSchematic.
function FieldClickLayer({ enabled, onPick }) {
  const tl = fcoord(0, 0);
  const br = fcoord(1, 1);
  const handle = (e) => {
    if (!enabled) return;
    const svg = e.target.ownerSVGElement;
    const pt = svg && svgEventPoint(e, svg);
    if (!pt) return;
    onPick({
      x: Math.min(1, Math.max(0, (pt.x - tl.cx) / (br.cx - tl.cx))),
      y: Math.min(1, Math.max(0, (pt.y - tl.cy) / (br.cy - tl.cy))),
    });
  };
  return (
    <rect x={tl.cx} y={tl.cy} width={br.cx - tl.cx} height={br.cy - tl.cy}
      fill="transparent" style={{ cursor: enabled ? "crosshair" : "default" }} onClick={handle} />
  );
}

function SnapshotCanvas({ jobId, frameTime, pairs, pending, activeIdx, pickEnabled, onPick, onSelect, onDelete, onMeta }) {
  const videoRef = React.useRef(null);
  const [meta, setMeta] = React.useState({ width: 1280, height: 720, duration: 0 });
  const [erroredSrc, setErroredSrc] = React.useState(null);
  const videoSrc = jobId ? `/api/jobs/${encodeURIComponent(jobId)}/source-video` : null;
  const videoError = videoSrc != null && erroredSrc === videoSrc;

  React.useEffect(() => {
    const v = videoRef.current;
    if (v && v.readyState >= 1) v.currentTime = frameTime;
  }, [frameTime, videoSrc]);

  const onLoadedMetadata = (e) => {
    const v = e.target;
    const next = { width: v.videoWidth || 1280, height: v.videoHeight || 720, duration: v.duration || 0 };
    setMeta(next);
    onMeta(next);
    v.currentTime = frameTime;
  };

  const vw = meta.width, vh = meta.height;

  const handleClick = (e) => {
    if (!pickEnabled) return;
    const pt = svgEventPoint(e, e.currentTarget);
    if (!pt || pt.x < 0 || pt.y < 0 || pt.x > vw || pt.y > vh) return;
    onPick({ x: pt.x / vw, y: pt.y / vh });
  };

  if (!videoSrc || videoError) {
    return (
      <div style={{ position: "absolute", inset: 0 }}>
        <Empty icon="play" title={videoSrc ? "Source video unavailable" : "No job selected"}
          sub={videoSrc ? "The selected job's source video could not be loaded." : "Pick a job in the toolbar to grab a reference frame."} />
      </div>
    );
  }

  return (
    <div style={{ position: "absolute", inset: 0 }}>
      <video
        ref={videoRef}
        key={videoSrc}
        src={videoSrc}
        preload="auto"
        muted
        playsInline
        onLoadedMetadata={onLoadedMetadata}
        onError={() => setErroredSrc(videoSrc)}
        style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "contain", background: "#000", pointerEvents: "none" }}
      />
      <svg viewBox={`0 0 ${vw} ${vh}`} preserveAspectRatio="xMidYMid meet"
        onClick={handleClick}
        style={{ position: "absolute", inset: 0, width: "100%", height: "100%", cursor: pickEnabled ? "crosshair" : "default" }}>
        {pairs.map((p, i) => (
          <g key={i} style={{ cursor: "pointer" }}
            onClick={(e) => { e.stopPropagation(); if (e.shiftKey) onDelete(i); else onSelect(i); }}>
            <line x1={p.img.x * vw - 10} y1={p.img.y * vh} x2={p.img.x * vw + 10} y2={p.img.y * vh} stroke="var(--accent)" strokeWidth="1" opacity="0.6" />
            <line x1={p.img.x * vw} y1={p.img.y * vh - 10} x2={p.img.x * vw} y2={p.img.y * vh + 10} stroke="var(--accent)" strokeWidth="1" opacity="0.6" />
            <circle cx={p.img.x * vw} cy={p.img.y * vh} r={i === activeIdx ? 14 : 12}
              fill="oklch(0.5 0 0 / 0.2)"
              stroke={i === activeIdx ? "var(--accent)" : "var(--warn)"}
              strokeWidth={i === activeIdx ? 2.5 : 1.5} />
            <text x={p.img.x * vw} y={p.img.y * vh + 3} textAnchor="middle"
              fontFamily="Geist Mono" fontSize="10" fontWeight="600" fill="white">{i + 1}</text>
          </g>
        ))}
        {pending?.img && (
          <circle cx={pending.img.x * vw} cy={pending.img.y * vh} r={13} fill="none"
            stroke="var(--accent)" strokeWidth="2" strokeDasharray="5 4" />
        )}
      </svg>
      <div style={{ position: "absolute", top: 10, left: 10, background: "rgba(0,0,0,0.55)", padding: "3px 8px", borderRadius: 4, fontFamily: "var(--mono)", fontSize: 11, color: "white", pointerEvents: "none" }}>
        {vw} × {vh} · t = {fmtTime(frameTime)}
      </div>
    </div>
  );
}
