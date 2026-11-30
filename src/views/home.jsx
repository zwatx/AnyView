// src/views/home.jsx — Today
//
// A dashboard for the focus event. The event strip partitions its matches
// into disjoint states; the left stack is the work in order (your next
// match with its strategy notes, matches waiting for analysis, what is up
// next, what was just analyzed); the right stack is what to look at (the
// latest recording with its teleop map, recent match notes) and the
// analysis queue across every event, which says so.
//
// Every count on this page is the length of the list it links to: the bar
// partitions the event's matches into disjoint states, and the work list
// renders exactly the failed / ready / analyzing partitions.

import React from "react";
import { Icon } from "../icons.jsx";
import { Link } from "../router.jsx";
import { AllianceRow, ScoreCell, StatusOf, Meter, LoadingState } from "../primitives.jsx";
import { FieldSchematic, HeatmapLayer, heatmapPeak } from "../field.jsx";
import { useData, useRobotTracks, isActiveJob, hasJobCalibration } from "../store.jsx";
import { useMyTeam, setMyTeam } from "../team.js";
import { shortMatchKey, formatJobTime } from "../util.js";
import { phasePoints } from "./heatmap.jsx";
import { MatchNotes, FilmPlayer, latestCompleteJob, useMatchNotesList } from "./review.jsx";
import "../dashboard-workspace.css";

const byLatestEvent = (a, b) =>
  String(b.start || "").localeCompare(String(a.start || ""))
  || String(b.end || "").localeCompare(String(a.end || ""))
  || String(a.code || "").localeCompare(String(b.code || ""));

const byLatestMatch = (a, b) =>
  Number(b.ts || 0) - Number(a.ts || 0)
  || String(b.id || "").localeCompare(String(a.id || ""));

// Unscheduled matches (ts 0) keep the store's level/number order at the end.
const bySchedule = (a, b) => (a.ts || Infinity) - (b.ts || Infinity);

// Schedules normally arrive pre-formatted; ISO strings get a short local form.
const whenLabel = (time) => {
  if (!time || !/^\d{4}-\d\d-\d\dT/.test(time)) return time || null;
  const d = new Date(time);
  return Number.isNaN(d.getTime()) ? time : d.toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" });
};

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

const WORK_LIMIT = 12;

export function HomeView() {
  const data = useData();
  const myTeam = useMyTeam();
  const { events, matches, jobs, watchBots } = data;

  // The overview focuses on followed events; the rest of the season is noise.
  const focusPool = data.followedEvents.length ? data.followedEvents : events;
  const focusEventsByRecency = [...focusPool].sort(byLatestEvent);
  const live = focusEventsByRecency.find((e) => e.status === "live");
  const focusEvent = live
    || focusEventsByRecency.find((e) => e.matches_played > 0)
    || focusEventsByRecency[0];

  const setup = buildSetupSteps(data);
  const setupDone = setup.every((s) => s.done || s.optional);

  if (events.length === 0) {
    return (
      <>
        <div className="view-head td-head">
          <div>
            <h1>Today</h1>
            <div className="lede">Nothing synced yet. These steps take you from an empty install to verified team paths.</div>
          </div>
        </div>
        <div className="view-body">
          <div className="td">
            <SetupChecklist steps={setup} />
          </div>
        </div>
      </>
    );
  }

  const state = focusEvent ? partitionEvent(data, focusEvent) : null;
  const focusIds = new Set(focusPool.map((e) => e.id));
  const recentResults = matches
    .filter((m) => m.played && m.tracked && focusIds.has(m.event_id))
    .sort(byLatestMatch)
    .slice(0, 6);
  const activeJobs = jobs.filter(isActiveJob);
  const recentJobs = jobs.filter((j) => !isActiveJob(j)).slice(0, 5);
  const ev = focusEvent ? encodeURIComponent(focusEvent.id) : "";

  return (
    <>
      <div className="view-head td-head">
        <div className="td-ident">
          <h1>
            {focusEvent ? focusEvent.name : "Today"}
            {focusEvent && <span className="td-code mono">{focusEvent.code}</span>}
          </h1>
          {focusEvent && (
            <div className="lede">
              {live ? <span className="td-live"><span className="live-mark" aria-hidden="true" />Live now</span> : <span>{data.followedEvents.length ? "Latest followed event" : "Latest synced event"}</span>}
              {focusEvent.city && <span>{focusEvent.city}</span>}
              <span className="td-links">
                <Link className="link" to={`/events/${ev}`}>Schedule</Link>
                <Link className="link" to={`/events/${ev}/teams`}>Teams</Link>
              </span>
            </div>
          )}
        </div>
        <div className="tail">
          <Link className="btn" to="/plan"><Icon name="splitview" size={12} /> Plan a match</Link>
          <Link className="btn primary" to="/track"><Icon name="plus" size={12} /> New analysis</Link>
        </div>
      </div>

      <div className="view-body">
        <div className="dash">
          {!setupDone && <div className="dw-tile"><SetupChecklist steps={setup} /></div>}

          {focusEvent && <Pipeline event={focusEvent} state={state} />}

          <div className="dash-grid">
            <div className="dash-col">
              <NextMatch myTeam={myTeam} />
              {focusEvent && <WorkQueue event={focusEvent} state={state} myTeam={myTeam} />}
              {focusEvent && state.upcoming.length > 0 && (
                <UpNext event={focusEvent} upcoming={state.upcoming} myTeam={myTeam} />
              )}
              {recentResults.length > 0 && (
                <section className="dw-tile dash-recent" aria-labelledby="td-recent">
                  <header className="dw-head">
                    <h2 id="td-recent">Recently analyzed</h2>
                    <span className="meta">replay, lineup and team paths</span>
                    <span className="tail"><Link className="link" to="/matches?tracked=1">All analyzed</Link></span>
                  </header>
                  <MatchRows
                    label="Recently analyzed matches"
                    matches={recentResults}
                    myTeam={myTeam}
                    sub={(m) => data.getEvent(m.event_id)?.code}
                    action={(m) => <Link className="btn sm" to={`/matches/${m.id}`} aria-label={`Replay ${m.label}`}>Replay</Link>}
                  />
                </section>
              )}
            </div>
            <div className="dash-col">
              <LatestFilm matches={recentResults} />
              <RecentNotes matches={recentResults} />
              <OpsTile activeJobs={activeJobs} recentJobs={recentJobs} watchBots={watchBots} />
            </div>
          </div>
        </div>
      </div>
    </>
  );
}

// ─── Operations: analysis queue, watchers, finished jobs ────

function OpsTile({ activeJobs, recentJobs, watchBots }) {
  const data = useData();
  const jobRow = (j, to, tail) => (
    <li key={j.id}>
      <Link className="td-li" to={to}>
        <span className="td-li-main">
          <span className="mono td-li-t">{j.match === "unpaired" ? j.id : shortMatchKey(j.match)}</span>
          <span className="td-li-s mono">{data.getEvent(j.event)?.code || "unpaired"}</span>
        </span>
        <span className="td-li-tail">{tail}</span>
      </Link>
    </li>
  );
  return (
    <section className="dw-tile dash-ops" aria-labelledby="td-queue">
      <header className="dw-head">
        <h2 id="td-queue">Analysis</h2>
        <span className="meta">{activeJobs.length ? `${plural(activeJobs.length, "job")} running · all events` : "idle · all events"}</span>
        <span className="tail"><Link className="link" to="/jobs">Jobs</Link></span>
      </header>
      {activeJobs.length > 0 && (
        <ul className="td-list" aria-label="Running and queued analysis">
          {activeJobs.slice(0, 6).map((j) => jobRow(j, `/jobs/${j.id}`, (
            <>
              <StatusOf status={j.status} />
              <Meter value={j.progress} width={48} />
              <span className="mono td-pct">{Math.round(j.progress * 100)}%</span>
            </>
          )))}
        </ul>
      )}
      {watchBots.length > 0 && (
        <ul className="td-list" aria-label="Stream watchers">
          {watchBots.slice(0, 3).map((b) => (
            <li key={b.id}>
              <Link className="td-li" to="/watchers">
                <span className="td-li-main">
                  <span className="td-li-t">{b.name}</span>
                  <span className="td-li-s mono">{b.jobs_complete}/{b.jobs} captured</span>
                </span>
                <span className="td-li-tail"><StatusOf status={b.status} /></span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {recentJobs.length > 0 ? (
        <ul className="td-list" aria-label="Finished recently">
          {recentJobs.map((j) => jobRow(j, j.status === "complete" ? `/jobs/${j.id}/video` : `/jobs/${j.id}`, (
            <>
              <StatusOf status={j.status} />
              <span className="mono td-when">{formatJobTime(j.started)}</span>
            </>
          )))}
        </ul>
      ) : activeJobs.length === 0 && (
        <p className="dw-empty">Nothing queued, running or finished yet.</p>
      )}
    </section>
  );
}

// ─── Latest film: the newest analyzed recording and its teleop map ──

function LatestFilm({ matches }) {
  const data = useData();
  const [index, setIndex] = React.useState(0);
  const match = matches[Math.min(index, matches.length - 1)] || null;
  const job = match ? latestCompleteJob(data.jobs, match) : null;
  const tracks = useRobotTracks(job?.has_projection ? { jobId: job.id } : null);
  const [red, blue] = React.useMemo(() => {
    const side = (alliance) => phasePoints(tracks.robots.filter((r) => r.alliance === alliance), "teleop", data.getMatch);
    return [side("red"), side("blue")];
  }, [tracks.robots, data.getMatch]);
  const peak = Math.max(heatmapPeak(red), heatmapPeak(blue));

  if (!match) {
    return (
      <section className="dw-tile dash-film" aria-labelledby="td-film">
        <header className="dw-head"><h2 id="td-film">Latest replay</h2></header>
        <p className="dw-empty">
          No analyzed matches at followed events yet. <Link className="link" to="/track">Analyze a match</Link> to
          see its video and teleop positions here.
        </p>
      </section>
    );
  }

  const ev = data.getEvent(match.event_id);
  const played = match.rScore != null && match.bScore != null;
  return (
    <section className="dw-tile dash-film" aria-labelledby="td-film">
      <header className="dw-head">
        <h2 id="td-film">Latest replay</h2>
        <span className="meta mono">{match.label} · {ev?.code}</span>
        {matches.length > 1 && (
          <span className="tail">
            <button type="button" className="link-button" disabled={index === 0}
              onClick={() => setIndex((i) => Math.max(0, i - 1))}>Newer</button>
            <button type="button" className="link-button" disabled={index >= matches.length - 1}
              onClick={() => setIndex((i) => Math.min(matches.length - 1, i + 1))}>Older</button>
          </span>
        )}
      </header>
      {job ? <FilmPlayer key={job.id} job={job} label={`${match.label} recording`} /> : (
        <div className="dw-film"><div className="dw-film-msg">No local recording for this match.</div></div>
      )}
      <div className="df-meta">
        {played && (
          <span className="df-score" aria-label={`Red ${match.rScore}, blue ${match.bScore}`}>
            <span className="r">{match.rScore}</span><span className="sep">–</span><span className="b">{match.bScore}</span>
          </span>
        )}
        <span className="df-teams">{match.red.join(" ")} <span aria-hidden="true">·</span> {match.blue.join(" ")}</span>
        <span className="grow" />
        <Link className="btn sm" to={`/matches/${match.id}`}>Open replay</Link>
      </div>
      <div className="dw-map">
        <p className="dw-map-cap">
          Teleop positions
          <span className="meta">{tracks.loading ? "loading…" : red.length + blue.length ? `${(red.length + blue.length).toLocaleString()} samples` : ""}</span>
        </p>
        {!job?.has_projection ? (
          <div className="dw-map-empty">No field positions for this recording.</div>
        ) : tracks.error ? (
          <div className="dw-map-empty">Positions couldn't be loaded. <button type="button" className="link-button" onClick={tracks.retry}>Retry</button></div>
        ) : tracks.loading ? (
          <div className="dw-map-empty">Loading positions…</div>
        ) : (
          <FieldSchematic showLabels={false} summary={`Teleop heatmap for ${match.label}: ${red.length} red and ${blue.length} blue samples.`}>
            <HeatmapLayer points={red} alliance="red" domainMax={peak} />
            <HeatmapLayer points={blue} alliance="blue" domainMax={peak} />
          </FieldSchematic>
        )}
      </div>
    </section>
  );
}

function RecentNotes({ matches }) {
  const data = useData();
  const { loading, notes, error } = useMatchNotesList(matches.map((m) => m.id));
  const withNotes = matches.filter((m) => notes[m.id]);
  return (
    <section className="dw-tile dash-notes" aria-labelledby="td-notes">
      <header className="dw-head">
        <h2 id="td-notes">Match notes</h2>
        <span className="meta">recently analyzed</span>
      </header>
      {loading ? (
        <p className="dw-empty" role="status">Loading notes…</p>
      ) : error ? (
        <p className="dw-empty">Notes couldn't be loaded from the backend.</p>
      ) : withNotes.length === 0 ? (
        <p className="dw-empty">
          No notes on recent matches yet. Write them in a replay's notes panel or in the{" "}
          <Link className="link" to="/plan">planner</Link>; they show up here.
        </p>
      ) : (
        <ul className="dw-note-list">
          {withNotes.map((m) => (
            <li key={m.id}>
              <Link className="dw-note" to={`/matches/${m.id}?panels=video,notes`}>
                <span className="dw-note-m">{m.label}</span>
                <span className="dw-note-ev">{data.getEvent(m.event_id)?.code}</span>
                <span className="dw-note-text">{notes[m.id].content.trim()}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

// ─── Event partition ─────────────────────────────────────────
// Each of the event's matches lands in exactly one state. A match with a
// queued or processing job is "analyzing", never "ready", so it can't be
// offered for a second analysis while the first is still running.

function partitionEvent(data, event) {
  const eventMatches = data.matchesOf(event.id);
  const eventJobs = data.jobs.filter((j) => j.event === event.id);
  const activeJob = new Map();
  const failedJob = new Map();
  for (const j of eventJobs) {
    if (isActiveJob(j) && !activeJob.has(j.match)) activeJob.set(j.match, j);
    // Jobs arrive newest first; the latest failure is the one to retry.
    if (j.status === "failed" && !failedJob.has(j.match)) failedJob.set(j.match, j);
  }
  const jobFor = (map, m) => map.get(m.id) || map.get(m.key);
  const out = { analyzed: [], analyzing: [], failed: [], ready: [], upcoming: [] };
  for (const m of eventMatches) {
    if (!m.played) out.upcoming.push(m);
    else if (m.tracked) out.analyzed.push(m);
    else if (jobFor(activeJob, m)) out.analyzing.push({ m, job: jobFor(activeJob, m) });
    else if (jobFor(failedJob, m)) out.failed.push({ m, job: jobFor(failedJob, m) });
    else out.ready.push(m);
  }
  out.upcoming.sort(bySchedule);
  out.ready.sort(byLatestMatch);
  out.total = eventMatches.length;
  return out;
}

// ─── Pipeline bar ────────────────────────────────────────────

// In-page jump that also moves keyboard focus to the target section and
// skips the smooth scroll when reduced motion is requested.
function jumpTo(id) {
  const el = document.getElementById(id);
  if (!el) return;
  const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  el.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
  el.focus({ preventScroll: true });
}

function Pipeline({ event, state }) {
  const ev = encodeURIComponent(event.id);
  const segs = [
    { id: "analyzed", label: "analyzed", n: state.analyzed.length, to: `/events/${ev}?show=tracked` },
    { id: "analyzing", label: "analyzing", n: state.analyzing.length, to: "#td-work" },
    { id: "failed", label: "failed", n: state.failed.length, to: "#td-work" },
    { id: "ready", label: "ready to analyze", n: state.ready.length, to: "#td-work" },
    { id: "upcoming", label: "still to play", n: state.upcoming.length, to: `/events/${ev}?show=upcoming` },
  ];
  const total = state.total;
  const played = total - state.upcoming.length;
  const coverage = played ? Math.round((state.analyzed.length / played) * 100) : 0;
  return (
    <section className="pipe" aria-labelledby="td-pipe">
      <header className="pipe-h">
        <h2 id="td-pipe">{event.code} matches</h2>
        <span className="pipe-fig mono">
          {played}<span className="of">/{total} played</span>
        </span>
        <span className="pipe-fig mono">
          {coverage}%<span className="of"> of played analyzed</span>
        </span>
      </header>
      <div className="pipe-bar" aria-hidden="true">
        {total > 0 && segs.filter((s) => s.n > 0).map((s) => (
          <span key={s.id} className={`pipe-seg ${s.id}`} style={{ flexGrow: s.n }} />
        ))}
      </div>
      <ul className="pipe-legend">
        {segs.map((s) => (
          <li key={s.id}>
            {s.to.startsWith("#") ? (
              <a className={`pipe-key ${s.id} ${s.n ? "" : "zero"}`} href={s.to}
                onClick={(e) => { e.preventDefault(); jumpTo(s.to.slice(1)); }}>
                <span className="sw" aria-hidden="true" /><span className="n mono">{s.n}</span> {s.label}
              </a>
            ) : (
              <Link className={`pipe-key ${s.id} ${s.n ? "" : "zero"}`} to={s.to}>
                <span className="sw" aria-hidden="true" /><span className="n mono">{s.n}</span> {s.label}
              </Link>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

// ─── Work at the event ───────────────────────────────────────

function WorkQueue({ event, state, myTeam }) {
  const ev = encodeURIComponent(event.id);
  const rows = [
    ...state.failed.map(({ m, job }) => ({ m, kind: "failed", job })),
    ...state.ready.map((m) => ({ m, kind: "ready" })),
    ...state.analyzing.map(({ m, job }) => ({ m, kind: "analyzing", job })),
  ];
  const shown = rows.slice(0, WORK_LIMIT);
  return (
    <section className="dw-tile td-sec dash-work" id="td-work" tabIndex={-1} aria-labelledby="td-work-h">
      <header className="dw-head">
        <h2 id="td-work-h">Work at {event.code}</h2>
        <span className="meta">{rows.length ? plural(rows.length, "played match", "played matches") + " without robot data" : "nothing waiting"}</span>
        {rows.length > 0 && <span className="tail"><Link className="link" to={`/events/${ev}?show=untracked`}>Open in schedule</Link></span>}
      </header>
      {rows.length === 0 ? (
        <p className="dw-empty">Every played match at {event.code} has robot data.</p>
      ) : (
        <ul className="mrows" aria-label={`Work at ${event.code}`}>
          {shown.map(({ m, kind, job }) => (
            <MatchRow key={m.id} m={m} myTeam={myTeam}
              state={kind === "failed"
                ? <span className="wk err" title={job.error || undefined}><span className="pd" />Failed</span>
                : kind === "analyzing"
                  ? <span className="wk"><span className="pd run" />{job.status === "queued" ? "Queued" : `${Math.round(job.progress * 100)}%`}</span>
                  : <span className="wk go"><span className="pd" />Ready</span>}
              action={kind === "failed"
                ? <Link className="btn sm" to={`/jobs/${job.id}`} aria-label={`Inspect and retry ${m.label}`}>Retry</Link>
                : kind === "analyzing"
                  ? <Link className="btn sm ghost" to={`/jobs/${job.id}`} aria-label={`Monitor ${m.label}`}>Monitor</Link>
                  : <Link className="btn sm primary" to={`/track?match=${m.id}`} aria-label={`Analyze ${m.label}`}>Analyze</Link>}
            />
          ))}
        </ul>
      )}
      {rows.length > shown.length && (
        <p className="dw-empty">
          {rows.length - shown.length} more in the <Link className="link" to={`/events/${ev}?show=untracked`}>{event.code} schedule</Link>
        </p>
      )}
    </section>
  );
}

// ─── Match rows ──────────────────────────────────────────────
// One row per match: id, both alliances, score or state, and one action.
// The grid reflows by container width (see .mrow) so actions and both
// alliances stay visible without horizontal scrolling.

function MatchRow({ m, myTeam, sub, state, action, showScore = true }) {
  const mine = Boolean(myTeam) && (m.red.includes(myTeam) || m.blue.includes(myTeam));
  return (
    <li className={`mrow ${mine ? "mine" : ""}`}>
      <span className="mrow-id">
        <Link className="mrow-title mono" to={`/matches/${m.id}`}>{m.label}</Link>
        {sub && <span className="mrow-sub mono">{sub}</span>}
      </span>
      <span className="mrow-al red" aria-label="Red alliance"><AllianceRow alliance="red" teams={m.red} highlight={myTeam} /></span>
      <span className="mrow-al blue" aria-label="Blue alliance"><AllianceRow alliance="blue" teams={m.blue} highlight={myTeam} /></span>
      <span className="mrow-score">{state || (showScore ? <ScoreCell r={m.rScore} b={m.bScore} played={m.played} /> : null)}</span>
      <span className="mrow-act">{action}</span>
    </li>
  );
}

function MatchRows({ label, matches, myTeam, sub, action, showScore = true }) {
  return (
    <ul className="mrows" aria-label={label}>
      {matches.map((m) => (
        <MatchRow key={m.id} m={m} myTeam={myTeam} sub={sub ? sub(m) : null} action={action(m)} showScore={showScore} />
      ))}
    </ul>
  );
}

// ─── Next match ──────────────────────────────────────────────

function trackedCountFor(matches, num) {
  return matches.filter((m) => m.tracked && (m.red.includes(num) || m.blue.includes(num))).length;
}

function etaLabel(ts) {
  if (!ts) return null;
  const mins = Math.round((ts * 1000 - Date.now()) / 60000);
  if (mins <= 0 || mins > 360) return null;
  return mins < 60 ? `in ~${mins} min` : `in ~${Math.round(mins / 60 * 10) / 10} h`;
}

function NextMatch({ myTeam }) {
  const data = useData();
  const head = (meta, tail) => (
    <header className="dw-head">
      <h2 id="td-next">Your next match</h2>
      {meta && <span className="meta">{meta}</span>}
      {tail && <span className="tail">{tail}</span>}
    </header>
  );
  const changeTeam = <button type="button" className="link-button" onClick={() => setMyTeam(0)}>Change team</button>;

  if (!myTeam) {
    return (
      <section className="dw-tile dash-next" aria-labelledby="td-next">
        {head()}
        <div className="nm-unset">
          <p>Set your team number to see its next match, partners, opponents, notes and how much tracked data you have on each.</p>
          <SetTeamInline />
        </div>
      </section>
    );
  }

  const upcoming = data.matchesForTeam(myTeam)
    .filter((m) => !m.played && m.red.length && m.blue.length)
    .sort(bySchedule);
  const next = upcoming[0];

  if (!next) {
    return (
      <section className="dw-tile dash-next" aria-labelledby="td-next">
        {head(<span className="mono">{myTeam}</span>, changeTeam)}
        {!data.loaded ? <LoadingState label="Loading schedule…" /> : (
          <p className="dw-empty">
            No upcoming matches for <span className="mono">{myTeam}</span> on synced schedules.{" "}
            <Link className="link" to="/plan">Open the planner</Link> to compare any lineup.
          </p>
        )}
      </section>
    );
  }

  const ev = data.getEvent(next.event_id);
  const eta = etaLabel(next.ts);
  const onRed = next.red.includes(myTeam);
  const lineup = [...next.red, ...next.blue];
  const withData = lineup.filter((n) => trackedCountFor(data.matches, n) > 0).length;

  const teamRow = (num) => {
    const t = data.getTeam(num);
    const tracked = trackedCountFor(data.matches, num);
    const mine = num === myTeam;
    return (
      <Link key={num} to={`/teams/${num}`} className={`dn-team ${mine ? "mine" : ""}`}>
        <span className="tn">{num}</span>
        <span className="nm">{mine ? "Your team" : (t?.name || "—")}</span>
        <span className={`cov ${tracked === 0 ? "none" : ""}`}>{tracked > 0 ? `${tracked} tracked` : "no data"}</span>
      </Link>
    );
  };

  return (
    <section className="dw-tile dash-next" aria-labelledby="td-next">
      {head(`${withData} of ${lineup.length} teams have tracked data`, changeTeam)}
      <div className="dn-hero">
        <span className="dn-title">{next.label}</span>
        <span className="dn-when">{[whenLabel(next.time), eta, ev?.code].filter(Boolean).join(" · ")}</span>
        <span className={`dn-side ${onRed ? "red" : "blue"}`}><span className="mono">{myTeam}</span> on {onRed ? "red" : "blue"}</span>
        <span className="dn-actions">
          <Link className="btn" to={`/matches/${next.id}`}>Open match</Link>
          <Link className="btn primary" to={`/plan?match=${next.id}`}>Plan this match</Link>
        </span>
      </div>
      <div className="dn-body">
        <div className="dn-alliance red" role="group" aria-label="Red alliance">
          <span className="dn-alliance-h">Red</span>
          {next.red.map(teamRow)}
        </div>
        <div className="dn-alliance blue" role="group" aria-label="Blue alliance">
          <span className="dn-alliance-h">Blue</span>
          {next.blue.map(teamRow)}
        </div>
        <div className="dn-notes dw-notes">
          <MatchNotes key={next.id} matchKey={next.id} label={`Strategy notes for ${next.label}`}
            placeholder={`Strategy for ${next.label} — partner roles, who plays defense, autos to avoid…`} />
        </div>
      </div>
    </section>
  );
}

function SetTeamInline() {
  const [value, setValue] = React.useState("");
  const commit = () => value.trim() && setMyTeam(value);
  return (
    <span className="row nm-set">
      <input
        className="input mono"
        inputMode="numeric"
        aria-label="Your team number"
        placeholder="Team #"
        value={value}
        onChange={(e) => setValue(e.target.value.replace(/\D/g, ""))}
        onKeyDown={(e) => e.key === "Enter" && commit()}
      />
      <button type="button" className="btn" onClick={commit} disabled={!value.trim()}>Set team</button>
    </span>
  );
}

// ─── Up next ─────────────────────────────────────────────────

function UpNext({ event, upcoming, myTeam }) {
  if (upcoming.length === 0) return null;
  const shown = upcoming.slice(0, 6);
  const ev = encodeURIComponent(event.id);
  return (
    <section className="dw-tile dash-upnext" aria-labelledby="td-upnext">
      <header className="dw-head">
        <h2 id="td-upnext">Up next</h2>
        <span className="meta">{plural(upcoming.length, "match", "matches")} left at {event.code}</span>
        {upcoming.length > shown.length && <span className="tail"><Link className="link" to={`/events/${ev}?show=upcoming`}>Full schedule</Link></span>}
      </header>
      <MatchRows
        label="Upcoming matches"
        matches={shown}
        myTeam={myTeam}
        showScore={false}
        sub={(m) => whenLabel(m.time)}
        action={(m) => <Link className="btn sm ghost" to={`/plan?match=${m.id}`} aria-label={`Plan ${m.label}`}>Plan</Link>}
      />
    </section>
  );
}

// ─── Setup checklist ─────────────────────────────────────────
//
// The calibration flow has a deliberate two-pass shape (first job has no
// top-down; its video becomes the calibration snapshot). Spell it out once,
// here, instead of leaking it as hints across three pages.

function buildSetupSteps(data) {
  const hasEvents = data.events.length > 0;
  const hasJobs = data.jobs.length > 0;
  const hasCals = data.calibrations.length > 0;
  const hasTopDown = data.jobs.some((j) => j.status === "complete" && hasJobCalibration(j));
  return [
    {
      title: "Connect The Blue Alliance",
      detail: "Paste a TBA read key and sync the season — schedules, teams, and scores.",
      to: "/settings",
      action: "Open Settings",
      done: hasEvents,
    },
    {
      title: "Analyze a first match video",
      detail: "Use a TBA video, upload a file, or link one. The first run has no field view yet; its video becomes your calibration snapshot.",
      to: "/track",
      action: "New analysis",
      done: hasJobs,
    },
    {
      title: "Build a calibration from that video",
      detail: "Pair points or scan AprilTags between a frame and the field. One calibration per camera angle, reused for every match.",
      to: "/calibrations/new",
      action: "New calibration",
      done: hasCals,
    },
    {
      title: "Analyze with the calibration attached",
      detail: "From here every job gets field positions: top-down replay, team autos, and heatmaps.",
      to: "/track",
      action: "New analysis",
      done: hasTopDown,
    },
    {
      title: "Deploy a stream watcher",
      detail: "At a live event, a watcher records and tracks each match automatically as it starts.",
      to: "/track?source=watch",
      action: "Deploy",
      done: data.watchBots.length > 0,
      optional: true,
    },
  ];
}

function SetupChecklist({ steps }) {
  let nextIdx = steps.findIndex((s) => !s.done && !s.optional);
  if (nextIdx === -1) nextIdx = steps.findIndex((s) => !s.done);
  const required = steps.filter((s) => !s.optional);
  const doneCount = required.filter((s) => s.done).length;
  return (
    <section className="td-sec" aria-labelledby="td-setup">
      <header className="td-sec-h">
        <h2 id="td-setup">Get set up</h2>
        <span className="meta">{doneCount} of {required.length} done · disappears when finished</span>
      </header>
      <ol className="setup">
        {steps.map((s, i) => {
          const state = s.done ? "done" : i === nextIdx ? "next" : "later";
          const inner = (
            <>
              <span className="bx">
                {s.done ? <Icon name="check" size={11} strokeWidth={2.2} /> : <span className="n mono">{i + 1}</span>}
              </span>
              <span className="body">
                <span className="t">
                  {s.title}
                  {s.optional && <span className="opt">optional</span>}
                </span>
                <span className="d">{s.detail}</span>
              </span>
              <span className="tail">
                {s.done ? <span className="muted">Done</span> : <span className="go">{s.action} <Icon name="chevr" size={10} /></span>}
              </span>
            </>
          );
          return (
            <li key={s.title}>
              {s.done
                ? <div className={`setup-step ${state}`}>{inner}</div>
                : <Link to={s.to} className={`setup-step ${state}`}>{inner}</Link>}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
