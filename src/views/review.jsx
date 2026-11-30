// src/views/review.jsx — match workspace
//
// One master clock (match-relative t) drives both panes: the video element
// seeks/plays against t + video_offset, the field renders pathPointAt(t).
// When the video is visible it is the clock source (rAF sampling); in
// field-only layouts a timer drives t.
//
// The stage is composable: video / field replay / heatmap / notes panels are
// added, removed, and drag-reordered, with the list in ?panels= so any view
// is a shareable URL. /matches/:key/heatmap resolves here with the heatmap
// panel up (old links keep working).

import React from "react";
import { createPortal } from "react-dom";
import { ReplayDockContext } from "../replay-dock.js";
import { replayTrackMap } from "../replay-tracks.js";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { apiGet, apiPut, apiPost } from "../api.js";
import { ConfirmDialog, Empty, LoadingState, Note, Segmented, Section, ToggleRow, StatusOf } from "../primitives.jsx";
import { FieldSchematic, RobotPip, HeatmapLayer, heatmapPeak } from "../field.jsx";
import {
  useData, useRobotTracks, useDetections, useIdentity, useShiftOrder, findFrameAtTime, pathPointAt,
  rebuiltPhaseAt, REBUILT_TIMING, REBUILT_CUMULATIVE,
} from "../store.jsx";
import { fmtTime, shortMatchKey } from "../util.js";
import { ScoreBand } from "./matches.jsx";
import { MatchFlow } from "../flow.jsx";
import { PHASE_ITEMS, phasePoints } from "./heatmap.jsx";
import "../dashboard-workspace.css";

const activateRow = (event, action) => {
  if (event.target !== event.currentTarget || !["Enter", " "].includes(event.key)) return;
  event.preventDefault();
  action();
};

const FOCUSABLE_SELECTOR = [
  "a[href]",
  "button:not([disabled])",
  "input:not([disabled])",
  "select:not([disabled])",
  "textarea:not([disabled])",
  '[tabindex]:not([tabindex="-1"])',
].join(",");

export function ReviewView({ matchKey, jobId, defaultPanels }) {
  const data = useData();

  // Resolve the match/job pair from either entry point.
  const match = matchKey
    ? data.getMatch(matchKey)
    : (() => {
        const j = data.jobs.find((x) => x.id === jobId);
        return j ? data.matches.find((m) => m.id === j.match || m.key === j.match) : null;
      })();
  const matchJobs = match
    ? data.jobs.filter((j) => j.match === match.id || j.match === match.key)
    : [];
  // Match the latest completed job used by the team and match track queries.
  const job = jobId
    ? data.jobs.find((x) => x.id === jobId)
    : latestCompleteJob(data.jobs, match);

  if (data.loaded && !match && !job) {
    return <Empty title={matchKey ? "Match not found" : "Job not found"} action={<Link className="btn" to={matchKey ? "/matches" : "/jobs"}>Back to list</Link>} />;
  }
  if (!match && !job) return <LoadingState label="Loading review workspace…" />;

  if (match && !job) {
    // No completed job yet — reflect the pipeline state instead of blindly
    // inviting a (possibly duplicate) track.
    const activeJob = matchJobs.find((j) => j.status === "processing") || matchJobs.find((j) => j.status === "queued");
    const failedJob = !activeJob && matchJobs.filter((j) => j.status === "failed").slice(-1)[0];
    let note;
    if (activeJob) {
      note = (
        <Note
          title={activeJob.status === "processing" ? "Tracking in progress" : "Tracking queued"}
          detail={`Job ${activeJob.id} is ${activeJob.status}${activeJob.status === "processing" ? ` — ${Math.round(activeJob.progress * 100)}% done` : ""}. Video and robot paths appear here when it completes.`}
          action={<Link className="btn" to={`/jobs/${activeJob.id}`}>Open job</Link>}
        />
      );
    } else if (failedJob) {
      note = (
        <Note
          icon="warn"
          title="Tracking failed for this match"
          detail={failedJob.error || "The last job for this match failed. Retry it from the job page — no need to queue a new one."}
          action={<Link className="btn primary" to={`/jobs/${failedJob.id}`}>Open job to retry</Link>}
        />
      );
    } else if (match.played) {
      note = (
        <Note
          title="No robot data for this match yet"
          detail="TBA provides the schedule and score above. Track this match to add the video player, top-down replay, and heatmap."
          action={(
            <Link className="btn primary" to={`/track?match=${match.id}`}>
              <Icon name="plus" size={12} /> Track this match
            </Link>
          )}
        />
      );
    } else {
      note = (
        <Note
          icon="splitview"
          title="This match hasn't been played yet"
          detail="Compare both alliances now — autos, heatmaps, and movement from every tracked match so far. Scores and tracking land here after it runs."
          action={(
            <Link className="btn primary" to={`/plan?match=${match.id}`}>
              <Icon name="splitview" size={12} /> Plan this match
            </Link>
          )}
        />
      );
    }
    return (
      <>
        <ReviewHead match={match} job={null} />
        <MatchFlow match={match} job={activeJob || failedJob || null} />
        <ScoreBand match={match} />
        <div className="view-body" style={{ padding: "16px var(--gutter)" }}>{note}</div>
      </>
    );
  }

  return <ReviewWorkspace key={job.id} match={match} job={job} defaultPanels={defaultPanels} />;
}

// The completed job the replay, team and match track queries all read:
// newest completion first, then newest id. Shared with Today and Plan so
// their embedded film plays the same recording the replay opens.
export function latestCompleteJob(jobs, match) {
  if (!match) return null;
  return jobs
    .filter((j) => j.status === "complete" && (j.match === match.id || j.match === match.key))
    .sort((a, b) => String(b.completed || "").localeCompare(String(a.completed || ""))
      || b.id.localeCompare(a.id))[0] || null;
}

// Seconds into the source recording where the match starts.
export function jobMatchStart(job) {
  const value = Number(job?.params?.match_start_video_ts ?? job?.params?.manual_match_start_seconds);
  return Number.isFinite(value) && value > 0 ? value : 0;
}

function ReviewHead({ match, job, tools }) {
  const data = useData();
  const ev = data.getEvent(match?.event_id || job?.event);
  return (
    <div className="view-head" style={{ paddingTop: 12, paddingBottom: 10 }}>
      <div>
        <h1>
          {match ? match.label : job.id}
          <span className="sub">{ev ? `${ev.code} — ${ev.name}` : job?.filename}</span>
        </h1>
        <div className="lede">
          {/* Matches without a schedule time carry an "—" placeholder; skip it
              so the line doesn't open with a dangling dash and separator. */}
          {match?.time && match.time !== "—" && <>
            {match.time}
            {job && <span>·</span>}
          </>}
          {job && <>
            <Link className="link" to={`/jobs/${job.id}`}>{job.id}</Link>
            {job.status !== "complete" && <StatusOf status={job.status} />}
          </>}
        </div>
      </div>
      <div className="tail">
        {match && !match.played && (
          <Link className="btn" to={`/plan?match=${match.id}`}>
            <Icon name="splitview" size={12} /> Plan
          </Link>
        )}
        {tools}
      </div>
    </div>
  );
}

// ─── Workspace panels ────────────────────────────────────────

const PANEL_DEFS = [
  { id: "video", label: "Video", icon: "play" },
  { id: "field", label: "Field replay", icon: "topdown" },
  { id: "heatmap", label: "Heatmap", icon: "heatmap" },
  { id: "notes", label: "Notes", icon: "edit" },
];

function pathWindow(points, start, end) {
  let lo = 0;
  let hi = points.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (points[mid].t < start) lo = mid + 1; else hi = mid;
  }
  const first = lo;
  hi = points.length;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (points[mid].t <= end) lo = mid + 1; else hi = mid;
  }
  return points.slice(first, lo);
}

function createPlaybackClock(initialTime) {
  let time = initialTime;
  const listeners = new Set();
  return {
    getSnapshot: () => time,
    subscribe: (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    set: (next) => {
      if (next === time) return;
      time = next;
      listeners.forEach((listener) => listener());
    },
  };
}

// A number remembered in localStorage. Storage can be unavailable (private
// windows, blocked site data); the pane then just uses the default.
function useStoredNumber(key, initial, min, max) {
  const clamp = React.useCallback((value) => Math.min(max, Math.max(min, value)), [min, max]);
  const [value, setValue] = React.useState(() => {
    try {
      const stored = Number(window.localStorage.getItem(key));
      return Number.isFinite(stored) && stored > 0 ? clamp(stored) : initial;
    } catch {
      return initial;
    }
  });
  const update = React.useCallback((next, persist = true) => {
    const clamped = clamp(next);
    setValue(clamped);
    if (!persist) return;
    try { window.localStorage.setItem(key, String(Math.round(clamped))); } catch { /* storage unavailable */ }
  }, [clamp, key]);
  return [value, update];
}

// A vertical pane divider: drag it, or focus it and use the arrow keys,
// Home/End, or Enter to restore the default. `fromPointer` maps a pointer
// x position to the controlled value; the value is saved when the drag ends.
function PaneSeparator({ className, label, value, min, max, step, valueText, onChange, fromPointer, defaultValue }) {
  const [dragging, setDragging] = React.useState(false);
  const onPointerDown = (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    event.currentTarget.focus({ preventScroll: true });
    setDragging(true);
  };
  const onPointerMove = (event) => {
    if (dragging) onChange(fromPointer(event.clientX), false);
  };
  const onPointerUp = (event) => {
    if (!dragging) return;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    setDragging(false);
    onChange(fromPointer(event.clientX));
  };
  const onKeyDown = (event) => {
    const keys = {
      ArrowLeft: value - step, ArrowRight: value + step,
      Home: min, End: max, Enter: defaultValue,
    };
    if (!(event.key in keys)) return;
    event.preventDefault();
    onChange(keys[event.key]);
  };
  return (
    <div
      className={`rs-sep ${className || ""} ${dragging ? "dragging" : ""}`}
      role="separator"
      tabIndex={0}
      aria-orientation="vertical"
      aria-label={label}
      aria-valuemin={min}
      aria-valuemax={max}
      aria-valuenow={Math.round(value)}
      aria-valuetext={valueText}
      title={`${label} — drag, or use arrow keys. Double-click to reset.`}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
      onDoubleClick={() => onChange(defaultValue)}
      onKeyDown={onKeyDown}
    />
  );
}

function usePlaybackTime(clock) {
  return React.useSyncExternalStore(clock.subscribe, clock.getSnapshot);
}

const FieldReplayPanel = React.memo(function FieldReplayPanel({
  clock, robots, showLabels, showTrails, trailLen, maxAge,
}) {
  const time = usePlaybackTime(clock);
  // Identity runs split a physical track whenever its team label changes.
  // Select its newest observation and expire older positions during gaps.
  const latest = new Map();
  for (const robot of robots) {
    const point = pathPointAt(robot.path, time);
    if (!point || time - point.t > maxAge || latest.get(robot.track_id)?.point.t > point.t) continue;
    latest.set(robot.track_id, { robot, point });
  }
  const repeated = new Map();
  for (const { robot } of latest.values()) {
    repeated.set(robot.label, (repeated.get(robot.label) || 0) + 1);
  }
  return (
    <div className="panel-scroll">
      <FieldSchematic showLabels={showLabels}
        summary={`${latest.size} recent robot positions at match time ${fmtTime(time)}.`}>
        {[...latest.values()].map(({ robot, point }) => {
          const trail = showTrails
            ? pathWindow(robot.path, time - trailLen, time)
            : [];
          const label = repeated.get(robot.label) > 1
            ? `${(robot.alliance || "?")[0].toUpperCase()}${robot.station || "?"}`
            : robot.label;
          return (
            <RobotPip
              key={robot.track_id}
              x={point.x} y={point.y}
              team={label} alliance={robot.alliance}
              size={140} showLabel={showLabels} trail={trail}
              faded={time - point.t > maxAge / 2}
            />
          );
        })}
      </FieldSchematic>
    </div>
  );
});

const VideoReplayPanel = React.memo(function VideoReplayPanel({
  clock, videoRef, videoSrc, videoOffset, detData, confMin, overlays,
  teamForDetection, onVideoError, onEnded,
}) {
  const time = usePlaybackTime(clock);
  const currentFrame = detData
    ? findFrameAtTime(detData.frames, time + videoOffset)
    : null;
  const detections = (currentFrame?.detections || [])
    .filter((detection) => detection.confidence >= confMin);
  return (
    <div className="review-video">
      <video
        ref={videoRef}
        key={videoSrc}
        src={videoSrc}
        preload="metadata"
        muted
        playsInline
        onError={() => onVideoError(videoSrc)}
        onLoadedMetadata={(event) => {
          event.target.currentTime = clock.getSnapshot() + videoOffset;
        }}
        onEnded={() => onEnded(false)}
      />
      {overlays.boxes && detections.length > 0 && (
        <DetectionOverlay
          dets={detections}
          vw={detData?.video_width || 1280}
          vh={detData?.video_height || 720}
          overlays={overlays}
          teamFor={(detection) => teamForDetection(
            detection.track_id,
            currentFrame?.frame_index,
          )}
        />
      )}
    </div>
  );
});

const ClockTransport = React.memo(function ClockTransport({
  clock, duration, playing, match, onScrub, onScrubEnd, onTogglePlay,
  videoOffset, hasVideo, rebuilt,
}) {
  const time = usePlaybackTime(clock);
  return (
    <Transport
      t={time}
      duration={duration}
      playing={playing}
      match={match}
      rebuilt={rebuilt}
      onScrub={onScrub}
      onScrubEnd={onScrubEnd}
      onTogglePlay={onTogglePlay}
      videoTime={hasVideo ? time + videoOffset : null}
    />
  );
});

// Six roster slots instead of one row per identity run. Tracker splits and
// re-acquired tracks stay in identity review; here each team is one row and
// anything not yet tied to a roster team collapses into "Unassigned".
function rosterSlots(match, robots) {
  if (match && (match.red.length || match.blue.length)) {
    const roster = new Set([...match.red, ...match.blue]);
    const slots = [
      ...match.red.map((team, i) => ({ key: `red${i + 1}`, alliance: "red", station: i + 1, team })),
      ...match.blue.map((team, i) => ({ key: `blue${i + 1}`, alliance: "blue", station: i + 1, team })),
    ].map((slot) => ({ ...slot, runs: robots.filter((robot) => robot.team === slot.team) }));
    const loose = robots.filter((robot) => !roster.has(robot.team));
    return { slots, loose };
  }
  // Unpaired recordings have no roster: group by alliance station instead.
  const byStation = new Map();
  for (const robot of robots) {
    const key = `${robot.alliance || "unknown"}${robot.station || ""}`;
    if (!byStation.has(key)) {
      byStation.set(key, { key, alliance: robot.alliance, station: robot.station, team: null, runs: [] });
    }
    byStation.get(key).runs.push(robot);
  }
  const slots = [...byStation.values()].sort((a, b) =>
    String(a.alliance).localeCompare(String(b.alliance)) * -1 || (a.station || 0) - (b.station || 0));
  return { slots, loose: [] };
}

function slotSeenAt(runs, time, maxAge) {
  for (const run of runs) {
    const point = pathPointAt(run.path, time);
    if (point && time - point.t <= maxAge) return run;
  }
  return null;
}

const RosterSummary = React.memo(function RosterSummary({
  clock, match, robots, hidden, onToggle, maxAge, provisional, reviewTo,
}) {
  const time = usePlaybackTime(clock);
  const data = useData();
  const { slots, loose } = React.useMemo(() => rosterSlots(match, robots), [match, robots]);
  const rows = slots.map((slot) => ({ ...slot, seen: slotSeenAt(slot.runs, time, maxAge) }));
  const seenCount = rows.filter((row) => row.seen).length;
  const looseSeen = slotSeenAt(loose, time, maxAge);

  const row = ({ key, alliance, station, team, runs, seen }, label, name) => {
    const ids = runs.map((run) => run.id);
    const visible = ids.length > 0 && ids.some((id) => !hidden.has(id));
    const slotName = alliance ? `${alliance === "red" ? "Red" : "Blue"} ${station || ""}`.trim() : "Track";
    const shownLabel = label || (seen ? seen.label : runs[0]?.label) || "—";
    return (
      <li key={key} className={`rs-slot ${alliance || ""} ${visible ? "" : "off"}`}>
        <span className="rs-slot-id">{slotName}</span>
        <span className="rs-slot-team">
          {team ? <Link className="mono" to={`/teams/${team}`}>{shownLabel}</Link> : <span className="mono">{shownLabel}</span>}
          {name && <span className="rs-slot-name">{name}</span>}
        </span>
        <span className={`rs-slot-state ${seen ? "on" : ""}`}>
          {runs.length === 0 ? "no track" : seen ? "tracked" : "not seen"}
        </span>
        <button type="button" className="icon-btn rs-eye" aria-pressed={visible}
          disabled={ids.length === 0}
          aria-label={`Show ${slotName} ${shownLabel} on the field map`}
          title={visible ? "Shown on the field map" : "Hidden from the field map"}
          onClick={() => onToggle(ids, visible)}>
          <Icon name={visible ? "check" : "eyeoff"} size={11} />
        </button>
      </li>
    );
  };

  return (
    <Section
      title="On the field"
      meta={`${seenCount} of ${rows.length} tracked at ${fmtTime(time)}`}
      tail={reviewTo && <Link className="link" to={reviewTo}>{provisional ? "IDs provisional · review" : "Identity review"}</Link>}
    >
      <ul className="rs-roster" aria-label="Robots by alliance station">
        {rows.map((slot) => {
          const name = slot.team ? data.getTeam(slot.team)?.name : null;
          // Teams without a synced nickname carry their key; don't repeat it.
          return row(slot, slot.team ? String(slot.team) : null, name !== `frc${slot.team}` ? name : null);
        })}
        {loose.length > 0 && row(
          { key: "loose", alliance: null, station: null, team: null, runs: loose, seen: looseSeen },
          "Unassigned",
          "track time not yet tied to a team",
        )}
      </ul>
    </Section>
  );
});

const DetectionCount = React.memo(function DetectionCount({
  clock, detData, videoOffset, confMin,
}) {
  const time = usePlaybackTime(clock);
  const frame = detData ? findFrameAtTime(detData.frames, time + videoOffset) : null;
  const detections = frame?.detections || [];
  let visible = 0;
  for (const detection of detections) {
    if (detection.confidence >= confMin) visible += 1;
  }
  return <>{visible}/{detections.length} in frame</>;
});

const PlaybackStatusSection = React.memo(function PlaybackStatusSection({
  clock, robots, match, videoOffset,
}) {
  const time = usePlaybackTime(clock);
  const inFrame = robots
    .map((robot) => ({ robot, point: pathPointAt(robot.path, time) }))
    .filter(({ point }) => point && Math.abs(point.t - time) <= 1.0);
  const meanConfidence = inFrame.length
    ? inFrame.reduce((sum, { point }) => sum + (point.conf || 0), 0) / inFrame.length
    : null;
  const phase = rebuiltPhaseAt(time, match);
  return (
    <Section title={`At t = ${fmtTime(time)}`}>
      <div className="kv" style={{ padding: "9px 12px" }}>
        <span className="k">Phase</span><span className="v">{phase.name}</span>
        <span className="k">Mean confidence</span>
        <span className="v">{meanConfidence == null ? "—" : meanConfidence.toFixed(2)}</span>
        {videoOffset > 0 && (<>
          <span className="k">Video offset</span><span className="v">+{videoOffset.toFixed(1)}s</span>
        </>)}
      </div>
    </Section>
  );
});

function ReviewWorkspace({ match, job, defaultPanels }) {
  const { query, setQuery } = useRoute();
  const [fullScreen, setFullScreen] = React.useState(false);
  const replayDock = React.useContext(ReplayDockContext);
  const rebuilt = String(match?.event_id || job.event || "").startsWith("2026");
  const hasOfficialShift = /^(red|blue)$/i.test(match?.auto_winner || "");
  const shiftEvidence = useShiftOrder(rebuilt && !hasOfficialShift && job.status === "complete" ? job.id : null);
  const phaseMatch = React.useMemo(() => shiftEvidence.data?.first_active
    ? { ...match, first_active: shiftEvidence.data.first_active, shift_source: "scoreboard" }
    : match, [match, shiftEvidence.data]);
  const shellRef = React.useRef(null);
  const focusButtonRef = React.useRef(null);
  const tracksRequest = useRobotTracks(job.status === "complete" ? { jobId: job.id } : null);
  const detectionsRequest = useDetections(job.status === "complete" ? job.id : null);
  const identityRequest = useIdentity(job.status === "complete" ? job.id : null);
  const { robots, loading: tracksLoading } = tracksRequest;
  const { data: detData, loading: detLoading } = detectionsRequest;
  const { data: identity, setData: setIdentity, loading: identityLoading } = identityRequest;
  const requestFailures = [tracksRequest, detectionsRequest, identityRequest]
    .filter((request) => request.error);
  const retryFailedRequests = () => requestFailures.forEach((request) => request.retry());

  const videoSrc = job.status === "complete" ? `/api/jobs/${encodeURIComponent(job.id)}/source-video` : null;
  const [videoFailureFor, setVideoFailureFor] = React.useState(null);
  const videoError = videoFailureFor === videoSrc;

  const hasField = robots.length > 0;
  const hasVideo = !!videoSrc && !videoError;
  const fieldish = hasField || tracksLoading;

  // Why a panel can't render right now (null = available).
  const blocked = {
    video: hasVideo ? null : "no local video",
    field: fieldish ? null : "needs a calibration",
    heatmap: fieldish ? null : "needs a calibration",
    notes: match ? null : "pair to a match first",
  };
  const fallback = ["video", "field"].filter((id) => !blocked[id]);

  // Panel list lives in the URL. ?panels=none means "deliberately empty";
  // legacy ?layout=video|field|both links still resolve.
  const legacy = { video: ["video"], field: ["field"], both: ["video", "field"] }[query.layout];
  const requested = query.panels === "none"
    ? []
    : (query.panels || "").split(",").filter((id) => PANEL_DEFS.some((d) => d.id === id));
  const wanted = query.panels
    ? requested
    : (legacy || (defaultPanels || []).filter((id) => !blocked[id]));
  const shown = (query.panels || legacy || wanted.length ? wanted : fallback).filter((id) => !blocked[id]);

  const setPanels = (list) => setQuery({
    panels: list.length === 0 ? "none" : list.join(",") === fallback.join(",") ? null : list.join(","),
    layout: null,
  });

  // Drag-to-reorder: ephemeral order while dragging, committed on drop.
  const [dragId, setDragId] = React.useState(null);
  const [dragOrder, setDragOrder] = React.useState(null);
  const order = dragOrder || shown;
  const dragStart = (id) => { setDragId(id); setDragOrder(shown); };
  const dragEnter = (id) => {
    if (!dragId || id === dragId) return;
    setDragOrder((prev) => {
      const list = (prev || shown).filter((x) => x !== dragId);
      list.splice(list.indexOf(id) === -1 ? list.length : list.indexOf(id), 0, dragId);
      return list;
    });
  };
  const dragEnd = () => {
    if (dragOrder && dragOrder.join(",") !== shown.join(",")) setPanels(dragOrder);
    setDragId(null);
    setDragOrder(null);
  };
  const movePanel = (id, offset) => {
    const from = shown.indexOf(id);
    const to = Math.min(shown.length - 1, Math.max(0, from + offset));
    if (from < 0 || from === to) return;
    const next = [...shown];
    next.splice(to, 0, next.splice(from, 1)[0]);
    setPanels(next);
  };

  // t=0 is match start; the video usually has pre-match padding.
  const videoOffset = job.params.match_start_video_ts ?? detData?.match_start_video_ts ?? robots[0]?.video_offset ?? 0;

  const duration = React.useMemo(() => {
    const lastTrack = robots.reduce((acc, r) => Math.max(acc, r.path[r.path.length - 1]?.t || 0), 0);
    const recorded = Number(job.params.match_duration_seconds ?? detData?.match_duration_seconds) || 0;
    const expected = rebuilt ? REBUILT_TIMING.total : recorded || Math.ceil(lastTrack || Number(job.params.duration_seconds) - videoOffset) || 0;
    return Math.max(1, expected, Math.ceil(lastTrack));
  }, [detData?.match_duration_seconds, job.params.match_duration_seconds, job.params.duration_seconds, rebuilt, robots, videoOffset]);

  // ── master clock ──
  const videoRef = React.useRef(null);
  const [clock] = React.useState(() => createPlaybackClock(Math.max(0, Number(query.t) || 0)));
  const [playing, setPlaying] = React.useState(false);

  const videoVisible = hasVideo && order.includes("video");

  const seek = React.useCallback((next) => {
    const clamped = Math.min(duration, Math.max(0, next));
    clock.set(clamped);
    const v = videoRef.current;
    if (v && v.readyState >= 1) v.currentTime = clamped + videoOffset;
  }, [clock, duration, videoOffset]);

  // The offset arrives with the track/detection data, usually after the video
  // element has already seeked — re-align once it's known.
  React.useEffect(() => {
    const v = videoRef.current;
    if (v && v.readyState >= 1 && v.paused) v.currentTime = clock.getSnapshot() + videoOffset;
  }, [clock, videoOffset]);

  // Sample only presented video frames while playing. Paused review workspaces
  // own no animation loop, and background tabs follow the browser's media clock.
  React.useEffect(() => {
    const video = videoRef.current;
    if (!videoVisible || !playing || !video) return undefined;
    let handle;
    const tick = (_now, metadata) => {
      if (!video.seeking) {
        clock.set(Math.max(0, (metadata?.mediaTime ?? video.currentTime) - videoOffset));
      }
      handle = video.requestVideoFrameCallback(tick);
    };
    if (typeof video.requestVideoFrameCallback === "function") {
      handle = video.requestVideoFrameCallback(tick);
      return () => video.cancelVideoFrameCallback(handle);
    }
    const fallback = () => {
      if (!video.seeking) clock.set(Math.max(0, video.currentTime - videoOffset));
      handle = requestAnimationFrame(fallback);
    };
    handle = requestAnimationFrame(fallback);
    return () => cancelAnimationFrame(handle);
  }, [clock, videoVisible, playing, videoOffset]);

  // Timer clock for field-only playback.
  React.useEffect(() => {
    if (!playing || videoVisible) return undefined;
    const iv = setInterval(() => {
      const current = clock.getSnapshot();
      clock.set(current >= duration ? 0 : current + 0.1);
    }, 100);
    return () => clearInterval(iv);
  }, [clock, playing, videoVisible, duration]);

  const togglePlay = React.useCallback(() => {
    const next = !playing;
    const v = videoRef.current;
    if (v && videoVisible) {
      if (next) {
        // Keep video and clock aligned before resuming.
        if (Math.abs(v.currentTime - (clock.getSnapshot() + videoOffset)) > 0.3) {
          v.currentTime = clock.getSnapshot() + videoOffset;
        }
        v.play().catch(() => {});
      } else {
        v.pause();
      }
    }
    const current = clock.getSnapshot();
    if (!next) setQuery({ t: current > 0.5 ? current.toFixed(1) : null });
    setPlaying(next);
  }, [clock, playing, videoVisible, videoOffset, setQuery]);
  const commitClockToUrl = React.useCallback(() => {
    const current = clock.getSnapshot();
    setQuery({ t: current > 0.5 ? current.toFixed(1) : null });
  }, [clock, setQuery]);

  // ── display state ──
  const [overlays, setOverlays] = React.useState({ boxes: true, labels: true, conf: false, alliance: true });
  const [confMin, setConfMin] = React.useState(0.3);
  const [showTrails, setShowTrails] = React.useState(true);
  const [trailLen, setTrailLen] = React.useState(6);
  const [showLabels, setShowLabels] = React.useState(true);
  const [hidden, setHidden] = React.useState(() => new Set());
  const toggleRobots = React.useCallback((robotIds, hide) => {
    setHidden((previous) => {
      const next = new Set(previous);
      for (const id of robotIds) {
        if (hide) next.add(id); else next.delete(id);
      }
      return next;
    });
  }, []);
  const fieldMaxAge = Math.max(.75, Math.min(2, 1.5 / (Number(job.params.effective_fps) || 10)));
  const identityLineup = identity?.lineup || [];
  const identityProvisional = identityLineup.some((row) => !row.manual_team_key)
    || (identity?.clusters || []).some((cluster) => cluster.status === "needs_review");

  // Desktop pane sizes: the first stage column (percent) and the rail
  // (px). Remembered per browser; phones stack and ignore both.
  const [split, setSplit] = useStoredNumber("anyview.replay.split", 50, 28, 72);
  const [railWidth, setRailWidth] = useStoredNumber("anyview.replay.rail", 288, 248, 440);
  const reviewRef = React.useRef(null);
  const gridRef = React.useRef(null);

  const visibleRobots = React.useMemo(
    () => robots.filter((robot) => !hidden.has(robot.id)),
    [robots, hidden],
  );
  const segmentsByTrack = React.useMemo(() => {
    const out = new Map();
    for (const s of identity?.segments || []) {
      if (!out.has(s.track_id)) out.set(s.track_id, []);
      out.get(s.track_id).push(s);
    }
    return out;
  }, [identity]);
  const videoTrackIds = React.useMemo(() => replayTrackMap(detData?.frames || [], identity?.video_track_anchors || []),
    [detData, identity]);
  const teamForDetection = React.useCallback((localTid, frameIndex) => {
    if (localTid == null || frameIndex == null) return null;
    const segs = segmentsByTrack.get(videoTrackIds.get(localTid));
    if (!segs) return null;
    const seg = segs.find((s) => frameIndex >= s.start_frame && frameIndex <= s.end_frame);
    return seg?.team_key ? String(seg.team_key).replace(/^frc/, "") : null;
  }, [segmentsByTrack, videoTrackIds]);

  const heatPhase = PHASE_ITEMS.some((p) => p.id === query.phase) ? query.phase : "all";
  const setHeatPhase = React.useCallback(
    (value) => setQuery({ phase: value === "all" ? null : value }),
    [setQuery],
  );

  const stageBusy = (tracksLoading || detLoading) && !hasVideo && !hasField;
  const complete = job.status === "complete";
  const hasPlayer = complete && (order.includes("video") || order.includes("field"));

  // Space or K plays and pauses, as in a video player. Controls, fields,
  // dialogs and focusable rows keep their own Space; the switcher and the
  // focus-view trap mark handled keys with preventDefault.
  React.useEffect(() => {
    if (!hasPlayer) return undefined;
    const onKey = (event) => {
      if (event.defaultPrevented || event.repeat || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key !== " " && event.key !== "k" && event.key !== "K") return;
      const target = event.target;
      if (target instanceof Element && target.id !== "main-content" && (target.isContentEditable
        || target.closest(`${FOCUSABLE_SELECTOR}, summary, video, dialog, [role]`))) return;
      event.preventDefault();
      togglePlay();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [hasPlayer, togglePlay]);

  React.useEffect(() => {
    if (!fullScreen) return undefined;
    const shell = shellRef.current;
    if (!shell) return undefined;
    const focusButton = focusButtonRef.current;
    const background = [...document.querySelectorAll(".wayfinder, .statusline, .trail, .skip-link")];
    const previous = background.map((element) => ({
      element,
      inert: element.inert,
      ariaHidden: element.getAttribute("aria-hidden"),
    }));
    for (const element of background) {
      element.inert = true;
      element.setAttribute("aria-hidden", "true");
    }
    const initialFocus = window.requestAnimationFrame(() => focusButton?.focus());
    const onKeyDown = (event) => {
      // Overlays above the workspace (the switcher) handle their own keys.
      if (event.defaultPrevented) return;
      if (event.key === "Escape") {
        event.preventDefault();
        setFullScreen(false);
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = [...shell.querySelectorAll(FOCUSABLE_SELECTOR)]
        .filter((element) => element.getClientRects().length > 0);
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      } else if (!shell.contains(document.activeElement)) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      window.cancelAnimationFrame(initialFocus);
      document.removeEventListener("keydown", onKeyDown);
      for (const { element, inert, ariaHidden } of previous) {
        element.inert = inert;
        if (ariaHidden == null) element.removeAttribute("aria-hidden");
        else element.setAttribute("aria-hidden", ariaHidden);
      }
      window.requestAnimationFrame(() => focusButton?.focus());
    };
  }, [fullScreen]);

  const panelBody = (id) => {
    if (id === "video") {
      return (
        <VideoReplayPanel
          clock={clock}
          videoRef={videoRef}
          videoSrc={videoSrc}
          videoOffset={videoOffset}
          detData={detData}
          confMin={confMin}
          overlays={overlays}
          teamForDetection={teamForDetection}
          onVideoError={setVideoFailureFor}
          onEnded={setPlaying}
        />
      );
    }
    if (id === "field") {
      if (!hasField) return <Empty title="Loading robot tracks…" />;
      return (
        <FieldReplayPanel
          clock={clock}
          robots={visibleRobots}
          showLabels={showLabels}
          showTrails={showTrails}
          trailLen={trailLen}
          maxAge={fieldMaxAge}
        />
      );
    }
    if (id === "heatmap") {
      return (
        <HeatmapPanel
          robots={robots}
          loading={tracksLoading}
          match={phaseMatch}
          phase={heatPhase}
          onPhase={setHeatPhase}
        />
      );
    }
    if (id === "notes") return <MatchNotes key={match.id} matchKey={match.id} />;
    return null;
  };

  return (
    <div
      ref={shellRef}
      className={`review-shell ${fullScreen ? "fullscreen" : ""}`}
      role={fullScreen ? "dialog" : undefined}
      aria-modal={fullScreen ? "true" : undefined}
      aria-label={fullScreen ? `${match?.label || job.id} review workspace` : undefined}
    >
      <ReviewHead
        match={match} job={job}
        tools={complete && (
          <>
            <button ref={focusButtonRef} type="button" className="btn" aria-pressed={fullScreen} onClick={() => setFullScreen((value) => !value)}>
              <Icon name="splitview" size={11} /> {fullScreen ? "Exit focus" : "Focus view"}
            </button>
            <AddPanelMenu blocked={blocked} shown={order} onAdd={(id) => setPanels([...shown, id])} />
          </>
        )}
      />
      <MatchFlow match={match} job={job} identity={identity} identityLoading={identityLoading}
        currentStep={query.lineup === "1" ? "identities" : "results"} />
      {match && <ScoreBand match={match} />}

      <div className="review rs" ref={reviewRef} style={{ "--rail-w": `${railWidth}px` }}>
        <div className="review-main">
          {requestFailures.length > 0 && (
            <Note
              icon="warn"
              title="Some match data couldn't be loaded"
              detail={requestFailures.map((request) => request.error).join(" · ")}
              action={<button className="btn sm" onClick={retryFailedRequests}>Retry</button>}
            />
          )}
          {videoError && (
            <Note icon="warn" title="Video preview couldn't be loaded"
              detail="The source may still be appearing locally or may use an unsupported codec."
              action={<button className="btn sm" onClick={() => setVideoFailureFor(null)}>Retry preview</button>} />
          )}
          <div className={`review-stage rs-stage n${Math.min(4, Math.max(1, order.length))}`}>
            {stageBusy && <Empty title="Loading match data…" />}

            {!stageBusy && !complete && (
              <Note
                title={job.status === "failed" ? "Tracking failed" : "Tracking in progress"}
                detail={job.status === "failed"
                  ? (job.error || "The job failed — retry it from the job page.")
                  : `This match's job is ${job.status}. Video and robot paths appear when it completes.`}
                action={<Link className="btn sm" to={`/jobs/${job.id}`}>Open job</Link>}
              />
            )}

            {complete && !stageBusy && order.length === 0 && (
              fallback.length === 0 ? (
                <Note
                  title="Nothing to replay"
                  detail="This job has no local video and no field-projected tracks. Add a calibration and analyze the match again to get the field replay."
                  action={<Link className="btn sm" to={`/calibrations/new?job=${encodeURIComponent(job.id)}`}>Add calibration</Link>}
                />
              ) : (
                <Empty
                  icon="splitview"
                  title="No panels on the stage"
                  sub="Use “Add panel” above to bring back video, field replay, heatmap, or notes."
                />
              )
            )}

            {complete && order.length > 0 && (
              <div ref={gridRef} className="rs-grid" style={{ "--split": split }}>
                {order.map((id, panelIndex) => {
                  const def = PANEL_DEFS.find((d) => d.id === id);
                  return (
                    <section
                      key={id}
                      className={`panel ${dragId === id ? "dragging" : ""}`}
                      onDragEnter={(e) => { e.preventDefault(); dragEnter(id); }}
                      onDragOver={(e) => e.preventDefault()}
                    >
                      <div
                        className="panel-hd"
                        draggable={order.length > 1}
                        title={order.length > 1 ? "Drag to reorder" : undefined}
                        onDragStart={(e) => { e.dataTransfer.effectAllowed = "move"; dragStart(id); }}
                        onDragEnd={dragEnd}
                      >
                        <Icon name={def.icon} size={12} />
                        <span>{def.label}</span>
                        <span className="tail">
                          {order.length > 1 && (
                            <span className="panel-order-controls">
                              <button
                                type="button"
                                className="icon-btn"
                                draggable={false}
                                disabled={panelIndex === 0}
                                aria-label={`Move ${def.label} panel earlier`}
                                title="Move panel earlier"
                                onClick={() => movePanel(id, -1)}
                              >
                                <Icon name="arrow_r" size={11} style={{ transform: "rotate(180deg)" }} />
                              </button>
                              <button
                                type="button"
                                className="icon-btn"
                                draggable={false}
                                disabled={panelIndex === order.length - 1}
                                aria-label={`Move ${def.label} panel later`}
                                title="Move panel later"
                                onClick={() => movePanel(id, 1)}
                              >
                                <Icon name="arrow_r" size={11} />
                              </button>
                            </span>
                          )}
                          <button className="icon-btn" title="Remove panel" aria-label={`Remove ${def.label} panel`} onClick={() => setPanels(shown.filter((x) => x !== id))}>
                            <Icon name="x" size={11} />
                          </button>
                        </span>
                      </div>
                      <div className="panel-body">{panelBody(id)}</div>
                    </section>
                  );
                })}
                {order.length > 1 && (
                  <PaneSeparator
                    className="rs-sep-cols"
                    label="Resize stage columns"
                    value={split} min={28} max={72} step={2} unit="%"
                    valueText={`${Math.round(split)}% left column`}
                    onChange={setSplit}
                    fromPointer={(clientX) => {
                      const rect = gridRef.current.getBoundingClientRect();
                      return ((clientX - rect.left) / rect.width) * 100;
                    }}
                    defaultValue={50}
                  />
                )}
              </div>
            )}
          </div>

          {hasPlayer && (() => {
            const player = <div className="review-transport">
              <ClockTransport
                clock={clock} duration={duration} playing={playing} match={phaseMatch} rebuilt={rebuilt}
                onScrub={seek} onScrubEnd={commitClockToUrl}
                onTogglePlay={togglePlay}
                videoOffset={videoOffset} hasVideo={hasVideo}
              />
            </div>;
            return replayDock && !fullScreen ? createPortal(player, replayDock) : player;
          })()}
        </div>

        <PaneSeparator
          className="rs-sep-rail"
          label="Resize side panel"
          value={railWidth} min={248} max={440} step={16} unit="px"
          valueText={`${Math.round(railWidth)} pixel side panel`}
          onChange={setRailWidth}
          fromPointer={(clientX) => reviewRef.current.getBoundingClientRect().right - clientX}
          defaultValue={288}
        />
        <div className="review-rail">
          {hasVideo && <MatchStartSection job={job} videoSrc={videoSrc}
            videoOffset={videoOffset} />}
          <IdentitySection identity={identity} jobId={job.id} open={query.lineup === "1"}
            videoOffset={videoOffset} onSeek={seek} onPayload={(payload) => {
              setIdentity(payload);
              tracksRequest.retry();
            }} />
          {hasField && (
            <RosterSummary
              clock={clock}
              match={match}
              robots={robots}
              hidden={hidden}
              onToggle={toggleRobots}
              maxAge={fieldMaxAge}
              provisional={identityProvisional}
              reviewTo={identity ? `/jobs/${job.id}/identity-review` : null}
            />
          )}

          {hasVideo && order.includes("video") && (
            <Section title="Video overlays">
              <div className="pad">
                <ToggleRow on={overlays.boxes} onChange={(v) => setOverlays((o) => ({ ...o, boxes: v }))}>Bounding boxes</ToggleRow>
                <ToggleRow on={overlays.labels} onChange={(v) => setOverlays((o) => ({ ...o, labels: v }))}>Labels</ToggleRow>
                <ToggleRow on={overlays.conf} onChange={(v) => setOverlays((o) => ({ ...o, conf: v }))}>Confidence %</ToggleRow>
                <ToggleRow on={overlays.alliance} onChange={(v) => setOverlays((o) => ({ ...o, alliance: v }))}>Alliance color</ToggleRow>
                <label className="field">
                  <div className="row">
                    <span className="l">Confidence ≥ {confMin.toFixed(2)}</span>
                    <span className="grow" />
                    <span className="mono muted" style={{ fontSize: 11 }}>
                      <DetectionCount clock={clock} detData={detData} videoOffset={videoOffset} confMin={confMin} />
                    </span>
                  </div>
                  <input type="range" min="0" max="1" step="0.01" value={confMin} onChange={(e) => setConfMin(+e.target.value)} />
                </label>
              </div>
            </Section>
          )}

          {hasField && order.includes("field") && (
            <Section title="Field display">
              <div className="pad">
                <ToggleRow on={showTrails} onChange={setShowTrails}>Robot trails</ToggleRow>
                <ToggleRow on={showLabels} onChange={setShowLabels}>Team labels</ToggleRow>
                <label className="field">
                  <div className="row">
                    <span className="l">Trail length</span>
                    <span className="grow" />
                    <span className="mono muted" style={{ fontSize: 11 }}>{trailLen}s</span>
                  </div>
                  <input type="range" min="1" max="30" step="1" value={trailLen} onChange={(e) => setTrailLen(+e.target.value)} />
                </label>
              </div>
            </Section>
          )}

          {hasField && (
            <PlaybackStatusSection
              clock={clock}
              robots={visibleRobots}
              match={match}
              videoOffset={videoOffset}
            />
          )}

          <Section title="Job">
            <div className="kv" style={{ padding: "9px 12px" }}>
              <span className="k">Job</span>
              <span className="v"><Link className="link" to={`/jobs/${job.id}`}>{job.id}</Link></span>
              <span className="k">Match</span><span className="v">{shortMatchKey(job.match)}</span>
              <span className="k">Source</span><span className="v">{job.filename}</span>
              <span className="k">Detections</span>
              <span className="v">{detData ? `${detData.total_detections.toLocaleString()} in ${detData.frames_processed} frames` : "—"}</span>
            </div>
          </Section>
        </div>
      </div>
    </div>
  );
}

function AddPanelMenu({ blocked, shown, onAdd }) {
  const [open, setOpen] = React.useState(false);
  const [pos, setPos] = React.useState(null);
  const btnRef = React.useRef(null);
  const popRef = React.useRef(null);
  const popId = React.useId();

  const close = React.useCallback((restoreFocus = true) => {
    setOpen(false);
    if (restoreFocus) window.requestAnimationFrame(() => btnRef.current?.focus());
  }, []);

  React.useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => {
      if (!popRef.current?.contains(e.target) && !btnRef.current?.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  React.useEffect(() => {
    if (!open) return undefined;
    const frame = window.requestAnimationFrame(() => {
      popRef.current?.querySelector("button:not([disabled])")?.focus();
    });
    return () => window.cancelAnimationFrame(frame);
  }, [open]);

  const items = PANEL_DEFS.filter((d) => !shown.includes(d.id));
  return (
    <>
      <button
        ref={btnRef}
        className="btn"
        disabled={items.length === 0}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? popId : undefined}
        title={items.length === 0 ? "Every panel is already on the stage" : undefined}
        onClick={() => {
          const r = btnRef.current.getBoundingClientRect();
          setPos({ top: r.bottom + 4, left: Math.min(r.left, window.innerWidth - 252) });
          setOpen((o) => !o);
        }}
      >
        <Icon name="plus" size={11} /> Add panel · {shown.length} active
      </button>
      {open && (
        <div
          id={popId}
          className="pk-pop"
          ref={popRef}
          role="menu"
          style={{ ...pos, width: 240 }}
          onKeyDown={(event) => { if (event.key === "Escape") { event.preventDefault(); close(); } }}
        >
          <div className="pk-list">
            {items.map((d) => (
              <button
                key={d.id}
                type="button"
                className="pk-item"
                role="menuitem"
                disabled={!!blocked[d.id]}
                onClick={() => { onAdd(d.id); close(); }}
              >
                <Icon name={d.icon} size={12} />
                <span className="pk-name">{d.label}</span>
                {blocked[d.id] && <span className="pk-tail pk-dim">{blocked[d.id]}</span>}
              </button>
            ))}
          </div>
        </div>
      )}
    </>
  );
}

// Combined red + blue heatmap for this match, phase-sectioned. The phase sits
// in ?phase= so it survives the trip to/from the heatmap explorer.
const HeatmapPanel = React.memo(function HeatmapPanel({ robots, loading, match, phase, onPhase }) {
  const [red, blue] = React.useMemo(() => {
    const redRobots = [];
    const blueRobots = [];
    for (const robot of robots) {
      (robot.alliance === "red" ? redRobots : blueRobots).push(robot);
    }
    return [
      phasePoints(redRobots, phase, () => match),
      phasePoints(blueRobots, phase, () => match),
    ];
  }, [robots, phase, match]);
  const sharedPeak = React.useMemo(
    () => Math.max(heatmapPeak(red), heatmapPeak(blue)),
    [red, blue],
  );
  return (
    <>
      <div className="panel-tools">
        <Segmented label="Heatmap phase" value={phase} onChange={onPhase} items={PHASE_ITEMS} />
        <span className="grow" />
        <span className="mono muted" style={{ fontSize: 10.5 }}>
          {loading ? "loading…" : `${(red.length + blue.length).toLocaleString()} samples`}
        </span>
      </div>
      <div className="panel-scroll">
        {loading && robots.length === 0 ? (
          <Empty title="Loading robot tracks…" />
        ) : (
          <>
            <FieldSchematic showLabels={false}
              summary={`${red.length} red and ${blue.length} blue heatmap samples in the ${phase} phase.`}>
              <HeatmapLayer points={red} alliance="red" domainMax={sharedPeak} />
              <HeatmapLayer points={blue} alliance="blue" domainMax={sharedPeak} />
            </FieldSchematic>
            {red.length + blue.length === 0 && (
              <div className="tbl-note" style={{ textAlign: "center" }}>No samples in this phase.</div>
            )}
          </>
        )}
      </div>
    </>
  );
});

// Per-match scouting notes, autosaved to the local backend. Shared by the
// replay notes panel, Today's next match and the planner.
export function MatchNotes({ matchKey, label = "Scouting notes", placeholder }) {
  const [text, setText] = React.useState(null);
  const [status, setStatus] = React.useState("loading");
  const [loadAttempt, setLoadAttempt] = React.useState(0);
  const timer = React.useRef(null);
  const latest = React.useRef("");
  const saved = React.useRef("");
  const mounted = React.useRef(true);
  const requestVersion = React.useRef(0);
  const writeQueue = React.useRef(Promise.resolve());
  const pendingWrite = React.useRef(null);

  const persist = React.useCallback((value, silent = false) => {
    if (pendingWrite.current?.value === value) return;
    if (!pendingWrite.current && value === saved.current) {
      if (!silent && mounted.current) setStatus("saved");
      return;
    }
    const version = ++requestVersion.current;
    if (!silent && mounted.current) setStatus("saving");
    const request = writeQueue.current
      .catch(() => undefined)
      .then(() => apiPut(`/api/matches/${encodeURIComponent(matchKey)}/notes`, { content: value }));
    writeQueue.current = request;
    pendingWrite.current = { value, request };
    request
      .then(() => {
        saved.current = value;
        if (mounted.current && version === requestVersion.current) {
          setStatus(latest.current === value ? "saved" : "dirty");
        }
      })
      .catch(() => {
        if (mounted.current && version === requestVersion.current) setStatus("error");
      })
      .finally(() => {
        if (pendingWrite.current?.request === request) pendingWrite.current = null;
      });
  }, [matchKey]);

  React.useEffect(() => {
    let cancelled = false;
    mounted.current = true;
    apiGet(`/api/matches/${encodeURIComponent(matchKey)}/notes`)
      .then((d) => {
        if (cancelled) return;
        setText(d.content || "");
        latest.current = d.content || "";
        saved.current = d.content || "";
        setStatus("saved");
      })
      .catch(() => {
        if (cancelled) return;
        setStatus("load-error");
      });
    return () => {
      cancelled = true;
      mounted.current = false;
      window.clearTimeout(timer.current);
      persist(latest.current, true);
    };
  }, [matchKey, persist, loadAttempt]);

  const onChange = (value) => {
    setText(value);
    latest.current = value;
    setStatus("dirty");
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => persist(value), 700);
  };

  const flush = () => {
    window.clearTimeout(timer.current);
    persist(latest.current);
  };

  const notesId = React.useId();
  const statusId = React.useId();
  if (status === "load-error") return <div className="sec-empty" role="alert">
    Couldn't load notes. <button className="link-button" type="button" onClick={() => {
      setStatus("loading");
      setLoadAttempt((attempt) => attempt + 1);
    }}>Retry</button>
  </div>;
  if (text === null) return <div className="sec-empty" role="status">Loading notes…</div>;
  return (
    <>
      <label className="sr-only" htmlFor={notesId}>{label}</label>
      <textarea
        id={notesId}
        className="notes-input"
        aria-describedby={statusId}
        placeholder={placeholder || "Scouting notes for this match — strategy, failure modes, defense assignments…"}
        value={text}
        onChange={(e) => onChange(e.target.value)}
        onBlur={flush}
      />
      <div
        id={statusId}
        className="notes-foot"
        role={status === "error" ? "alert" : "status"}
        aria-live={status === "error" ? "assertive" : "polite"}
        aria-atomic="true"
      >
        {status === "dirty" || status === "saving" ? <span>Saving…</span>
          : status === "error" ? <span className="err">Couldn't save. <button className="link-button" type="button" onClick={flush}>Retry</button></span>
            : <span>Saved</span>}
      </div>
    </>
  );
}

// A source recording that opens at the match start. Native controls keep
// play, scrub, mute and fullscreen standard; it never autoplays.
export function FilmPlayer({ job, label }) {
  const [failed, setFailed] = React.useState(false);
  const start = jobMatchStart(job);
  return (
    <div className="dw-film">
      {failed ? (
        <div className="dw-film-msg">The recording couldn't be loaded. It may still be downloading or use an unsupported codec.</div>
      ) : (
        <video
          src={`/api/jobs/${encodeURIComponent(job.id)}/source-video#t=${start}`}
          controls
          muted
          playsInline
          preload="auto"
          aria-label={label}
          onError={() => setFailed(true)}
        />
      )}
    </div>
  );
}

// ─── Notes from recent matches ───────────────────────────────

// Notes for several matches at once (Today, Plan). Only non-empty notes
// come back; a failed request just leaves that match out.
export function useMatchNotesList(matchKeys) {
  const key = matchKeys.join(",");
  const [state, setState] = React.useState({ key: null, notes: {}, error: false });
  React.useEffect(() => {
    if (!key) return undefined;
    let cancelled = false;
    const keys = key.split(",");
    Promise.allSettled(keys.map((k) => apiGet(`/api/matches/${encodeURIComponent(k)}/notes`)))
      .then((results) => {
        if (cancelled) return;
        const notes = {};
        results.forEach((result, i) => {
          if (result.status === "fulfilled" && result.value?.content?.trim()) notes[keys[i]] = result.value;
        });
        setState({ key, notes, error: results.every((result) => result.status === "rejected") });
      });
    return () => { cancelled = true; };
  }, [key]);
  const current = state.key === key;
  return { loading: Boolean(key) && !current, notes: current ? state.notes : {}, error: current && state.error };
}

// A review crop thumbnail. Zoomable crops toggle to a larger inline height on
// click (no modal); a broken/missing image removes itself.
// Keyed by `src` at each call site, so a changed source remounts and resets
// this local state rather than needing a reset effect.
function CropImg({ src, alt, className, zoomable }) {
  const [hidden, setHidden] = React.useState(false);
  const [big, setBig] = React.useState(false);
  if (hidden) return null;
  return (
    <img
      src={src}
      alt={alt || ""}
      loading="lazy"
      className={`${className}${zoomable && big ? " big" : ""}`}
      role={zoomable ? "button" : undefined}
      tabIndex={zoomable ? 0 : undefined}
      aria-label={zoomable ? `${big ? "Reduce" : "Enlarge"} ${alt || "robot"} crop` : undefined}
      aria-pressed={zoomable ? big : undefined}
      onClick={zoomable ? (e) => { e.stopPropagation(); setBig((b) => !b); } : undefined}
      onKeyDown={zoomable ? (event) => activateRow(event, () => setBig((b) => !b)) : undefined}
      onError={() => setHidden(true)}
    />
  );
}

function IdentitySection({ identity, jobId, open, videoOffset, onSeek, onPayload }) {
  if (!identity) return null;
  const lineup = identity.lineup || [];
  const clusters = identity.clusters || [];
  if (!lineup.length && !clusters.length) return null;
  const pending = clusters.filter((cluster) => cluster.status === "needs_review").length;
  const confirmed = lineup.filter((row) => row.manual_team_key && row.manual_team_key === row.team_key).length;

  return (
    <Section title="Identity" meta={pending ? `${pending} intervals to review` : undefined}>
      {lineup.length > 0 && (
        <details className="review-form" open={open || undefined}>
          <summary>Opening lineup · {confirmed} of {lineup.length} confirmed</summary>
          <OpeningLineupForm identity={identity} jobId={jobId} videoOffset={videoOffset}
            onSeek={onSeek} onPayload={onPayload} />
        </details>
      )}
      <div className="id-review-cta">
        <Link className="btn id-review-btn" to={`/jobs/${jobId}/identity-review`}>
          <Icon name="splitview" size={12} /> {pending ? `Review intervals (${pending})` : "Open interval review"}
        </Link>
      </div>
    </Section>
  );
}

function OpeningLineupForm({ identity, jobId, videoOffset, onSeek, onPayload }) {
  const [edits, setEdits] = React.useState({});
  const [busy, setBusy] = React.useState(false);
  const [message, setMessage] = React.useState(null);
  const { lineup, teams, crops } = identity;
  const assignments = Object.fromEntries(lineup.flatMap((row) => {
    const team = edits[row.segment_id];
    return team && team !== row.manual_team_key && teams[row.alliance]?.includes(team)
      ? [[row.segment_id, team]] : [];
  }));
  const selected = Object.keys(assignments);
  const effective = lineup.flatMap((row) => {
    const team = assignments[row.segment_id] ?? row.manual_team_key;
    return team ? [`${row.alliance}:${team}`] : [];
  });
  const duplicates = new Set(effective).size !== effective.length;
  const hasUnreadSuggestions = lineup.some((row) =>
    row.bumper_read && !row.manual_team_key && edits[row.segment_id] == null);

  function useBumperReads() {
    const reserved = new Set(lineup.map((row) =>
      edits[row.segment_id] || row.manual_team_key).filter(Boolean));
    setEdits((current) => {
      const next = { ...current };
      for (const row of lineup) {
        if (row.manual_team_key || current[row.segment_id] != null) continue;
        const suggestion = row.bumper_read?.team_key;
        // Do not carry an unverified station guess into the OCR selection.
        next[row.segment_id] = suggestion && !reserved.has(suggestion) ? suggestion : "";
      }
      return next;
    });
    setMessage(null);
  }

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setMessage(null);
    try {
      const payload = await apiPut(`/api/jobs/${jobId}/identity/lineup`, { assignments });
      setEdits({});
      setMessage({ text: "Opening assignments saved." });
      onPayload(payload);
    } catch (error) {
      setMessage({ error: true, text: error.message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={save}>
      <p className="help">Check the bumpers before confirming. {lineup.length < 6 && `${6 - lineup.length} ${6 - lineup.length === 1 ? "robot has" : "robots have"} no opening track.`}</p>
      {lineup.some((row) => row.bumper_read) && (
        <button type="button" className="btn" disabled={busy || !hasUnreadSuggestions} onClick={useBumperReads}>
          Use bumper reads
        </button>
      )}
      {lineup.map((row) => {
        const tid = Number(row.track_id.split("_").pop());
        const slot = `${row.alliance === "red" ? "Red" : "Blue"} track ${row.station}`;
        const read = row.bumper_read;
        const team = edits[row.segment_id] ?? row.manual_team_key ?? "";
        const readNumber = read?.team_key.replace(/^frc/, "");
        const crop = crops?.lineup?.[tid];
        const cropFrame = Number(crop?.match(/_f(\d+)\.jpg$/)?.[1]);
        const hasCrop = cropFrame >= row.start_frame && cropFrame <= row.end_frame;
        return (
          <div className="id-lineup" key={row.segment_id}>
            <button type="button" className="icon-btn" aria-label={`Show ${slot} in video`}
              onClick={() => onSeek((read?.video_ts ?? row.video_ts) - videoOffset)}>
              <Icon name="play" size={12} />
            </button>
            {hasCrop && <CropImg key={crop} className="id-crop-lineup" alt={slot}
              src={`/api/jobs/${jobId}/identity/crops/${encodeURIComponent(crop)}`} />}
            <div className="lineup-team">
              <label className="field">
                <span>{slot}</span>
                <select className="input" value={team}
                  disabled={busy || !teams[row.alliance]?.length}
                  onChange={(event) => {
                    const team = event.target.value;
                    setEdits((prev) => ({ ...prev, [row.segment_id]: team }));
                    setMessage(null);
                  }}>
                  <option value="">{row.manual_team_key ? "Keep saved assignment" : "Unconfirmed"}</option>
                  {(teams[row.alliance] || []).map((team) => (
                    <option value={team} key={team}>{team.replace(/^frc/, "")}</option>
                  ))}
                </select>
              </label>
              {read && <p className="help">Bumper read {readNumber}</p>}
            </div>
          </div>
        );
      })}
      {duplicates && <p className="help" role="status">Assign each team to one track.</p>}
      {!teams.red?.length && !teams.blue?.length && <p className="help">Sync the match lineup before assigning teams.</p>}
      {message && <p className="help" role={message.error ? "alert" : "status"}>{message.text}</p>}
      <button className="btn primary" disabled={busy || duplicates || selected.length === 0}>
        {busy ? "Saving…" : "Confirm lineup"}
      </button>
    </form>
  );
}

function MatchStartSection({ job, videoSrc, videoOffset }) {
  const { jobs, refresh } = useData();
  const videoRef = React.useRef(null);
  const [seconds, setSeconds] = React.useState(String(Number(videoOffset.toFixed(3))));
  const [confirm, setConfirm] = React.useState(false);
  const [pending, setPending] = React.useState(null);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  const [detectors, setDetectors] = React.useState([]);
  const [detector, setDetector] = React.useState(job.model);
  const rerun = jobs.find((item) => item.id === pending);
  const waiting = pending && (!rerun || ["queued", "processing"].includes(rerun.status));
  const selectedDetector = detectors.find((item) => item.id === detector)?.id || detectors[0]?.id || detector;

  React.useEffect(() => {
    let current = true;
    apiGet("/api/settings").then((settings) => {
      if (current) setDetectors(settings.model?.detectors || []);
    }).catch(() => {});
    return () => { current = false; };
  }, []);

  async function retrack() {
    setBusy(true);
    setError("");
    try {
      const result = await apiPost(`/api/jobs/${job.id}/retrack`, {
        manual_match_start_seconds: Number(seconds),
        model_id: selectedDetector,
      });
      setPending(result.job_id);
      refresh();
    } catch (error) {
      setError(error.message);
    } finally {
      setBusy(false);
      setConfirm(false);
    }
  }

  return (
    <Section title="Match start" meta={`${videoOffset.toFixed(2)} s · ${job.params.manual_match_start_seconds != null
      ? "manual" : job.params.match_start_video_ts != null ? "detected" : "video start"}`}>
      <details className="review-form">
        <summary>Adjust match start</summary>
        <video ref={videoRef} className="match-start-preview" controls playsInline preload="none" src={videoSrc}
          aria-label="Source video for choosing the match start" />
        <form onSubmit={(event) => { event.preventDefault(); setConfirm(true); }}>
          <label className="field">
            <span>Start time in source video (seconds)</span>
            <input className="input" type="number" min="0" step="any" required value={seconds}
              onChange={(event) => setSeconds(event.target.value)} />
          </label>
          {detectors.length > 1 && (
            <label className="field">
              <span>Detector</span>
              <select className="input" value={selectedDetector} onChange={(event) => setDetector(event.target.value)}>
                {detectors.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}
              </select>
            </label>
          )}
          {selectedDetector !== detector && (
            <p className="help">The original detector is unavailable. This rerun will use {detectors[0]?.name}.</p>
          )}
          <div className="review-form-actions">
            <button className="btn" type="button" onClick={() => {
              const video = videoRef.current;
              if (video?.readyState >= 1) {
                video.pause();
                setSeconds(String(video.currentTime));
                setError("");
              } else setError("Load or play the preview before selecting a frame.");
            }}>Use current frame</button>
            <button className="btn primary" disabled={busy || waiting}>Rerun tracking</button>
          </div>
        </form>
        {pending && <p className="help" role="status">
          {waiting ? "Rerun in progress. " : rerun.status === "complete" ? "Rerun complete. " : "Rerun stopped. "}
          {rerun?.status === "complete"
            ? <Link className="link" to={`/jobs/${pending}/video?lineup=1`}>Review corrected replay</Link>
            : <Link className="link" to={`/jobs/${pending}`}>Open new job</Link>}
          {rerun?.error && <> · {rerun.error}</>}
        </p>}
        {error && <p className="help" role="alert">{error}</p>}
        <ConfirmDialog open={confirm} busy={busy}
          title={`Rerun tracking from ${Number(seconds).toFixed(2)} s?`}
          description="This analyzes the source from the selected time. The new tracks need a fresh lineup confirmation."
          confirmLabel="Rerun tracking" onConfirm={retrack} onCancel={() => setConfirm(false)} />
      </details>
    </Section>
  );
}

function DetectionOverlay({ dets, vw, vh, overlays, teamFor }) {
  return (
    <svg className="overlay" viewBox={`0 0 ${vw} ${vh}`} preserveAspectRatio="xMidYMid meet"
      aria-hidden="true" focusable="false">
      {dets.map((det, i) => {
        const [x1, y1, x2, y2] = det.bbox;
        const color = overlays.alliance
          ? (det.label === "red" ? "rgb(255 70 70 / 0.9)" : det.label === "blue" ? "rgb(50 130 255 / 0.9)" : "rgb(255 180 40 / 0.9)")
          : "rgb(42 181 255 / 0.9)";
        // Prefer the resolved team number from identity segments; fall back to
        // the alliance label when identity has nothing for this detection.
        const labelText = overlays.labels ? (teamFor?.(det) || det.label) : "";
        const tagW = (overlays.labels ? 46 : 0) + (overlays.conf ? 40 : 0);
        return (
          <g key={`${det.label}-${i}`}>
            <rect x={x1} y={y1} width={x2 - x1} height={y2 - y1} fill="none" stroke={color} strokeWidth={2} />
            {tagW > 0 && (
              <>
                <rect x={x1} y={Math.max(0, y1 - 20)} width={tagW + 8} height="20" fill={color} rx="2" />
                <text x={x1 + 4} y={Math.max(0, y1 - 20) + 14} fontFamily="Geist Mono, monospace" fontSize="12" fontWeight="600" fill="white">
                  {labelText}{overlays.labels && overlays.conf ? " " : ""}{overlays.conf ? det.confidence.toFixed(2) : ""}
                </text>
              </>
            )}
          </g>
        );
      })}
    </svg>
  );
}

// ─── Transport (master clock UI) ─────────────────────────────

export function Transport({ t, duration, playing, match, rebuilt, onScrub, onScrubEnd, onTogglePlay, videoTime, step = 5 }) {
  const phase = rebuilt ? rebuiltPhaseAt(t, match) : { id: "replay", name: "REPLAY", remaining: Math.max(0, duration - t) };
  const railRef = React.useRef(null);
  const [scrubbing, setScrubbing] = React.useState(false);

  const seekFromClient = (clientX) => {
    const r = railRef.current.getBoundingClientRect();
    onScrub(Math.min(duration, Math.max(0, ((clientX - r.left) / r.width) * duration)));
  };
  const onPointerDown = (e) => {
    e.preventDefault();
    railRef.current.setPointerCapture(e.pointerId);
    setScrubbing(true);
    seekFromClient(e.clientX);
  };
  const onPointerMove = (e) => { if (scrubbing) seekFromClient(e.clientX); };
  const onPointerUp = (e) => {
    if (railRef.current?.hasPointerCapture(e.pointerId)) railRef.current.releasePointerCapture(e.pointerId);
    if (scrubbing) {
      setScrubbing(false);
      onScrubEnd?.();
    }
  };
  const onTimelineKeyDown = (e) => {
    let next = null;
    if (e.key === "ArrowLeft" || e.key === "ArrowDown") next = t - step;
    if (e.key === "ArrowRight" || e.key === "ArrowUp") next = t + step;
    if (e.key === "PageDown") next = t - 10;
    if (e.key === "PageUp") next = t + 10;
    if (e.key === "Home") next = 0;
    if (e.key === "End") next = duration;
    if (next == null) return;
    e.preventDefault();
    onScrub(Math.min(duration, Math.max(0, next)));
    onScrubEnd?.();
  };

  const pct = (Math.min(t, duration) / duration) * 100;
  const shiftAlliance = (seg) => {
    // An official auto result or a corroborated video read sets the shift order.
    if (!seg.id.startsWith("shift")) return null;
    const at = rebuiltPhaseAt(seg.start, match);
    return at.redActive === true ? "red" : at.blueActive === true ? "blue" : "unknown";
  };
  const currentAlliance = shiftAlliance(phase);
  const context = currentAlliance === "red" ? "Red hub active"
    : currentAlliance === "blue" ? "Blue hub active"
      : currentAlliance === "unknown" ? "Hub order unknown" : "";
  const segments = rebuilt ? REBUILT_CUMULATIVE : [{ id: "replay", start: 0, end: duration, duration }];

  return (
    <div className="rt-tray">
      <div className="rt-head">
        <div className="rt-controls">
          <button type="button" className="rt-btn" onClick={() => { onScrub(Math.max(0, t - step)); onScrubEnd?.(); }} aria-label={`Back ${step} seconds`}>
            <Icon name="rewind" size={12} />
          </button>
          <button type="button" className="rt-btn play" onClick={onTogglePlay} aria-label={playing ? "Pause" : "Play"}
            aria-keyshortcuts="Space K" title={`${playing ? "Pause" : "Play"} (Space or K)`}>
            <span key={playing ? "pause" : "play"} className="rt-glyph"><Icon name={playing ? "pause" : "play"} size={13} /></span>
          </button>
          <button type="button" className="rt-btn" onClick={() => { onScrub(Math.min(duration, t + step)); onScrubEnd?.(); }} aria-label={`Forward ${step} seconds`}>
            <Icon name="ff" size={12} />
          </button>
        </div>

        <div className="rt-clock">
          <span key={phase.id} className="rt-phase">{phase.name}</span>
          <span className="rt-remaining">{fmtTime(phase.remaining)}</span>
        </div>

        <span className="rt-context">{context}</span>
      </div>

      <div
        ref={railRef}
        className={`rt-rail ${scrubbing ? "scrubbing" : ""}`}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onKeyDown={onTimelineKeyDown}
        role="slider"
        tabIndex={0}
        aria-label="Match timeline"
        aria-valuemin={0}
        aria-valuemax={duration}
        aria-valuenow={Math.round(t)}
        aria-valuetext={`${fmtTime(t)} of ${fmtTime(duration)}, ${phase.name.toLowerCase()}`}
      >
        <div className="rt-segs">
          {segments.map((seg) => {
            const state = t >= seg.end ? "past" : t >= seg.start ? "current" : "future";
            return (
              <div
                key={seg.id}
                className={`rt-seg ${seg.id} ${state}`}
                data-alliance={shiftAlliance(seg) || undefined}
                style={{
                  width: `${(seg.duration / duration) * 100}%`,
                  ...(state === "current" ? { "--fill": `${((t - seg.start) / seg.duration) * 100}%` } : null),
                }}
              >
                <span>{seg.label}</span>
              </div>
            );
          })}
          {rebuilt && duration > REBUILT_TIMING.total && (
            <div className={`rt-seg overrun ${t >= REBUILT_TIMING.total ? "current" : "future"}`}
              style={{
                width: `${((duration - REBUILT_TIMING.total) / duration) * 100}%`,
                "--fill": `${Math.max(0, (t - REBUILT_TIMING.total) / (duration - REBUILT_TIMING.total)) * 100}%`,
              }}>
              <span>+</span>
            </div>
          )}
        </div>
        <div className="rt-handle" style={{ left: `${pct}%` }} aria-hidden="true" />
      </div>

      <div className="rt-foot">
        <span className="rt-elapsed">{fmtTime(t)} <span>/ {fmtTime(duration)}</span></span>
        <div className="rt-meta">
          {phase.id === "switch" && phase.nextActive && <span>{phase.nextActive === "red" ? "Red" : "Blue"} opens shift 1</span>}
          {rebuilt && match?.shift_source === "scoreboard" && <span>Shift order from video</span>}
          {videoTime != null && <span>video {fmtTime(videoTime)}</span>}
        </div>
      </div>
    </div>
  );
}
