// src/views/matches.jsx — Matches list + shared scoreboard band

import { Link, useRoute } from "../router.jsx";
import { AllianceRow, ScoreCell, StatusOf, Checkbox } from "../primitives.jsx";
import { useData } from "../store.jsx";

export function MatchesView() {
  const data = useData();
  const { query, setQuery, navigate } = useRoute();
  const q = (query.q || "").trim().toLowerCase();
  // During a live event the list defaults to it; "All events" stays one click
  // away (stored explicitly as ?event=all so the choice sticks).
  const liveEvent = data.events.find((e) => e.status === "live");
  const eventFilter = query.event || liveEvent?.id || "all";
  const trackedOnly = query.tracked === "1";

  const matchesQuery = (m) => {
    if (!q) return true;
    if (m.label.toLowerCase().includes(q)) return true;
    const num = q.replace(/\D/g, "");
    return !!num && [...m.red, ...m.blue].some((n) => String(n).startsWith(num));
  };
  const all = data.matches
    .filter((m) => (eventFilter === "all" ? true : m.event_id === eventFilter))
    .filter((m) => !trackedOnly || m.tracked)
    .filter(matchesQuery);
  // Within one event the schedule order makes sense; across all events,
  // newest first is what people actually scan for.
  const sorted = eventFilter === "all" ? [...all].sort((a, b) => b.ts - a.ts) : all;

  return (
    <>
      <div className="view-head">
        <div>
          <h1>Matches</h1>
          <div className="lede">Every match on synced schedules</div>
        </div>
      </div>

      <div className="filterbar">
        <input
          className="input"
          style={{ width: 220 }}
          placeholder="Filter by team or match…"
          value={query.q || ""}
          onChange={(e) => setQuery({ q: e.target.value })}
        />
        <select className="input" style={{ width: 220 }} value={eventFilter} onChange={(e) => setQuery({ event: e.target.value === "all" && !liveEvent ? null : e.target.value })}>
          <option value="all">All events</option>
          {data.events.filter((e) => e.matches_total > 0).map((e) => (
            <option key={e.id} value={e.id}>{e.code} — {e.name}</option>
          ))}
        </select>
        <Checkbox checked={trackedOnly} onChange={(v) => setQuery({ tracked: v ? "1" : null })}>Tracked only</Checkbox>
        <span className="grow" />
        <span className="count">{all.length} matches</span>
      </div>

      <div className="view-body">
        <table className="tbl">
          <thead><tr>
            <th style={{ width: 70 }}>Event</th>
            <th style={{ width: 76 }}>Match</th>
            <th style={{ width: 140 }}>Time</th>
            <th>Red</th>
            <th>Blue</th>
            <th style={{ width: 90 }}>Score</th>
            <th style={{ width: 90 }}>Robots</th>
          </tr></thead>
          <tbody>
            {sorted.slice(0, 200).map((m) => (
              <tr key={m.id} className="rowlink" onClick={() => navigate(`/matches/${m.id}`)}>
                <td><span className="mono muted">{data.getEvent(m.event_id)?.code}</span></td>
                <td><Link className="mono primary" to={`/matches/${m.id}`} onClick={(e) => e.stopPropagation()}>{m.label}</Link></td>
                <td><span className="mono muted">{m.time}</span></td>
                <td><AllianceRow alliance="red" teams={m.red} /></td>
                <td><AllianceRow alliance="blue" teams={m.blue} /></td>
                <td><ScoreCell r={m.rScore} b={m.bScore} played={m.played} /></td>
                <td>{m.tracked ? <StatusOf status="tracked" /> : <span className="dash">—</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {sorted.length > 200 && (
          <div className="tbl-note">Showing the first 200 of {sorted.length} — narrow it down with the filters above.</div>
        )}
      </div>
    </>
  );
}

// ─── Scoreboard band (shared by review + match heatmap) ─────

export function ScoreBand({ match }) {
  const data = useData();
  const played = match.played && match.rScore != null;
  const redWins = played && match.rScore > match.bScore;
  const lineup = (nums) => (
    <div className="lineup">
      {nums.map((n) => {
        const t = data.getTeam(n);
        return (
          <Link key={n} to={`/teams/${n}`}>
            <span className="tn">{n}</span>
            <span className="nm">{t?.name || ""}</span>
          </Link>
        );
      })}
    </div>
  );
  return (
    <div className="scoreband">
      <div className="side red">
        <span className="bigscore">{played ? match.rScore : "—"}</span>
        {lineup(match.red)}
      </div>
      <div className="mid">
        {played ? (
          <div>
            <div className={`outcome ${redWins ? "red" : "blue"}`}>{redWins ? "Red wins" : "Blue wins"}</div>
            <div className="by">by {Math.abs((match.rScore || 0) - (match.bScore || 0))}</div>
          </div>
        ) : (
          <div>
            <div className="outcome" style={{ color: "var(--text-3)" }}>{match.label}</div>
            <div className="by">{match.time}</div>
          </div>
        )}
      </div>
      <div className="side blue">
        <span className="bigscore">{played ? match.bScore : "—"}</span>
        {lineup(match.blue)}
      </div>
    </div>
  );
}
