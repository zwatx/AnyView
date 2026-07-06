// src/views/review.jsx — match review workspace
//
// One master clock (match-relative t) drives both panes: the video element
// seeks/plays against t + video_offset, the field renders pathPointAt(t).
// When the video is visible it is the clock source (rAF sampling); in
// field-only layouts a timer drives t.

import React from "react";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { Empty, Note, Segmented, Section, ToggleRow, StatusOf } from "../primitives.jsx";
import { FieldSchematic, RobotPip } from "../field.jsx";
import {
  useData, useRobotTracks, useDetections, findFrameAtTime, pathPointAt,
  rebuiltPhaseAt, REBUILT_TIMING, REBUILT_CUMULATIVE,
} from "../store.jsx";
import { fmtTime, shortMatchKey } from "../util.js";
import { ScoreBand } from "./matches.jsx";

export function ReviewView({ matchKey, jobId }) {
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
  const job = jobId
    ? data.jobs.find((x) => x.id === jobId)
    : matchJobs.filter((j) => j.status === "complete").slice(-1)[0];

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
        <ReviewHead match={match} job={null} layout={null} />
        <ScoreBand match={match} />
        <div className="view-body" style={{ padding: 16 }}>{note}</div>
      </>
    );
  }

  return <ReviewWorkspace match={match} job={job} />;
}

function ReviewHead({ match, job, layout, setLayout, options }) {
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
        {options?.length > 1 && setLayout && (
          <Segmented value={layout} onChange={setLayout} items={options} />
        )}
        {match && !match.played && (
          <Link className="btn" to={`/plan?match=${match.id}`}>
            <Icon name="splitview" size={12} /> Plan
          </Link>
        )}
        {match && match.tracked && (
          <Link className="btn" to={`/matches/${match.id}/heatmap`}>
            <Icon name="heatmap" size={12} /> Heatmap
          </Link>
        )}
      </div>
    </div>
  );
}

function ReviewWorkspace({ match, job }) {
  const { query, setQuery } = useRoute();
  const { robots, loading: tracksLoading } = useRobotTracks(job.status === "complete" ? { jobId: job.id } : null);
  const { data: detData, loading: detLoading } = useDetections(job.status === "complete" ? job.id : null);

  const videoSrc = job.status === "complete" ? `/api/jobs/${encodeURIComponent(job.id)}/source-video` : null;
  const [videoError, setVideoError] = React.useState(false);
  React.useEffect(() => setVideoError(false), [videoSrc]);

  const hasField = robots.length > 0;
  const hasVideo = !!videoSrc && !videoError;

  // t=0 is match start; the video usually has pre-match padding.
  const videoOffset = robots[0]?.video_offset ?? detData?.match_start_video_ts ?? 0;

  const duration = React.useMemo(() => {
    const lastTrack = robots.reduce((acc, r) => Math.max(acc, r.path[r.path.length - 1]?.t || 0), 0);
    return Math.max(REBUILT_TIMING.total, Math.ceil(lastTrack));
  }, [robots]);

  const available = [
    hasVideo && hasField && { id: "both", label: "Video + field" },
    hasVideo && { id: "video", label: "Video" },
    hasField && { id: "field", label: "Field" },
  ].filter(Boolean);
  const layout = available.some((o) => o.id === query.layout) ? query.layout : (available[0]?.id || "video");

  // ── master clock ──
  const videoRef = React.useRef(null);
  const [t, setT] = React.useState(() => Math.max(0, Number(query.t) || 0));
  const [playing, setPlaying] = React.useState(false);
  const tRef = React.useRef(t);
  React.useEffect(() => { tRef.current = t; }, [t]);

  const videoVisible = hasVideo && layout !== "field";

  const seek = React.useCallback((next) => {
    const clamped = Math.min(duration, Math.max(0, next));
    setT(clamped);
    const v = videoRef.current;
    if (v && v.readyState >= 1) v.currentTime = clamped + videoOffset;
  }, [duration, videoOffset]);

  // The offset arrives with the track/detection data, usually after the video
  // element has already seeked — re-align once it's known.
  React.useEffect(() => {
    const v = videoRef.current;
    if (v && v.readyState >= 1 && v.paused) v.currentTime = tRef.current + videoOffset;
  }, [videoOffset]);

  // Video drives the clock when visible (rAF sampling for smooth field pips).
  React.useEffect(() => {
    if (!videoVisible) return undefined;
    let raf;
    const tick = () => {
      const v = videoRef.current;
      if (v && !v.paused && !v.seeking) setT(Math.max(0, v.currentTime - videoOffset));
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [videoVisible, videoOffset]);

  // Timer clock for field-only playback.
  React.useEffect(() => {
    if (!playing || videoVisible) return undefined;
    const iv = setInterval(() => setT((x) => (x >= duration ? 0 : x + 0.1)), 100);
    return () => clearInterval(iv);
  }, [playing, videoVisible, duration]);

  const togglePlay = React.useCallback(() => {
    const next = !playing;
    const v = videoRef.current;
    if (v && videoVisible) {
      if (next) {
        // Keep video and clock aligned before resuming.
        if (Math.abs(v.currentTime - (tRef.current + videoOffset)) > 0.3) {
          v.currentTime = tRef.current + videoOffset;
        }
        v.play().catch(() => {});
      } else {
        v.pause();
      }
    }
    if (!next) setQuery({ t: tRef.current > 0.5 ? tRef.current.toFixed(1) : null });
    setPlaying(next);
  }, [playing, videoVisible, videoOffset, setQuery]);

  // ── display state ──
  const [overlays, setOverlays] = React.useState({ boxes: true, labels: true, conf: false, alliance: true });
  const [confMin, setConfMin] = React.useState(0.3);
  const [showTrails, setShowTrails] = React.useState(true);
  const [trailLen, setTrailLen] = React.useState(6);
  const [showLabels, setShowLabels] = React.useState(true);
  const [hidden, setHidden] = React.useState(() => new Set());

  const visibleRobots = robots.filter((r) => !hidden.has(r.track_id));
  const inFrame = visibleRobots
    .map((r) => ({ r, p: pathPointAt(r.path, t) }))
    .filter(({ p }) => p && Math.abs(p.t - t) <= 1.0);
  const meanConf = inFrame.length
    ? inFrame.reduce((s, { p }) => s + (p.conf || 0), 0) / inFrame.length
    : null;

  const videoTime = t + videoOffset;
  const currentFrame = detData ? findFrameAtTime(detData.frames, videoTime) : null;
  const currentDets = currentFrame?.detections || [];
  const visibleDets = currentDets.filter((d) => d.confidence >= confMin);
  const phase = rebuiltPhaseAt(t, match);

  const stageBusy = (tracksLoading || detLoading) && !hasVideo && !hasField;

  return (
    <>
      <ReviewHead match={match} job={job} layout={layout} options={available}
        setLayout={(v) => setQuery({ layout: v === available[0]?.id ? null : v })} />
      {match && <ScoreBand match={match} />}

      <div className="review">
        <div className="review-main">
          <div className={`review-stage ${layout === "both" ? "both" : ""}`}>
            {stageBusy && <Empty title="Loading match data…" />}

            {!stageBusy && job.status !== "complete" && (
              <Note
                title={job.status === "failed" ? "Tracking failed" : "Tracking in progress"}
                detail={job.status === "failed"
                  ? (job.error || "The job failed — retry it from the job page.")
                  : `This match's job is ${job.status}. Video and robot paths appear when it completes.`}
                action={<Link className="btn sm" to={`/jobs/${job.id}`}>Open job</Link>}
              />
            )}

            {videoVisible && (
              <div className="review-pane">
                <div className="review-video">
                  <video
                    ref={videoRef}
                    key={videoSrc}
                    src={videoSrc}
                    preload="auto"
                    muted
                    playsInline
                    onError={() => setVideoError(true)}
                    onLoadedMetadata={(e) => { e.target.currentTime = tRef.current + videoOffset; }}
                    onEnded={() => setPlaying(false)}
                  />
                  {overlays.boxes && visibleDets.length > 0 && (
                    <DetectionOverlay
                      dets={visibleDets}
                      vw={detData?.video_width || 1280}
                      vh={detData?.video_height || 720}
                      overlays={overlays}
                    />
                  )}
                </div>
              </div>
            )}

            {job.status === "complete" && hasField && layout !== "video" && (
              <div className="review-pane">
                <div className="review-field">
                  <FieldSchematic showLabels={showLabels}>
                    {visibleRobots.map((r) => {
                      const cur = pathPointAt(r.path, t);
                      if (!cur) return null;
                      const trail = showTrails
                        ? r.path.filter((p) => p.t >= t - trailLen && p.t <= t)
                        : [];
                      return (
                        <RobotPip
                          key={r.track_id}
                          x={cur.x} y={cur.y}
                          team={r.label} alliance={r.alliance}
                          size={140} showLabel={showLabels} trail={trail}
                          faded={Math.abs(cur.t - t) > 1.5}
                        />
                      );
                    })}
                  </FieldSchematic>
                </div>
              </div>
            )}

            {job.status === "complete" && !hasVideo && !hasField && !tracksLoading && !detLoading && (
              <Note
                title="Nothing to replay"
                detail="This job has no local video and no field-projected tracks. Re-run it with a calibration attached to get the top-down replay."
                action={<Link className="btn sm" to={`/jobs/${job.id}`}>Open job</Link>}
              />
            )}
          </div>

          {job.status === "complete" && (hasVideo || hasField) && (
            <div className="review-transport">
              <Transport
                t={t} duration={duration} playing={playing} match={match}
                onScrub={seek} onScrubEnd={() => setQuery({ t: t > 0.5 ? t.toFixed(1) : null })}
                onTogglePlay={togglePlay}
                videoTime={hasVideo ? videoTime : null}
              />
            </div>
          )}
        </div>

        <div className="review-rail">
          {hasField && (
            <Section title="Robots" meta={`${robots.length}`}>
              <table className="tbl">
                <tbody>
                  {robots.map((r) => {
                    const on = !hidden.has(r.track_id);
                    const cur = pathPointAt(r.path, t);
                    return (
                      <tr
                        key={r.track_id}
                        className="rowlink"
                        style={{ opacity: on ? 1 : 0.4 }}
                        onClick={() => {
                          const n = new Set(hidden);
                          if (n.has(r.track_id)) n.delete(r.track_id); else n.add(r.track_id);
                          setHidden(n);
                        }}
                      >
                        <td style={{ width: 18 }}>
                          <span style={{
                            display: "inline-block", width: 5, height: 16, borderRadius: 1.5,
                            background: r.alliance === "red" ? "var(--red)" : "var(--blue)",
                          }} />
                        </td>
                        <td><span className="mono primary">{r.label}</span></td>
                        <td className="muted" style={{ width: 40 }}>{(r.alliance || "?").charAt(0).toUpperCase()}{r.station || ""}</td>
                        <td style={{ width: 52 }}><span className="mono">{cur ? cur.conf.toFixed(2) : "—"}</span></td>
                        <td style={{ width: 30 }} className="r"><Icon name={on ? "eyeoff" : "reload"} size={11} /></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </Section>
          )}

          {hasVideo && (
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
                    <span className="mono muted" style={{ fontSize: 11 }}>{visibleDets.length}/{currentDets.length} in frame</span>
                  </div>
                  <input type="range" min="0" max="1" step="0.01" value={confMin} onChange={(e) => setConfMin(+e.target.value)} />
                </label>
              </div>
            </Section>
          )}

          {hasField && layout !== "video" && (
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
            <Section title={`At t = ${fmtTime(t)}`}>
              <div className="kv" style={{ padding: "9px 12px" }}>
                <span className="k">Phase</span><span className="v">{phase.name}</span>
                <span className="k">Robots in frame</span><span className="v">{inFrame.length}</span>
                <span className="k">Mean confidence</span><span className="v">{meanConf == null ? "—" : meanConf.toFixed(2)}</span>
                {videoOffset > 0 && (<>
                  <span className="k">Video offset</span><span className="v">+{videoOffset.toFixed(1)}s</span>
                </>)}
              </div>
            </Section>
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

function DetectionOverlay({ dets, vw, vh, overlays }) {
  return (
    <svg className="overlay" viewBox={`0 0 ${vw} ${vh}`} preserveAspectRatio="xMidYMid meet">
      {dets.map((det, i) => {
        const [x1, y1, x2, y2] = det.bbox;
        const color = overlays.alliance
          ? (det.label === "red" ? "rgb(255 70 70 / 0.9)" : det.label === "blue" ? "rgb(50 130 255 / 0.9)" : "rgb(255 180 40 / 0.9)")
          : "rgb(42 181 255 / 0.9)";
        const tagW = (overlays.labels ? 46 : 0) + (overlays.conf ? 40 : 0);
        return (
          <g key={`${det.label}-${i}`}>
            <rect x={x1} y={y1} width={x2 - x1} height={y2 - y1} fill="none" stroke={color} strokeWidth={2} />
            {tagW > 0 && (
              <>
                <rect x={x1} y={Math.max(0, y1 - 20)} width={tagW + 8} height="20" fill={color} rx="2" />
                <text x={x1 + 4} y={Math.max(0, y1 - 20) + 14} fontFamily="Geist Mono, monospace" fontSize="12" fontWeight="600" fill="white">
                  {overlays.labels ? det.label : ""}{overlays.labels && overlays.conf ? " " : ""}{overlays.conf ? det.confidence.toFixed(2) : ""}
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

  return (
    <div className="transport">
      <div className="transport-top">
        <div className={`alliance-status red ${phase.redActive ? "is-active" : ""}`}>
          <span className={`live-dot ${phase.redActive ? "on" : ""}`} />
          <span className="alliance-name">Red</span>
          <span>{phase.redActive ? "active" : phase.id === "switch" ? "set" : "inactive"}</span>
        </div>
        <div className="time-core">
          <span className={`phase-name ${phase.id}`}>{phase.name}</span>
          <span className="clock-main">{fmtTime(phase.remaining)}</span>
          <span className="clock-secondary">t {fmtTime(t)}</span>
        </div>
        <div className={`alliance-status blue ${phase.blueActive ? "is-active" : ""}`}>
          <span className={`live-dot ${phase.blueActive ? "on" : ""}`} />
          <span className="alliance-name">Blue</span>
          <span>{phase.blueActive ? "active" : phase.id === "switch" ? "set" : "inactive"}</span>
        </div>
      </div>

      <div
        ref={railRef}
        className={`phase-rail ${scrubbing ? "scrubbing" : ""}`}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        role="slider"
        aria-label="Match timeline"
        aria-valuemin={0}
        aria-valuemax={duration}
        aria-valuenow={Math.round(t)}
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
          <span>{phase.id === "switch" ? `${phase.nextActive} opens shift 1` : `${phase.matchRemaining.toFixed(0)}s match left`}</span>
          <span>{phase.seed} auto seed</span>
          {videoTime != null && <span>video {fmtTime(videoTime)}</span>}
        </div>
      </div>
    </div>
  );
}
