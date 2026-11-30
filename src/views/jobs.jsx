// src/views/jobs.jsx — jobs table + job detail

import React from "react";
import { toast } from "sonner";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { apiGet, apiPost, apiDelete } from "../api.js";
import { StatusOf, Meter, Empty, LoadingState, Segmented, Section, ConfirmDialog, AreaTabs, Note } from "../primitives.jsx";
import { useData, isActiveJob, hasJobCalibration } from "../store.jsx";
import { formatLogTime, normalizeLogLevel, shortMatchKey, formatJobTime } from "../util.js";
import { MatchFlow } from "../flow.jsx";

const STATUS_FILTERS = ["processing", "queued", "complete", "failed"];

export function JobsView() {
  const data = useData();
  const { query, setQuery } = useRoute();
  const status = ["operational", "all", ...STATUS_FILTERS].includes(query.status) ? query.status : "operational";
  const q = (query.q || "").trim().toLowerCase();

  const jobs = [...data.jobs].sort((a, b) => {
    // Active first, then most recent.
    const act = Number(isActiveJob(b)) - Number(isActiveJob(a));
    if (act !== 0) return act;
    return String(b.started || "").localeCompare(String(a.started || ""));
  });
  const statusItems = status === "all"
    ? jobs
    : status === "operational"
      ? jobs.filter((j) => isActiveJob(j) || j.status === "failed")
      : jobs.filter((j) => j.status === status);
  const items = statusItems.filter((j) => !q
    || j.id.toLowerCase().includes(q)
    || j.filename.toLowerCase().includes(q)
    || String(j.match || "").toLowerCase().includes(q)
    || String(data.getEvent(j.event)?.code || "").toLowerCase().includes(q));

  return (
    <>
      <AreaTabs area="analysis" current="jobs" />
      <div className="view-head">
        <div>
          <h1>Analysis jobs</h1>
          <div className="lede">Each job detects and tracks robots in one match video. Open a finished job to confirm identities and review team paths.</div>
        </div>
        <div className="tail">
          <Link className="btn primary" to="/track"><Icon name="plus" size={14} /> New analysis</Link>
        </div>
      </div>

      <div className="filterbar">
        <Segmented
          label="Job status"
          value={status}
          onChange={(v) => setQuery({ status: v === "operational" ? null : v })}
          items={[
            { id: "operational", label: "Needs attention", count: jobs.filter((j) => isActiveJob(j) || j.status === "failed").length },
            { id: "all", label: "All", count: jobs.length },
            ...STATUS_FILTERS.map((s) => ({ id: s, label: s[0].toUpperCase() + s.slice(1), count: jobs.filter((j) => j.status === s).length })),
          ]}
        />
        <input className="input" style={{ width: 230 }} aria-label="Filter analysis jobs" placeholder="Find source, match, event, or job…"
          value={query.q || ""} onChange={(e) => setQuery({ q: e.target.value || null })} />
        <span className="grow" />
        <span className="count">{items.length} jobs</span>
      </div>

      <div className="view-body">
        {items.length === 0 ? (
          <Empty
            icon="job"
            title={jobs.length === 0 ? "No jobs yet" : status === "operational" ? "No jobs need attention" : "No jobs match this filter"}
            sub={jobs.length === 0 ? "Start an analysis to detect and track robots in a match video." : status === "operational" ? "Nothing is queued, processing, or failed." : undefined}
            action={jobs.length > 0 && status === "operational" && <button className="btn" onClick={() => setQuery({ status: "all" })}>View completed jobs</button>}
          />
        ) : (
          <table className="tbl" tabIndex={0} aria-label="Analysis jobs; scroll horizontally for more columns">
            <thead><tr>
              <th style={{ width: 100 }}>Match</th>
              <th>Source</th>
              <th style={{ width: 110 }}>Status</th>
              <th style={{ width: 120 }}>Next step</th>
              <th style={{ width: 150 }}>Progress</th>
              <th style={{ width: 110 }}>Top-down</th>
              <th style={{ width: 130 }}>Started</th>
            </tr></thead>
            <tbody>
              {items.map((j) => (
                <tr key={j.id}>
                  <td><Link className="mono primary" to={`/jobs/${j.id}`} onClick={(e) => e.stopPropagation()}>{shortMatchKey(j.match)}</Link></td>
                  <td>
                    <div className="row" style={{ gap: 6 }}>
                      <Icon name={j.source === "youtube" ? "link" : "upload"} size={12} />
                      <span style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{j.filename}</span>
                    </div>
                    <div className="sub mono">{j.id}</div>
                  </td>
                  <td>
                    <StatusOf status={j.status} />
                    {j.error && <div className="sub" style={{ color: "var(--err)" }}>{j.error}</div>}
                  </td>
                  <td>
                    {j.status === "complete"
                      ? <Link className="link accent" to={`/jobs/${j.id}/video`}>Open replay</Link>
                      : j.status === "failed"
                        ? <Link className="link accent" to={`/jobs/${j.id}`}>Inspect &amp; retry</Link>
                        : <Link className="link" to={`/jobs/${j.id}`}>Monitor job</Link>}
                  </td>
                  <td>
                    <div className="cellbar">
                      <Meter value={j.progress} tone={j.status === "failed" ? "err" : j.status === "complete" ? "ok" : ""} width={70} />
                      <span className="v">{Math.round(j.progress * 100)}%</span>
                    </div>
                  </td>
                  <td>{hasJobCalibration(j) ? <span className="mono muted">{j.calibration}</span> : <span className="dash">—</span>}</td>
                  <td><span className="mono muted">{formatJobTime(j.started)}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </>
  );
}

// ─── Job detail ──────────────────────────────────────────────

export function JobDetailView({ id }) {
  const data = useData();
  const { navigate } = useRoute();
  const j = data.jobs.find((x) => x.id === id);
  const [actionBusy, setActionBusy] = React.useState(null);
  const [confirmDelete, setConfirmDelete] = React.useState(false);
  const [logResult, setLogResult] = React.useState({ jobId: null, state: "loading", logs: [] });
  const [previewFailureFor, setPreviewFailureFor] = React.useState(null);
  const [trackResult, setTrackResult] = React.useState({ jobId: null, state: "loading", tracks: [], error: null });
  const [trackAttempt, setTrackAttempt] = React.useState(0);

  const jobId = j?.id;
  const jobActive = j ? isActiveJob(j) : false;
  const jobStatus = j?.status;
  const runLog = logResult.jobId === jobId ? logResult.logs : [];
  const logState = logResult.jobId === jobId ? logResult.state : "loading";
  const previewKey = `${jobId}:${jobStatus}:${j?.filename || ""}`;
  const previewError = previewFailureFor === previewKey;
  const tracks = trackResult.jobId === jobId ? trackResult.tracks : [];
  const trackState = trackResult.jobId === jobId ? trackResult.state : "loading";
  const tracksLoading = Boolean(jobId && jobStatus === "complete" && trackState === "loading");

  React.useEffect(() => {
    if (!jobId) return undefined;
    let cancelled = false;
    const loadLogs = async () => {
      try {
        const logs = await apiGet(`/api/jobs/${encodeURIComponent(jobId)}/logs`);
        if (!cancelled) {
          setLogResult({ jobId, state: "ready", logs });
        }
      } catch {
        if (!cancelled) setLogResult({ jobId, state: "error", logs: [] });
      }
    };
    loadLogs();
    const interval = jobActive ? window.setInterval(loadLogs, 2500) : null;
    return () => {
      cancelled = true;
      if (interval) window.clearInterval(interval);
    };
  }, [jobId, jobActive]);

  React.useEffect(() => {
    if (!jobId || jobStatus !== "complete") return undefined;
    let cancelled = false;
    apiGet(`/api/jobs/${encodeURIComponent(jobId)}/tracks`)
      .then((d) => { if (!cancelled) setTrackResult({ jobId, state: "ready", tracks: d.tracks || [], error: null }); })
      .catch((error) => {
        if (!cancelled) setTrackResult({
          jobId,
          state: "error",
          tracks: [],
          error: error instanceof Error ? error.message : String(error),
        });
      });
    return () => { cancelled = true; };
  }, [jobId, jobStatus, trackAttempt]);

  if (!j) {
    if (data.loading) return <LoadingState label="Loading job…" />;
    if (data.error && !data.loaded) {
      return (
        <Empty
          icon="warn"
          title="Job unavailable"
          sub="The local backend isn't responding. This page loads the job as soon as it is reachable again."
        />
      );
    }
    return (
      <Empty
        title="Job not found"
        sub="The queue entry is probably still syncing. Head back to jobs and refresh in a moment."
        action={<Link className="btn primary" to="/jobs">Go to jobs</Link>}
      />
    );
  }

  const hasTopDown = hasJobCalibration(j);
  const params = j.params || {};
  const workingWidth = Number(params.max_width || params.working_width || 0);
  const fpsCap = Number(params.max_fps || params.effective_fps || 0);

  const toggleIgnoreTrack = async (trackId) => {
    const track = tracks.find((t) => t.track_id === trackId);
    if (!track) return;
    const action = track.ignored ? "unignore" : "ignore";
    const shortId = trackId.replace(`${j.id}_`, "");
    try {
      await apiPost(`/api/jobs/${encodeURIComponent(j.id)}/tracks/${encodeURIComponent(shortId)}/${action}`);
      setTrackResult((prev) => prev.jobId === jobId ? {
        ...prev,
        tracks: prev.tracks.map((t) => (t.track_id === trackId ? { ...t, ignored: action === "ignore" ? 1 : 0 } : t)),
      } : prev);
      toast.success(`Track #${shortId} ${action === "ignore" ? "ignored" : "restored"}`);
    } catch (error) {
      toast.error(`Could not ${action} track`, { description: error.message });
    }
  };

  const copyRunLog = async () => {
    const text = runLog.map((l) => `${formatLogTime(l.created_at)} ${String(l.level || "info").toUpperCase()} ${l.message}`).join("\n");
    try {
      await navigator.clipboard.writeText(text || "No run log entries yet.");
      toast.success("Run log copied");
    } catch {
      toast.error("Could not copy run log");
    }
  };

  const runJobAction = async (action) => {
    setActionBusy(action);
    try {
      await apiPost(`/api/jobs/${encodeURIComponent(j.id)}/${action}`);
      await data.refresh();
      toast.success(`Job ${action === "retry" ? "queued to run" : `${action}led`}`);
    } catch (error) {
      toast.error(`Could not ${action} job`, { description: String(error.message || error).slice(0, 180) });
    } finally {
      setActionBusy(null);
    }
  };

  const deleteJob = async () => {
    if (isActiveJob(j)) {
      toast.error("Active jobs cannot be deleted", { description: "Cancel or wait for the worker to stop first." });
      return;
    }
    setConfirmDelete(false);
    setActionBusy("delete");
    try {
      await apiDelete(`/api/jobs/${encodeURIComponent(j.id)}`);
      toast.success("Job deleted");
      navigate("/jobs");
      data.refresh();
    } catch (error) {
      setActionBusy(null);
      toast.error("Could not delete job", { description: String(error.message || error).slice(0, 180) });
    }
  };

  const canPreviewVideo = (j.status === "complete" || j.source === "upload" || j.source === "video_path") && !previewError;
  return (
    <>
      <div className="view-head">
        <div>
          <h1>
            <span>{j.filename}</span>
          </h1>
          <div className="lede">
            <StatusOf status={j.status} />
            <span className="mono">{j.id}</span>
            <span>Started {formatJobTime(j.started)} · {j.model}</span>
          </div>
        </div>
        <div className="tail">
          {j.status === "queued" && <button className="btn" disabled={!!actionBusy} onClick={() => runJobAction("cancel")}><Icon name="x" size={12} /> {actionBusy === "cancel" ? "Canceling…" : "Cancel"}</button>}
          {j.status === "queued" && <button className="btn primary" disabled={!!actionBusy} onClick={() => runJobAction("retry")}><Icon name="play" size={12} /> {actionBusy === "retry" ? "Starting…" : "Run now"}</button>}
          {j.status === "failed" && <button className="btn primary" disabled={!!actionBusy} onClick={() => runJobAction("retry")}><Icon name="reload" size={12} /> {actionBusy === "retry" ? "Retrying…" : "Retry"}</button>}
          {j.status === "complete" && (
            <Link className="btn" to={`/track?${new URLSearchParams({ from: j.id, ...(j.event ? { event: j.event } : {}) })}`}>
              <Icon name="reload" size={12} /> Re-analyze
            </Link>
          )}
          {j.status === "complete" && !hasJobCalibration(j) && (
            <Link className="btn" to={`/calibrations/new?job=${encodeURIComponent(j.id)}`}>
              <Icon name="calibrate" size={12} /> Add calibration
            </Link>
          )}
          {j.status === "complete" && (
            <Link className="btn primary" to={`/jobs/${j.id}/video`}>
              <Icon name="play" size={12} /> Open replay
            </Link>
          )}
        </div>
      </div>

      <MatchFlow
        match={data.getMatch(j.match) || data.matches.find((m) => m.key === j.match) || null}
        job={j}
        currentStep="analysis"
      />

      {j.status === "failed" && j.error && (
        <div className="job-error-note" role="alert">
          <Note icon="warn" title="Analysis failed" detail={j.error} />
        </div>
      )}

      <div className="stats">
        <div className="stat"><div className="l">Progress</div><div className="v">{Math.round(j.progress * 100)}<span className="unit">%</span></div></div>
        <div className="stat"><div className="l">Source</div><div className="v" style={{ fontSize: 14 }}>{j.source}</div></div>
        <div className="stat">
          <div className="l">Match</div>
          <div className="v" style={{ fontSize: 14 }}>{shortMatchKey(j.match)}</div>
          <div className="d">{data.getEvent(j.event)?.code || ""}</div>
        </div>
        <div className="stat">
          <div className="l">Top-down</div>
          <div className="v" style={{ fontSize: 14 }}>{hasTopDown ? j.calibration : "none"}</div>
        </div>
      </div>

      <div className="view-body" style={{ padding: "14px var(--gutter)" }}>
        <div className="job-detail-grid">
          <div className="col" style={{ gap: 18 }}>
            <Section title="Source video" meta={j.status === "processing" ? "processing live" : null}>
              <div style={{ padding: "10px 0 0" }}>
                <div className="video-frame">
                  {canPreviewVideo ? (
                    <video
                      key={j.id}
                      src={`/api/jobs/${encodeURIComponent(j.id)}/source-video`}
                      controls
                      preload="metadata"
                      muted
                      onError={() => setPreviewFailureFor(previewKey)}
                    />
                  ) : (
                    <Empty
                      icon="play"
                      title={previewError ? "Video preview unavailable" : "No local video preview"}
                      sub={previewError
                        ? "The video file could not be loaded. It may still be encoding, missing, or using an unsupported codec."
                        : "This job was queued from a remote source. The video appears here once it is available locally."}
                      action={previewError && (
                        <button className="btn sm" onClick={() => setPreviewFailureFor(null)}>Retry preview</button>
                      )}
                    />
                  )}
                </div>
                {isActiveJob(j) && (
                  <div style={{ marginTop: 10 }}>
                    <div className="row">
                      <span className="muted" style={{ fontSize: 11.5 }}>Overall progress</span>
                      <span className="grow" />
                      <span className="mono" style={{ fontSize: 11.5 }}>{Math.round(j.progress * 100)}%</span>
                    </div>
                    <div style={{ height: 5, background: "var(--panel-2)", borderRadius: 3, overflow: "hidden", marginTop: 4 }}>
                      <div style={{ height: "100%", width: `${j.progress * 100}%`, background: "var(--accent)" }} />
                    </div>
                  </div>
                )}
              </div>
            </Section>

            <Section
              title="Run log"
              tail={<button className="btn sm ghost" onClick={copyRunLog}><Icon name="copy" size={11} /> Copy</button>}
            >
              <details className="detail-disclosure">
                <summary>{runLog.length ? `View ${runLog.length} log entries` : "View run log"}</summary>
                <div className="log" style={{ marginTop: 10, maxHeight: 340 }}>
                {runLog.length > 0 ? runLog.map((l, i) => (
                  <div key={`${l.sequence || i}-${l.created_at}`}>
                    <span className="ts">{formatLogTime(l.created_at)}</span>{" "}
                    <span className={`lvl-${normalizeLogLevel(l.level)}`}>{l.message}</span>
                  </div>
                )) : (
                  <div className="muted">
                    {logState === "loading" ? "Loading run log…" : logState === "error" ? "Run log is unavailable for this job." : "No run log entries yet."}
                  </div>
                )}
                </div>
              </details>
            </Section>
          </div>

          <div className="col" style={{ gap: 18 }}>
            <Section title="Configuration">
              <details className="detail-disclosure">
                <summary>View source, model, and inference settings</summary>
                <div className="kv" style={{ padding: "10px 0 0" }}>
                <span className="k">Source</span><span className="v">{j.source}</span>
                <span className="k">Source path</span><span className="v">{j.filename}</span>
                <span className="k">Match</span><span className="v">{j.match}</span>
                <span className="k">Event</span><span className="v">{data.getEvent(j.event)?.code || "—"}</span>
                <span className="k">Model</span><span className="v">{j.model}</span>
                <span className="k">Field mapping</span><span className="v">{hasTopDown ? j.calibration : params.auto_calibration?.reason || "Video only"}</span>
                {(params.side_calibration_ids?.length > 0 || params.auto_calibration?.sides?.length > 0) && <>
                  <span className="k">Side views</span><span className="v">{params.side_calibration_ids?.join(", ") || params.auto_calibration.sides.length}</span>
                  {params.side_fusion && <><span className="k">Side observations</span><span className="v">{params.side_fusion.added} used · {params.side_fusion.duplicates} duplicates skipped</span></>}
                </>}
                <span className="k">Working res</span><span className="v">{workingWidth || "native"}px @ {fpsCap || "source"} fps</span>
                <span className="k">Confidence</span><span className="v">{Number(params.confidence ?? 0.5).toFixed(2)}</span>
                <span className="k">Match detect</span><span className="v">{params.detect_match_bounds === false ? "disabled" : "enabled"}</span>
                </div>
              </details>
            </Section>

            {j.status === "complete" && (
              <Section title="Tracks" meta={`${tracks.filter((t) => !t.ignored).length}/${tracks.length} used`}>
                {tracksLoading ? (
                  <div className="sec-empty">Loading tracks…</div>
                ) : trackState === "error" ? (
                  <div className="sec-empty">
                    Tracks couldn't be loaded. {trackResult.error}{" "}
                    <button className="btn sm" onClick={() => {
                      setTrackResult({ jobId, state: "loading", tracks: [], error: null });
                      setTrackAttempt((value) => value + 1);
                    }}>Retry</button>
                  </div>
                ) : tracks.length === 0 ? (
                  <div className="sec-empty">No tracks found for this job.</div>
                ) : (
                  <table className="tbl">
                    <thead><tr>
                      <th style={{ width: 46 }}>ID</th>
                      <th style={{ width: 74 }}>Alliance</th>
                      <th style={{ width: 70 }}>Frames</th>
                      <th style={{ width: 50 }}>Lost</th>
                      <th style={{ width: 56 }}>Reacq.</th>
                      <th style={{ width: 44 }} />
                    </tr></thead>
                    <tbody>
                      {tracks
                        .slice()
                        .sort((a, b) => (parseInt(a.track_id.split("_").pop(), 10) || 0) - (parseInt(b.track_id.split("_").pop(), 10) || 0))
                        .map((track) => {
                          const shortId = track.track_id.replace(`${j.id}_`, "");
                          const isIgnored = !!track.ignored;
                          const frameSpan = (track.end_frame || 0) - (track.start_frame || 0);
                          const allianceColor = track.alliance === "red" ? "var(--red)" : track.alliance === "blue" ? "var(--blue)" : "var(--text-4)";
                          return (
                            <tr key={track.track_id} style={{ opacity: isIgnored ? 0.4 : 1 }}>
                              <td><span className="mono primary">#{shortId}</span></td>
                              <td>
                                <span className="row" style={{ gap: 5 }}>
                                  <span style={{ display: "inline-block", width: 5, height: 14, borderRadius: 1.5, background: allianceColor }} />
                                  <span>{track.alliance || "—"}</span>
                                </span>
                              </td>
                              <td><span className="mono">{frameSpan.toLocaleString()}</span></td>
                              <td><span className="mono muted">{track.lost_count || 0}</span></td>
                              <td><span className="mono muted">{track.reacquired_count || 0}</span></td>
                              <td className="r">
                                <button
                                  className="icon-btn"
                                  aria-label={isIgnored ? `Restore track ${shortId}` : `Ignore track ${shortId}`}
                                  onClick={() => toggleIgnoreTrack(track.track_id)}
                                  title={isIgnored ? "Restore this track" : "Ignore this track"}
                                >
                                  <Icon name={isIgnored ? "reload" : "eyeoff"} size={11} />
                                </button>
                              </td>
                            </tr>
                          );
                        })}
                    </tbody>
                  </table>
                )}
              </Section>
            )}
            <Section title="Danger zone">
              <div className="danger-zone-row">
                <div>
                  <strong>Delete this analysis job</strong>
                  <p className="help">Permanently removes tracks, identity review data, logs, and generated outputs.</p>
                </div>
                <button className="btn danger" disabled={!!actionBusy || isActiveJob(j)} onClick={() => setConfirmDelete(true)}>
                  <Icon name="trash" size={12} /> Delete job
                </button>
              </div>
            </Section>
          </div>
        </div>
      </div>
      <ConfirmDialog
        open={confirmDelete}
        danger
        busy={actionBusy === "delete"}
        title="Delete this analysis job?"
        description="Tracks, identity review data, logs, and generated outputs will be permanently removed. This cannot be undone."
        confirmLabel="Delete job"
        onCancel={() => setConfirmDelete(false)}
        onConfirm={deleteJob}
      />
    </>
  );
}
