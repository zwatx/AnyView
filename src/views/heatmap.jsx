// src/views/heatmap.jsx — heatmap explorer + single-match heatmap
//
// Phase sections: auto / teleop / endgame come from match-relative time;
// active / inactive use the 2026 shift model (which alliance is allowed to
// score at t), computed per robot from its match + alliance.

import React from "react";
import { Icon } from "../icons.jsx";
import { Link, useRoute, qs } from "../router.jsx";
import { Note, Segmented, Section, Checkbox, AreaTabs } from "../primitives.jsx";
import { TeamPicker } from "../picker.jsx";
import { FieldSchematic, HeatmapLayer, heatmapPeak } from "../field.jsx";
import { useData, useRobotTracks, phaseOfT, allianceActiveAt } from "../store.jsx";
import { teamNickname } from "../util.js";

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
  const tracked = data.matches.find((m) => m.has_projection);
  const fromTracked = tracked && [...tracked.red, ...tracked.blue].find((n) => n !== exclude);
  return fromTracked || data.teams.find((t) => t.num !== exclude)?.num || 0;
}

export function HeatmapExplorerView() {
  const data = useData();
  const { query, setQuery } = useRoute();
  const [resolution, setResolution] = React.useState(50);
  const [intensity, setIntensity] = React.useState(1);

  const anyTracked = data.matches.some((m) => m.has_projection);
  const team = Number(query.team) || defaultTeam(data);
  const team2 = Number(query.team2) || 0;
  const compare = !!team2;
  const phase = PHASE_ITEMS.some((p) => p.id === query.phase) ? query.phase : "all";
  const selectedKeys = query.matches ? new Set(query.matches.split(",")) : null;

  const teamA = useRobotTracks(team ? { teamKey: String(team) } : null);
  const teamB = useRobotTracks(compare ? { teamKey: String(team2) } : null);
  const requestFailures = [teamA, teamB].filter((request) => request.error);

  const trackedMatchesFor = (num) =>
    data.matches.filter((m) => m.has_projection && (m.red.includes(num) || m.blue.includes(num)));
  const includedMatches = trackedMatchesFor(team);

  if (!anyTracked) {
    return (
      <>
        <AreaTabs area="teams" current="heatmaps" />
        <div className="view-head">
          <div>
            <h1>Heatmaps</h1>
            <div className="lede">Where robots spend their time on the field</div>
          </div>
        </div>
        <div className="view-body" style={{ padding: "16px var(--gutter)" }}>
          <Note
            title="No robot data to map yet"
            detail="Heatmaps are built from field-projected robot positions. Analyze a match with a calibration attached and team heatmaps appear here."
            action={<Link className="btn primary" to="/track"><Icon name="plus" size={12} /> New analysis</Link>}
          />
        </div>
      </>
    );
  }

  const panels = [
    { team, tracks: teamA, scope: selectedKeys },
    ...(compare ? [{ team: team2, tracks: teamB, scope: null }] : []),
  ].map((panel) => ({
    ...panel,
    pts: phasePoints(panel.tracks.robots, phase, data.getMatch, panel.scope),
  }));
  const sharedPeak = compare
    ? Math.max(...panels.map((panel) => heatmapPeak(panel.pts, resolution)))
    : null;

  return (
    <>
      <AreaTabs area="teams" current="heatmaps" />
      <div className="view-head">
        <div>
          <h1>Heatmaps</h1>
          <div className="lede">Where robots spend their time · sectioned by match phase</div>
        </div>
      </div>

      <div className="filterbar">
        <span>Phase</span>
        <Segmented label="Heatmap phase" value={phase} onChange={(v) => setQuery({ phase: v === "all" ? null : v })} items={PHASE_ITEMS} />
        <span className="sep" />
        <label className="range-control">
          <span>Resolution</span>
          <input type="range" min="20" max="80" step="2" value={resolution}
            aria-describedby="heatmap-resolution-value"
            onChange={(e) => setResolution(+e.target.value)} />
          <output id="heatmap-resolution-value" className="mono">{resolution}</output>
        </label>
        <label className="range-control">
          <span>Intensity</span>
          <input type="range" min="0.5" max="2" step="0.1" value={intensity}
            aria-describedby="heatmap-intensity-value"
            onChange={(e) => setIntensity(+e.target.value)} />
          <output id="heatmap-intensity-value" className="mono">{intensity.toFixed(1)}×</output>
        </label>
      </div>

      {requestFailures.length > 0 && (
        <div className="view-body" style={{ padding: "14px var(--gutter) 0" }}>
          <Note icon="warn" title="Heatmap tracks couldn't be loaded"
            detail={requestFailures.map((request) => request.error).join(" · ")}
            action={<button className="btn sm" onClick={() => requestFailures.forEach((request) => request.retry())}>Retry</button>} />
        </div>
      )}

      <div className="heatmap-layout">
        <div className="heatmap-sidebar">
          <Section title="Subject">
            <div style={{ padding: "10px 12px", display: "grid", gap: 10 }}>
              <label className="field">
                <span className="l">Team</span>
                <TeamPicker
                  value={team}
                  onChange={(id) => id && setQuery({ team: id, matches: null })}
                />
                {!query.team && (
                  <span className="help">Showing the first team with projected tracking data.</span>
                )}
              </label>
              <label className="field">
                <span className="l">Compare with</span>
                <TeamPicker
                  value={team2 || null}
                  onChange={(id) => setQuery({ team2: id })}
                  exclude={team}
                  placeholder="No comparison"
                  clearLabel="None"
                />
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
                      <div key={m.id} className="row" style={{ justifyContent: "space-between", gap: 4 }}>
                        <Checkbox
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
                        <Link
                          className="icon-btn"
                          title="Open this match — heatmap + video, same phase"
                          aria-label={`Open ${m.label} heatmap and video`}
                          to={`/matches/${m.id}${qs({ panels: "heatmap,video", phase: phase === "all" ? null : phase })}`}
                        >
                          <Icon name="open" size={11} />
                        </Link>
                      </div>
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
                <span>0</span><span>relative density</span><span>{compare ? "shared peak" : "panel peak"}</span>
              </div>
              <p className="help" style={{ marginTop: 8 }}>
                {compare
                  ? "Both teams use the same peak, so color strength is directly comparable."
                  : "The selected team's busiest area defines the peak color."}
              </p>
            </div>
          </Section>
        </div>

        <div className="heatmap-content">
          <div className={`heatmap-panels ${compare ? "compare" : ""}`}>
            {panels.map((p) => {
              const t = data.getTeam(p.team);
              const pts = p.pts;
              const matchCount = new Set(
                p.tracks.robots.filter((r) => !p.scope || p.scope.has(r.match_key)).map((r) => r.match_key),
              ).size;
              return (
                <div key={p.team}>
                  <div className="row" style={{ padding: "0 2px 7px", fontSize: 12.5 }}>
                    <Link className="link" to={`/teams/${p.team}`}>
                      <span className="mono" style={{ fontWeight: 650 }}>{p.team}</span> <span className="muted">{teamNickname(t, p.team)}</span>
                    </Link>
                    <span className="grow" />
                    <span className="muted mono" style={{ fontSize: 11 }}>
                      {p.tracks.loading ? "loading…" : `${matchCount} matches · ${pts.length.toLocaleString()} samples`}
                    </span>
                  </div>
                  <FieldSchematic showLabels
                    summary={`${pts.length} heatmap samples for team ${p.team} across ${matchCount} matches.`}>
                    <HeatmapLayer points={pts} resolution={resolution} intensity={intensity} domainMax={sharedPeak} />
                  </FieldSchematic>
                  {!p.tracks.loading && pts.length === 0 && (
                    <div className="tbl-note" style={{ textAlign: "center" }}>
                      No samples for this phase — {teamNickname(t, p.team) || p.team} has no tracked data here yet.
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
