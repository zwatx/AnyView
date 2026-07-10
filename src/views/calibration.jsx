// src/views/calibration.jsx — calibrations list + point-pair editor

import React from "react";
import { toast } from "sonner";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { apiGet, apiPost } from "../api.js";
import { StatusOf, Empty, Segmented, Section } from "../primitives.jsx";
import { Picker, EventPicker } from "../picker.jsx";
import { FieldSchematic, fcoord } from "../field.jsx";
import { useData } from "../store.jsx";
import { fmtTime, shortMatchKey } from "../util.js";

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
  const [mode, setMode] = React.useState("pick"); // pick | section | preview
  // Normalized {x1,y1,x2,y2} crop marking the main field view (null = full frame).
  const [section, setSection] = React.useState(cal?.section_of_interest || null);
  const [cameraLabel, setCameraLabel] = React.useState(cal?.camera || "");
  const [eventKey, setEventKey] = React.useState(cal?.event_id || "");
  const [saving, setSaving] = React.useState(false);
  const [loadedFrom, setLoadedFrom] = React.useState(cal ? cal.id : null);

  // Editing an existing calibration: the snapshot may land after mount.
  React.useEffect(() => {
    if (!isNew && cal && loadedFrom !== cal.id) {
      const timer = window.setTimeout(() => {
        setPairs(pairsFrom(cal));
        setCameraLabel(cal.camera || "");
        setEventKey(cal.event_id || "");
        setSection(cal.section_of_interest || null);
        setLoadedFrom(cal.id);
      }, 0);
      return () => window.clearTimeout(timer);
    }
    return undefined;
  }, [isNew, cal, loadedFrom]);

  // Frame source: picked by event + match. Each match with a video-bearing
  // job maps to its newest such job; matches with only a TBA YouTube link are
  // offered too (selecting one downloads the VOD into the local cache);
  // jobs never paired stay reachable under "Unpaired jobs".
  // Source ids: a job id, or "yt:<match_key>" for a YouTube-backed match.
  const videoJobs = data.jobs.filter((j) => j.status === "complete" || j.status === "processing");
  const [sourceId, setSourceId] = React.useState("");
  const jobsByMatch = React.useMemo(() => {
    const map = new Map();
    for (const j of videoJobs) {
      if (j.match && j.match !== "unpaired" && !map.has(j.match)) map.set(j.match, j); // jobs arrive newest-first
    }
    return map;
  }, [videoJobs]);
  const matchesWithVideo = data.matches.filter(
    (m) => (jobsByMatch.has(m.id) || jobsByMatch.has(m.key)) && (!eventKey || m.event_id === eventKey),
  );
  const ytMatches = data.matches.filter(
    (m) => m.has_video
      && !(jobsByMatch.has(m.id) || jobsByMatch.has(m.key))
      && (!eventKey || m.event_id === eventKey),
  );
  const unpairedJobs = videoJobs.filter((j) => !j.match || j.match === "unpaired");
  const jobForMatch = (m) => jobsByMatch.get(m.id) || jobsByMatch.get(m.key);
  // Never default to a YouTube source — that would kick off a download the
  // user didn't ask for.
  const defaultSourceId = matchesWithVideo.length
    ? jobForMatch(matchesWithVideo[0]).id
    : (unpairedJobs[0]?.id || videoJobs[0]?.id || "");
  const effectiveSourceId = sourceId || defaultSourceId;
  const ytKey = effectiveSourceId.startsWith("yt:") ? effectiveSourceId.slice(3) : null;
  const ytMatch = ytKey ? data.getMatch(ytKey) : null;
  const [frameTime, setFrameTime] = React.useState(2.0);
  const [scrubOpen, setScrubOpen] = React.useState(false);
  const [videoMeta, setVideoMeta] = React.useState({ width: 1280, height: 720, duration: 0 });
  const job = ytKey ? null : data.jobs.find((j) => j.id === effectiveSourceId);

  // YouTube sources download on demand; poll until the cache file lands.
  // ytState: null | "downloading" | "ready" | { error }
  const [ytResult, setYtResult] = React.useState({ key: null, state: null });
  const ytState = ytKey
    ? (ytResult.key === ytKey ? ytResult.state : "downloading")
    : null;
  React.useEffect(() => {
    if (!ytKey) return undefined;
    let cancelled = false;
    let timer;
    const poll = async () => {
      try {
        const d = await apiGet(`/api/matches/${encodeURIComponent(ytKey)}/video-status`);
        if (cancelled) return;
        if (d.status === "ready") setYtResult({ key: ytKey, state: "ready" });
        else if (d.status === "error") setYtResult({ key: ytKey, state: { error: d.error || "Download failed" } });
        else timer = window.setTimeout(poll, 2000);
      } catch {
        if (!cancelled) timer = window.setTimeout(poll, 4000);
      }
    };
    apiPost(`/api/matches/${encodeURIComponent(ytKey)}/fetch-video`)
      .then((d) => {
        if (cancelled) return;
        if (d.status === "ready") setYtResult({ key: ytKey, state: "ready" });
        else poll();
      })
      .catch((err) => {
        if (!cancelled) setYtResult({
          key: ytKey,
          state: { error: err instanceof Error ? err.message : String(err) },
        });
      });
    return () => { cancelled = true; window.clearTimeout(timer); };
  }, [ytKey]);

  const videoSrc = ytKey
    ? (ytState === "ready" ? `/api/matches/${encodeURIComponent(ytKey)}/source-video` : null)
    : (effectiveSourceId ? `/api/jobs/${encodeURIComponent(effectiveSourceId)}/source-video` : null);

  // Picking a match ties the calibration to that match's event; an explicit
  // event choice overrides (and filters the match list).
  const effectiveEventKey = eventKey || (isNew && (job?.event || ytMatch?.event_id)) || "";
  const pickEvent = (id) => {
    setEventKey(id || "");
    // Drop a selected snapshot that belongs to a different event.
    const currentMatchKey = ytKey
      || (() => { const j = data.jobs.find((x) => x.id === effectiveSourceId); return j?.match !== "unpaired" ? j?.match : null; })();
    if (id && currentMatchKey) {
      const m = data.getMatch(currentMatchKey) || data.matches.find((x) => x.key === currentMatchKey);
      if (m && m.event_id !== id) setSourceId("");
    }
  };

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

  const updatePendingCoordinate = (space, axis, rawValue) => {
    if (rawValue === "") return;
    const value = Number(rawValue);
    if (!Number.isFinite(value)) return;
    const scale = space === "img"
      ? (axis === "x" ? videoMeta.width : videoMeta.height)
      : 1;
    const normalized = Math.min(1, Math.max(0, value / scale));
    setPending((previous) => ({
      ...previous,
      [space]: { ...(previous[space] || { x: 0.5, y: 0.5 }), [axis]: normalized },
    }));
  };
  const updateSectionCoordinate = (axis, rawValue) => {
    if (rawValue === "") return;
    const value = Number(rawValue);
    if (!Number.isFinite(value)) return;
    setSection((previous) => ({
      ...(previous || { x1: 0.1, y1: 0.1, x2: 0.9, y2: 0.9 }),
      [axis]: Math.min(1, Math.max(0, value)),
    }));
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
        section_of_interest: section,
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
            { id: "section", label: "Field area" },
            { id: "preview", label: "Preview fit" },
          ]} />
          <Link className="btn" to="/calibrations"><Icon name="x" size={12} /> Discard</Link>
          <button className="btn primary" disabled={saving || pairs.length < 4} onClick={save}>
            <Icon name="check" size={12} /> {saving ? "Saving…" : "Save calibration"}
          </button>
        </div>
      </div>

      <div className="filterbar">
        <span>Event</span>
        <EventPicker
          style={{ width: 180 }}
          value={effectiveEventKey || null}
          onChange={pickEvent}
          events={data.eventChoices(effectiveEventKey)}
          placeholder="Unassigned"
          clearLabel="Unassign"
        />
        <span>Match</span>
        <Picker
          style={{ width: 250 }}
          value={effectiveSourceId || null}
          onChange={(id) => setSourceId(id || "")}
          groups={[
            {
              label: "Matches with local video",
              items: matchesWithVideo.map((m) => {
                const j = jobForMatch(m);
                return { id: j.id, m, filename: j.filename };
              }),
            },
            {
              label: "From TBA YouTube link",
              items: ytMatches.map((m) => ({ id: `yt:${m.id}`, m, yt: true })),
            },
            { label: "Unpaired jobs", items: unpairedJobs.map((j) => ({ id: j.id, filename: j.filename })) },
          ]}
          searchText={(it) => (it.m
            ? `${it.m.label} ${data.getEvent(it.m.event_id)?.code || ""} ${it.m.red.join(" ")} ${it.m.blue.join(" ")} ${it.id}`
            : `${it.id} ${it.filename}`)}
          placeholder={videoJobs.length || ytMatches.length
            ? (eventKey && !matchesWithVideo.length && !ytMatches.length ? "No videos for this event yet" : "Pick a match with video…")
            : "No match videos yet"}
          searchPlaceholder="Match number or team…"
          renderRow={(it) => (
            <span className="pk-row">
              <span className="mono pk-strong">{it.m ? it.m.label : it.id}</span>
              {it.m && <span className="mono pk-dim">{data.getEvent(it.m.event_id)?.code}</span>}
              {!it.yt && <span className="pk-name">{it.filename}</span>}
              <span className="pk-tail pk-dim mono">{it.yt ? "youtube" : it.m ? it.id : ""}</span>
            </span>
          )}
          renderValue={(it) => (
            <span className="pk-row">
              <span className="mono pk-strong">{it.m ? it.m.label : it.id}</span>
              {it.m && <span className="mono pk-dim">{data.getEvent(it.m.event_id)?.code}</span>}
              <span className="pk-name">{it.yt ? "youtube" : it.filename}</span>
            </span>
          )}
        />
        <span className="kbd mono">t = {frameTime.toFixed(1)}s</span>
        <button className={`btn sm ${scrubOpen ? "" : "ghost"}`} onClick={() => setScrubOpen((o) => !o)}>
          <Icon name="edit" size={11} /> Change frame
        </button>
        <span className="sep" />
        <span>Camera</span>
        <input className="input" style={{ height: 24, fontSize: 11, width: 130 }}
          placeholder="camera label" value={cameraLabel} onChange={(e) => setCameraLabel(e.target.value)} />
        <span className="grow" />
        {mode === "section" ? (
          <>
            <button className="btn sm ghost" disabled={!section} onClick={() => setSection(null)}>
              <Icon name="trash" size={11} /> Clear area
            </button>
            <span style={{ fontSize: 11.5 }}>
              Drag a box around the main field view — detection only runs inside it. Leave unset to use the full frame.
            </span>
          </>
        ) : (
          <span style={{ fontSize: 11.5 }}>
            Click matching points on the snapshot and the field, then add the pair. <span className="kbd">Shift</span>+click a point to delete it.
          </span>
        )}
      </div>

      <div className="view-body">
        <div className="cal-grid">
          <div className="cal-pane">
            <div className="hd">
              <Icon name="play" size={12} />
              <span>
                {job ? `Snapshot from ${job.id}` : ytMatch ? `Snapshot from YouTube · ${ytMatch.label}` : "Snapshot"}
              </span>
              <span className="tail">
                {job ? shortMatchKey(job.match) : ytMatch ? data.getEvent(ytMatch.event_id)?.code : "—"} · {fmtTime(frameTime)}
              </span>
            </div>
            <div className="cal-canvas">
              <SnapshotCanvas
                videoSrc={videoSrc}
                missing={ytKey ? (
                  typeof ytState === "object" && ytState
                    ? { title: "YouTube download failed", sub: ytState.error }
                    : { title: "Downloading match video…", sub: "Pulling the VOD from YouTube with yt-dlp — usually a minute or two. It stays cached for future calibrations." }
                ) : null}
                frameTime={frameTime}
                pairs={pairs}
                pending={pending}
                activeIdx={activeIdx}
                pickEnabled={mode === "pick"}
                sectionMode={mode === "section"}
                section={section}
                onSectionChange={setSection}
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
              <FieldSchematic showLabels
                summary={`Top-down calibration reference with ${pairs.length} paired points.`}>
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

        {mode === "section" && (
          <Section title="Field area coordinates" meta="keyboard alternative">
            <div className="form-grid" style={{ padding: "10px 0" }}>
              {[
                ["x1", "Left (0–1)"],
                ["y1", "Top (0–1)"],
                ["x2", "Right (0–1)"],
                ["y2", "Bottom (0–1)"],
              ].map(([axis, label]) => (
                <label className="field" key={axis}>
                  <span className="l">{label}</span>
                  <input
                    className="input mono"
                    type="number"
                    min={0}
                    max={1}
                    step={0.01}
                    value={section?.[axis] ?? ""}
                    placeholder="—"
                    onChange={(event) => updateSectionCoordinate(axis, event.target.value)}
                  />
                </label>
              ))}
              <div className="help" style={{ gridColumn: "1 / -1" }}>
                Enter normalized bounds or drag a rectangle over the snapshot.
              </div>
            </div>
          </Section>
        )}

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
          {mode === "pick" && (
            <div className="form-grid" style={{ padding: "10px 0" }}>
              {[
                ["img", "x", "Image X (px)", videoMeta.width],
                ["img", "y", "Image Y (px)", videoMeta.height],
                ["field", "x", "Field X (0–1)", 1],
                ["field", "y", "Field Y (0–1)", 1],
              ].map(([space, axis, label, scale]) => (
                <label className="field" key={`${space}-${axis}`}>
                  <span className="l">{label}</span>
                  <input
                    className="input mono"
                    type="number"
                    min={0}
                    max={scale}
                    step={space === "img" ? 1 : 0.01}
                    value={pending[space] ? Math.round(pending[space][axis] * scale * 100) / 100 : ""}
                    placeholder="—"
                    onChange={(event) => updatePendingCoordinate(space, axis, event.target.value)}
                  />
                </label>
              ))}
              <div className="help" style={{ gridColumn: "1 / -1" }}>
                Keyboard alternative: enter image and normalized field coordinates, then choose Add pair.
              </div>
            </div>
          )}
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
                    <button className="icon-btn" title="Clear pending" aria-label="Clear pending point pair" onClick={() => setPending({ img: null, field: null })}>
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
                    <td>
                      <button type="button" className="link-button mono"
                        aria-pressed={i === activeIdx}
                        aria-label={`Select point pair ${i + 1}`}
                        onClick={(event) => { event.stopPropagation(); setActiveIdx(i); }}>
                        {i + 1}
                      </button>
                    </td>
                    <td>Pair {i + 1}</td>
                    <td><span className="mono muted">{Math.round(p.img.x * videoMeta.width)}, {Math.round(p.img.y * videoMeta.height)}</span></td>
                    <td><span className="mono muted">{p.field.x.toFixed(2)}, {p.field.y.toFixed(2)}</span></td>
                    <td>
                      {err != null
                        ? <span className="mono" style={{ color: rmsColor(err) }}>{err.toFixed(2)} px</span>
                        : <span className="dash">—</span>}
                    </td>
                    <td className="r">
                      <button className="icon-btn" title="Delete pair" aria-label={`Delete point pair ${i + 1}`}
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

function SnapshotCanvas({ videoSrc, missing, frameTime, pairs, pending, activeIdx, pickEnabled, sectionMode, section, onSectionChange, onPick, onSelect, onDelete, onMeta }) {
  const videoRef = React.useRef(null);
  const [meta, setMeta] = React.useState({ width: 1280, height: 720, duration: 0 });
  const [erroredSrc, setErroredSrc] = React.useState(null);
  const [drag, setDrag] = React.useState(null); // in-progress section drag, normalized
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

  const normPoint = (e) => {
    const pt = svgEventPoint(e, e.currentTarget);
    if (!pt) return null;
    return { x: Math.min(1, Math.max(0, pt.x / vw)), y: Math.min(1, Math.max(0, pt.y / vh)) };
  };

  const startSectionDrag = (e) => {
    if (!sectionMode || e.button !== 0) return;
    const p = normPoint(e);
    if (!p) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    setDrag({ x1: p.x, y1: p.y, x2: p.x, y2: p.y });
  };

  const moveSectionDrag = (e) => {
    if (!drag) return;
    const p = normPoint(e);
    if (p) setDrag((d) => ({ ...d, x2: p.x, y2: p.y }));
  };

  const endSectionDrag = () => {
    if (!drag) return;
    setDrag(null);
    const rect = {
      x1: Math.min(drag.x1, drag.x2),
      y1: Math.min(drag.y1, drag.y2),
      x2: Math.max(drag.x1, drag.x2),
      y2: Math.max(drag.y1, drag.y2),
    };
    if (rect.x2 - rect.x1 < 0.01 && rect.y2 - rect.y1 < 0.01) return; // stray click
    if (rect.x2 - rect.x1 < 0.1 || rect.y2 - rect.y1 < 0.1) {
      toast.error("Field area too small", { description: "The box must span at least 10% of the frame in both directions." });
      return;
    }
    onSectionChange(rect);
  };

  if (!videoSrc || videoError) {
    return (
      <div style={{ position: "absolute", inset: 0 }}>
        <Empty
          icon="play"
          title={videoError ? "Source video unavailable" : missing?.title || "No match selected"}
          sub={videoError
            ? "The selected source video could not be loaded."
            : missing?.sub || "Pick a match in the toolbar to grab a reference frame."}
        />
      </div>
    );
  }

  return (
    <div style={{ position: "absolute", inset: 0 }}>
      <video
        ref={videoRef}
        key={videoSrc}
        src={videoSrc}
        preload="metadata"
        muted
        playsInline
        onLoadedMetadata={onLoadedMetadata}
        onError={() => setErroredSrc(videoSrc)}
        style={{ position: "absolute", inset: 0, width: "100%", height: "100%", objectFit: "contain", background: "#000", pointerEvents: "none" }}
      />
      <svg viewBox={`0 0 ${vw} ${vh}`} preserveAspectRatio="xMidYMid meet"
        aria-hidden="true" focusable="false"
        onClick={handleClick}
        onPointerDown={startSectionDrag}
        onPointerMove={moveSectionDrag}
        onPointerUp={endSectionDrag}
        style={{ position: "absolute", inset: 0, width: "100%", height: "100%", cursor: pickEnabled || sectionMode ? "crosshair" : "default" }}>
        {(() => {
          const r = drag || section;
          if (!r) return null;
          const x1 = Math.min(r.x1, r.x2) * vw, y1 = Math.min(r.y1, r.y2) * vh;
          const x2 = Math.max(r.x1, r.x2) * vw, y2 = Math.max(r.y1, r.y2) * vh;
          return (
            <g pointerEvents="none">
              <path fillRule="evenodd" fill="rgba(0,0,0,0.45)"
                d={`M0 0H${vw}V${vh}H0Z M${x1} ${y1}H${x2}V${y2}H${x1}Z`} />
              <rect x={x1} y={y1} width={x2 - x1} height={y2 - y1} fill="none"
                stroke="var(--accent)" strokeWidth={sectionMode ? 2 : 1.25}
                strokeDasharray={drag ? "6 4" : undefined} />
              {sectionMode && (
                <text x={x1 + 6} y={y1 + 16} fontFamily="Geist Mono" fontSize="12" fill="white">
                  {Math.round(((x2 - x1) / vw) * 100)}% × {Math.round(((y2 - y1) / vh) * 100)}%
                </text>
              )}
            </g>
          );
        })()}
        <g pointerEvents={sectionMode ? "none" : undefined}>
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
        </g>
      </svg>
      <div style={{ position: "absolute", top: 10, left: 10, background: "rgba(0,0,0,0.55)", padding: "3px 8px", borderRadius: 4, fontFamily: "var(--mono)", fontSize: 11, color: "white", pointerEvents: "none" }}>
        {vw} × {vh} · t = {fmtTime(frameTime)}
      </div>
    </div>
  );
}
