// src/views/identityReview.jsx — full-page identity-review workspace
//
// A dedicated, keyboard-driven page for clearing identity-risk clusters. Each
// cluster is a moment where the tracker may have swapped team numbers between
// robots; the reviewer looks at big before/after crops (and the video / field
// when unsure) and pins the correct team per participating robot — seconds
// each. Every pin/dismiss re-solves on the server and returns the refreshed
// payload, which swaps into state without a refetch. When every participant is
// answered (or a cluster-level action fires) the page auto-advances to the
// next needs_review cluster by rank.
//
// Clock note: cluster.video_ts_* is the video element's clock; the field is
// match-relative (t = video_ts − video_offset).

import React from "react";
import { createPortal } from "react-dom";
import { toast } from "sonner";
import { Link } from "../router.jsx";
import { Icon } from "../icons.jsx";
import { ReplayDockContext } from "../replay-dock.js";
import { apiPost } from "../api.js";
import { LoadingState, Note } from "../primitives.jsx";
import { FieldSchematic, RobotPip } from "../field.jsx";
import { useData, useIdentity, useRobotTracks, pathPointAt } from "../store.jsx";
import { fmtTime } from "../util.js";
import { MatchFlow } from "../flow.jsx";

const teamNum = (key) => String(key || "").replace(/^frc/, "");
const byRank = (a, b) => (a.rank ?? 0) - (b.rank ?? 0);

function parseTids(cluster) {
  if (!cluster) return [];
  if (Array.isArray(cluster.track_ids)) return cluster.track_ids;
  try { return JSON.parse(cluster.track_ids_json || "[]"); } catch { return []; }
}

// A crop thumbnail that toggles between a large and an extra-large inline size
// on click (no modal). Loads eagerly — this page can be reviewed while
// backgrounded, and lazy images never load in a hidden tab. Broken/missing
// sources remove themselves. Keyed by `src` at the call site so a changed
// source remounts and resets local state.
function IdrCrop({ src, alt }) {
  const [gone, setGone] = React.useState(false);
  const [big, setBig] = React.useState(false);
  if (gone) return null;
  return (
    <button
      type="button"
      className="idr-crop-button"
      aria-label={`${big ? "Reduce" : "Enlarge"} ${alt || "robot"} crop`}
      aria-pressed={big}
      onClick={() => setBig((b) => !b)}
    >
      <img
        src={src}
        alt={alt || ""}
        className={`idr-crop${big ? " big" : ""}`}
        onError={() => setGone(true)}
      />
    </button>
  );
}

export function IdentityReviewView({ jobId }) {
  const data = useData();
  const dock = React.useContext(ReplayDockContext);
  const job = data.jobs.find((j) => j.id === jobId);
  const complete = job?.status === "complete";

  const { data: identity, setData: setIdentity, loading: idLoading, error: idError, retry: retryIdentity } =
    useIdentity(complete ? jobId : null);
  const {
    robots,
    loading: tracksLoading,
    error: tracksError,
    retry: retryTracks,
  } = useRobotTracks(complete ? { jobId } : null);

  const [selectedId, setSelectedId] = React.useState(null);
  const [answered, setAnswered] = React.useState(() => new Set());
  const [focusIdx, setFocusIdx] = React.useState(0);
  const [busy, setBusy] = React.useState(false);
  const [failedVideo, setFailedVideo] = React.useState(null);

  const videoRef = React.useRef(null);
  const replayTimer = React.useRef(null);

  const videoOffset = robots[0]?.video_offset ?? 0;
  const teams = identity?.teams || { red: [], blue: [] };
  const crops = identity?.crops || { clusters: {}, lineup: {} };
  const cropSrc = React.useCallback(
    (f) => `/api/jobs/${encodeURIComponent(jobId)}/identity/crops/${encodeURIComponent(f)}`,
    [jobId],
  );

  const clusters = React.useMemo(
    () => (identity?.clusters || []).slice().sort(byRank),
    [identity],
  );
  const needsReview = React.useMemo(
    () => clusters.filter((c) => c.status === "needs_review"),
    [clusters],
  );

  // Selection is derived so we never have to seed it from an effect. Open work
  // advances automatically; resolved/auto/dismissed clusters only open when a
  // reviewer explicitly selects one from the spot-check queue.
  const cluster =
    clusters.find((c) => c.cluster_id === selectedId) || needsReview[0] || null;

  // local track id (1-6) → robot, for labels / alliance.
  const robotByTid = React.useMemo(() => {
    const out = {};
    for (const r of robots) out[Number(String(r.track_id).split("_").pop())] = r;
    return out;
  }, [robots]);

  // Segments grouped by full track_id, ascending by start_frame.
  const segsByTrack = React.useMemo(() => {
    const out = {};
    for (const s of identity?.segments || []) (out[s.track_id] ||= []).push(s);
    for (const list of Object.values(out)) list.sort((a, b) => a.start_frame - b.start_frame);
    return out;
  }, [identity]);

  // The track's post-cluster segment: the one spanning the frame just after the
  // cluster; else the earliest segment starting at/after the cluster; else the
  // track's last segment. This is the pin target for that robot.
  const postClusterSeg = (tid, c) => {
    const segs = segsByTrack[`${jobId}_${tid}`];
    if (!segs || segs.length === 0) return null;
    const f = c.frame_end + 1;
    const spanning = segs.find((s) => f >= s.start_frame && f <= s.end_frame);
    if (spanning) return spanning;
    const after = segs.find((s) => s.start_frame >= c.frame_end);
    return after || segs[segs.length - 1];
  };

  const tids = React.useMemo(() => parseTids(cluster), [cluster]);

  const allianceOf = (tid) =>
    robotByTid[tid]?.alliance || cluster?.alliance || (tid <= 3 ? "red" : "blue");

  // ── mutations ──
  const run = async (fn) => {
    setBusy(true);
    try {
      const res = await fn();
      if (res) setIdentity(res);
      return res;
    } catch (error) {
      toast.error("Could not update identity", {
        description: error instanceof Error ? error.message : String(error),
      });
      return null;
    } finally {
      setBusy(false);
    }
  };

  const selectCluster = (id) => {
    setSelectedId(id);
    setAnswered(new Set());
    setFocusIdx(0);
  };

  // After a mutation, jump to the next open cluster by rank from the fresh
  // payload (the just-resolved cluster is no longer needs_review). None left →
  // the "all clear" state.
  const advanceFrom = (payload) => {
    const open = (payload?.clusters || []).slice().sort(byRank).filter((c) => c.status === "needs_review");
    selectCluster(open[0] ? open[0].cluster_id : null);
  };

  const pin = (segment_id, team_key) =>
    apiPost(`/api/jobs/${jobId}/identity/evidence`, { segment_id, team_key, source: "manual" });

  const answerRobot = async (tid, team_key) => {
    if (busy || !cluster) return;
    const seg = postClusterSeg(tid, cluster);
    if (!seg) {
      toast.error("Could not assign this robot", {
        description: "No identity segment is available at this review point.",
      });
      return;
    }
    const res = await run(() => pin(seg.segment_id, team_key));
    if (!res) return;
    const next = new Set(answered);
    next.add(tid);
    if (next.size >= tids.length) {
      advanceFrom(res);
    } else {
      setAnswered(next);
      // focus the next still-unanswered robot
      for (let i = 1; i <= tids.length; i++) {
        const idx = (focusIdx + i) % tids.length;
        if (!next.has(tids[idx])) { setFocusIdx(idx); break; }
      }
    }
  };

  const looksRight = async () => {
    if (busy || !cluster) return;
    const assignments = tids
      .map((tid) => postClusterSeg(tid, cluster))
      .filter((seg) => seg?.team_key);
    if (assignments.length === 0) {
      toast.error("Could not confirm this cluster", {
        description: "No solved team assignments are available to confirm.",
      });
      return;
    }
    // Keep the page busy for the complete confirmation pass. The backend
    // returns a fresh solved payload after each pin; only the final payload is
    // committed locally, and any failed request leaves this cluster selected.
    const res = await run(async () => {
      let latest = null;
      for (const seg of assignments) latest = await pin(seg.segment_id, seg.team_key);
      return latest;
    });
    if (!res) return;
    advanceFrom(res);
  };

  const cantTell = async () => {
    if (busy || !cluster) return;
    const res = await run(() =>
      apiPost(`/api/jobs/${jobId}/identity/clusters/${cluster.cluster_id}/dismiss`));
    if (!res) return;
    advanceFrom(res);
  };

  const stepCluster = (dir) => {
    if (!cluster) return;
    const idx = clusters.findIndex((c) => c.cluster_id === cluster.cluster_id);
    const nextIdx = idx + dir;
    if (nextIdx >= 0 && nextIdx < clusters.length) selectCluster(clusters[nextIdx].cluster_id);
  };

  // ── video: seek to the cluster start on change; native controls otherwise ──
  const seekToCluster = React.useCallback(() => {
    const v = videoRef.current;
    if (v && cluster && v.readyState >= 1) {
      v.currentTime = Math.max(0, (cluster.video_ts_start ?? 0) - 2);
    }
  }, [cluster]);

  React.useEffect(() => {
    seekToCluster();
    return () => window.clearTimeout(replayTimer.current);
  }, [cluster?.cluster_id, seekToCluster]);

  const replay = () => {
    const v = videoRef.current;
    if (!v || !cluster) return;
    const start = Math.max(0, (cluster.video_ts_start ?? 0) - 2);
    const span = Math.max(0, (cluster.video_ts_end ?? 0) - (cluster.video_ts_start ?? 0));
    v.currentTime = start;
    // On stacked layouts the video sits below the robot cards; bring it up
    // (clear of the dock, via scroll-margin) so Replay is never off screen.
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    v.scrollIntoView({ block: "nearest", behavior: reduce ? "auto" : "smooth" });
    v.play().catch(() => {});
    window.clearTimeout(replayTimer.current);
    replayTimer.current = window.setTimeout(() => { v.pause(); }, (span + 4) * 1000);
  };

  // ── keyboard flow (bag ref keeps the listener stable + never stale) ──
  const bag = React.useRef({});
  React.useEffect(() => {
    bag.current = { cluster, tids, focusIdx, busy, teams, robotByTid, allianceOf, answerRobot, looksRight, cantTell, stepCluster };
  });
  React.useEffect(() => {
    const onKey = (e) => {
      // Browser and OS shortcuts (⌘D bookmark, Ctrl+Backspace, ⌘←) must never
      // pin or dismiss a cluster; only bare keys drive the review.
      if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey) return;
      const t = e.target;
      if (t?.isContentEditable || t?.closest?.(
        'button, a[href], input, textarea, select, summary, video, [role="button"], [role="option"], [role="slider"]',
      )) return;
      const b = bag.current;
      if (!b.cluster) return;
      if (e.key === "ArrowLeft") { e.preventDefault(); b.stepCluster(-1); return; }
      if (e.key === "ArrowRight") { e.preventDefault(); b.stepCluster(1); return; }
      if (e.key === "ArrowDown") {
        if (b.tids.length === 0) return;
        e.preventDefault();
        setFocusIdx((i) => (i + 1) % b.tids.length);
        return;
      }
      if (e.key === "ArrowUp") {
        if (b.tids.length === 0) return;
        e.preventDefault();
        setFocusIdx((i) => (i - 1 + b.tids.length) % b.tids.length);
        return;
      }
      if (b.busy) return;
      if (e.key === "Enter") { e.preventDefault(); b.looksRight(); return; }
      if (e.key === "Backspace" || e.key === "d" || e.key === "D") { e.preventDefault(); b.cantTell(); return; }
      if (e.key === "1" || e.key === "2" || e.key === "3") {
        const tid = b.tids[b.focusIdx];
        if (tid == null) return;
        const cand = (b.teams[b.allianceOf(tid)] || [])[Number(e.key) - 1];
        if (cand) { e.preventDefault(); b.answerRobot(tid, cand); }
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // ── gates ──
  if (data.loaded && !job) {
    return (
      <div className="view-body" style={{ padding: "16px var(--gutter)" }}>
        <h1 className="sr-only">Identity review</h1>
        <Note icon="warn" title="Job not found" detail={`No tracking job ${jobId} in local data.`}
          action={<Link className="btn" to="/jobs">Back to jobs</Link>} />
      </div>
    );
  }
  if (job && !complete) {
    return (
      <div className="view-body" style={{ padding: "16px var(--gutter)" }}>
        <h1 className="sr-only">Identity review</h1>
        <Note
          title={job.status === "failed" ? "Tracking failed" : "Tracking not complete"}
          detail={job.status === "failed"
            ? (job.error || "This job failed — retry it from the job page.")
            : `Job ${job.id} is ${job.status}. Identity review opens once tracking completes.`}
          action={<Link className="btn" to={`/jobs/${jobId}`}>Open job</Link>} />
      </div>
    );
  }
  if (!identity && (idLoading || tracksLoading || !data.loaded)) {
    return <><h1 className="sr-only">Identity review</h1><LoadingState label="Loading identity review…" /></>;
  }
  if (idError || tracksError) {
    return (
      <div className="view-body" style={{ padding: "16px var(--gutter)" }}>
        <h1 className="sr-only">Identity review</h1>
        <Note icon="warn" title="Couldn't load identity review data"
          detail={[idError, tracksError].filter(Boolean).join(" · ")}
          action={<button className="btn" onClick={() => {
            if (idError) retryIdentity();
            if (tracksError) retryTracks();
          }}>Retry</button>} />
      </div>
    );
  }
  if (!identity) {
    return (
      <div className="view-body" style={{ padding: "16px var(--gutter)" }}>
        <h1 className="sr-only">Identity review</h1>
        <Note icon="warn" title="Couldn't load identity data"
          detail="The identity payload for this job failed to load. Is the backend up?"
          action={<Link className="btn" to={`/jobs/${jobId}`}>Open job</Link>} />
      </div>
    );
  }

  const match = job ? data.getMatch(job.match) || data.matches.find((m) => m.key === job.match) || null : null;
  const resolvedCount = clusters.filter((c) => c.status === "resolved").length;
  const dismissedCount = clusters.filter((c) => c.status === "dismissed").length;
  const autoCount = clusters.filter((c) => c.status === "auto").length;
  const reviewedCount = resolvedCount + dismissedCount;
  const reviewPool = needsReview.length + reviewedCount;

  const clusterMatchT = (c) => Math.max(0, (c.video_ts_start ?? 0) - videoOffset);
  const videoSrc = `/api/jobs/${encodeURIComponent(jobId)}/source-video`;
  const videoMissing = failedVideo === videoSrc;

  // field window (match-relative)
  const midT = cluster ? ((cluster.video_ts_start + cluster.video_ts_end) / 2) - videoOffset : 0;
  const winStart = cluster ? cluster.video_ts_start - videoOffset - 5 : 0;
  const winEnd = cluster ? cluster.video_ts_end - videoOffset + 5 : 0;
  const span = cluster
    ? `${fmtTime(clusterMatchT(cluster))}–${fmtTime(Math.max(0, (cluster.video_ts_end ?? 0) - videoOffset))}`
    : "";

  const decisions = cluster && (
    <div className="idr-decide" role="group" aria-label="Interval decision" aria-busy={busy || undefined}>
      <button type="button" className="btn idr-decide-replay" onClick={replay} disabled={videoMissing}
        aria-label={videoMissing ? "Replay unavailable: no source video" : `Replay ${span}`}>
        <Icon name="play" size={12} />Replay
      </button>
      <button type="button" className="btn" disabled={busy} onClick={cantTell}>Can’t tell</button>
      <button type="button" className="btn primary" disabled={busy} onClick={looksRight}>Looks right</button>
    </div>
  );

  return (
    <div className="idr">
      <MatchFlow match={match} job={job} identity={identity} currentStep="identities" />
      <header className="idr-head">
        <h1>
          Identity review
          <span className="idr-head-sub">
            {match ? <Link className="link accent" to={`/matches/${match.id}`}>{match.label}</Link> : jobId}
          </span>
        </h1>
        <span className="idr-progress mono">{reviewedCount} of {reviewPool} reviewed</span>
        <span className="idr-remaining">{needsReview.length} to review</span>
        <Link className="btn sm" to={`/jobs/${jobId}/video?lineup=1`}>Opening lineup</Link>
        <span className="idr-keys mono">
          1/2/3 assign · ↑↓ focus · Enter looks right · D can’t tell · ←→ prev/next
        </span>
      </header>

      {!cluster ? (
        <div className="idr-clear">
          <div className="idr-clear-t">No intervals to review</div>
          <div className="idr-clear-s mono">
            {autoCount} auto-resolved · {resolvedCount} confirmed · {dismissedCount} dismissed
          </div>
          <IdentityNextStep identity={identity} jobId={jobId} match={match} />
          <details className="idr-spotcheck">
            <summary>Spot-check resolved clusters <span className="mono">{clusters.length}</span></summary>
            <QueueTable
              clusters={clusters} cluster={null} onSelect={selectCluster}
              robotByTid={robotByTid} clusterMatchT={clusterMatchT}
            />
          </details>
        </div>
      ) : (
        <>
          <div className="idr-body">
            <div className="idr-left">
              {tids.map((tid, i) => {
                const robot = robotByTid[tid];
                const alliance = allianceOf(tid);
                const seg = postClusterSeg(tid, cluster);
                const pick = seg?.team_key || null;
                const cc = crops.clusters?.[cluster.cluster_id]?.[tid] || {};
                const pre = (cc.pre || []).slice(0, 3);
                const post = (cc.post || []).slice(0, 3);
                const done = answered.has(tid);
                const cands = teams[alliance] || [];
                return (
                  <div
                    key={tid}
                    className={`idr-robot ${i === focusIdx ? "focused" : ""}`}
                    onFocusCapture={() => setFocusIdx(i)}
                  >
                    <div className="idr-robot-hd">
                      <span className="idr-sw" style={{ background: alliance === "red" ? "var(--red)" : "var(--blue)" }} />
                      <span className="idr-robot-label mono">{robot?.label ?? tid}</span>
                      <span className="idr-robot-alliance">{alliance === "red" ? "Red" : "Blue"}</span>
                      <span className="idr-robot-pick mono">
                        {pick ? `solver: ${teamNum(pick)}` : "solver: —"}
                      </span>
                      {done && <span className="idr-answered">answered</span>}
                    </div>

                    {pre.length + post.length === 0 ? (
                      <div className="idr-nocrop">no crops — use the video</div>
                    ) : (
                      <div className="idr-crops">
                        <div className="idr-crop-side">
                          <div className="idr-crop-strip">
                            {pre.length === 0
                              ? <div className="idr-nocrop sm">—</div>
                              : pre.map((f) => <IdrCrop key={f} src={cropSrc(f)} alt={`robot ${robot?.label ?? tid} before identity risk`} />)}
                          </div>
                          <div className="idr-crop-cap">before</div>
                        </div>
                        <div className="idr-crop-div" />
                        <div className="idr-crop-side">
                          <div className="idr-crop-strip">
                            {post.length === 0
                              ? <div className="idr-nocrop sm">—</div>
                              : post.map((f) => <IdrCrop key={f} src={cropSrc(f)} alt={`robot ${robot?.label ?? tid} after identity risk`} />)}
                          </div>
                          <div className="idr-crop-cap">after</div>
                        </div>
                      </div>
                    )}

                    <div className="idr-teams">
                      {cands.map((key, ci) => (
                        <button
                          key={key}
                          type="button"
                          className={`idr-team-btn ${key === pick ? "pick" : ""} ${done && key === pick ? "answered" : ""}`}
                          disabled={busy}
                          onClick={(e) => { e.stopPropagation(); setFocusIdx(i); if (seg) answerRobot(tid, key); }}
                        >
                          <span className="idr-team-key">{ci + 1}</span>
                          <span className="mono">{teamNum(key)}</span>
                        </button>
                      ))}
                      {cands.length === 0 && <span className="idr-nocrop sm">no candidates</span>}
                    </div>
                  </div>
                );
              })}

              {/* One decision row. It rides in the floating dock above the
                  page tabs (like the replay transport) so it stays in reach
                  however far the cards scroll; inline only without a dock. */}
              {dock ? createPortal(decisions, dock) : decisions}
            </div>

            <div className="idr-right">
              {videoMissing ? (
                <div className="idr-nofield">Source video unavailable — compare the crops and the field.</div>
              ) : (
                <div className="idr-video">
                  <video
                    ref={videoRef}
                    key={videoSrc}
                    src={videoSrc}
                    preload="metadata"
                    muted
                    playsInline
                    controls
                    onLoadedMetadata={seekToCluster}
                    onError={() => setFailedVideo(videoSrc)}
                  />
                </div>
              )}

              {robots.length > 0 ? (
                <FieldSchematic showLabels={false}
                  summary={`${tids.length} robots involved in this identity review window around ${midT.toFixed(1)} seconds.`}>
                  {robots.map((r) => {
                    const lid = Number(String(r.track_id).split("_").pop());
                    const part = tids.includes(lid);
                    const cur = pathPointAt(r.path, midT);
                    if (!cur) return null;
                    const trail = part ? r.path.filter((p) => p.t >= winStart && p.t <= winEnd) : [];
                    return (
                      <RobotPip
                        key={r.id}
                        x={cur.x} y={cur.y}
                        team={r.label} alliance={r.alliance}
                        size={140} showLabel={part} trail={trail} faded={!part}
                      />
                    );
                  })}
                </FieldSchematic>
              ) : (
                <div className="idr-nofield">No field-projected tracks — use the video.</div>
              )}

              <div className="idr-meta mono">
                <span>{span}</span>
                <span>risk {(cluster.risk ?? 0).toFixed(2)}</span>
                {Number.isFinite(cluster.impact) && <span>affects ~{Math.round(cluster.impact)}s</span>}
                {cluster.margin != null && <span>margin {Number(cluster.margin).toFixed(2)}</span>}
                <span className="idr-meta-rank">rank {cluster.rank ?? "—"}</span>
              </div>
            </div>
          </div>

          <QueueTable
            clusters={clusters} cluster={cluster} onSelect={selectCluster}
            robotByTid={robotByTid} clusterMatchT={clusterMatchT}
          />
        </>
      )}
    </div>
  );
}

function QueueTable({ clusters, cluster, onSelect, robotByTid, clusterMatchT }) {
  return (
    <div className="idr-queue">
      <table className="tbl">
        <thead>
          <tr>
            <th style={{ width: 48 }}>Rank</th>
            <th style={{ width: 76 }}>Time</th>
            <th style={{ width: 64 }}>Alliance</th>
            <th>Robots</th>
            <th style={{ width: 80 }} className="r">Impact</th>
            <th style={{ width: 96 }}>Status</th>
          </tr>
        </thead>
        <tbody>
          {clusters.map((c) => {
            const tids = parseTids(c);
            const muted = c.status === "resolved" || c.status === "dismissed" || c.status === "auto";
            return (
              <tr
                key={c.cluster_id}
                className={cluster && c.cluster_id === cluster.cluster_id ? "selected" : ""}
                style={muted ? { opacity: 0.5 } : undefined}
              >
                <td>
                  <button
                    type="button"
                    className="idr-rank-btn mono"
                    aria-label={`Open identity cluster rank ${c.rank ?? "unknown"}`}
                    aria-current={cluster && c.cluster_id === cluster.cluster_id ? "true" : undefined}
                    onClick={(event) => { event.stopPropagation(); onSelect(c.cluster_id); }}
                  >
                    {c.rank ?? "—"}
                  </button>
                </td>
                <td><span className="mono">{fmtTime(clusterMatchT(c))}</span></td>
                <td>
                  <span className="idr-sw" style={{ background: c.alliance === "red" ? "var(--red)" : "var(--blue)", marginRight: 6 }} />
                  {c.alliance === "red" ? "Red" : "Blue"}
                </td>
                <td className="mono">{tids.map((t) => robotByTid[t]?.label ?? t).join(", ")}</td>
                <td className="r"><span className="mono">{Number.isFinite(c.impact) ? `${Math.round(c.impact)}s` : "—"}</span></td>
                <td>{c.status === "needs_review" ? "needs review" : c.status}</td>
              </tr>
            );
          })}
          {clusters.length === 0 && (
            <tr><td colSpan={6} className="tbl-note">No identity clusters for this job.</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

// After the interval queue is clear: send the scout to whatever still blocks
// trustworthy team paths (the opening lineup), or on to the paths themselves.
function IdentityNextStep({ identity, jobId, match }) {
  const lineup = identity.lineup || [];
  const confirmed = lineup.filter((row) => row.manual_team_key && row.manual_team_key === row.team_key).length;
  if (lineup.length && confirmed < lineup.length) {
    return (
      <div className="idr-next">
        <p>The opening lineup is not confirmed yet, so team names on these paths are still suggestions.</p>
        <Link className="btn primary" to={`/jobs/${jobId}/video?lineup=1`}>
          Confirm opening lineup · {confirmed} of {lineup.length}
        </Link>
      </div>
    );
  }
  const teams = match ? [...match.red.map((n) => [n, "red"]), ...match.blue.map((n) => [n, "blue"])] : [];
  return (
    <div className="idr-next">
      <p>{lineup.length
        ? "Identities are confirmed. Team paths from this match are ready."
        : "There are no opening tracks to confirm the lineup."}</p>
      <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
        <Link className="btn primary" to={match ? `/matches/${match.id}` : `/jobs/${jobId}/video`}>Open match replay</Link>
        {teams.map(([num, alliance]) => (
          <Link key={num} className={`btn team-auto-link ${alliance}`} to={`/teams/${num}/autos`}>{num} autos</Link>
        ))}
      </div>
    </div>
  );
}
