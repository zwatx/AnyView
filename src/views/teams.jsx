// src/views/teams.jsx — Teams list, team detail, auto-path gallery

import React from "react";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import {
  AllianceRow, StatusOf, TeamChip, Empty, LoadingState, Note, Section, Segmented, ToggleRow, AreaTabs,
} from "../primitives.jsx";
import { FieldSchematic, HeatmapLayer, AutoPath } from "../field.jsx";
import { useData, useRobotTracks, REBUILT_TIMING, phaseOfT } from "../store.jsx";
import { teamNickname } from "../util.js";

const hasScore = (m) => Boolean(m?.played) && m.rScore != null && m.bScore != null;

export function TeamsView() {
  const data = useData();
  const { query, setQuery } = useRoute();
  const q = (query.q || "").trim().toLowerCase();
  const sort = ["number", "name", "tracked"].includes(query.sort) ? query.sort : "number";
  const limit = Math.min(Math.max(200, data.teams.length), Math.max(200, Number.parseInt(query.limit || "200", 10) || 200));

  // One pass over the schedule instead of a scan per team.
  const counts = React.useMemo(() => {
    const map = new Map();
    for (const m of data.matches) {
      for (const n of [...m.red, ...m.blue]) {
        const c = map.get(n) || { scheduled: 0, played: 0, tracked: 0 };
        c.scheduled += 1;
        if (m.played) c.played += 1;
        if (m.tracked) c.tracked += 1;
        map.set(n, c);
      }
    }
    return map;
  }, [data.matches]);

  const items = data.teams.filter((t) =>
    !q || String(t.num).startsWith(q) || t.name.toLowerCase().includes(q) || t.city.toLowerCase().includes(q));
  const sortedItems = [...items].sort((a, b) => {
    if (sort === "name") return a.name.localeCompare(b.name) || a.num - b.num;
    if (sort === "tracked") return (counts.get(b.num)?.tracked || 0) - (counts.get(a.num)?.tracked || 0) || a.num - b.num;
    return a.num - b.num;
  });

  return (
    <>
      <AreaTabs area="teams" current="teams" />
      <div className="view-head">
        <div>
          <h1>Teams</h1>
          <div className="lede">{data.teams.length} teams on synced schedules</div>
        </div>
      </div>
      <div className="filterbar">
        <input
          className="input"
          style={{ width: 250 }}
          aria-label="Filter teams"
          placeholder="Filter by number, name, or city…"
          value={query.q || ""}
          onChange={(e) => setQuery({ q: e.target.value })}
        />
        <select className="input compact-select" aria-label="Sort teams" value={sort}
          onChange={(e) => setQuery({ sort: e.target.value === "number" ? null : e.target.value })}>
          <option value="number">Team number</option>
          <option value="name">Team name</option>
          <option value="tracked">Most tracked</option>
        </select>
        <span className="grow" />
        <span className="count">{items.length} teams</span>
      </div>
      <div className="view-body">
        {items.length === 0 ? (
          <Empty title="No teams match this search" sub="Try a different team number, name, or city."
            action={<button className="btn" onClick={() => setQuery({ q: null })}>Clear search</button>} />
        ) : (
        <table className="tbl" tabIndex={0} aria-label="Teams directory; scroll horizontally for more columns">
          <thead><tr>
            <th style={{ width: 80 }}>Team</th>
            <th>Name</th>
            <th>Location</th>
            <th style={{ width: 90 }}>Scheduled</th>
            <th style={{ width: 90 }}>Played</th>
            <th style={{ width: 90 }}>Tracked</th>
          </tr></thead>
          <tbody>
            {sortedItems.slice(0, limit).map((t) => {
              const c = counts.get(t.num) || { scheduled: 0, played: 0, tracked: 0 };
              return (
                <tr key={t.num}>
                  <td><Link className="mono primary" to={`/teams/${t.num}`} onClick={(e) => e.stopPropagation()}>{t.num}</Link></td>
                  <td style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{teamNickname(t) || <span className="dash">—</span>}</td>
                  <td className="muted">{t.city}</td>
                  <td><span className="mono">{c.scheduled || <span className="dash">—</span>}</span></td>
                  <td><span className="mono">{c.played || <span className="dash">—</span>}</span></td>
                  <td><span className="mono">{c.tracked || <span className="dash">—</span>}</span></td>
                </tr>
              );
            })}
          </tbody>
        </table>
        )}
        {items.length > limit && (
          <div className="tbl-note">
            Showing {limit} of {items.length}.{" "}
            <button className="link-button" onClick={() => setQuery({ limit: String(limit + 200) })}>Show 200 more</button>
          </div>
        )}
      </div>
    </>
  );
}

// ─── Team detail ─────────────────────────────────────────────

export function TeamDetailView({ num }) {
  const data = useData();
  const t = data.getTeam(num);
  const teamMatches = data.matchesForTeam(num);
  const trackedMatches = teamMatches.filter((m) => m.tracked);
  const projectedMatches = teamMatches.filter((m) => m.has_projection);
  const hasProjection = projectedMatches.length > 0;
  const trackRequest = useRobotTracks(hasProjection ? { teamKey: String(num) } : null);
  const { robots } = trackRequest;
  const [phase, setPhase] = React.useState("all");

  if (!t) {
    if (data.loading) return <LoadingState label="Loading team…" />;
    return <Empty title="Team not found" action={<Link className="btn" to="/teams">All teams</Link>} />;
  }

  // A played match without a synced score has no result; it must not count
  // as a tie (null === null) or render "null–null".
  const scoredMatches = teamMatches.filter(hasScore);
  const wins = scoredMatches.filter((m) => (m.red.includes(num) ? m.rScore > m.bScore : m.bScore > m.rScore)).length;
  const ties = scoredMatches.filter((m) => m.rScore === m.bScore).length;
  const heatPoints = robots
    .flatMap((r) => r.path)
    .filter((p) => phase === "all" || phaseOfT(p.t) === phase);

  return (
    <>
      <div className="view-head">
        <div>
          <h1>
            <span className="mono">{t.num}</span>
            {teamNickname(t) && <span>{teamNickname(t)}</span>}
          </h1>
          <div className="lede">{t.city || "Location unknown"}</div>
        </div>
        <div className="tail">
          <Link className="btn" to={`/teams/${num}/autos`}>
            <Icon name="topdown" size={12} /> Autos
          </Link>
          <Link className="btn" to={`/heatmaps?team=${num}${phase !== "all" ? `&phase=${phase}` : ""}`}>
            <Icon name="heatmap" size={12} /> Heatmap explorer
          </Link>
        </div>
      </div>

      <div className="stats">
        <div className="stat"><div className="l">Scheduled</div><div className="v">{teamMatches.length}</div><div className="d">matches from TBA</div></div>
        <div className="stat"><div className="l">Played</div><div className="v">{teamMatches.filter((m) => m.played).length}</div></div>
        <div className="stat"><div className="l">Record</div><div className="v">{scoredMatches.length ? `${wins}–${scoredMatches.length - wins - ties}–${ties}` : "—"}</div><div className="d">{scoredMatches.length ? "W–L–T" : "no scores synced"}</div></div>
        <div className="stat">
          <div className="l">Tracked</div><div className="v">{trackedMatches.length}</div>
          <div className="d">{hasProjection ? "field paths available" : trackedMatches.length ? "tracks need calibration" : "no robot data yet"}</div>
        </div>
      </div>

      <div className={`coverage-line ${trackedMatches.length === teamMatches.filter((m) => m.played).length ? "complete" : "partial"}`}>
        <strong>Tracking evidence</strong>
        <span>{trackedMatches.length} of {teamMatches.filter((m) => m.played).length} played matches tracked</span>
        <span>·</span>
        <span>{projectedMatches.length} with field projection</span>
        {trackedMatches.length < teamMatches.filter((m) => m.played).length && (
          <Link className="link accent" to="/track">Track another match</Link>
        )}
      </div>

      <div className="view-body">
        {trackRequest.error && (
          <Note icon="warn" title="Robot paths couldn't be loaded" detail={trackRequest.error}
            action={<button className="btn sm" onClick={trackRequest.retry}>Retry</button>} />
        )}
        <div className="two-col" style={{ paddingTop: 16 }}>
          <div className="col">
            <Section title="Match history" meta={`${teamMatches.length} matches`}>
              <table className="tbl">
                <thead><tr>
                  <th style={{ width: 60 }}>Event</th>
                  <th style={{ width: 76 }}>Match</th>
                  <th style={{ width: 66 }}>Alliance</th>
                  <th>Partners</th>
                  <th style={{ width: 90 }}>Result</th>
                  <th style={{ width: 82 }}>Robots</th>
                </tr></thead>
                <tbody>
                  {teamMatches.slice(0, 24).map((m) => {
                    const onRed = m.red.includes(num);
                    const partners = onRed ? m.red.filter((n) => n !== num) : m.blue.filter((n) => n !== num);
                    const won = onRed ? m.rScore > m.bScore : m.bScore > m.rScore;
                    const scored = hasScore(m);
                    const tied = scored && m.rScore === m.bScore;
                    const own = onRed ? m.rScore : m.bScore;
                    const opp = onRed ? m.bScore : m.rScore;
                    return (
                      <tr key={m.id}>
                        <td><span className="mono muted">{data.getEvent(m.event_id)?.code}</span></td>
                        <td><Link className="mono primary" to={`/matches/${m.id}`} onClick={(e) => e.stopPropagation()}>{m.label}</Link></td>
                        <td><TeamChip num={onRed ? "Red" : "Blue"} alliance={onRed ? "red" : "blue"} /></td>
                        <td><AllianceRow alliance={onRed ? "red" : "blue"} teams={partners} /></td>
                        <td>
                          <span className="mono" style={{ color: scored ? (won ? "var(--ok)" : "var(--text-3)") : "var(--text-4)" }}>
                            {scored ? `${tied ? "T" : won ? "W" : "L"} ${own}–${opp}` : m.played ? "Played" : "—"}
                          </span>
                        </td>
                        <td>{m.tracked ? <StatusOf status="tracked" /> : <span className="dash">—</span>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </Section>
          </div>

          <div className="col">
            <Section
              title="Field heatmap"
              meta={hasProjection ? `${projectedMatches.length} projected matches` : null}
              tail={hasProjection && (
                <Segmented label="Heatmap phase" value={phase} onChange={setPhase} items={[
                  { id: "all", label: "All" },
                  { id: "auto", label: "Auto" },
                  { id: "teleop", label: "Teleop" },
                  { id: "endgame", label: "Endgame" },
                ]} />
              )}
            >
              <div style={{ padding: "10px 0" }}>
                {hasProjection ? (
                  <FieldSchematic showLabels={false}
                    summary={`${heatPoints.length} field-position samples for team ${num} in the ${phase} phase.`}>
                    <HeatmapLayer points={heatPoints} intensity={1.1} />
                  </FieldSchematic>
                ) : (
                  <Note
                    title="No heatmap yet"
                    detail="Track this team's matches with a calibration attached to see where they spend their time."
                    action={<Link className="btn sm" to="/track">Track a match</Link>}
                  />
                )}
              </div>
            </Section>

            <Section title="Movement" meta="from tracked positions">
              {hasProjection && robots.length > 0 ? (
                <MovementProfile robots={robots} team={num} />
              ) : (
                <div className="sec-empty">No movement data yet.</div>
              )}
            </Section>
          </div>
        </div>
      </div>
    </>
  );
}

// Distance covered + field positioning aggregated across a team's tracks.
// Field is 54 ft wide (normalized x·54, y·27 for feet conversions).
export function movementStats(robots) {
  let totalDist = 0;
  let offensiveSamples = 0;
  let samples = 0;
  for (const r of robots) {
    const offensive = (p) => (r.alliance === "red" ? p.x > 0.5 : p.x < 0.5);
    for (let i = 0; i < r.path.length; i++) {
      const p = r.path[i];
      samples += 1;
      if (offensive(p)) offensiveSamples += 1;
      if (i > 0) {
        const q = r.path[i - 1];
        totalDist += Math.hypot((p.x - q.x) * 54, (p.y - q.y) * 27);
      }
    }
  }
  const matches = new Set(robots.map((r) => r.match_key)).size || 1;
  return {
    matches,
    avgDistance: Math.round(totalDist / matches),
    offensiveShare: samples ? Math.round((offensiveSamples / samples) * 100) : null,
  };
}

function MovementProfile({ robots }) {
  const s = movementStats(robots);
  return (
    <div className="stats" style={{ borderBottom: 0 }}>
      <div className="stat">
        <div className="l">Avg distance / match</div>
        <div className="v">{s.avgDistance}<span className="unit"> ft</span></div>
      </div>
      <div className="stat">
        <div className="l">Time in opponent half</div>
        <div className="v">{s.offensiveShare == null ? "—" : `${s.offensiveShare}%`}</div>
      </div>
    </div>
  );
}

// ─── Auto gallery ────────────────────────────────────────────

// Distinct overlay colors for stacking several autos on one field.
export const OVERLAY_COLORS = [
  "oklch(0.72 0.17 35)", "oklch(0.72 0.15 250)", "oklch(0.75 0.15 145)",
  "oklch(0.80 0.14 85)", "oklch(0.72 0.15 300)", "oklch(0.78 0.12 195)",
  "oklch(0.65 0.18 5)", "oklch(0.82 0.10 120)",
];

// A team's auto segment (t = 0..autoEnd) for each tracked match.
export function useTeamAutos(num, enabled = true) {
  const request = useRobotTracks(enabled ? { teamKey: String(num) } : null);
  const { robots, loading } = request;
  const autos = React.useMemo(() => (
    robots
      .map((r) => ({
        ...r,
        path: r.path.filter((p) => p.t <= REBUILT_TIMING.autoEnd),
      }))
      .filter((r) => r.path.length > 1)
  ), [robots]);
  return { ...request, autos, loading };
}

export function TeamAutosView({ num }) {
  const data = useData();
  const t = data.getTeam(num);
  const { autos, loading, error, retry } = useTeamAutos(num);
  const [overlay, setOverlay] = React.useState(false);

  if (!t && !data.loading) {
    return <Empty title="Team not found" action={<Link className="btn" to="/teams">All teams</Link>} />;
  }

  return (
    <>
      <div className="view-head">
        <div>
          <h1>
            <span className="mono">{num}</span>
            {teamNickname(t, num) && <span>{teamNickname(t, num)}</span>}
            <span className="sub">· autonomous paths</span>
          </h1>
          <div className="lede">First {REBUILT_TIMING.autoEnd} seconds of every tracked match — start dot, end square</div>
        </div>
        <div className="tail">
          <div style={{ width: 170 }}>
            <ToggleRow on={overlay} onChange={setOverlay}>Overlay on one field</ToggleRow>
          </div>
          <Link className="btn" to={`/teams/${num}`}>Team page</Link>
        </div>
      </div>

      <div className="view-body">
        {error ? (
          <Empty title="Auto paths couldn't be loaded" sub={error}
            action={<button className="btn" onClick={retry}>Retry</button>} />
        ) : loading ? (
          <Empty title="Loading robot tracks…" />
        ) : autos.length === 0 ? (
          <Empty
            icon="bot"
            title="No auto paths yet"
            sub="Track this team's matches with a calibration attached — auto paths are cut from the first 20 seconds of each tracked match."
            action={<Link className="btn primary" to="/track">Track a match</Link>}
          />
        ) : overlay ? (
          <div style={{ maxWidth: 900, margin: "0 auto", padding: 16 }}>
            <FieldSchematic showLabels summary={`${autos.length} autonomous paths for team ${num}.`}>
              {autos.map((a, i) => (
                <AutoPath key={a.id} path={a.path} color={OVERLAY_COLORS[i % OVERLAY_COLORS.length]} opacity={0.85} />
              ))}
            </FieldSchematic>
            <div className="row" style={{ flexWrap: "wrap", gap: 12, padding: "10px 2px" }}>
              {autos.map((a, i) => {
                const m = data.getMatch(a.match_key);
                return (
                  <Link key={a.id} to={`/jobs/${a.job_id}/video?lineup=1`} className="row link" style={{ gap: 6, fontSize: 12 }}>
                    <span style={{ width: 10, height: 10, borderRadius: 2, background: OVERLAY_COLORS[i % OVERLAY_COLORS.length] }} />
                    <span className="mono">{m?.label || a.match_key}</span>
                  </Link>
                );
              })}
            </div>
          </div>
        ) : (
          <div className="gallery">
            {autos.map((a) => {
              const m = data.getMatch(a.match_key);
              const onRed = a.alliance === "red";
              const scored = hasScore(m);
              const won = scored && (onRed ? m.rScore > m.bScore : m.bScore > m.rScore);
              const tied = scored && m.rScore === m.bScore;
              return (
                <div key={a.id} className="cell">
                  <div className="cap">
                    <Link className="m link" to={`/matches/${a.match_key}`}>{m?.label || a.match_key}</Link>
                    <span className="r">{data.getEvent(m?.event_id)?.code}</span>
                    {scored && (
                      <span className="r" style={{ color: won ? "var(--ok)" : "var(--text-3)" }}>
                        {tied ? "T" : won ? "W" : "L"} {onRed ? m.rScore : m.bScore}–{onRed ? m.bScore : m.rScore}
                      </span>
                    )}
                    <Link className="tail link" to={`/jobs/${a.job_id}/video?lineup=1`}>Review auto</Link>
                  </div>
                  <FieldSchematic showLabels={false}
                    summary={`Autonomous path for team ${num} in ${m?.label || a.match_key}.`}>
                    <AutoPath path={a.path} alliance={a.alliance} />
                  </FieldSchematic>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </>
  );
}
