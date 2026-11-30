// src/views/plan.jsx — match planner
//
// Pick an upcoming match (auto-fills both alliances) or type six team
// numbers. The board compares the alliances as units: one table of team
// facts, every tracked auto on one field (a color per team), and a combined
// position heatmap for the chosen phase (teleop by default). Below it, film
// of earlier analyzed matches involving any of the six teams, and the
// match's own strategy notes next to notes from those earlier matches.
// Lineup and phase live in the query string, so a plan is shareable.

import React from "react";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { Empty, Segmented } from "../primitives.jsx";
import { MatchPicker } from "../picker.jsx";
import { FieldSchematic, HeatmapLayer, AutoPath } from "../field.jsx";
import { useData, useRobotTracks, REBUILT_TIMING } from "../store.jsx";
import { teamNickname } from "../util.js";
import { useMyTeam } from "../team.js";
import { movementStats, OVERLAY_COLORS } from "./teams.jsx";
import { PHASE_ITEMS, phasePoints } from "./heatmap.jsx";
import { MatchNotes, FilmPlayer, latestCompleteJob, useMatchNotesList } from "./review.jsx";
import "../dashboard-workspace.css";

const DEFAULT_PHASE = "teleop";
// Per-team path colors, the same three on both alliances. Red and blue are
// left to the alliances themselves so a path never reads as the wrong side.
const TEAM_COLORS = [OVERLAY_COLORS[2], OVERLAY_COLORS[3], OVERLAY_COLORS[4]];
const FILM_LIMIT = 8;

function parseTeams(csv) {
  return String(csv || "")
    .split(",")
    .map((s) => Number(s.trim()))
    .map((n) => Number.isFinite(n) && n > 0 ? n : null)
    .slice(0, 3);
}

const byTime = (a, b) => (a.ts || Infinity) - (b.ts || Infinity);
const byNewest = (a, b) => Number(b.ts || 0) - Number(a.ts || 0) || String(b.id).localeCompare(String(a.id));


export function PlanView() {
  const data = useData();
  const { query, setQuery } = useRoute();
  const myTeam = useMyTeam();

  const match = query.match ? data.getMatch(query.match) : null;
  const redSlots = match ? match.red : parseTeams(query.red);
  const blueSlots = match ? match.blue : parseTeams(query.blue);
  const red = redSlots.filter(Boolean);
  const blue = blueSlots.filter(Boolean);
  const phase = PHASE_ITEMS.some((p) => p.id === query.phase) ? query.phase : DEFAULT_PHASE;
  const ready = red.length > 0 || blue.length > 0;
  const selectedTeams = [...red, ...blue];
  const duplicateTeams = new Set(selectedTeams.filter((num, index) => selectedTeams.indexOf(num) !== index));
  const unknownTeams = new Set(data.loaded ? selectedTeams.filter((num) => !data.getTeam(num)) : []);
  const entryIssues = [
    ...(duplicateTeams.size ? [`Remove duplicate team${duplicateTeams.size === 1 ? "" : "s"}: ${[...duplicateTeams].join(", ")}`] : []),
    ...(unknownTeams.size ? [`Not on a synced schedule: ${[...unknownTeams].join(", ")}`] : []),
  ];

  const plannable = data.matches.filter((m) => m.red.length && m.blue.length);
  const upcoming = plannable.filter((m) => !m.played);

  // Quick picks: your team's next matches when a team is set, otherwise the
  // next few on the schedule; with nothing left to play, the latest analyzed
  // matches. The picker stays as the full fallback.
  const mineUpcoming = myTeam ? upcoming.filter((m) => m.red.includes(myTeam) || m.blue.includes(myTeam)) : [];
  const nextUp = (mineUpcoming.length ? mineUpcoming : upcoming).slice().sort(byTime).slice(0, 8);
  const quick = nextUp.length ? nextUp
    : plannable.filter((m) => m.played && m.tracked).sort(byNewest).slice(0, 8);
  const quickTitle = mineUpcoming.length ? `Next for ${myTeam}`
    : nextUp.length ? "Next on the schedule" : "Recently analyzed";

  const six = new Set(selectedTeams);
  const film = six.size === 0 ? [] : data.matches
    .filter((m) => m.played && m.tracked && [...m.red, ...m.blue].some((n) => six.has(n)))
    .sort(byNewest)
    .slice(0, FILM_LIMIT);

  const setSlot = (alliance, idx, value) => {
    const lineup = { red: [...redSlots], blue: [...blueSlots] };
    lineup[alliance][idx] = value;
    setQuery({ match: null, red: lineup.red.join(",").replace(/,+$/, "") || null,
      blue: lineup.blue.join(",").replace(/,+$/, "") || null });
  };
  const ev = match ? data.getEvent(match.event_id) : null;

  return (
    <>
      <div className="view-head">
        <div>
          <h1>
            {match ? `Plan ${match.label}` : "Plan a match"}
            {ev && <span className="sub">{ev.code} — {ev.name}</span>}
          </h1>
          <div className="lede">
            {match
              ? [match.played ? "Played" : "Scheduled", match.time !== "—" && match.time].filter(Boolean).join(" · ")
              : "Compare both alliances before a match: autos, teleop positioning, record, film and notes"}
          </div>
        </div>
        <div className="tail">
          {match && (
            <Link className="btn" to={`/matches/${match.id}`}>
              <Icon name="match" size={12} /> Open {match.label}
            </Link>
          )}
          {ready && <button type="button" className="btn ghost" onClick={() => setQuery({ match: null, red: null, blue: null })}>Clear</button>}
        </div>
      </div>

      <div className="view-body">
        <div className="pl">
          <section className="dw-tile" aria-label="Choose the lineup">
            <div className="pl-setup">
              <label className="field">
                <span className="l">Match</span>
                <MatchPicker
                  value={match?.id || null}
                  onChange={(id) => setQuery({ match: id, red: null, blue: null })}
                  groups={[
                    { label: "Upcoming", matches: upcoming.slice().sort(byTime) },
                    { label: "Played", matches: plannable.filter((m) => m.played).slice().reverse() },
                  ]}
                  placeholder="Pick a match to fill both alliances…"
                  clearLabel="Clear"
                />
              </label>
              <div className="field">
                <span className="l">Or type six teams</span>
                <div className="pl-lineup">
                  {[0, 1, 2].map((i) => (
                    <input key={`r${i}`} className="input red" placeholder={`R${i + 1}`} value={redSlots[i] ?? ""}
                      inputMode="numeric"
                      aria-label={`Red alliance team ${i + 1}`}
                      aria-invalid={duplicateTeams.has(redSlots[i]) || unknownTeams.has(redSlots[i]) || undefined}
                      onChange={(e) => setSlot("red", i, e.target.value.replace(/\D/g, ""))} />
                  ))}
                  <span className="vs" aria-hidden="true">vs</span>
                  {[0, 1, 2].map((i) => (
                    <input key={`b${i}`} className="input blue" placeholder={`B${i + 1}`} value={blueSlots[i] ?? ""}
                      inputMode="numeric"
                      aria-label={`Blue alliance team ${i + 1}`}
                      aria-invalid={duplicateTeams.has(blueSlots[i]) || unknownTeams.has(blueSlots[i]) || undefined}
                      onChange={(e) => setSlot("blue", i, e.target.value.replace(/\D/g, ""))} />
                  ))}
                </div>
              </div>
            </div>
            {quick.length > 0 && (
              <div className="pl-quick" role="group" aria-label={quickTitle}>
                <span className="pl-quick-l">{quickTitle}</span>
                {quick.map((m) => (
                  <button key={m.id} type="button" aria-pressed={match?.id === m.id}
                    title={`Red ${m.red.join(", ")} vs blue ${m.blue.join(", ")}`}
                    onClick={() => setQuery({ match: m.id, red: null, blue: null })}>
                    <span className="m">{m.label}</span>
                    <span className="w">{[data.getEvent(m.event_id)?.code, m.time !== "—" && m.time].filter(Boolean).join(" · ")}</span>
                  </button>
                ))}
              </div>
            )}
            {entryIssues.length > 0 && <p className="pl-issue" role="alert">{entryIssues.join(" · ")}</p>}
          </section>

          {!ready ? (
            <Empty
              icon="splitview"
              title="Pick a match or type team numbers"
              sub="The board compares both alliances: every tracked auto, teleop positioning, record, film of earlier matches and your notes."
            />
          ) : entryIssues.length > 0 ? (
            <Empty
              icon="warn"
              title="Fix the alliance lineup"
              sub="Each team can appear once and must be on a synced schedule before the comparison is reliable."
            />
          ) : (
            <>
              <div className="pl-toolbar">
                <span className="l">Position maps</span>
                <Segmented label="Position map phase" value={phase}
                  onChange={(v) => setQuery({ phase: v === DEFAULT_PHASE ? null : v })} items={PHASE_ITEMS} />
              </div>
              <div className="pl-board">
                <AllianceBoard alliance="red" teams={red} phase={phase} myTeam={myTeam} />
                <AllianceBoard alliance="blue" teams={blue} phase={phase} myTeam={myTeam} />
              </div>
              <div className="pl-lower">
                <FilmTile key={film.map((m) => m.id).join(",")} film={film} teams={[...red, ...blue]} />
                <NotesTile match={match} film={film} />
              </div>
            </>
          )}
        </div>
      </div>
    </>
  );
}

// ─── One alliance ────────────────────────────────────────────

function useTeamTracks(data, num) {
  const tracked = num ? data.matchesForTeam(num).some((m) => m.tracked) : false;
  return useRobotTracks(tracked ? { teamKey: String(num) } : null);
}

function AllianceBoard({ alliance, teams, phase, myTeam }) {
  const data = useData();
  // Exactly three hook calls, whatever the lineup length.
  const requests = [useTeamTracks(data, teams[0]), useTeamTracks(data, teams[1]), useTeamTracks(data, teams[2])];
  const loading = requests.some((r, i) => teams[i] && r.loading);
  const failed = requests.filter((r, i) => teams[i] && r.error);

  const rows = teams.map((num, i) => {
    const robots = requests[i].robots;
    const matches = data.matchesForTeam(num);
    const played = matches.filter((m) => m.played && m.rScore != null);
    const wins = played.filter((m) => (m.red.includes(num) ? m.rScore > m.bScore : m.bScore > m.rScore)).length;
    const ties = played.filter((m) => m.rScore === m.bScore).length;
    const autos = robots
      .map((r) => ({ ...r, path: r.path.filter((p) => p.t <= REBUILT_TIMING.autoEnd) }))
      .filter((r) => r.path.length > 1);
    return {
      num, color: TEAM_COLORS[i], team: data.getTeam(num), robots, autos,
      played: matches.filter((m) => m.played).length,
      tracked: matches.filter((m) => m.tracked).length,
      record: played.length ? `${wins}–${played.length - wins - ties}–${ties}` : null,
      stats: robots.length ? movementStats(robots) : null,
    };
  });
  const allRobots = rows.flatMap((row) => row.robots);
  const heat = phasePoints(allRobots, phase, data.getMatch);
  const autoCount = rows.reduce((sum, row) => sum + row.autos.length, 0);
  const tracked = rows.reduce((sum, row) => sum + row.tracked, 0);
  const played = rows.reduce((sum, row) => sum + row.played, 0);
  const phaseLabel = PHASE_ITEMS.find((p) => p.id === phase)?.label || phase;
  const name = alliance === "red" ? "Red" : "Blue";

  const mapState = (hasData, emptyText) => {
    if (failed.length) {
      return (
        <div className="dw-map-empty">
          <span>Track data couldn't be loaded. <button type="button" className="link-button" onClick={() => failed.forEach((r) => r.retry())}>Retry</button></span>
        </div>
      );
    }
    if (loading && !hasData) return <div className="dw-map-empty" role="status">Loading tracks…</div>;
    if (!hasData) return <div className="dw-map-empty">{emptyText}</div>;
    return null;
  };

  return (
    <section className={`dw-tile pl-alliance ${alliance}`} aria-labelledby={`pl-${alliance}`}>
      <header className="pl-alliance-h">
        <h2 id={`pl-${alliance}`}>{name} alliance</h2>
        <span className="meta">{tracked} of {played} played team-matches tracked</span>
      </header>

      <table className="pl-teams">
        <thead>
          <tr>
            <th scope="col">Team</th>
            <th scope="col">Record</th>
            <th scope="col" className="hide-sm">Tracked</th>
            <th scope="col">Autos</th>
            <th scope="col" title="Average distance driven per tracked match">Dist / match</th>
            <th scope="col" className="hide-sm" title="Share of tracked time spent in the opponent half">Opp. half</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.num} className={row.num === myTeam ? "mine" : undefined}>
              <td className="team">
                <Link className="pl-team" to={`/teams/${row.num}`}>
                  <span className="sw" style={{ background: row.color }} aria-hidden="true" />
                  <span className="tn">{row.num}</span>
                  {teamNickname(row.team, row.num) && <span className="nm">{teamNickname(row.team, row.num)}</span>}
                </Link>
              </td>
              <td>{row.record || <span className="none">—</span>}</td>
              <td className="hide-sm">{row.tracked}/{row.played}</td>
              <td>{row.autos.length ? <Link className="link" to={`/teams/${row.num}/autos`}>{row.autos.length}</Link> : <span className="none">0</span>}</td>
              <td>{row.stats ? `${row.stats.avgDistance} ft` : <span className="none">—</span>}</td>
              <td className="hide-sm">{row.stats?.offensiveShare != null ? `${row.stats.offensiveShare}%` : <span className="none">—</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="pl-maps">
        <div className="dw-map">
          <p className="dw-map-cap">
            Autos <span className="meta">first {REBUILT_TIMING.autoEnd}s · start dot to end square · {autoCount}</span>
          </p>
          {mapState(autoCount > 0, tracked ? "No auto paths in the tracked matches." : "No tracked matches for these teams yet.") || (
            <FieldSchematic showLabels={false} summary={`${autoCount} autonomous paths for the ${name.toLowerCase()} alliance teams.`}>
              {rows.flatMap((row) => row.autos.map((a) => (
                <AutoPath key={a.id} path={a.path} color={row.color} width={30} opacity={0.85} />
              )))}
            </FieldSchematic>
          )}
        </div>
        <div className="dw-map">
          <p className="dw-map-cap">
            {phaseLabel} positions <span className="meta">{heat.length ? `${heat.length.toLocaleString()} samples` : ""}</span>
          </p>
          {mapState(heat.length > 0, allRobots.length ? `No samples in ${phaseLabel.toLowerCase()}.` : "No tracked positions for these teams yet.") || (
            <FieldSchematic showLabels={false} summary={`${heat.length} ${phaseLabel.toLowerCase()} position samples for the ${name.toLowerCase()} alliance.`}>
              <HeatmapLayer points={heat} alliance={alliance} resolution={40} />
            </FieldSchematic>
          )}
        </div>
      </div>
    </section>
  );
}

// ─── Film of earlier matches ─────────────────────────────────

function FilmTile({ film, teams }) {
  const data = useData();
  const [selected, setSelected] = React.useState(film[0]?.id || null);
  const active = film.find((m) => m.id === selected) || film[0] || null;
  const job = active ? latestCompleteJob(data.jobs, active) : null;
  const six = new Set(teams);
  return (
    <section className="dw-tile" aria-labelledby="pl-film">
      <header className="dw-head">
        <h2 id="pl-film">Film</h2>
        <span className="meta">analyzed matches with these teams</span>
        {active && <span className="tail"><Link className="link" to={`/matches/${active.id}`}>Open {active.label} replay</Link></span>}
      </header>
      {!active ? (
        <p className="dw-empty">
          None of these teams has an analyzed match yet. <Link className="link" to="/track">Analyze one</Link> to watch it here.
        </p>
      ) : (
        <>
          {job ? <FilmPlayer key={job.id} job={job} label={`${active.label} recording`} /> : (
            <div className="dw-film"><div className="dw-film-msg">No local recording for {active.label}.</div></div>
          )}
          <ul className="pl-film-list" aria-label="Analyzed matches with these teams">
            {film.map((m) => (
              <li key={m.id} className="pl-film-row" aria-current={m.id === active.id ? "true" : undefined}>
                <span className="m">{m.label}<span className="ev">{data.getEvent(m.event_id)?.code}</span></span>
                <span className="who">
                  {[...m.red, ...m.blue].filter((n) => six.has(n)).map((n) => (
                    <span key={n} className={m.red.includes(n) ? "red" : "blue"}>{n}</span>
                  ))}
                </span>
                <span className="acts">
                  <button type="button" className="btn sm" aria-pressed={m.id === active.id}
                    aria-label={`Watch ${m.label} here`} onClick={() => setSelected(m.id)}>
                    <Icon name="play" size={10} /> Watch
                  </button>
                  <Link className="btn sm ghost" to={`/matches/${m.id}`} aria-label={`Open ${m.label} replay`}>Replay</Link>
                </span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

// ─── Notes ───────────────────────────────────────────────────

function NotesTile({ match, film }) {
  const data = useData();
  const earlier = film.filter((m) => m.id !== match?.id);
  const { loading, notes, error } = useMatchNotesList(earlier.map((m) => m.id));
  const withNotes = earlier.filter((m) => notes[m.id]);
  return (
    <section className="dw-tile" aria-labelledby="pl-notes">
      <header className="dw-head">
        <h2 id="pl-notes">Strategy notes</h2>
        {match && <span className="meta">{match.label} · saved automatically</span>}
      </header>
      {match ? (
        <div className="dw-notes">
          <MatchNotes key={match.id} matchKey={match.id} label={`Strategy notes for ${match.label}`}
            placeholder={`Plan for ${match.label} — auto lanes, who defends, cycle targets, endgame order…`} />
        </div>
      ) : (
        <p className="dw-empty">Pick a scheduled match to keep notes with it. Typed lineups aren't saved.</p>
      )}
      <h3 className="pl-notes-sub">From earlier matches</h3>
      {loading ? (
        <p className="dw-empty" role="status">Loading notes…</p>
      ) : error ? (
        <p className="dw-empty">Notes couldn't be loaded from the backend.</p>
      ) : withNotes.length === 0 ? (
        <p className="dw-empty">No notes on these teams' analyzed matches yet.</p>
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
