// src/store.jsx — backend data context + polling hooks
//
// DataProvider polls /api/offline/snapshot and exposes the mapped model via
// useData(). The raw payload is compared between polls so the app only
// re-renders when the backend actually changed. Actions call refresh()
// instead of reloading the page.

import React from "react";
import { toast } from "sonner";
import { apiGet, apiPost } from "./api.js";

// ─── Job status helpers ──────────────────────────────────────

export function normalizeJobStatus(status) {
  const value = String(status || "queued").toLowerCase();
  if (["queued", "queued_for_remote", "pending", "requested"].includes(value)) return "queued";
  if (["processing", "active", "running", "in_progress"].includes(value)) return "processing";
  if (["complete", "completed", "done", "success", "succeeded"].includes(value)) return "complete";
  if (["failed", "error"].includes(value)) return "failed";
  return value;
}

export const isActiveJob = (job) => job.status === "processing" || job.status === "queued";

export const isHistoricalJob = (job) =>
  job.status === "complete" || job.status === "failed" || job.status === "cancelled";

export function hasJobCalibration(job) {
  const value = String(job?.calibration || job?.calibration_id || job?.params?.calibration_id || "").trim().toLowerCase();
  return !!value && !["none", "remote", "null", "undefined", "no top-down", "unpaired"].includes(value);
}

// ─── 2026 "Rebuilt" match timing model ───────────────────────

export const REBUILT_TIMING = {
  total: 163,
  autoEnd: 20,
  segments: [
    { id: "auto", label: "A", name: "AUTO", duration: 20 },
    { id: "switch", label: "S", name: "SWITCH", duration: 3 },
    { id: "transition", label: "T", name: "TRANSITION", duration: 10 },
    { id: "shift1", label: "1", name: "SHIFT 1", duration: 25 },
    { id: "shift2", label: "2", name: "SHIFT 2", duration: 25 },
    { id: "shift3", label: "3", name: "SHIFT 3", duration: 25 },
    { id: "shift4", label: "4", name: "SHIFT 4", duration: 25 },
    { id: "endgame", label: "E", name: "END GAME", duration: 30 },
  ],
};

export const REBUILT_CUMULATIVE = REBUILT_TIMING.segments.reduce((acc, seg) => {
  const start = acc.length ? acc[acc.length - 1].end : 0;
  acc.push({ ...seg, start, end: start + seg.duration });
  return acc;
}, []);

function autoSeedForMatch(m) {
  if (m?.auto_winner === "red" || m?.auto_winner === "blue") return m.auto_winner;
  if (typeof m?.rScore === "number" && typeof m?.bScore === "number") return m.rScore >= m.bScore ? "red" : "blue";
  return "red";
}

export function rebuiltPhaseAt(t, m) {
  const clamped = Math.min(REBUILT_TIMING.total, Math.max(0, t));
  const segment = REBUILT_CUMULATIVE.find((seg) => clamped < seg.end) || REBUILT_CUMULATIVE[REBUILT_CUMULATIVE.length - 1];
  const seed = autoSeedForMatch(m);
  let redActive = false;
  let blueActive = false;
  if (segment.id === "auto" || segment.id === "transition" || segment.id === "endgame") {
    redActive = true;
    blueActive = true;
  } else if (segment.id.startsWith("shift")) {
    const oddShift = segment.id === "shift1" || segment.id === "shift3";
    redActive = seed === "red" ? !oddShift : oddShift;
    blueActive = !redActive;
  }
  return {
    ...segment,
    elapsed: clamped,
    remaining: Math.max(0, segment.end - clamped),
    matchRemaining: Math.max(0, REBUILT_TIMING.total - clamped),
    redActive,
    blueActive,
    seed,
    nextActive: seed === "red" ? "blue" : "red",
  };
}

// Coarse phase for filtering, assuming t=0 is match start.
export function phaseOfT(t) {
  if (t < REBUILT_TIMING.autoEnd) return "auto";
  if (t >= REBUILT_TIMING.total - 30) return "endgame";
  return "teleop";
}

// Whether an alliance is "active" (allowed to score) at time t under the
// 2026 shift model. Used by the active/inactive heatmap sections.
export function allianceActiveAt(t, match, alliance) {
  const phase = rebuiltPhaseAt(t, match);
  return alliance === "red" ? phase.redActive : phase.blueActive;
}

// Last path point at or before time t (paths are ordered by t).
export function pathPointAt(path, t) {
  if (!path || path.length === 0) return null;
  let lo = 0, hi = path.length - 1;
  if (t < path[0].t) return path[0];
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (path[mid].t <= t) lo = mid; else hi = mid - 1;
  }
  return path[lo];
}

// ─── Snapshot → app model mapping ────────────────────────────

const LEVEL_ORDER = { qm: 10, ef: 20, qf: 30, sf: 40, f: 50 };

// Local file paths and long URLs are noise in tables — show just the tail.
function displaySourceName(source) {
  const value = String(source || "");
  if (/^https?:\/\//i.test(value)) return value.replace(/^https?:\/\/(www\.)?/i, "");
  const parts = value.split("/").filter(Boolean);
  if (parts.length <= 1) return value;
  // Keep the parent dir when the filename alone is generic (e.g. source_hq.mp4).
  const tail = parts.slice(-2).join("/");
  return parts.length > 2 ? `…/${tail}` : tail;
}

function parseJson(raw, fallback) {
  if (raw == null) return fallback;
  if (typeof raw !== "string") return raw;
  try { return JSON.parse(raw) ?? fallback; } catch { return fallback; }
}

function formatUnixTime(value) {
  if (!value) return "—";
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value);
  return new Date(n * 1000).toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function labelForMatch(match) {
  if (match.comp_level === "qm") return `Qual ${match.match_number}`;
  if (match.comp_level === "f") return `F ${match.match_number}`;
  return `${(match.comp_level || "").toUpperCase()} ${match.set_number}-${match.match_number}`;
}

export function mapWatchBot(bot) {
  const runner = bot.runner || null;
  return {
    id: bot.watch_bot_id,
    name: bot.name,
    url: bot.stream_url,
    event: bot.event_key,
    status: runner?.state || bot.status || "idle",
    error: runner?.error || null,
    running: !!runner,
    frames_read: runner?.frames_read || 0,
    last_robot_count: runner?.last_robot_count ?? null,
    matches_detected: runner?.matches_detected || 0,
    last_detected: runner?.last_detection_at || bot.last_job_at || null,
    current_job_id: runner?.current_job_id || null,
    jobs: bot.jobs || 0,
    jobs_complete: bot.jobs_complete || 0,
    auto_track: !!bot.auto_track,
  };
}

function mapSnapshot(snapshot) {
  const events = snapshot.events || [];
  const teams = snapshot.teams || [];
  const matches = snapshot.matches || [];
  const jobs = snapshot.jobs || [];
  const calibrations = snapshot.calibrations || [];
  const watchBots = snapshot.watch_bots || [];

  // The snapshot ships alliances as a flat table; group them per match.
  const alliancesByMatch = {};
  for (const row of snapshot.match_alliances || []) {
    (alliancesByMatch[row.match_key] ||= []).push(row);
  }

  const mappedJobs = jobs.map((job) => {
    const id = job.job_id || job.request_id;
    // /api/jobs ships parsed `params`; the offline snapshot ships raw `params_json`
    const params = job.params || parseJson(job.params_json, {});
    const calibrationId = job.calibration_id || params.calibration_id || null;
    const sourcePath = job.source_ref || job.source_url || job.upload_path || id;
    return {
      id,
      request_id: job.request_id,
      watch_bot_id: params.watch_bot_id || null,
      filename: displaySourceName(sourcePath),
      source_path: sourcePath,
      source: job.source_type || job.source || "remote",
      event: job.event_key,
      match: job.match_key || "unpaired",
      calibration: calibrationId || "none",
      calibration_id: calibrationId,
      model: job.model_id || "onnx-local",
      status: normalizeJobStatus(job.status),
      progress: Number(job.progress || 0),
      started: job.started_at || job.created_at || null,
      error: job.error,
      params,
    };
  });

  // A match is "tracked" once a completed job is paired to it.
  const trackedMatchKeys = new Set(
    mappedJobs.filter((j) => j.status === "complete" && j.match !== "unpaired").map((j) => j.match),
  );

  const teamCountsByEvent = {};
  for (const team of teams) {
    if (!team.event_key) continue;
    teamCountsByEvent[team.event_key] = (teamCountsByEvent[team.event_key] || 0) + 1;
  }
  const matchCountsByEvent = {};
  const playedCountsByEvent = {};
  const trackedCountsByEvent = {};
  for (const match of matches) {
    matchCountsByEvent[match.event_key] = (matchCountsByEvent[match.event_key] || 0) + 1;
    if (match.status === "played") playedCountsByEvent[match.event_key] = (playedCountsByEvent[match.event_key] || 0) + 1;
    if (trackedMatchKeys.has(match.match_key)) trackedCountsByEvent[match.event_key] = (trackedCountsByEvent[match.event_key] || 0) + 1;
  }

  const mappedEvents = events.map((event) => ({
    id: event.event_key,
    code: (event.event_key || "").replace(/^\d{4}/, "").toUpperCase() || event.event_key,
    name: event.name,
    city: event.city || "",
    venue: event.venue || "",
    start: event.start_date || "",
    end: event.end_date || event.start_date || "",
    teams: teamCountsByEvent[event.event_key] || 0,
    matches_total: matchCountsByEvent[event.event_key] || 0,
    matches_played: playedCountsByEvent[event.event_key] || 0,
    tracked: trackedCountsByEvent[event.event_key] || 0,
    status: event.status || "unknown",
    official: !!event.official,
  }));

  const mappedTeams = teams.map((team) => ({
    num: Number(team.team_number),
    key: team.team_key,
    name: team.nickname || team.team_key,
    city: [team.city, team.state_prov, team.country].filter(Boolean).join(", "),
  }));

  const allianceTeams = (matchKey, alliance) =>
    (alliancesByMatch[matchKey] || [])
      .filter((row) => row.alliance === alliance)
      .sort((a, b) => a.station - b.station)
      .map((row) => Number(String(row.team_key).replace(/^frc/, "")));

  const mappedMatches = matches
    .slice()
    .sort((a, b) => (
      (LEVEL_ORDER[a.comp_level] ?? 90) - (LEVEL_ORDER[b.comp_level] ?? 90)
      || Number(a.set_number || 0) - Number(b.set_number || 0)
      || Number(a.match_number || 0) - Number(b.match_number || 0)
    ))
    .map((match) => ({
      id: match.match_key,
      event_id: match.event_key,
      key: `${match.comp_level}${match.match_number}`,
      number: Number(match.match_number),
      level: match.comp_level,
      label: labelForMatch(match),
      ts: Number(match.actual_time || match.scheduled_time) || 0,
      time: formatUnixTime(match.actual_time || match.scheduled_time),
      red: allianceTeams(match.match_key, "red"),
      blue: allianceTeams(match.match_key, "blue"),
      rScore: match.red_score,
      bScore: match.blue_score,
      played: match.status === "played",
      tracked: trackedMatchKeys.has(match.match_key),
      has_video: !!match.has_video,
    }));

  const mappedCalibrations = calibrations.map((cal) => {
    // Snapshot rows ship the raw *_json columns; /api/calibrations ships parsed arrays.
    const imagePoints = cal.image_points || parseJson(cal.image_points_json, []);
    const fieldPoints = cal.field_points || parseJson(cal.field_points_json, []);
    return {
      id: cal.calibration_id,
      venue: cal.event_key || "Unassigned event",
      camera: cal.camera_label,
      event_id: cal.event_key,
      points: imagePoints.length,
      image_points: imagePoints,
      field_points: fieldPoints,
      homography: parseJson(cal.homography_json, null),
      rms: cal.rms_error,
      created: cal.created_at || "local",
      verified: !!cal.verified,
      draft: false,
    };
  });

  return {
    events: mappedEvents,
    teams: mappedTeams,
    matches: mappedMatches,
    calibrations: mappedCalibrations,
    jobs: mappedJobs,
    watchBots: watchBots.map(mapWatchBot),
  };
}

const EMPTY = mapSnapshot({});

// ─── Data context ────────────────────────────────────────────

const DataContext = React.createContext(null);

export function DataProvider({ children }) {
  const [state, setState] = React.useState({ loading: true, loaded: false, error: null, data: EMPTY });
  const lastRaw = React.useRef("");

  const load = React.useCallback(async () => {
    try {
      const res = await fetch("/api/offline/snapshot");
      if (!res.ok) throw new Error(`snapshot ${res.status}`);
      const raw = await res.text();
      if (raw === lastRaw.current) {
        setState((prev) => (prev.loading || prev.error ? { ...prev, loading: false, loaded: true, error: null } : prev));
        return;
      }
      lastRaw.current = raw;
      setState({ loading: false, loaded: true, error: null, data: mapSnapshot(JSON.parse(raw)) });
    } catch (error) {
      setState((prev) => ({ ...prev, loading: false, error: error instanceof Error ? error.message : String(error) }));
    }
  }, []);

  React.useEffect(() => {
    load();
    const id = window.setInterval(load, 2000);
    return () => window.clearInterval(id);
  }, [load]);

  const value = React.useMemo(() => {
    const { events, teams, matches, calibrations, jobs, watchBots } = state.data;
    const eventById = new Map(events.map((e) => [e.id, e]));
    const matchById = new Map(matches.map((m) => [m.id, m]));
    const teamByNum = new Map(teams.map((t) => [t.num, t]));
    return {
      events, teams, matches, calibrations, jobs, watchBots,
      loading: state.loading,
      loaded: state.loaded,
      error: state.error,
      refresh: load,
      getEvent: (id) => eventById.get(id),
      getMatch: (id) => matchById.get(id),
      getTeam: (num) => teamByNum.get(Number(num)),
      matchesOf: (eventId) => matches.filter((m) => m.event_id === eventId),
      matchesForTeam: (num) => matches.filter((m) => m.red.includes(Number(num)) || m.blue.includes(Number(num))),
      hasTopDownForMatch: (match) =>
        !!match && jobs.some(
          (job) => job.status === "complete" && (job.match === match.id || job.match === match.key) && hasJobCalibration(job),
        ),
    };
  }, [state, load]);

  return <DataContext.Provider value={value}>{children}</DataContext.Provider>;
}

export function useData() {
  const ctx = React.useContext(DataContext);
  if (!ctx) throw new Error("useData outside DataProvider");
  return ctx;
}

// ─── Robot track data ────────────────────────────────────────
// Field-projected tracks from /api/track-points, shaped into robots:
// { team, label, alliance, station, video_offset, path: [{t, x, y, conf}] }.
// `t` is match-relative (t=0 = match start); video time = t + video_offset.

function shapeTracks(tracks) {
  return (tracks || [])
    .filter((t) => !t.ignored && (t.points || []).length > 0)
    .map((t) => ({
      track_id: t.track_id,
      job_id: t.job_id,
      match_key: t.match_key,
      team: t.team_key ? Number(String(t.team_key).replace(/^frc/, "")) : null,
      label: t.team_key
        ? String(t.team_key).replace(/^frc/, "")
        : `${(t.alliance || "?")[0].toUpperCase()}${t.station || "?"}`,
      alliance: t.alliance,
      station: t.station,
      video_offset: Number(t.video_offset || 0),
      path: (t.points || []).map(([ts, x, y, conf]) => ({ t: ts, x, y, conf })),
    }));
}

export function useRobotTracks(query) {
  const params = query?.jobId
    ? `job_id=${encodeURIComponent(query.jobId)}`
    : query?.matchKey
      ? `match_key=${encodeURIComponent(query.matchKey)}`
      : query?.teamKey
        ? `team_key=${encodeURIComponent(query.teamKey)}`
        : null;
  const [state, setState] = React.useState({ loading: !!params, robots: [] });
  React.useEffect(() => {
    if (!params) {
      setState({ loading: false, robots: [] });
      return undefined;
    }
    let cancelled = false;
    setState({ loading: true, robots: [] });
    apiGet(`/api/track-points?${params}`)
      .then((data) => { if (!cancelled) setState({ loading: false, robots: shapeTracks(data.tracks) }); })
      .catch(() => { if (!cancelled) setState({ loading: false, robots: [] }); });
    return () => { cancelled = true; };
  }, [params]);
  return state;
}

// ─── Detections (per-frame boxes for the video overlay) ─────

export function useDetections(jobId) {
  const [state, setState] = React.useState({ loading: !!jobId, data: null });
  React.useEffect(() => {
    if (!jobId) {
      setState({ loading: false, data: null });
      return undefined;
    }
    let cancelled = false;
    setState({ loading: true, data: null });
    apiGet(`/api/jobs/${encodeURIComponent(jobId)}/detections`)
      .then((data) => { if (!cancelled) setState({ loading: false, data }); })
      .catch(() => { if (!cancelled) setState({ loading: false, data: null }); });
    return () => { cancelled = true; };
  }, [jobId]);
  return state;
}

// Frame with the greatest video_ts <= t (frames are ordered by video_ts).
export function findFrameAtTime(frames, videoTs) {
  if (!frames || frames.length === 0) return null;
  let lo = 0, hi = frames.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (frames[mid].video_ts <= videoTs) lo = mid; else hi = mid - 1;
  }
  return frames[lo];
}

// ─── Watch bots (live runtime state) ─────────────────────────

export async function deployWatchBot({ name, streamUrl, eventKey, autoTrack, settings }) {
  const data = await apiPost("/api/watch-bots", {
    name,
    stream_url: streamUrl,
    event_key: eventKey || null,
    auto_track: autoTrack !== false,
    settings: settings || {},
    start: true,
  });
  if (data.runner_error) throw new Error(data.runner_error);
  return data;
}

export function useWatchBots(intervalMs = 2000) {
  const [state, setState] = React.useState({ loading: true, bots: [] });
  const load = React.useCallback(async () => {
    try {
      const data = await apiGet("/api/watch-bots");
      setState({ loading: false, bots: data.map(mapWatchBot) });
    } catch {
      setState((prev) => ({ ...prev, loading: false }));
    }
  }, []);
  React.useEffect(() => {
    load();
    const id = window.setInterval(load, intervalMs);
    return () => window.clearInterval(id);
  }, [load, intervalMs]);
  return { ...state, refresh: load };
}

// ─── Sync status ─────────────────────────────────────────────

export function useSyncStatus() {
  const [status, setStatus] = React.useState({ loading: true, stale: true, stale_reason: "Checking server freshness" });
  const previousRevision = React.useRef(null);
  const previousPull = React.useRef(null);

  React.useEffect(() => {
    let cancelled = false;
    const check = async () => {
      try {
        const next = await apiGet("/api/sync/status");
        if (cancelled) return;
        setStatus({ ...next, loading: false, reachable: true });
        const revisionChanged = previousRevision.current != null && next.cloud_revision > previousRevision.current;
        const pullChanged = previousPull.current && next.last_pull_at && next.last_pull_at !== previousPull.current;
        if (revisionChanged || pullChanged) {
          toast.success("Pulled fresh server data", { description: `Cloud revision ${next.cloud_revision}` });
        }
        previousRevision.current = next.cloud_revision;
        previousPull.current = next.last_pull_at;
      } catch (error) {
        if (!cancelled) {
          setStatus((prev) => ({
            ...prev,
            loading: false,
            reachable: false,
            stale: true,
            stale_reason: "Cannot reach local backend or sync status",
            last_error: error instanceof Error ? error.message : String(error),
          }));
        }
      }
    };
    check();
    const id = window.setInterval(check, 30000);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, []);

  return status;
}
