// src/views/events.jsx — Events list + event detail (tabs as sub-routes)

import React from "react";
import { toast } from "sonner";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { apiDelete, apiPost } from "../api.js";
import {
  AllianceRow, ScoreCell, StatusOf, Meter, Empty, LoadingState, Segmented, LinkTabs, ConfirmDialog, AreaTabs,
} from "../primitives.jsx";
import { useData } from "../store.jsx";
import { teamNickname } from "../util.js";
import { CalibrationsTable } from "./calibration.jsx";

// Toggle followed on the backend; the snapshot poll picks up the new state.
// Following an event with no schedule yet also pulls it from TBA, so a
// starred event shows up under "With results" without a separate sync click.
export function useFollowEvent() {
  const data = useData();
  return async (event, followed) => {
    try {
      await apiPost(`/api/events/${event.id}/follow`, { followed });
      data.refresh();
      if (followed && event.matches_total === 0) {
        try {
          const res = await apiPost(`/api/tba/events/${event.id}/sync`);
          if (res.ok) {
            toast.success(`Following ${event.code} — schedule synced`, { description: `${res.matches} matches · ${res.teams} teams` });
          } else {
            toast.error(`Following ${event.code} — schedule not synced`, { description: res.message || "Check TBA key and internet" });
          }
          data.refresh();
        } catch (error) {
          toast.error(`Following ${event.code} — schedule not synced`, {
            description: `The event was followed, but its schedule failed: ${String(error.message || error)}`,
          });
        }
      }
    } catch (error) {
      toast.error(followed ? "Couldn't follow event" : "Couldn't unfollow event", {
        description: String(error.message || error),
      });
    }
  };
}

function FollowStar({ event, size = 13 }) {
  const setFollowed = useFollowEvent();
  return (
    <button
      className="btn sm ghost"
      aria-label={event.followed ? `Unfollow ${event.name}` : `Follow ${event.name}`}
      style={{ padding: "2px 5px", color: event.followed ? "var(--accent)" : "var(--text-3)" }}
      title={event.followed ? "Unfollow — hide from lists and pickers" : "Follow — show in lists and pickers"}
      onClick={(e) => { e.stopPropagation(); setFollowed(event, !event.followed); }}
    >
      <Icon name={event.followed ? "starfill" : "star"} size={size} />
    </button>
  );
}

export function EventsView() {
  const data = useData();
  const { query, setQuery } = useRoute();
  const followed = data.followedEvents;
  const withData = data.events.filter((e) => e.matches_played > 0);
  // Before anything is followed there is no "following" list to show, so
  // start on the season browser; afterwards, following is home base.
  const filter = ["all", "data", "following"].includes(query.filter)
    ? query.filter
    : followed.length ? "following" : "all";
  const q = (query.q || "").trim().toLowerCase();
  const sort = ["date", "name", "status"].includes(query.sort) ? query.sort : "date";
  const matchesQuery = (e) =>
    !q || e.name.toLowerCase().includes(q) || e.code.toLowerCase().includes(q) || e.city.toLowerCase().includes(q);
  const items = (filter === "following" ? followed : filter === "data" ? withData : data.events)
    .filter(matchesQuery)
    .slice()
    .sort((a, b) => {
      if (sort === "name") return a.name.localeCompare(b.name);
      if (sort === "status") return String(a.status).localeCompare(String(b.status)) || String(b.start).localeCompare(String(a.start));
      return String(b.start).localeCompare(String(a.start));
    });

  return (
    <>
      <AreaTabs area="matches" current="events" />
      <div className="view-head">
        <div>
          <h1>Events</h1>
          <div className="lede">Following {followed.length} of {data.events.length} events this season</div>
        </div>
      </div>
      <div className="filterbar">
        <Segmented
          label="Event filter"
          value={filter}
          onChange={(v) => setQuery({ filter: v })}
          items={[
            { id: "following", label: "Following", count: followed.length },
            { id: "data", label: "With results", count: withData.length },
            { id: "all", label: "All season", count: data.events.length },
          ]}
        />
        <input
          className="input"
          style={{ width: 220 }}
          aria-label="Find an event"
          placeholder="Find an event…"
          value={query.q || ""}
          onChange={(e) => setQuery({ q: e.target.value || null })}
        />
        <select className="input compact-select" aria-label="Sort events" value={sort}
          onChange={(e) => setQuery({ sort: e.target.value === "date" ? null : e.target.value })}>
          <option value="date">Newest date</option>
          <option value="name">Event name</option>
          <option value="status">Status</option>
        </select>
      </div>
      <div className="view-body">
        {items.length === 0 ? (
          <Empty
            title={filter === "following" && !q ? "Not following any events" : "No events match these filters"}
            sub={filter === "following" && !q
              ? "Follow the events you're scouting — pickers and lists only show followed events. Unfollow when you're done with one."
              : "Try a different search or show the full season."}
            action={<button className="btn" onClick={() => setQuery({ filter: "all", q: null })}>
              {filter === "following" && !q ? "Browse the season" : "Clear filters"}
            </button>}
          />
        ) : (
          <table className="tbl" tabIndex={0} aria-label="Events directory; scroll horizontally for more columns">
            <thead><tr>
              <th style={{ width: 80 }}>Code</th>
              <th>Event</th>
              <th style={{ width: 76 }}>Follow</th>
              <th style={{ width: 160 }}>Dates</th>
              <th style={{ width: 70 }}>Teams</th>
              <th style={{ width: 150 }}>Matches played</th>
              <th style={{ width: 80 }}>Tracked</th>
            </tr></thead>
            <tbody>
              {items.map((e) => (
                <tr key={e.id}>
                  <td><Link className="mono primary" to={`/events/${e.id}`} onClick={(ev) => ev.stopPropagation()}>{e.code}</Link></td>
                  <td>
                    <div className="primary" style={{ overflow: "hidden", textOverflow: "ellipsis" }}>{e.name}</div>
                    <div className="sub">{[e.venue, e.city].filter(Boolean).join(" · ")}</div>
                  </td>
                  <td><FollowStar event={e} /></td>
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
        )}
      </div>
    </>
  );
}

// ─── Event detail ────────────────────────────────────────────

export function EventDetailView({ eventKey, tab }) {
  const data = useData();
  const setFollowed = useFollowEvent();
  const [syncing, setSyncing] = React.useState(false);
  const [confirmClear, setConfirmClear] = React.useState(false);
  const actionsRef = React.useRef(null);
  const actionsSummaryRef = React.useRef(null);
  const ev = data.getEvent(eventKey);
  const all = data.matchesOf(eventKey);
  if (!ev) {
    if (data.loading) return <LoadingState label="Loading event…" />;
    return <Empty title="Event not found" action={<Link className="btn" to="/events">All events</Link>} />;
  }

  const eventTeams = [...new Set(all.flatMap((m) => [...m.red, ...m.blue]))].sort((a, b) => a - b);
  const eventCals = data.calibrations.filter((c) => c.event_id === ev.id);

  const eventMatchIds = new Set(all.map((m) => m.id));
  const eventJobs = data.jobs.filter((j) => j.event === ev.id || eventMatchIds.has(j.match)).length;
  const hasData = ev.matches_total > 0 || eventJobs > 0 || eventCals.length > 0;
  const clearParts = [
    ev.matches_total && `${ev.matches_total} matches`,
    eventJobs && `${eventJobs} tracking job${eventJobs === 1 ? "" : "s"} with robot tracks`,
    eventCals.length && `${eventCals.length} calibration${eventCals.length === 1 ? "" : "s"}`,
    "the team list",
  ].filter(Boolean);
  const clearSummary = clearParts.length > 1
    ? `${clearParts.slice(0, -1).join(", ")}, and ${clearParts.at(-1)}`
    : clearParts[0];

  const clearAllData = async () => {
    setConfirmClear(false);
    try {
      const res = await apiDelete(`/api/events/${ev.id}/data`);
      toast.success(`Cleared all ${ev.code} data`, {
        description: `${res.matches} matches · ${res.jobs} jobs · ${res.calibrations} calibrations · ${res.teams} teams removed`,
      });
      data.refresh();
    } catch (error) {
      toast.error("Couldn't clear event data", { description: String(error.message || error) });
    }
  };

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
          <button
            className="btn"
            style={ev.followed ? { color: "var(--accent)" } : undefined}
            title={ev.followed ? "Unfollow — hide from lists and pickers" : "Follow — show in lists and pickers"}
            onClick={() => setFollowed(ev, !ev.followed)}
          >
            <Icon name={ev.followed ? "starfill" : "star"} size={12} /> {ev.followed ? "Following" : "Follow"}
          </button>
          <details ref={actionsRef} className="actions-menu"
            onKeyDown={(event) => {
              if (event.key !== "Escape") return;
              event.preventDefault();
              actionsRef.current?.removeAttribute("open");
              actionsSummaryRef.current?.focus();
            }}>
            <summary ref={actionsSummaryRef} className="btn">More <Icon name="chevr" size={10} /></summary>
            <div className="actions-menu-pop">
              <a aria-label="Open event on The Blue Alliance" href={`https://www.thebluealliance.com/event/${ev.id}`} target="_blank" rel="noopener noreferrer"
                onClick={() => actionsRef.current?.removeAttribute("open")}>
                <Icon name="open" size={12} /> Open on TBA
              </a>
              <button type="button" aria-label="Re-sync event schedule" onClick={() => { actionsRef.current?.removeAttribute("open"); resync(); }} disabled={syncing}>
                <Icon name="reload" size={12} /> {syncing ? "Syncing…" : "Re-sync schedule"}
              </button>
              {hasData && (
                <button type="button" className="danger" aria-label="Clear all event data" onClick={() => { actionsRef.current?.removeAttribute("open"); setConfirmClear(true); }}>
                  <Icon name="trash" size={12} /> Clear all data
                </button>
              )}
            </div>
          </details>
          <Link className="btn primary" to={`/track?event=${ev.id}`}>
            <Icon name="plus" size={12} /> Analyze a match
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
      ]} />

      {tab === "matches" && <EventMatchesTab all={all} />}
      {tab === "teams" && <EventTeamsTab all={all} eventTeams={eventTeams} />}
      {tab === "calibrations" && (
        <div className="view-body">
          <div className="coverage-line">
            <strong>{eventCals.some((cal) => cal.verified) ? "Verified calibration available" : "Verify a calibration before competition use"}</strong>
            <span>Tracking jobs use the camera/event calibration you explicitly select; lower fit error is better.</span>
          </div>
          <CalibrationsTable rows={eventCals} />
        </div>
      )}
      {tab === "rankings" && (
        <div className="view-body">
          <Empty title="Rankings unavailable" sub="This local build does not import TBA rankings or OPR/DPR yet." />
        </div>
      )}
      {!["matches", "teams", "calibrations", "rankings"].includes(tab) && (
        <div className="view-body"><Empty title="Unknown tab" /></div>
      )}
      <ConfirmDialog
        open={confirmClear}
        danger
        title={`Clear all ${ev.code} data?`}
        description={`This permanently removes ${clearSummary}. You will need to re-sync and re-track the event to recover it.`}
        confirmLabel="Clear event data"
        onCancel={() => setConfirmClear(false)}
        onConfirm={clearAllData}
      />
    </>
  );
}

function EventMatchesTab({ all }) {
  const { query, setQuery } = useRoute();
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
          label="Match filter"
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
        {filtered.length === 0 ? (
          <Empty title="No matches in this view" sub="Choose another tracking filter to see the event schedule." />
        ) : (
        <table className="tbl" tabIndex={0} aria-label="Event matches; scroll horizontally for more columns">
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
              <tr key={m.id}>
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
        )}
      </div>
    </>
  );
}

function EventTeamsTab({ all, eventTeams }) {
  const data = useData();
  const sortedTeams = [...eventTeams].sort((a, b) => {
    const trackedFor = (num) => all.filter((m) => m.tracked && (m.red.includes(num) || m.blue.includes(num))).length;
    return trackedFor(a) - trackedFor(b) || a - b;
  });
  return (
    <div className="view-body">
      <table className="tbl" tabIndex={0} aria-label="Event teams; scroll horizontally for more columns">
        <thead><tr>
          <th style={{ width: 80 }}>Team</th>
          <th>Name</th>
          <th>Location</th>
          <th style={{ width: 130 }}>Matches at event</th>
          <th style={{ width: 130 }}>Tracked</th>
        </tr></thead>
        <tbody>
          {sortedTeams.map((num) => {
            const t = data.getTeam(num);
            if (!t) return null;
            const played = all.filter((m) => m.red.includes(num) || m.blue.includes(num));
            const tracked = played.filter((m) => m.tracked);
            const firstMissing = played.find((m) => m.played && !m.tracked);
            return (
              <tr key={num}>
                <td><Link className="mono primary" to={`/teams/${num}`} onClick={(e) => e.stopPropagation()}>{t.num}</Link></td>
                <td>{teamNickname(t) || <span className="dash">—</span>}</td>
                <td className="muted">{t.city}</td>
                <td><span className="mono">{played.length}</span></td>
                <td>
                  <div className="cellbar">
                    <Meter value={tracked.length / Math.max(1, played.length)} tone="ok" width={56} />
                    <span className="v">{tracked.length}/{played.length}</span>
                  </div>
                  {firstMissing && <Link className="link accent" to={`/track?match=${firstMissing.id}`}>Analyze next</Link>}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
