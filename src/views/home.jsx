// src/views/home.jsx — Overview
//
// Workflow-first: setup checklist until the pipeline is proven out, then
// "your next match → plan it" up top with pipeline health underneath.

import React from "react";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { AllianceRow, ScoreCell, StatusOf, Meter, Section } from "../primitives.jsx";
import { useData, isActiveJob, hasJobCalibration } from "../store.jsx";
import { useMyTeam, setMyTeam } from "../team.js";
import { shortMatchKey, formatJobTime } from "../util.js";

const byLatestEvent = (a, b) =>
  String(b.start || "").localeCompare(String(a.start || ""))
  || String(b.end || "").localeCompare(String(a.end || ""))
  || String(a.code || "").localeCompare(String(b.code || ""));

const byLatestMatch = (a, b) =>
  Number(b.ts || 0) - Number(a.ts || 0)
  || String(b.id || "").localeCompare(String(a.id || ""));

export function HomeView() {
  const data = useData();
  const { navigate } = useRoute();
  const myTeam = useMyTeam();
  const { events, matches, jobs, watchBots } = data;

  // The overview focuses on followed events; the rest of the season is noise.
  const focusPool = data.followedEvents.length ? data.followedEvents : events;
  const focusEventsByRecency = [...focusPool].sort(byLatestEvent);
  const live = focusEventsByRecency.find((e) => e.status === "live");
  const focusEvent = live
    || focusEventsByRecency.find((e) => e.matches_played > 0)
    || focusEventsByRecency[0];
  const activeJobs = jobs.filter(isActiveJob);
  const recentJobs = jobs.filter((j) => !isActiveJob(j)).slice(0, 5);
  const toTrack = matches
    .filter((m) => m.played && !m.tracked && (!focusEvent || m.event_id === focusEvent.id))
    .sort(byLatestMatch)
    .slice(0, 8);
  const focusIds = new Set(focusPool.map((e) => e.id));
  const recentResults = matches
    .filter((m) => m.played && focusIds.has(m.event_id))
    .sort(byLatestMatch)
    .slice(0, 8);

  const setup = buildSetupSteps(data);
  const setupDone = setup.every((s) => s.done || s.optional);

  if (events.length === 0) {
    return (
      <>
        <div className="view-head">
          <div>
            <h1>Overview</h1>
            <div className="lede">Nothing synced yet — the checklist below gets you from zero to top-down replays.</div>
          </div>
        </div>
        <div className="view-body">
          <div style={{ maxWidth: 640, margin: "0 auto", padding: "26px 18px" }}>
            <SetupChecklist steps={setup} />
          </div>
        </div>
      </>
    );
  }

  return (
    <>
      <div className="view-head">
        <div>
          <h1>Overview</h1>
          {focusEvent && (
            <div className="lede">
              <span>{live ? "Live now:" : "Latest event:"}</span>
              <Link className="link" to={`/events/${focusEvent.id}`}>
                {focusEvent.code} — {focusEvent.name}
              </Link>
              <span>· {focusEvent.matches_played}/{focusEvent.matches_total} matches played</span>
            </div>
          )}
        </div>
        <div className="tail">
          <Link className="btn" to="/plan"><Icon name="splitview" size={12} /> Match planner</Link>
        </div>
      </div>

      <NextMatchBand myTeam={myTeam} />

      <div className="view-body">
        {!setupDone && (
          <div style={{ padding: "16px 18px 0" }}>
            <SetupChecklist steps={setup} />
          </div>
        )}

        <div className="two-col" style={{ paddingTop: 16 }}>
          <div className="col">
            <Section title="Ready to track" meta={`played, no robot data yet${focusEvent ? ` · ${focusEvent.code}` : ""}`}>
              {toTrack.length === 0 ? (
                <div className="sec-empty">Every played match here is tracked.</div>
              ) : (
                <table className="tbl">
                  <thead><tr>
                    <th style={{ width: 76 }}>Match</th>
                    <th>Red</th>
                    <th>Blue</th>
                    <th style={{ width: 90 }}>Score</th>
                    <th style={{ width: 76 }} />
                  </tr></thead>
                  <tbody>
                    {toTrack.map((m) => (
                      <tr key={m.id} className="rowlink" onClick={() => navigate(`/matches/${m.id}`)}>
                        <td><Link className="mono primary" to={`/matches/${m.id}`} onClick={(e) => e.stopPropagation()}>{m.label}</Link></td>
                        <td><AllianceRow alliance="red" teams={m.red} /></td>
                        <td><AllianceRow alliance="blue" teams={m.blue} /></td>
                        <td><ScoreCell r={m.rScore} b={m.bScore} /></td>
                        <td className="r">
                          <Link className="btn sm" to={`/track?match=${m.id}`} onClick={(e) => e.stopPropagation()}>Track</Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Section>

            <Section title="Recent results">
              <table className="tbl">
                <thead><tr>
                  <th style={{ width: 62 }}>Event</th>
                  <th style={{ width: 70 }}>Match</th>
                  <th>Red</th>
                  <th>Blue</th>
                  <th style={{ width: 90 }}>Score</th>
                  <th style={{ width: 82 }}>Robots</th>
                </tr></thead>
                <tbody>
                  {recentResults.map((m) => (
                    <tr key={m.id} className="rowlink" onClick={() => navigate(`/matches/${m.id}`)}>
                      <td><span className="mono muted">{data.getEvent(m.event_id)?.code}</span></td>
                      <td><Link className="mono primary" to={`/matches/${m.id}`} onClick={(e) => e.stopPropagation()}>{m.label}</Link></td>
                      <td><AllianceRow alliance="red" teams={m.red} /></td>
                      <td><AllianceRow alliance="blue" teams={m.blue} /></td>
                      <td><ScoreCell r={m.rScore} b={m.bScore} /></td>
                      <td>{m.tracked ? <StatusOf status="tracked" /> : <span className="dash">—</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Section>
          </div>

          <div className="col">
            {watchBots.length > 0 && (
              <Section
                title="Stream watchers"
                tail={<Link className="btn sm ghost" to="/watchers">Manage <Icon name="chevr" size={10} /></Link>}
              >
                <table className="tbl">
                  <tbody>
                    {watchBots.slice(0, 3).map((b) => (
                      <tr key={b.id} className="rowlink" onClick={() => navigate("/watchers")}>
                        <td><span className="primary">{b.name}</span></td>
                        <td style={{ width: 100 }}><StatusOf status={b.status} /></td>
                        <td style={{ width: 100 }} className="r">
                          <span className="mono muted">{b.jobs_complete}/{b.jobs} captured</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Section>
            )}

            <Section
              title="Tracking now"
              tail={<Link className="btn sm ghost" to="/jobs">All jobs <Icon name="chevr" size={10} /></Link>}
            >
              {activeJobs.length === 0 ? (
                <div className="sec-empty">
                  Nothing in the queue. <Link className="link accent" to="/track">Track a match</Link> to get robot paths.
                </div>
              ) : (
                <table className="tbl">
                  <thead><tr>
                    <th>Match</th>
                    <th style={{ width: 96 }}>Status</th>
                    <th style={{ width: 120 }}>Progress</th>
                  </tr></thead>
                  <tbody>
                    {activeJobs.slice(0, 8).map((j) => (
                      <tr key={j.id} className="rowlink" onClick={() => navigate(`/jobs/${j.id}`)}>
                        <td>
                          <Link className="mono primary" to={`/jobs/${j.id}`} onClick={(e) => e.stopPropagation()}>
                            {j.match === "unpaired" ? j.id : shortMatchKey(j.match)}
                          </Link>
                          <div className="sub">{j.filename}</div>
                        </td>
                        <td><StatusOf status={j.status} /></td>
                        <td>
                          <div className="cellbar">
                            <Meter value={j.progress} width={64} />
                            <span className="v">{Math.round(j.progress * 100)}%</span>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Section>

            {recentJobs.length > 0 && (
              <Section title="Finished recently">
                <table className="tbl">
                  <thead><tr>
                    <th>Match</th>
                    <th style={{ width: 96 }}>Status</th>
                    <th style={{ width: 110 }}>When</th>
                  </tr></thead>
                  <tbody>
                    {recentJobs.map((j) => (
                      <tr key={j.id} className="rowlink" onClick={() => navigate(`/jobs/${j.id}`)}>
                        <td>
                          <Link className="mono primary" to={`/jobs/${j.id}`} onClick={(e) => e.stopPropagation()}>
                            {j.match === "unpaired" ? j.id : shortMatchKey(j.match)}
                          </Link>
                          <div className="sub">{j.filename}</div>
                        </td>
                        <td><StatusOf status={j.status} /></td>
                        <td><span className="mono muted">{formatJobTime(j.started)}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Section>
            )}
          </div>
        </div>
      </div>
    </>
  );
}

// ─── Next match band ─────────────────────────────────────────

function trackedCountFor(matches, num) {
  return matches.filter((m) => m.tracked && (m.red.includes(num) || m.blue.includes(num))).length;
}

function etaLabel(ts) {
  if (!ts) return null;
  const mins = Math.round((ts * 1000 - Date.now()) / 60000);
  if (mins <= 0 || mins > 360) return null;
  return mins < 60 ? `in ~${mins} min` : `in ~${Math.round(mins / 60 * 10) / 10} h`;
}

function NextMatchBand({ myTeam }) {
  const data = useData();

  if (!myTeam) {
    return (
      <div className="nextmatch unset">
        <span className="muted">Scouting for a team?</span>
        <SetTeamInline />
        <span className="muted" style={{ fontSize: 11.5 }}>Your next match and its planner shortcut appear here.</span>
      </div>
    );
  }

  const upcoming = data.matchesForTeam(myTeam)
    .filter((m) => !m.played && m.red.length && m.blue.length)
    .sort((a, b) => (a.ts || Infinity) - (b.ts || Infinity));
  const next = upcoming[0];

  if (!next) {
    if (!data.loaded) return null;
    return (
      <div className="nextmatch unset">
        <span className="muted">
          No upcoming matches for <span className="mono" style={{ color: "var(--text)" }}>{myTeam}</span> on synced schedules.
        </span>
        <Link className="link accent" to="/plan" style={{ fontSize: 12.5 }}>Open the planner anyway</Link>
      </div>
    );
  }

  const ev = data.getEvent(next.event_id);
  const eta = etaLabel(next.ts);
  const onRed = next.red.includes(myTeam);

  const cell = (num, alliance) => {
    const t = data.getTeam(num);
    const tracked = trackedCountFor(data.matches, num);
    const mine = num === myTeam;
    return (
      <Link key={num} to={`/teams/${num}`} className={`nm-team ${alliance} ${mine ? "mine" : ""}`}>
        <span className="tn mono">{num}</span>
        <span className="nm">{mine ? "your team" : (t?.name || "—")}</span>
        <span className={`cov mono ${tracked === 0 ? "none" : ""}`}>
          {tracked > 0 ? `${tracked} tracked` : "no data"}
        </span>
      </Link>
    );
  };

  return (
    <div className="nextmatch">
      <div className="nm-head">
        <span className="nm-label">Next match · <span className="mono">{myTeam}</span> on {onRed ? "red" : "blue"}</span>
        <span className="nm-title mono">{next.label}</span>
        <span className="nm-time mono">{next.time}{eta ? ` · ${eta}` : ""}</span>
        {ev && <span className="muted mono" style={{ fontSize: 11 }}>{ev.code}</span>}
        <span className="grow" />
        <Link className="btn" to={`/matches/${next.id}`}>Open match</Link>
        <Link className="btn primary" to={`/plan?match=${next.id}`}>
          <Icon name="splitview" size={12} /> Plan this match
        </Link>
      </div>
      <div className="nm-grid">
        {next.red.map((n) => cell(n, "red"))}
        {next.blue.map((n) => cell(n, "blue"))}
      </div>
    </div>
  );
}

function SetTeamInline() {
  const [value, setValue] = React.useState("");
  const commit = () => value.trim() && setMyTeam(value);
  return (
    <span className="row" style={{ gap: 6 }}>
      <input
        className="input mono"
        style={{ width: 90, height: 24, fontSize: 12 }}
        inputMode="numeric"
        placeholder="team #"
        value={value}
        onChange={(e) => setValue(e.target.value.replace(/\D/g, ""))}
        onKeyDown={(e) => e.key === "Enter" && commit()}
      />
      <button className="btn sm" onClick={commit} disabled={!value.trim()}>Set</button>
    </span>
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
      title: "Track a first match video",
      detail: "Upload or link one match. The first run has no top-down yet — that's expected; its video becomes your calibration snapshot.",
      to: "/track",
      action: "Track a match",
      done: hasJobs,
    },
    {
      title: "Build a calibration from that video",
      detail: "Pair points between a frame and the field schematic. One calibration per camera angle, reused for every match.",
      to: "/calibrations/new",
      action: "New calibration",
      done: hasCals,
    },
    {
      title: "Track with the calibration attached",
      detail: "From here every job gets field positions — top-down replay, autos, and heatmaps.",
      to: "/track",
      action: "Track a match",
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
  return (
    <Section title="Get set up" meta="one-time pipeline setup — disappears when done">
      <div className="setup">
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
                {s.done ? <span className="muted">done</span> : <span className="go">{s.action} <Icon name="chevr" size={10} /></span>}
              </span>
            </>
          );
          return s.done ? (
            <div key={s.title} className={`setup-step ${state}`}>{inner}</div>
          ) : (
            <Link key={s.title} to={s.to} className={`setup-step ${state}`}>{inner}</Link>
          );
        })}
      </div>
    </Section>
  );
}
