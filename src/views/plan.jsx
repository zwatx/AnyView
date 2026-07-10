// src/views/plan.jsx — match planner
//
// Pick an upcoming match (auto-fills both alliances) or type six team
// numbers, then compare: auto paths, phase heatmaps, movement stats, record.
// All state lives in the query string so a plan is shareable.

import React from "react";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { Empty, Segmented } from "../primitives.jsx";
import { MatchPicker } from "../picker.jsx";
import { FieldSchematic, HeatmapLayer, AutoPath } from "../field.jsx";
import { useData, useRobotTracks, REBUILT_TIMING } from "../store.jsx";
import { useMyTeam } from "../team.js";
import { movementStats, OVERLAY_COLORS } from "./teams.jsx";
import { PHASE_ITEMS, phasePoints } from "./heatmap.jsx";

function parseTeams(csv) {
  return String(csv || "")
    .split(",")
    .map((s) => Number(s.trim()))
    .filter((n) => Number.isFinite(n) && n > 0)
    .slice(0, 3);
}

export function PlanView() {
  const data = useData();
  const { query, setQuery } = useRoute();
  const myTeam = useMyTeam();

  const match = query.match ? data.getMatch(query.match) : null;
  const red = match ? match.red : parseTeams(query.red);
  const blue = match ? match.blue : parseTeams(query.blue);
  const phase = PHASE_ITEMS.some((p) => p.id === query.phase) ? query.phase : "all";
  const ready = red.length > 0 || blue.length > 0;

  const plannable = data.matches.filter((m) => m.red.length && m.blue.length);
  const upcoming = plannable.filter((m) => !m.played);

  // Quick picks: your team's next matches when a team is set, otherwise the
  // next few on the schedule. The full select below stays as the fallback.
  const byTime = (a, b) => (a.ts || Infinity) - (b.ts || Infinity);
  const quick = (myTeam
    ? upcoming.filter((m) => m.red.includes(myTeam) || m.blue.includes(myTeam))
    : upcoming
  ).slice().sort(byTime).slice(0, 6);
  const quickTitle = myTeam && quick.length > 0 ? `Next for ${myTeam}` : "Next on the schedule";

  const setSlot = (alliance, idx, value) => {
    const current = alliance === "red" ? [...red] : [...blue];
    current[idx] = value;
    const cleaned = current.map((n) => (Number.isFinite(Number(n)) && Number(n) > 0 ? Number(n) : "")).join(",");
    setQuery({ match: null, [alliance]: cleaned.replace(/,+$/, "") || null });
  };

  return (
    <>
      <div className="view-head">
        <div>
          <h1>Match planner</h1>
          <div className="lede">Compare both alliances before a match — autos, positioning, and record from tracked data</div>
        </div>
        <div className="tail">
          {match && (
            <Link className="btn" to={`/matches/${match.id}`}>
              <Icon name="match" size={12} /> Open {match.label}
            </Link>
          )}
          {ready && <button className="btn ghost" onClick={() => setQuery({ match: null, red: null, blue: null })}>Clear</button>}
        </div>
      </div>

      <div className="plan-entry">
        <div className="col" style={{ gap: 10 }}>
          {quick.length > 0 && (
            <div className="plan-quick">
              <div className="pq-head">{quickTitle}</div>
              {quick.map((m) => {
                const highlight = (nums) => nums.map((n, i) => (
                  <React.Fragment key={`${n}-${i}`}>
                    {n === myTeam ? <b>{n}</b> : n}{i < nums.length - 1 ? "," : ""}
                  </React.Fragment>
                ));
                return (
                  <button
                    key={m.id}
                    type="button"
                    className={match?.id === m.id ? "active" : ""}
                    onClick={() => setQuery({ match: m.id, red: null, blue: null })}
                  >
                    <span className="m">{m.label}</span>
                    <span className="al">R {highlight(m.red)} vs B {highlight(m.blue)}</span>
                    <span className="when">{m.time}</span>
                  </button>
                );
              })}
            </div>
          )}
          <label className="field">
            <span className="l">Or any match</span>
            <MatchPicker
              value={match?.id || null}
              onChange={(id) => setQuery({ match: id, red: null, blue: null })}
              groups={[
                { label: "Upcoming", matches: upcoming.slice().sort(byTime) },
                { label: "Played", matches: plannable.filter((m) => m.played).slice().reverse() },
              ]}
              placeholder="Pick a match to auto-fill both alliances…"
              clearLabel="Clear"
            />
          </label>
          <label className="field">
            <span className="l" style={{ color: "var(--red)" }}>Red alliance</span>
            <div className="plan-slots">
              {[0, 1, 2].map((i) => (
                <input key={i} className="input" placeholder={`R${i + 1}`} value={red[i] ?? ""}
                  onChange={(e) => setSlot("red", i, e.target.value)} />
              ))}
            </div>
          </label>
        </div>
        <div className="vs">vs</div>
        <div className="col" style={{ gap: 10 }}>
          <label className="field">
            <span className="l">Phase for heatmaps</span>
            <Segmented value={phase} onChange={(v) => setQuery({ phase: v === "all" ? null : v })} items={PHASE_ITEMS} />
          </label>
          <label className="field">
            <span className="l" style={{ color: "var(--blue)" }}>Blue alliance</span>
            <div className="plan-slots">
              {[0, 1, 2].map((i) => (
                <input key={i} className="input" placeholder={`B${i + 1}`} value={blue[i] ?? ""}
                  onChange={(e) => setSlot("blue", i, e.target.value)} />
              ))}
            </div>
          </label>
        </div>
      </div>

      <div className="view-body">
        {!ready ? (
          <Empty
            icon="splitview"
            title="Pick a match or enter team numbers"
            sub="The board compares each team's autonomous paths, field heatmap, movement stats, and record side by side."
          />
        ) : (
          <div className="plan-board">
            {red.map((n) => <PlanColumn key={`r${n}`} num={n} alliance="red" phase={phase} />)}
            {blue.map((n) => <PlanColumn key={`b${n}`} num={n} alliance="blue" phase={phase} />)}
          </div>
        )}
        {ready && (
          <div className="tbl-note" style={{ borderTop: "1px solid var(--grid)" }}>
            Autos show the first {REBUILT_TIMING.autoEnd}s of each tracked match (start dot → end square), one color per match.
            Heatmaps respect the phase filter above. Click a team number for its full page.
          </div>
        )}
      </div>
    </>
  );
}

function PlanColumn({ num, alliance, phase }) {
  const data = useData();
  const team = data.getTeam(num);
  const teamMatches = data.matchesForTeam(num);
  const trackedCount = teamMatches.filter((m) => m.tracked).length;
  const trackRequest = useRobotTracks(trackedCount > 0 ? { teamKey: String(num) } : null);
  const { robots, loading } = trackRequest;

  const autos = React.useMemo(() => (
    robots
      .map((r) => ({ ...r, path: r.path.filter((p) => p.t <= REBUILT_TIMING.autoEnd) }))
      .filter((r) => r.path.length > 1)
  ), [robots]);
  const heatPts = phasePoints(robots, phase, data.getMatch);

  const played = teamMatches.filter((m) => m.played);
  const wins = played.filter((m) => (m.red.includes(num) ? m.rScore > m.bScore : m.bScore > m.rScore)).length;
  const ties = played.filter((m) => m.rScore === m.bScore).length;
  const stats = robots.length ? movementStats(robots) : null;

  return (
    <div className={`plan-col ${alliance}`}>
      <div className="head">
        <Link className="tn link" to={`/teams/${num}`}>{num}</Link>
        <span className="nm">{team?.name || "unknown team"}</span>
      </div>

      {trackRequest.error && (
        <div className="nodata">
          Track data unavailable. <button className="btn sm" onClick={trackRequest.retry}>Retry</button>
        </div>
      )}

      <div className="fieldbox">
        {loading ? (
          <div className="nodata">Loading tracks…</div>
        ) : autos.length > 0 ? (
          <>
            <FieldSchematic showLabels={false} summary={`${autos.length} autonomous paths for team ${num}.`}>
              {autos.map((a, i) => (
                <AutoPath key={a.id} path={a.path} color={OVERLAY_COLORS[i % OVERLAY_COLORS.length]} width={34} opacity={0.85} />
              ))}
            </FieldSchematic>
            <div className="row" style={{ justifyContent: "space-between", fontSize: 10.5, color: "var(--text-3)", paddingTop: 4 }}>
              <span>{autos.length} auto{autos.length === 1 ? "" : "s"}</span>
              <Link className="link" to={`/teams/${num}/autos`}>expand</Link>
            </div>
          </>
        ) : (
          <div className="nodata">No auto paths tracked.</div>
        )}
      </div>

      <div className="fieldbox">
        {robots.length > 0 && heatPts.length > 0 ? (
          <FieldSchematic showLabels={false}
            summary={`${heatPts.length} ${phase} heatmap samples for team ${num}.`}>
            <HeatmapLayer points={heatPts} alliance={alliance} resolution={40} />
          </FieldSchematic>
        ) : (
          <div className="nodata">{robots.length > 0 ? "No samples in this phase." : "No heatmap data."}</div>
        )}
      </div>

      <div className="facts">
        <div className="f"><span className="k">Record</span><span className="v">{wins}–{played.length - wins - ties}–{ties}</span></div>
        <div className="f"><span className="k">Played</span><span className="v">{played.length}</span></div>
        <div className="f"><span className="k">Tracked</span><span className="v">{trackedCount}</span></div>
        <div className="f"><span className="k">Avg dist / match</span><span className="v">{stats ? `${stats.avgDistance} ft` : "—"}</span></div>
        <div className="f"><span className="k">Opp. half time</span><span className="v">{stats?.offensiveShare != null ? `${stats.offensiveShare}%` : "—"}</span></div>
      </div>

      {trackedCount === 0 && !data.loading && (
        <div className="nodata">
          No tracked matches — schedule data only.{" "}
          <Link className="link accent" to="/track">Track one</Link>
        </div>
      )}
    </div>
  );
}
