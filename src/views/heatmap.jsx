// src/views/heatmap.jsx — heatmap explorer + single-match heatmap
//
// Phase sections: auto / teleop / endgame come from match-relative time;
// active / inactive use the 2026 shift model (which alliance is allowed to
// score at t), computed per robot from its match + alliance.

import React from "react";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { Empty, Note, Segmented, Section, Checkbox } from "../primitives.jsx";
import { FieldSchematic, HeatmapLayer } from "../field.jsx";
import { useData, useRobotTracks, phaseOfT, allianceActiveAt } from "../store.jsx";
import { ScoreBand } from "./matches.jsx";

export const PHASE_ITEMS = [
  { id: "all", label: "All" },
  { id: "auto", label: "Auto" },
  { id: "teleop", label: "Teleop" },
  { id: "endgame", label: "Endgame" },
  { id: "active", label: "Active shifts" },
  { id: "inactive", label: "Inactive shifts" },
];

// Points from one robot-track filtered to a phase section.
export function robotPhasePoints(robot, phase, getMatch) {
  if (phase === "all") return robot.path;
  if (phase === "active" || phase === "inactive") {
    const m = getMatch(robot.match_key);
    const want = phase === "active";
    return robot.path.filter((p) => allianceActiveAt(p.t, m, robot.alliance) === want);
  }
  return robot.path.filter((p) => phaseOfT(p.t) === phase);
}

export function phasePoints(robots, phase, getMatch, matchKeys = null) {
  return robots
    .filter((r) => !matchKeys || matchKeys.has(r.match_key))
    .flatMap((r) => robotPhasePoints(r, phase, getMatch));
}

// ─── Explorer ────────────────────────────────────────────────

function defaultTeam(data, exclude) {
  const tracked = data.matches.find((m) => m.tracked);
  const fromTracked = tracked && [...tracked.red, ...tracked.blue].find((n) => n !== exclude);
  return fromTracked || data.teams.find((t) => t.num !== exclude)?.num || 0;
}

export function HeatmapExplorerView() {
  const data = useData();
  const { query, setQuery } = useRoute();
  const [resolution, setResolution] = React.useState(50);
  const [intensity, setIntensity] = React.useState(1);

  const anyTracked = data.matches.some((m) => m.tracked);
  const team = Number(query.team) || defaultTeam(data);
  const team2 = Number(query.team2) || 0;
  const compare = !!team2;
  const phase = PHASE_ITEMS.some((p) => p.id === query.phase) ? query.phase : "all";
  const selectedKeys = query.matches ? new Set(query.matches.split(",")) : null;

  const teamA = useRobotTracks(team ? { teamKey: String(team) } : null);
  const teamB = useRobotTracks(compare ? { teamKey: String(team2) } : null);

  const trackedMatchesFor = (num) =>
    data.matches.filter((m) => m.tracked && (m.red.includes(num) || m.blue.includes(num)));
  const includedMatches = trackedMatchesFor(team);

  if (!anyTracked) {
    return (
      <>
        <div className="view-head">
          <div>
            <h1>Heatmaps</h1>
            <div className="lede">Where robots spend their time on the field</div>
          </div>
        </div>
        <div className="view-body" style={{ padding: 16 }}>
          <Note
            title="No robot data to map yet"
            detail="Heatmaps are built from tracked robot positions. Track a match with a calibration attached and team heatmaps appear here."
            action={<Link className="btn primary" to="/track"><Icon name="plus" size={12} /> Track a match</Link>}
          />
        </div>
      </>
    );
  }

  const panels = [
    { team, tracks: teamA, scope: selectedKeys },
    ...(compare ? [{ team: team2, tracks: teamB, scope: null }] : []),
  ];

  return (
    <>
      <div className="view-head">
        <div>
          <h1>Heatmaps</h1>
          <div className="lede">Where robots spend their time · sectioned by match phase</div>
        </div>
      </div>

      <div className="filterbar">
        <span>Phase</span>
        <Segmented value={phase} onChange={(v) => setQuery({ phase: v === "all" ? null : v })} items={PHASE_ITEMS} />
        <span className="sep" />
        <span>Resolution</span>
        <input type="range" min="20" max="80" step="2" value={resolution} onChange={(e) => setResolution(+e.target.value)} style={{ width: 90 }} />
        <span>Intensity</span>
        <input type="range" min="0.5" max="2" step="0.1" value={intensity} onChange={(e) => setIntensity(+e.target.value)} style={{ width: 90 }} />
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "240px 1fr", flex: 1, minHeight: 0 }}>
        <div style={{ borderRight: "1px solid var(--border)", background: "var(--bg-2)", overflow: "auto" }}>
          <Section title="Subject">
            <div style={{ padding: "10px 12px", display: "grid", gap: 10 }}>
              <label className="field">
                <span className="l">Team</span>
                <select className="input" value={team} onChange={(e) => setQuery({ team: e.target.value, matches: null })}>
                  {data.teams.map((t) => <option key={t.num} value={t.num}>{t.num} — {t.name}</option>)}
                </select>
              </label>
              <label className="field">
                <span className="l">Compare with</span>
                <select className="input" value={team2 || ""} onChange={(e) => setQuery({ team2: e.target.value || null })}>
                  <option value="">— none —</option>
                  {data.teams.filter((t) => t.num !== team).map((t) => <option key={t.num} value={t.num}>{t.num} — {t.name}</option>)}
                </select>
              </label>
              <Link className="btn sm" to={`/teams/${team}/autos`}>
                <Icon name="topdown" size={11} /> View {team} autos
              </Link>
            </div>
          </Section>

          {!compare && (
            <Section title="Matches included" meta={selectedKeys ? `${selectedKeys.size} of ${includedMatches.length}` : "all"}>
              {includedMatches.length === 0 ? (
                <div className="sec-empty">No tracked matches for team {team} yet.</div>
              ) : (
                <div style={{ padding: "8px 12px", display: "grid", gap: 6 }}>
                  {includedMatches.map((m) => {
                    const checked = !selectedKeys || selectedKeys.has(m.id);
                    return (
                      <Checkbox
                        key={m.id}
                        checked={checked}
                        onChange={(v) => {
                          const next = new Set(selectedKeys || includedMatches.map((x) => x.id));
                          if (v) next.add(m.id); else next.delete(m.id);
                          const all = next.size === includedMatches.length;
                          setQuery({ matches: all ? null : [...next].join(",") });
                        }}
                      >
                        <span className="mono">{m.label}</span>
                        <span className="muted" style={{ marginLeft: 6, fontSize: 11 }}>{data.getEvent(m.event_id)?.code}</span>
                      </Checkbox>
                    );
                  })}
                  {selectedKeys && (
                    <button className="btn sm ghost" onClick={() => setQuery({ matches: null })}>Select all</button>
                  )}
                </div>
              )}
            </Section>
          )}

          <Section title="Color scale">
            <div style={{ padding: "10px 12px" }}>
              <div style={{
                height: 10, borderRadius: 4, marginBottom: 4,
                background: "linear-gradient(to right, transparent, oklch(0.6 0.18 200) 30%, oklch(0.78 0.20 200))",
              }} />
              <div className="row mono" style={{ justifyContent: "space-between", fontSize: 10.5, color: "var(--text-3)" }}>
                <span>0</span><span>median</span><span>peak</span>
              </div>
            </div>
          </Section>
        </div>

        <div style={{ overflow: "auto", padding: 14 }}>
          <div style={{ display: "grid", gridTemplateColumns: compare ? "1fr 1fr" : "1fr", gap: 16, maxWidth: compare ? undefined : 900, margin: compare ? undefined : "0 auto" }}>
            {panels.map((p) => {
              const t = data.getTeam(p.team);
              const pts = phasePoints(p.tracks.robots, phase, data.getMatch, p.scope);
              const matchCount = new Set(
                p.tracks.robots.filter((r) => !p.scope || p.scope.has(r.match_key)).map((r) => r.match_key),
              ).size;
              return (
                <div key={p.team}>
                  <div className="row" style={{ padding: "0 2px 7px", fontSize: 12.5 }}>
                    <Link className="link" to={`/teams/${p.team}`}>
                      <span className="mono" style={{ fontWeight: 650 }}>{p.team}</span> <span className="muted">{t?.name}</span>
                    </Link>
                    <span className="grow" />
                    <span className="muted mono" style={{ fontSize: 11 }}>
                      {p.tracks.loading ? "loading…" : `${matchCount} matches · ${pts.length.toLocaleString()} samples`}
                    </span>
                  </div>
                  <FieldSchematic showLabels>
                    <HeatmapLayer points={pts} resolution={resolution} intensity={intensity} />
                  </FieldSchematic>
                  {!p.tracks.loading && pts.length === 0 && (
                    <div className="tbl-note" style={{ textAlign: "center" }}>
                      No samples for this phase — {t?.name || p.team} has no tracked data here yet.
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </>
  );
}

// ─── Single-match heatmap ────────────────────────────────────

export function MatchHeatmapView({ matchKey }) {
  const data = useData();
  const { query, setQuery } = useRoute();
  const match = data.getMatch(matchKey);
  const { robots, loading } = useRobotTracks(match?.tracked ? { matchKey } : null);
  const phase = PHASE_ITEMS.some((p) => p.id === query.phase) ? query.phase : "all";

  if (!match) {
    if (data.loading) return null;
    return <Empty title="Match not found" action={<Link className="btn" to="/matches">All matches</Link>} />;
  }

  const byAlliance = (alliance) =>
    phasePoints(robots.filter((r) => r.alliance === alliance), phase, () => match);

  return (
    <>
      <div className="view-head" style={{ paddingTop: 12, paddingBottom: 10 }}>
        <div>
          <h1>
            {match.label}
            <span className="sub">{data.getEvent(match.event_id)?.name} · heatmap</span>
          </h1>
        </div>
        <div className="tail">
          <Segmented value={phase} onChange={(v) => setQuery({ phase: v === "all" ? null : v })} items={PHASE_ITEMS} />
          <Link className="btn" to={`/matches/${match.id}`}>
            <Icon name="play" size={12} /> Review
          </Link>
        </div>
      </div>
      <ScoreBand match={match} />

      <div className="view-body" style={{ padding: 16 }}>
        {!match.tracked ? (
          <Note
            title="No robot data for this match"
            detail="Track this match with a calibration attached to build its heatmap."
            action={<Link className="btn primary" to={`/track?match=${match.id}`}>Track this match</Link>}
          />
        ) : loading ? (
          <Empty title="Loading robot tracks…" />
        ) : (
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
            {["red", "blue"].map((alliance) => {
              const pts = byAlliance(alliance);
              return (
                <div key={alliance}>
                  <div className="row" style={{ padding: "0 2px 7px", fontSize: 12.5 }}>
                    <span style={{ color: `var(--${alliance})`, fontWeight: 600 }}>
                      {alliance === "red" ? "Red alliance" : "Blue alliance"}
                    </span>
                    <span className="grow" />
                    <span className="muted mono" style={{ fontSize: 11 }}>{pts.length.toLocaleString()} samples</span>
                  </div>
                  <FieldSchematic showLabels={false}>
                    <HeatmapLayer points={pts} alliance={alliance} />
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
