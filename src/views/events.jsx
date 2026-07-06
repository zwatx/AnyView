// src/views/events.jsx — Events list + event detail (tabs as sub-routes)

import React from "react";
import { toast } from "sonner";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { apiPost } from "../api.js";
import {
  AllianceRow, ScoreCell, StatusOf, Meter, Empty, Segmented, LinkTabs,
} from "../primitives.jsx";
import { useData } from "../store.jsx";
import { CalibrationsTable } from "./calibration.jsx";

export function EventsView() {
  const data = useData();
  const { query, setQuery, navigate } = useRoute();
  const filter = query.filter === "data" ? "data" : "all";
  const withData = data.events.filter((e) => e.matches_played > 0);
  const items = filter === "data" ? withData : data.events;

  return (
    <>
      <div className="view-head">
        <div>
          <h1>Events</h1>
          <div className="lede">{data.events.length} events this season · {withData.length} with match results</div>
        </div>
      </div>
      <div className="filterbar">
        <Segmented
          value={filter}
          onChange={(v) => setQuery({ filter: v === "all" ? null : v })}
          items={[
            { id: "all", label: "All", count: data.events.length },
            { id: "data", label: "With results", count: withData.length },
          ]}
        />
      </div>
      <div className="view-body">
        <table className="tbl">
          <thead><tr>
            <th style={{ width: 80 }}>Code</th>
            <th>Event</th>
            <th style={{ width: 160 }}>Dates</th>
            <th style={{ width: 70 }}>Teams</th>
            <th style={{ width: 150 }}>Matches played</th>
            <th style={{ width: 80 }}>Tracked</th>
          </tr></thead>
          <tbody>
            {items.map((e) => (
              <tr key={e.id} className="rowlink" onClick={() => navigate(`/events/${e.id}`)}>
                <td><Link className="mono primary" to={`/events/${e.id}`} onClick={(ev) => ev.stopPropagation()}>{e.code}</Link></td>
                <td>
                  <div className="primary" style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{e.name}</div>
                  <div className="sub">{[e.venue, e.city].filter(Boolean).join(" · ")}</div>
                </td>
                <td><span className="mono muted">{e.start}{e.end !== e.start ? ` → ${e.end.slice(5)}` : ""}</span></td>
                <td><span className="mono">{e.teams || <span className="dash">—</span>}</span></td>
                <td>
                  {e.matches_total ? (
                    <div className="cellbar">
                      <Meter value={e.matches_played / e.matches_total} width={64} />
                      <span className="v">{e.matches_played}/{e.matches_total}</span>
                    </div>
                  ) : <span className="dash">—</span>}
                </td>
                <td>{e.tracked > 0 ? <span className="mono">{e.tracked}</span> : <span className="dash">—</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

// ─── Event detail ────────────────────────────────────────────

export function EventDetailView({ eventKey, tab }) {
  const data = useData();
  const [syncing, setSyncing] = React.useState(false);
  const ev = data.getEvent(eventKey);
  const all = data.matchesOf(eventKey);
  if (!ev) {
    if (data.loading) return null;
    return <Empty title="Event not found" action={<Link className="btn" to="/events">All events</Link>} />;
  }

  const eventTeams = [...new Set(all.flatMap((m) => [...m.red, ...m.blue]))].sort((a, b) => a - b);
  const eventCals = data.calibrations.filter((c) => c.event_id === ev.id);

  const resync = async () => {
    setSyncing(true);
    try {
      const res = await apiPost(`/api/tba/events/${ev.id}/sync`);
      if (res.ok) {
        toast.success("Event synced from TBA", { description: `${res.matches} matches · ${res.teams} teams` });
        data.refresh();
      } else {
        toast.error("Event sync failed", { description: res.message || "Check TBA key and internet" });
      }
    } catch (error) {
      toast.error("Event sync failed", { description: String(error.message || error) });
    } finally {
      setSyncing(false);
    }
  };

  return (
    <>
      <div className="view-head">
        <div>
          <h1>
            <span className="mono" style={{ color: "var(--accent)", fontSize: 12 }}>{ev.code}</span>
            <span>{ev.name}</span>
            {["live", "upcoming"].includes(ev.status) && <StatusOf status={ev.status} />}
          </h1>
          <div className="lede">{[ev.venue, ev.city, `${ev.start}${ev.end !== ev.start ? ` → ${ev.end}` : ""}`].filter(Boolean).join(" · ")}</div>
        </div>
        <div className="tail">
          <a className="btn" href={`https://www.thebluealliance.com/event/${ev.id}`} target="_blank" rel="noopener noreferrer">
            <Icon name="open" size={12} /> Open on TBA
          </a>
          <button className="btn" onClick={resync} disabled={syncing}>
            <Icon name="reload" size={12} /> {syncing ? "Syncing…" : "Re-sync schedule"}
          </button>
          <Link className="btn primary" to={`/track?event=${ev.id}`}>
            <Icon name="plus" size={12} /> Track match
          </Link>
        </div>
      </div>

      <div className="stats">
        <div className="stat"><div className="l">Matches scheduled</div><div className="v">{ev.matches_total}</div></div>
        <div className="stat">
          <div className="l">Matches played</div><div className="v">{ev.matches_played}</div>
          <div className="d">{Math.round((ev.matches_played / Math.max(1, ev.matches_total)) * 100)}% of schedule</div>
        </div>
        <div className="stat">
          <div className="l">Tracked</div><div className="v">{ev.tracked}</div>
          <div className="d">{ev.matches_played - ev.tracked} untracked</div>
        </div>
        <div className="stat"><div className="l">Teams</div><div className="v">{eventTeams.length || ev.teams}</div></div>
        <div className="stat">
          <div className="l">Calibrations</div><div className="v">{eventCals.length}</div>
          <div className="d">{eventCals.length ? "ready for top-down" : "needed for top-down"}</div>
        </div>
      </div>

      <LinkTabs items={[
        { to: `/events/${ev.id}`, label: "Matches", count: all.length, active: tab === "matches" },
        { to: `/events/${ev.id}/teams`, label: "Teams", count: eventTeams.length, active: tab === "teams" },
        { to: `/events/${ev.id}/calibrations`, label: "Calibrations", count: eventCals.length, active: tab === "calibrations" },
        { to: `/events/${ev.id}/rankings`, label: "Rankings", active: tab === "rankings" },
      ]} />

      {tab === "matches" && <EventMatchesTab all={all} />}
      {tab === "teams" && <EventTeamsTab all={all} eventTeams={eventTeams} />}
      {tab === "calibrations" && (
        <div className="view-body"><CalibrationsTable rows={eventCals} /></div>
      )}
      {tab === "rankings" && (
        <div className="view-body">
          <Empty title="Rankings not synced" sub="Enable rankings + OPR/DPR sync in Settings to pull standings from TBA." />
        </div>
      )}
      {!["matches", "teams", "calibrations", "rankings"].includes(tab) && (
        <div className="view-body"><Empty title="Unknown tab" /></div>
      )}
    </>
  );
}

function EventMatchesTab({ all }) {
  const { query, setQuery, navigate } = useRoute();
  const filter = ["tracked", "untracked", "upcoming"].includes(query.show) ? query.show : "all";
  const filtered = all.filter((m) => {
    if (filter === "tracked") return m.tracked;
    if (filter === "untracked") return m.played && !m.tracked;
    if (filter === "upcoming") return !m.played;
    return true;
  });

  return (
    <>
      <div className="filterbar">
        <Segmented
          value={filter}
          onChange={(v) => setQuery({ show: v === "all" ? null : v })}
          items={[
            { id: "all", label: "All", count: all.length },
            { id: "tracked", label: "Tracked", count: all.filter((m) => m.tracked).length },
            { id: "untracked", label: "Untracked", count: all.filter((m) => m.played && !m.tracked).length },
            { id: "upcoming", label: "Upcoming", count: all.filter((m) => !m.played).length },
          ]}
        />
      </div>
      <div className="view-body">
        <table className="tbl">
          <thead><tr>
            <th style={{ width: 76 }}>Match</th>
            <th style={{ width: 140 }}>Time</th>
            <th>Red alliance</th>
            <th>Blue alliance</th>
            <th style={{ width: 90 }}>Score</th>
            <th style={{ width: 100 }}>Tracking</th>
            <th style={{ width: 86 }}>Video</th>
          </tr></thead>
          <tbody>
            {filtered.map((m) => (
              <tr key={m.id} className="rowlink" onClick={() => navigate(`/matches/${m.id}`)}>
                <td><Link className="mono primary" to={`/matches/${m.id}`} onClick={(e) => e.stopPropagation()}>{m.label}</Link></td>
                <td><span className="mono muted">{m.time}</span></td>
                <td><AllianceRow alliance="red" teams={m.red} /></td>
                <td><AllianceRow alliance="blue" teams={m.blue} /></td>
                <td><ScoreCell r={m.rScore} b={m.bScore} played={m.played} /></td>
                <td><StatusOf status={m.tracked ? "tracked" : m.played ? "untracked" : "scheduled"} /></td>
                <td>
                  {m.has_video
                    ? <span className="muted row" style={{ gap: 4 }}><Icon name="link" size={10} /> youtube</span>
                    : <span className="dash">—</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function EventTeamsTab({ all, eventTeams }) {
  const data = useData();
  const { navigate } = useRoute();
  return (
    <div className="view-body">
      <table className="tbl">
        <thead><tr>
          <th style={{ width: 80 }}>Team</th>
          <th>Name</th>
          <th>Location</th>
          <th style={{ width: 130 }}>Matches at event</th>
          <th style={{ width: 130 }}>Tracked</th>
        </tr></thead>
        <tbody>
          {eventTeams.map((num) => {
            const t = data.getTeam(num);
            if (!t) return null;
            const played = all.filter((m) => m.red.includes(num) || m.blue.includes(num));
            const tracked = played.filter((m) => m.tracked);
            return (
              <tr key={num} className="rowlink" onClick={() => navigate(`/teams/${num}`)}>
                <td><Link className="mono primary" to={`/teams/${num}`} onClick={(e) => e.stopPropagation()}>{t.num}</Link></td>
                <td>{t.name}</td>
                <td className="muted">{t.city}</td>
                <td><span className="mono">{played.length}</span></td>
                <td>
                  <div className="cellbar">
                    <Meter value={tracked.length / Math.max(1, played.length)} tone="ok" width={56} />
                    <span className="v">{tracked.length}/{played.length}</span>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
