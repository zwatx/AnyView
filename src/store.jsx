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
  if (job?.params?.auto_calibration?.main) return true;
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

function normalizeAutoWinner(value) {
  const winner = String(value || "").toLowerCase();
  return winner === "red" || winner === "blue" ? winner : null;
}

function autoSeedForMatch(m) {
  return normalizeAutoWinner(m?.auto_winner);
}

export function rebuiltPhaseAt(t, m) {
  const clamped = Math.min(REBUILT_TIMING.total, Math.max(0, t));
  const segment = REBUILT_CUMULATIVE.find((seg) => clamped < seg.end) || REBUILT_CUMULATIVE[REBUILT_CUMULATIVE.length - 1];
  const seed = autoSeedForMatch(m);
  const firstActive = seed ? (seed === "red" ? "blue" : "red") : normalizeAutoWinner(m?.first_active);
  let redActive = false;
  let blueActive = false;
  if (segment.id === "auto" || segment.id === "transition" || segment.id === "endgame") {
    redActive = true;
    blueActive = true;
  } else if (segment.id.startsWith("shift")) {
    if (firstActive) {
      const oddShift = segment.id === "shift1" || segment.id === "shift3";
      redActive = firstActive === "red" ? oddShift : !oddShift;
      blueActive = !redActive;
    } else {
      // Keep ambiguous samples out of both active and inactive filters.
      redActive = null;
      blueActive = null;
    }
  }
  return {
    ...segment,
    elapsed: clamped,
    remaining: Math.max(0, segment.end - clamped),
    matchRemaining: Math.max(0, REBUILT_TIMING.total - clamped),
    redActive,
    blueActive,
    seed,
    nextActive: firstActive,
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
  if (alliance === "red") return phase.redActive;
  if (alliance === "blue") return phase.blueActive;
  return null;
}

// Last path point at or before time t (paths are ordered by t).
export function pathPointAt(path, t) {
  if (!path || path.length === 0) return null;
  let lo = 0, hi = path.length - 1;
  if (t < path[0].t) return null;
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
    error: runner?.error || bot.last_error || null,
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
  const eventTeams = snapshot.event_teams || [];
  const matches = snapshot.matches || [];
  const jobs = snapshot.jobs || [];
  const calibrations = snapshot.calibrations || [];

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
      source: job.source_type || job.source || "remote",
      event: job.event_key,
      match: job.match_key || "unpaired",
      calibration: calibrationId || (params.auto_calibration?.main ? "Automatic AprilTags" : "none"),
      calibration_id: calibrationId,
      model: job.model_id || "onnx-local",
      status: normalizeJobStatus(job.status),
      progress: Number(job.progress || 0),
      started: job.started_at || job.created_at || null,
      completed: job.completed_at || null,
      error: job.error,
      params,
      has_detections: Number(params.total_detections || 0) > 0,
      has_tracks: !!job.has_tracks,
      has_projection: !!job.has_projection,
    };
  });

  const completePairedJobs = mappedJobs.filter(
    (job) => job.status === "complete" && job.match !== "unpaired",
  );
  const trackedMatchKeys = new Set(
    completePairedJobs.filter((job) => job.has_tracks).map((job) => job.match),
  );
  const detectionMatchKeys = new Set(
    completePairedJobs.filter((job) => job.has_detections).map((job) => job.match),
  );
  const projectionMatchKeys = new Set(
    completePairedJobs.filter((job) => job.has_projection).map((job) => job.match),
  );

  const teamKeysByEvent = {};
  for (const membership of eventTeams) {
    if (!membership.event_key || !membership.team_key) continue;
    (teamKeysByEvent[membership.event_key] ||= new Set()).add(membership.team_key);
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
    teams: teamKeysByEvent[event.event_key]?.size || 0,
    matches_total: matchCountsByEvent[event.event_key] || 0,
    matches_played: playedCountsByEvent[event.event_key] || 0,
    tracked: trackedCountsByEvent[event.event_key] || 0,
    status: event.status || "unknown",
    official: !!event.official,
    followed: !!event.followed,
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
      auto_winner: normalizeAutoWinner(match.auto_winner),
      auto_tied: !!match.auto_tied,
      autoRedScore: match.auto_red_score,
      autoBlueScore: match.auto_blue_score,
      played: match.status === "played",
      tracked: trackedMatchKeys.has(match.match_key),
      has_detections: detectionMatchKeys.has(match.match_key),
      has_projection: projectionMatchKeys.has(match.match_key),
      has_video: !!match.has_video,
    }));

  const mappedCalibrations = calibrations.map((cal) => {
    // Snapshot rows ship the raw *_json columns; /api/calibrations ships parsed arrays.
    const imagePoints = cal.image_points || parseJson(cal.image_points_json, []);
    const fieldPoints = cal.field_points || parseJson(cal.field_points_json, []);
    const projection = parseJson(cal.homography_json, null);
    return {
      id: cal.calibration_id,
      venue: cal.event_key || "Unassigned event",
      camera: cal.camera_label,
      camera_role: projection?.camera_role === "side" ? "side" : "main",
      event_id: cal.event_key,
      points: imagePoints.length,
      image_points: imagePoints,
      field_points: fieldPoints,
      homography: projection?.matrix || projection,
      tag_fit: projection?.tag_fit || null,
      field_x_range: projection?.field_x_range || null,
      section_of_interest: cal.section_of_interest || parseJson(cal.section_of_interest_json, null),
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
  };
}

const EMPTY = mapSnapshot({});

// ─── Data context ────────────────────────────────────────────

const DataContext = React.createContext(null);

function useWatchBotFeed(intervalMs = 2000) {
  const [state, setState] = React.useState({ loading: true, bots: [] });
  const lastRaw = React.useRef(null);
  const inFlight = React.useRef(null);
  const mounted = React.useRef(true);

  const load = React.useCallback(() => {
    if (!mounted.current) return Promise.resolve();
    if (inFlight.current) return inFlight.current.promise;

    const request = { controller: new AbortController(), promise: null };
    request.promise = (async () => {
      try {
        const res = await fetch("/api/watch-bots", { signal: request.controller.signal });
        if (!res.ok) throw new Error(`watch bots ${res.status}`);
        const raw = await res.text();
        if (!mounted.current) return;
        if (raw === lastRaw.current) {
          setState((prev) => (prev.loading ? { ...prev, loading: false } : prev));
          return;
        }
        lastRaw.current = raw;
        const bots = JSON.parse(raw).map(mapWatchBot);
        setState({ loading: false, bots });
      } catch (error) {
        if (error?.name !== "AbortError" && mounted.current) {
          setState((prev) => ({ ...prev, loading: false }));
        }
      } finally {
        if (inFlight.current === request) inFlight.current = null;
      }
    })();
    inFlight.current = request;
    return request.promise;
  }, []);

  React.useEffect(() => {
    mounted.current = true;
    let intervalId = null;
    const stopPolling = () => {
      if (intervalId === null) return;
      window.clearInterval(intervalId);
      intervalId = null;
    };
    const startPolling = () => {
      if (document.hidden || intervalId !== null) return;
      intervalId = window.setInterval(() => { void load(); }, intervalMs);
    };
    const onVisibilityChange = () => {
      if (document.hidden) {
        stopPolling();
      } else {
        void load();
        startPolling();
      }
    };

    if (!document.hidden) {
      void load();
      startPolling();
    }
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      mounted.current = false;
      stopPolling();
      document.removeEventListener("visibilitychange", onVisibilityChange);
      const request = inFlight.current;
      inFlight.current = null;
      request?.controller.abort();
    };
  }, [intervalMs, load]);

  return { ...state, refresh: load };
}

export function DataProvider({ children }) {
  const [state, setState] = React.useState({ loading: true, loaded: false, error: null, data: EMPTY });
  const watchBotFeed = useWatchBotFeed();
  const lastRaw = React.useRef(null);
  const lastEtag = React.useRef("");
  const inFlight = React.useRef(null);
  const mounted = React.useRef(true);

  const load = React.useCallback(() => {
    if (!mounted.current) return Promise.resolve();
    if (inFlight.current) return inFlight.current.promise;

    const request = { controller: new AbortController(), promise: null };
    request.promise = (async () => {
      try {
        const headers = lastEtag.current ? { "If-None-Match": lastEtag.current } : undefined;
        const res = await fetch("/api/offline/snapshot", {
          headers,
          signal: request.controller.signal,
        });
        if (res.status === 304) {
          if (mounted.current) {
            setState((prev) => (prev.loading || prev.error
              ? { ...prev, loading: false, loaded: true, error: null }
              : prev));
          }
          return;
        }
        if (!res.ok) throw new Error(`snapshot ${res.status}`);
        const raw = await res.text();
        if (!mounted.current) return;
        if (raw === lastRaw.current) {
          lastEtag.current = res.headers.get("ETag") || "";
          setState((prev) => (prev.loading || prev.error
            ? { ...prev, loading: false, loaded: true, error: null }
            : prev));
          return;
        }
        const data = mapSnapshot(JSON.parse(raw));
        lastEtag.current = res.headers.get("ETag") || "";
        lastRaw.current = raw;
        setState({ loading: false, loaded: true, error: null, data });
      } catch (error) {
        if (error?.name !== "AbortError" && mounted.current) {
          setState((prev) => ({
            ...prev,
            loading: false,
            error: error instanceof Error ? error.message : String(error),
          }));
        }
      } finally {
        if (inFlight.current === request) inFlight.current = null;
      }
    })();
    inFlight.current = request;
    return request.promise;
  }, []);

  const refresh = React.useCallback(() => {
    const pending = inFlight.current?.promise;
    return pending ? pending.then(() => (mounted.current ? load() : undefined)) : load();
  }, [load]);

  React.useEffect(() => {
    mounted.current = true;
    let intervalId = null;

    const stopPolling = () => {
      if (intervalId === null) return;
      window.clearInterval(intervalId);
      intervalId = null;
    };
    const startPolling = () => {
      if (document.hidden || intervalId !== null) return;
      intervalId = window.setInterval(() => { void load(); }, 2000);
    };
    const onVisibilityChange = () => {
      if (document.hidden) {
        stopPolling();
      } else {
        void load();
        startPolling();
      }
    };

    if (!document.hidden) {
      void load();
      startPolling();
    }
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      mounted.current = false;
      stopPolling();
      document.removeEventListener("visibilitychange", onVisibilityChange);
      const request = inFlight.current;
      inFlight.current = null;
      request?.controller.abort();
    };
  }, [load]);

  const value = React.useMemo(() => {
    const { events, teams, matches, calibrations, jobs } = state.data;
    const watchBots = watchBotFeed.bots;
    const eventById = new Map(events.map((e) => [e.id, e]));
    const matchById = new Map(matches.map((m) => [m.id, m]));
    const teamByNum = new Map(teams.map((t) => [t.num, t]));
    const followedEvents = events.filter((e) => e.followed);
    // Options for event dropdowns: followed events only (the whole season is
    // noise), falling back to all before anything is followed. `currentId`
    // keeps an already-selected unfollowed event choosable.
    const eventChoices = (currentId) => {
      const base = followedEvents.length ? followedEvents : events;
      if (currentId && !base.some((e) => e.id === currentId)) {
        const current = eventById.get(currentId);
        if (current) return [current, ...base];
      }
      return base;
    };
    return {
      events, teams, matches, calibrations, jobs, watchBots,
      followedEvents, eventChoices,
      loading: state.loading,
      loaded: state.loaded,
      error: state.error,
      refresh,
      watchBotsLoading: watchBotFeed.loading,
      refreshWatchBots: watchBotFeed.refresh,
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
  }, [state, refresh, watchBotFeed.bots, watchBotFeed.loading, watchBotFeed.refresh]);

  return <DataContext.Provider value={value}>{children}</DataContext.Provider>;
}

export function useData() {
  const ctx = React.useContext(DataContext);
  if (!ctx) throw new Error("useData outside DataProvider");
  return ctx;
}

// ─── Robot track data ────────────────────────────────────────
// Field-projected tracks from /api/track-points, shaped into robots:
// `id` identifies one resolved identity run; `track_id` remains the physical
// tracker identity used by segment/evidence APIs.
// { id, track_id, team, label, alliance, station, video_offset, path: [{t, x, y, conf}] }.
// `t` is match-relative (t=0 = match start); video time = t + video_offset.

function shapeTracks(tracks) {
  return (tracks || [])
    .filter((t) => !t.ignored && (t.points || []).length > 0)
    .map((t) => ({
      id: t.identity_run_id || t.track_id,
      identity_run_id: t.identity_run_id || null,
      track_id: t.track_id,
      segment_id: t.segment_id || null,
      segment_ids: t.segment_ids || [],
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

function useApiResource(key, url) {
  const [attempt, setAttempt] = React.useState(0);
  const [result, setResult] = React.useState({ key: null, state: "idle", data: null, error: null });
  React.useEffect(() => {
    if (!key) return undefined;
    let cancelled = false;
    apiGet(url)
      .then((data) => {
        if (!cancelled) setResult({ key, state: "ready", data, error: null });
      })
      .catch((error) => {
        if (!cancelled) setResult({
          key,
          state: "error",
          data: null,
          error: error instanceof Error ? error.message : String(error),
        });
      });
    return () => { cancelled = true; };
  }, [key, url, attempt]);
  const retry = React.useCallback(() => {
    setResult((previous) => previous.key === key
      ? { key, state: "loading", data: null, error: null }
      : previous);
    setAttempt((value) => value + 1);
  }, [key]);
  const setData = React.useCallback(
    (data) => setResult({ key, state: "ready", data, error: null }),
    [key],
  );
  const current = result.key === key;
  return {
    loading: Boolean(key && (!current || result.state === "loading")),
    data: current ? result.data : null,
    error: current ? result.error : null,
    retry,
    setData,
  };
}

export function useRobotTracks(query) {
  const params = query?.jobId
    ? `job_id=${encodeURIComponent(query.jobId)}`
    : query?.matchKey
      ? `match_key=${encodeURIComponent(query.matchKey)}`
      : query?.teamKey
        ? `team_key=${encodeURIComponent(query.teamKey)}`
        : null;
  const result = useApiResource(params, params ? `/api/track-points?${params}` : null);
  return { ...result, robots: shapeTracks(result.data?.tracks) };
}

// ─── Detections (per-frame boxes for the video overlay) ─────

export function useDetections(jobId) {
  return useApiResource(
    jobId,
    jobId ? `/api/jobs/${encodeURIComponent(jobId)}/detections` : null,
  );
}

export function useShiftOrder(jobId) {
  return useApiResource(jobId, jobId ? `/api/jobs/${encodeURIComponent(jobId)}/shift-order` : null);
}

// ─── Identity (risk events, segments, evidence for the review UI) ──
// Same shape as useDetections. `setData` lets a pin/dismiss response payload
// replace state in place — the POST returns the refreshed payload, so we swap
// it in without a refetch.

export function useIdentity(jobId) {
  return useApiResource(
    jobId,
    jobId ? `/api/jobs/${encodeURIComponent(jobId)}/identity` : null,
  );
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

export function useWatchBots() {
  const { watchBots, watchBotsLoading, refreshWatchBots } = useData();
  return { loading: watchBotsLoading, bots: watchBots, refresh: refreshWatchBots };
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
