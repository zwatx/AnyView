// src/views/jobs.jsx — jobs table + job detail

import React from "react";
import { toast } from "sonner";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { apiGet, apiPost, apiDelete } from "../api.js";
import { StatusOf, Meter, Empty, Segmented, Section } from "../primitives.jsx";
import { useData, isActiveJob, hasJobCalibration } from "../store.jsx";
import { formatLogTime, normalizeLogLevel, shortMatchKey, formatJobTime } from "../util.js";

const STATUS_FILTERS = ["processing", "queued", "complete", "failed"];

export function JobsView() {
  const data = useData();
  const { query, setQuery, navigate } = useRoute();
  const status = STATUS_FILTERS.includes(query.status) ? query.status : "all";

  const jobs = [...data.jobs].sort((a, b) => {
    // Active first, then most recent.
    const act = Number(isActiveJob(b)) - Number(isActiveJob(a));
    if (act !== 0) return act;
    return String(b.started || "").localeCompare(String(a.started || ""));
  });
  const items = status === "all" ? jobs : jobs.filter((j) => j.status === status);

  return (
    <>
      <div className="view-head">
        <div>
          <h1>Tracking jobs</h1>
          <div className="lede">Each job runs robot detection over one match video</div>
        </div>
        <div className="tail">
          <Link className="btn primary" to="/track">
            <Icon name="plus" size={12} /> Track a match
          </Link>
        </div>
      </div>

      <div className="filterbar">
        <Segmented
          value={status}
          onChange={(v) => setQuery({ status: v === "all" ? null : v })}
          items={[
            { id: "all", label: "All", count: jobs.length },
            ...STATUS_FILTERS.map((s) => ({ id: s, label: s[0].toUpperCase() + s.slice(1), count: jobs.filter((j) => j.status === s).length })),
          ]}
        />
        <span className="grow" />
        <span className="count">{items.length} jobs</span>
      </div>

      <div className="view-body">
        {items.length === 0 ? (
          <Empty
            icon="job"
            title={jobs.length === 0 ? "No jobs yet" : "No jobs match this filter"}
            sub={jobs.length === 0 ? "Track a match to run robot detection over its video." : undefined}
            action={jobs.length === 0 && <Link className="btn primary" to="/track">Track a match</Link>}
          />
        ) : (
          <table className="tbl">
            <thead><tr>
              <th style={{ width: 100 }}>Match</th>
              <th>Source</th>
              <th style={{ width: 110 }}>Status</th>
              <th style={{ width: 150 }}>Progress</th>
              <th style={{ width: 110 }}>Top-down</th>
              <th style={{ width: 130 }}>Started</th>
            </tr></thead>
            <tbody>
              {items.map((j) => (
                <tr key={j.id} className="rowlink" onClick={() => navigate(`/jobs/${j.id}`)}>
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
    if (data.loading) return null;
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
    if (!window.confirm(`Delete ${j.id}?\n\nTracks, identity review data, logs, and generated outputs for this job will be permanently removed.`)) {
      return;
    }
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
            <span className="mono">{j.id}</span>
            <span className="sub">{j.filename}</span>
          </h1>
          <div className="lede">
            <StatusOf status={j.status} />
            <span>Started {formatJobTime(j.started)} · {j.model}</span>
          </div>
        </div>
        <div className="tail">
          {j.status === "queued" && <button className="btn" disabled={!!actionBusy} onClick={() => runJobAction("cancel")}><Icon name="x" size={12} /> {actionBusy === "cancel" ? "Canceling…" : "Cancel"}</button>}
          {j.status === "queued" && <button className="btn primary" disabled={!!actionBusy} onClick={() => runJobAction("retry")}><Icon name="play" size={12} /> {actionBusy === "retry" ? "Starting…" : "Run now"}</button>}
          {j.status === "failed" && <button className="btn primary" disabled={!!actionBusy} onClick={() => runJobAction("retry")}><Icon name="reload" size={12} /> {actionBusy === "retry" ? "Retrying…" : "Retry"}</button>}
          {j.status === "complete" && (
            <Link className="btn primary" to={`/jobs/${j.id}/video`}>
              <Icon name="play" size={12} /> Review
            </Link>
          )}
          <button className="btn danger" disabled={!!actionBusy || isActiveJob(j)} onClick={deleteJob}><Icon name="trash" size={12} /> {actionBusy === "delete" ? "Deleting…" : "Delete"}</button>
        </div>
      </div>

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

      <div className="view-body" style={{ padding: 14 }}>
        <div style={{ display: "grid", gridTemplateColumns: "minmax(0, 1.4fr) minmax(0, 1fr)", gap: 20, alignItems: "start" }}>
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
            </Section>
          </div>

          <div className="col" style={{ gap: 18 }}>
            <Section title="Configuration">
              <div className="kv" style={{ padding: "10px 0 0" }}>
                <span className="k">Source</span><span className="v">{j.source}</span>
                <span className="k">Source path</span><span className="v">{j.filename}</span>
                <span className="k">Match</span><span className="v">{j.match}</span>
                <span className="k">Event</span><span className="v">{data.getEvent(j.event)?.code || "—"}</span>
                <span className="k">Model</span><span className="v">{j.model}</span>
                <span className="k">Calibration</span><span className="v">{hasTopDown ? j.calibration : "no top-down"}</span>
                <span className="k">Working res</span><span className="v">{workingWidth || "native"}px @ {fpsCap || "source"} fps</span>
                <span className="k">Confidence</span><span className="v">{Number(params.confidence ?? 0.5).toFixed(2)}</span>
                <span className="k">Match detect</span><span className="v">{params.detect_match_bounds === false ? "disabled" : "enabled"}</span>
                {j.error && (<><span className="k">Error</span><span className="v" style={{ color: "var(--err)", whiteSpace: "normal" }}>{j.error}</span></>)}
              </div>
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
          </div>
        </div>
      </div>
    </>
  );
}
