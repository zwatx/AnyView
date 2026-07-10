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
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { apiGet, apiPut, apiPost } from "../api.js";
import { Empty, Note, Segmented, Section, ToggleRow, StatusOf } from "../primitives.jsx";
import { FieldSchematic, RobotPip, HeatmapLayer, heatmapPeak } from "../field.jsx";
import {
  useData, useRobotTracks, useDetections, useIdentity, findFrameAtTime, pathPointAt,
  rebuiltPhaseAt, REBUILT_TIMING, REBUILT_CUMULATIVE,
} from "../store.jsx";
import { fmtTime, shortMatchKey } from "../util.js";
import { ScoreBand } from "./matches.jsx";
import { PHASE_ITEMS, phasePoints } from "./heatmap.jsx";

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
  // Most recent complete job for the match, sorted explicitly by `started`
  // (ISO strings; lexicographic compare, null-safe) instead of relying on
  // data.jobs array order. Matches the backend's "latest complete job per
  // match" rule in /api/track-points, so re-tracked matches show the new job.
  const job = jobId
    ? data.jobs.find((x) => x.id === jobId)
    : matchJobs
        .filter((j) => j.status === "complete")
        .sort((a, b) => String(b.started || "").localeCompare(String(a.started || "")))[0];

  if (data.loaded && !match && !job) {
    return <Empty title={matchKey ? "Match not found" : "Job not found"} action={<Link className="btn" to={matchKey ? "/matches" : "/jobs"}>Back to list</Link>} />;
  }
  if (!match && !job) return null;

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
        <ScoreBand match={match} />
        <div className="view-body" style={{ padding: 16 }}>{note}</div>
      </>
    );
  }

  return <ReviewWorkspace match={match} job={job} defaultPanels={defaultPanels} />;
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
          {match?.time}
          {job && <>
            <span>·</span>
            <Link className="link" to={`/jobs/${job.id}`}>job {job.id}</Link>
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

function usePlaybackTime(clock) {
  return React.useSyncExternalStore(clock.subscribe, clock.getSnapshot);
}

const FieldReplayPanel = React.memo(function FieldReplayPanel({
  clock, robots, showLabels, showTrails, trailLen,
}) {
  const time = usePlaybackTime(clock);
  return (
    <div className="panel-scroll">
      <FieldSchematic showLabels={showLabels}
        summary={`${robots.length} visible robots plotted at match time ${fmtTime(time)}.`}>
        {robots.map((robot) => {
          const current = pathPointAt(robot.path, time);
          if (!current) return null;
          const trail = showTrails
            ? pathWindow(robot.path, time - trailLen, time)
            : [];
          return (
            <RobotPip
              key={robot.id}
              x={current.x} y={current.y}
              team={robot.label} alliance={robot.alliance}
              size={140} showLabel={showLabels} trail={trail}
              faded={Math.abs(current.t - time) > 1.5}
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
  videoOffset, hasVideo,
}) {
  const time = usePlaybackTime(clock);
  return (
    <Transport
      t={time}
      duration={duration}
      playing={playing}
      match={match}
      onScrub={onScrub}
      onScrubEnd={onScrubEnd}
      onTogglePlay={onTogglePlay}
      videoTime={hasVideo ? time + videoOffset : null}
    />
  );
});

const RobotStatusTable = React.memo(function RobotStatusTable({
  clock, robots, hidden, onToggle,
}) {
  const time = usePlaybackTime(clock);
  return (
    <table className="tbl">
      <tbody>
        {robots.map((robot) => {
          const visible = !hidden.has(robot.id);
          const current = pathPointAt(robot.path, time);
          return (
            <tr
              key={robot.id}
              className="rowlink"
              style={{ opacity: visible ? 1 : 0.4 }}
              onClick={() => onToggle(robot.id)}
            >
              <td style={{ width: 18 }}>
                <span style={{
                  display: "inline-block", width: 5, height: 16, borderRadius: 1.5,
                  background: robot.alliance === "red" ? "var(--red)" : "var(--blue)",
                }} />
              </td>
              <td><span className="mono primary">{robot.label}</span></td>
              <td className="muted" style={{ width: 40 }}>
                {(robot.alliance || "?").charAt(0).toUpperCase()}{robot.station || ""}
              </td>
              <td style={{ width: 52 }}><span className="mono">
                {current ? current.conf.toFixed(2) : "—"}
              </span></td>
              <td style={{ width: 30 }} className="r">
                <Icon name={visible ? "eyeoff" : "reload"} size={11} />
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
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
        <span className="k">Robots in frame</span><span className="v">{inFrame.length}</span>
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
  const tracksRequest = useRobotTracks(job.status === "complete" ? { jobId: job.id } : null);
  const detectionsRequest = useDetections(job.status === "complete" ? job.id : null);
  const identityRequest = useIdentity(job.status === "complete" ? job.id : null);
  const { robots, loading: tracksLoading } = tracksRequest;
  const { data: detData, loading: detLoading } = detectionsRequest;
  const { data: identity, setData: setIdentity } = identityRequest;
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

  // t=0 is match start; the video usually has pre-match padding.
  const videoOffset = robots[0]?.video_offset ?? detData?.match_start_video_ts ?? 0;

  const duration = React.useMemo(() => {
    const lastTrack = robots.reduce((acc, r) => Math.max(acc, r.path[r.path.length - 1]?.t || 0), 0);
    return Math.max(REBUILT_TIMING.total, Math.ceil(lastTrack));
  }, [robots]);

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
  const toggleRobot = React.useCallback((robotId) => {
    setHidden((previous) => {
      const next = new Set(previous);
      if (next.has(robotId)) next.delete(robotId); else next.add(robotId);
      return next;
    });
  }, []);

  const visibleRobots = React.useMemo(
    () => robots.filter((robot) => !hidden.has(robot.id)),
    [robots, hidden],
  );
  // Segments grouped by local track id (suffix of the full track_id), so the
  // overlay can resolve a detection's team at the current frame.
  const segsByTid = React.useMemo(() => {
    const out = {};
    for (const s of identity?.segments || []) {
      const tid = Number(String(s.track_id).split("_").pop());
      (out[tid] ||= []).push(s);
    }
    return out;
  }, [identity]);
  const teamForDetection = React.useCallback((localTid, frameIndex) => {
    if (localTid == null || frameIndex == null) return null;
    const segs = segsByTid[localTid];
    if (!segs) return null;
    const seg = segs.find((s) => frameIndex >= s.start_frame && frameIndex <= s.end_frame);
    return seg?.team_key ? String(seg.team_key).replace(/^frc/, "") : null;
  }, [segsByTid]);

  const heatPhase = PHASE_ITEMS.some((p) => p.id === query.phase) ? query.phase : "all";
  const setHeatPhase = React.useCallback(
    (value) => setQuery({ phase: value === "all" ? null : value }),
    [setQuery],
  );

  const stageBusy = (tracksLoading || detLoading) && !hasVideo && !hasField;
  const complete = job.status === "complete";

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
        />
      );
    }
    if (id === "heatmap") {
      return (
        <HeatmapPanel
          robots={robots}
          loading={tracksLoading}
          match={match}
          phase={heatPhase}
          onPhase={setHeatPhase}
        />
      );
    }
    if (id === "notes") return <NotesPanel key={match.id} matchKey={match.id} />;
    return null;
  };

  return (
    <>
      <ReviewHead
        match={match} job={job}
        tools={complete && (
          <AddPanelMenu blocked={blocked} shown={order} onAdd={(id) => setPanels([...shown, id])} />
        )}
      />
      {match && <ScoreBand match={match} />}

      <div className="review">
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
          <div className={`review-stage n${Math.min(4, Math.max(1, order.length))}`}>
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
                  detail="This job has no local video and no field-projected tracks. Re-run it with a calibration attached to get the top-down replay."
                  action={<Link className="btn sm" to={`/jobs/${job.id}`}>Open job</Link>}
                />
              ) : (
                <Empty
                  icon="splitview"
                  title="No panels on the stage"
                  sub="Use “Add panel” above to bring back video, field replay, heatmap, or notes."
                />
              )
            )}

            {complete && order.map((id) => {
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
                      <button className="icon-btn" title="Remove panel" aria-label={`Remove ${def.label} panel`} onClick={() => setPanels(shown.filter((x) => x !== id))}>
                        <Icon name="x" size={11} />
                      </button>
                    </span>
                  </div>
                  <div className="panel-body">{panelBody(id)}</div>
                </section>
              );
            })}
          </div>

          {complete && (order.includes("video") || order.includes("field")) && (
            <div className="review-transport">
              <ClockTransport
                clock={clock} duration={duration} playing={playing} match={match}
                onScrub={seek} onScrubEnd={commitClockToUrl}
                onTogglePlay={togglePlay}
                videoOffset={videoOffset} hasVideo={hasVideo}
              />
            </div>
          )}
        </div>

        <div className="review-rail">
          {hasField && (
            <Section title="Robots" meta={`${robots.length}`}>
              <RobotStatusTable
                clock={clock}
                robots={robots}
                hidden={hidden}
                onToggle={toggleRobot}
              />
            </Section>
          )}

          <IdentitySection
            identity={identity}
            robots={robots}
            onSeek={seek}
            onPayload={setIdentity}
            jobId={job.id}
          />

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
    </>
  );
}

function AddPanelMenu({ blocked, shown, onAdd }) {
  const [open, setOpen] = React.useState(false);
  const [pos, setPos] = React.useState(null);
  const btnRef = React.useRef(null);
  const popRef = React.useRef(null);

  React.useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => {
      if (!popRef.current?.contains(e.target) && !btnRef.current?.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const items = PANEL_DEFS.filter((d) => !shown.includes(d.id));
  return (
    <>
      <button
        ref={btnRef}
        className="btn"
        disabled={items.length === 0}
        title={items.length === 0 ? "Every panel is already on the stage" : undefined}
        onClick={() => {
          const r = btnRef.current.getBoundingClientRect();
          setPos({ top: r.bottom + 4, left: Math.min(r.left, window.innerWidth - 252) });
          setOpen((o) => !o);
        }}
      >
        <Icon name="plus" size={11} /> Add panel
      </button>
      {open && (
        <div className="pk-pop" ref={popRef} style={{ ...pos, width: 240 }}>
          <div className="pk-list">
            {items.map((d) => (
              <button
                key={d.id}
                type="button"
                className="pk-item"
                disabled={!!blocked[d.id]}
                onClick={() => { onAdd(d.id); setOpen(false); }}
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
        <Segmented value={phase} onChange={onPhase} items={PHASE_ITEMS} />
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

// Per-match scouting notes, autosaved to the local backend.
function NotesPanel({ matchKey }) {
  const [text, setText] = React.useState(null);
  const [status, setStatus] = React.useState("loading");
  const timer = React.useRef(null);
  const latest = React.useRef("");
  const saved = React.useRef("");
  const mounted = React.useRef(true);
  const requestVersion = React.useRef(0);
  const writeQueue = React.useRef(Promise.resolve());

  const persist = React.useCallback((value, silent = false) => {
    const version = ++requestVersion.current;
    if (!silent && mounted.current) setStatus("saving");
    const request = writeQueue.current
      .catch(() => undefined)
      .then(() => apiPut(`/api/matches/${encodeURIComponent(matchKey)}/notes`, { content: value }));
    writeQueue.current = request;
    request
      .then(() => {
        saved.current = value;
        if (mounted.current && version === requestVersion.current) {
          setStatus(latest.current === value ? "saved" : "dirty");
        }
      })
      .catch(() => {
        if (mounted.current && version === requestVersion.current) setStatus("error");
      });
    return request;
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
        setText("");
        setStatus("error");
      });
    return () => {
      cancelled = true;
      mounted.current = false;
      window.clearTimeout(timer.current);
      if (latest.current !== saved.current) void persist(latest.current, true);
    };
  }, [matchKey, persist]);

  const onChange = (value) => {
    setText(value);
    latest.current = value;
    setStatus("dirty");
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => persist(value), 700);
  };

  const flush = () => {
    window.clearTimeout(timer.current);
    if (latest.current !== saved.current) void persist(latest.current);
  };

  if (text === null) return <div className="sec-empty">Loading notes…</div>;
  return (
    <>
      <textarea
        className="notes-input"
        placeholder="Scouting notes for this match — strategy, failure modes, defense assignments…"
        value={text}
        onChange={(e) => onChange(e.target.value)}
        onBlur={flush}
      />
      <div className="notes-foot">
        {status === "dirty" || status === "saving" ? <span>Saving…</span>
          : status === "error" ? <span className="err">Couldn't save — is the backend up?</span>
            : <span>Saved</span>}
      </div>
    </>
  );
}

// Identity review rail: confirm the starting lineup and clear flagged
// identity-risk events. Every pin/dismiss re-solves on the server and returns
// the refreshed payload, which onPayload swaps into state without a refetch.
// A single `busy` flag disables the whole panel while a request is in flight;
// failures are swallowed silently (this view has no toast) and leave the data
// unchanged.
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
      onClick={zoomable ? (e) => { e.stopPropagation(); setBig((b) => !b); } : undefined}
      onError={() => setHidden(true)}
    />
  );
}

function TeamChips({ teams, alliance, current, onPick, busy }) {
  return (
    <span className="id-teams">
      {(teams[alliance] || []).map((key) => (
        <button
          key={key}
          type="button"
          className={`tchip ${key === current ? "on" : ""}`}
          disabled={busy}
          onClick={(event) => { event.stopPropagation(); onPick(key); }}
        >
          {String(key || "").replace(/^frc/, "")}
        </button>
      ))}
    </span>
  );
}

function IdentitySection({ identity, robots, onSeek, onPayload, jobId }) {
  const [busy, setBusy] = React.useState(false);

  const crops = identity?.crops || { lineup: {} };
  const cropSrc = React.useCallback(
    (f) => `/api/jobs/${encodeURIComponent(jobId)}/identity/crops/${encodeURIComponent(f)}`,
    [jobId],
  );

  const run = React.useCallback(async (fn) => {
    setBusy(true);
    try {
      const res = await fn();
      if (res) onPayload(res);
    } catch {
      // leave the current view unchanged on failure — no toast in this view
    } finally {
      setBusy(false);
    }
  }, [onPayload]);

  // Segments grouped by full track_id, ascending by start_frame.
  const segsByTrack = React.useMemo(() => {
    const out = {};
    for (const s of identity?.segments || []) (out[s.track_id] ||= []).push(s);
    for (const list of Object.values(out)) list.sort((a, b) => a.start_frame - b.start_frame);
    return out;
  }, [identity]);

  // Segments carrying non-'prior' (confirmed/manual) evidence — a track with
  // any such segment is already vouched for and drops off the lineup strip.
  const pinnedSegs = React.useMemo(() => {
    const out = new Set();
    for (const e of identity?.evidence || []) if (e.source !== "prior") out.add(e.segment_id);
    return out;
  }, [identity]);

  const teams = identity?.teams || { red: [], blue: [] };
  const clusters = identity?.clusters || [];

  // Robots whose track has no confirmed evidence on any segment.
  const lineup = React.useMemo(() => {
    const out = [];
    const firstRunByTrack = new Map();
    for (const r of robots) {
      const prior = firstRunByTrack.get(r.track_id);
      if (!prior || (r.path[0]?.t ?? Infinity) < (prior.path[0]?.t ?? Infinity)) {
        firstRunByTrack.set(r.track_id, r);
      }
    }
    for (const r of firstRunByTrack.values()) {
      const segs = segsByTrack[r.track_id];
      if (!segs || segs.length === 0) continue;
      if (segs.some((s) => pinnedSegs.has(s.segment_id))) continue;
      out.push({ robot: r, first: segs[0] });
    }
    return out;
  }, [robots, segsByTrack, pinnedSegs]);

  if (!identity) return null;
  if (clusters.length === 0 && lineup.length === 0) return null;

  const pin = (segment_id, team_key) =>
    run(() => apiPost(`/api/jobs/${jobId}/identity/evidence`, { segment_id, team_key, source: "manual" }));

  const needsReview = clusters.filter((c) => c.status === "needs_review").length;
  const autoCount = clusters.filter((c) => c.status === "auto").length;
  const dismissedCount = clusters.filter((c) => c.status === "dismissed").length;
  const meta = needsReview ? `${needsReview} to review` : "all clear";

  return (
    <Section title="Identity" meta={meta}>
      {lineup.length > 0 && (
        <>
          <div className="id-subhead">Confirm lineup</div>
          {lineup.map(({ robot, first }) => {
            const tid = Number(String(robot.track_id).split("_").pop());
            const lineupCrop = crops.lineup?.[tid];
            return (
              <div key={robot.track_id} className="id-lineup" onClick={() => onSeek(0.5)}>
                <span className="sw" style={{ background: robot.alliance === "red" ? "var(--red)" : "var(--blue)" }} />
                <button type="button" className="icon-btn"
                  aria-label={`Seek to lineup for robot ${robot.label}`}
                  onClick={(event) => { event.stopPropagation(); onSeek(0.5); }}>
                  <Icon name="play" size={10} />
                </button>
                {lineupCrop && (
                  <CropImg key={lineupCrop} src={cropSrc(lineupCrop)} alt={`robot ${robot.label}`} className="id-crop-lineup" zoomable={false} />
                )}
                <span className="id-label mono primary">{robot.label}</span>
                <TeamChips
                  teams={teams}
                  alliance={robot.alliance}
                  current={first.team_key}
                  onPick={(key) => pin(first.segment_id, key)}
                  busy={busy}
                />
              </div>
            );
          })}
        </>
      )}

      <div className="id-review-cta">
        <Link className={`btn ${needsReview ? "primary" : ""} id-review-btn`} to={`/jobs/${jobId}/identity-review`}>
          <Icon name="splitview" size={12} />
          {needsReview ? `Review identity (${needsReview})` : "Open identity review"}
        </Link>
        <div className="tbl-note">
          {needsReview} to review · {autoCount} auto · {dismissedCount} dismissed
        </div>
      </div>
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

function allianceStateLabel(active, phaseId) {
  if (phaseId === "switch") return "set";
  if (active === true) return "active";
  if (active === false) return "inactive";
  return "unknown";
}

export function Transport({ t, duration, playing, match, onScrub, onScrubEnd, onTogglePlay, videoTime, step = 5 }) {
  const phase = rebuiltPhaseAt(t, match);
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

  return (
    <div className="transport">
      <div className="transport-top">
        <div className={`alliance-status red ${phase.redActive ? "is-active" : ""}`}>
          <span className={`live-dot ${phase.redActive ? "on" : ""}`} />
          <span className="alliance-name">Red</span>
          <span>{allianceStateLabel(phase.redActive, phase.id)}</span>
        </div>
        <div className="time-core">
          <span className={`phase-name ${phase.id}`}>{phase.name}</span>
          <span className="clock-main">{fmtTime(phase.remaining)}</span>
          <span className="clock-secondary">t {fmtTime(t)}</span>
        </div>
        <div className={`alliance-status blue ${phase.blueActive ? "is-active" : ""}`}>
          <span className={`live-dot ${phase.blueActive ? "on" : ""}`} />
          <span className="alliance-name">Blue</span>
          <span>{allianceStateLabel(phase.blueActive, phase.id)}</span>
        </div>
      </div>

      <div
        ref={railRef}
        className={`phase-rail ${scrubbing ? "scrubbing" : ""}`}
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
        aria-valuetext={`${fmtTime(t)} of ${fmtTime(duration)}`}
      >
        {REBUILT_CUMULATIVE.map((seg) => (
          <div
            key={seg.id}
            className={`phase-seg ${seg.id} ${phase.id === seg.id ? "current" : ""}`}
            style={{ width: `${(seg.duration / duration) * 100}%` }}
          >
            <span>{seg.label}</span>
          </div>
        ))}
        {duration > REBUILT_TIMING.total && (
          <div className="phase-seg overrun" style={{ width: `${((duration - REBUILT_TIMING.total) / duration) * 100}%` }}>
            <span>+</span>
          </div>
        )}
        <div className="playhead" style={{ left: `calc(${(Math.min(t, duration) / duration) * 100}% - 1px)` }} />
      </div>

      <div className="transport-controls">
        <button className="hud-btn" onClick={() => { onScrub(Math.max(0, t - step)); onScrubEnd?.(); }} aria-label={`Back ${step} seconds`}>
          <Icon name="rewind" size={12} />
        </button>
        <button className="hud-btn play" onClick={onTogglePlay} aria-label={playing ? "Pause" : "Play"}>
          <Icon name={playing ? "pause" : "play"} size={13} />
        </button>
        <button className="hud-btn" onClick={() => { onScrub(Math.min(duration, t + step)); onScrubEnd?.(); }} aria-label={`Forward ${step} seconds`}>
          <Icon name="ff" size={12} />
        </button>
        <span className="hud-time">{fmtTime(t)} <span>/ {fmtTime(duration)}</span></span>
        <div className="transport-meta">
          <span>{phase.id === "switch"
            ? (phase.nextActive ? `${phase.nextActive} opens shift 1` : "shift 1 order unknown")
            : `${phase.matchRemaining.toFixed(0)}s match left`}</span>
          <span>{phase.seed ? `${phase.seed} auto seed` : "auto seed unknown"}</span>
          {videoTime != null && <span>video {fmtTime(videoTime)}</span>}
        </div>
      </div>
    </div>
  );
}
