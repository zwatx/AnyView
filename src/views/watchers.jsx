// src/views/watchers.jsx — stream watch bots: deploy form + table + logs

import React from "react";
import { toast } from "sonner";
import { Icon } from "../icons.jsx";
import { Link } from "../router.jsx";
import { apiGet, apiPost, apiDelete } from "../api.js";
import { StatusOf, Empty, ConfirmDialog, AreaTabs } from "../primitives.jsx";
import { useData, useWatchBots } from "../store.jsx";
import { formatLogTime, normalizeLogLevel, formatJobTime } from "../util.js";

export function WatchersView() {
  const { bots, loading, refresh } = useWatchBots(2000);
  return (
    <>
      <AreaTabs area="analysis" current="watchers" />
      <div className="view-head">
        <div>
          <h1>Stream watchers</h1>
          <div className="lede">
            A watcher follows a live stream, detects each match start, and records and analyzes the match as it happens.
          </div>
        </div>
        <div className="tail">
          <Link className="btn primary" to="/track?source=watch">
            <Icon name="bot" size={12} /> New watcher
          </Link>
        </div>
      </div>
      <div className="view-body">
        {bots.length === 0 && !loading ? (
          <Empty
            icon="bot"
            title="No watchers yet"
            sub="Point one at a Twitch, YouTube Live, or RTSP stream and each match is recorded and analyzed as it starts."
            action={<Link className="btn primary" to="/track?source=watch">Deploy a watcher</Link>}
          />
        ) : (
          <BotsTable bots={bots} refresh={refresh} />
        )}
      </div>
    </>
  );
}

function BotLogs({ botId }) {
  const [logs, setLogs] = React.useState(null);
  React.useEffect(() => {
    let cancelled = false;
    const load = () => {
      apiGet(`/api/watch-bots/${encodeURIComponent(botId)}/logs`)
        .then((d) => { if (!cancelled) setLogs(d); })
        .catch(() => { if (!cancelled) setLogs([]); });
    };
    load();
    const id = window.setInterval(load, 3000);
    return () => { cancelled = true; window.clearInterval(id); };
  }, [botId]);
  return (
    <div className="log" style={{ margin: "8px 12px 12px", maxHeight: 180 }}>
      {logs === null ? <div className="muted">Loading…</div>
        : logs.length === 0 ? <div className="muted">No activity yet.</div>
          : logs.map((l, i) => (
            <div key={`${l.sequence || i}-${l.created_at}`}>
              <span className="ts">{formatLogTime(l.created_at)}</span>{" "}
              <span className={`lvl-${normalizeLogLevel(l.level)}`}>{l.message}</span>
            </div>
          ))}
    </div>
  );
}

function BotsTable({ bots, refresh }) {
  const data = useData();
  const [openLogs, setOpenLogs] = React.useState(null);
  const [busyBot, setBusyBot] = React.useState(null);
  const [deleteBot, setDeleteBot] = React.useState(null);

  const botAction = async (bot, action) => {
    if (action === "delete") setDeleteBot(null);
    setBusyBot(bot.id);
    try {
      const result = action === "delete"
        ? await apiDelete(`/api/watch-bots/${encodeURIComponent(bot.id)}`)
        : await apiPost(`/api/watch-bots/${encodeURIComponent(bot.id)}/${action}`);
      if (action === "start") toast.info(`${bot.name} is connecting`, { description: "The status will change to watching after the stream opens." });
      if (action === "stop" && result.stopping) toast.info(`${bot.name} is still stopping`, { description: "The active frame read or capture is finishing." });
      if (action === "stop" && !result.stopping) toast.success(`${bot.name} stopped`);
      if (action === "delete") toast.success(`${bot.name} deleted`);
      refresh();
      data.refresh();
    } catch (error) {
      toast.error(`Could not ${action} watch bot`, { description: String(error.message || error).slice(0, 180) });
    } finally {
      setBusyBot(null);
    }
  };

  return (
    <>
    <table className="tbl" style={{ marginTop: 4 }} tabIndex={0} aria-label="Stream watchers; scroll horizontally for more columns">
      <thead><tr>
        <th>Name</th>
        <th>Source</th>
        <th style={{ width: 70 }}>Event</th>
        <th style={{ width: 110 }}>Status</th>
        <th style={{ width: 90 }}>Robots now</th>
        <th style={{ width: 100 }}>Captures</th>
        <th style={{ width: 130 }}>Last detection</th>
        <th style={{ width: 170 }} />
      </tr></thead>
      <tbody>
        {bots.map((b) => (
          <React.Fragment key={b.id}>
            <tr>
              <td>
                <button
                  type="button"
                  className="link-button primary"
                  aria-expanded={openLogs === b.id}
                  aria-controls={`watch-bot-logs-${b.id}`}
                  onClick={(event) => {
                    event.stopPropagation();
                    setOpenLogs(openLogs === b.id ? null : b.id);
                  }}
                >
                  {b.name}
                </button>
                <div className="sub mono">{b.id}</div>
              </td>
              <td>
                <div className="row" style={{ gap: 6 }}>
                  <Icon name="link" size={11} />
                  <span className="mono" style={{ fontSize: 11.5, overflow: "hidden", textOverflow: "ellipsis" }}>{b.url}</span>
                </div>
                {b.error && <div className="sub" style={{ color: "var(--err)" }}>{b.error}</div>}
              </td>
              <td><span className="mono muted">{data.getEvent(b.event)?.code || "—"}</span></td>
              <td><StatusOf status={b.status} /></td>
              <td><span className="mono">{b.running ? (b.last_robot_count ?? "—") : "—"}</span></td>
              <td>
                <span className="mono">{b.jobs_complete}/{b.jobs}</span>
                {b.current_job_id && (
                  <Link className="btn sm ghost" style={{ marginLeft: 6 }} to={`/jobs/${b.current_job_id}`} onClick={(e) => e.stopPropagation()}>
                    live <Icon name="chevr" size={9} />
                  </Link>
                )}
              </td>
              <td><span className="mono muted">{formatJobTime(b.last_detected)}</span></td>
              <td onClick={(e) => e.stopPropagation()}>
                <div className="rowactions">
                  {b.running ? (
                    <button className="btn sm" disabled={busyBot === b.id} onClick={() => botAction(b, "stop")}>
                      <Icon name="pause" size={10} /> Stop
                    </button>
                  ) : (
                    <button className="btn sm primary" disabled={busyBot === b.id} onClick={() => botAction(b, "start")}>
                      <Icon name="play" size={10} /> Watch
                    </button>
                  )}
                  <button className="btn sm ghost danger" aria-label={`Delete watch bot ${b.name}`} disabled={busyBot === b.id} onClick={() => setDeleteBot(b)}>
                    <Icon name="trash" size={10} />
                  </button>
                </div>
              </td>
            </tr>
            {openLogs === b.id && (
              <tr>
                <td id={`watch-bot-logs-${b.id}`} colSpan={8} style={{ padding: 0, background: "var(--bg-2)", height: "auto" }}>
                  <BotLogs botId={b.id} />
                </td>
              </tr>
            )}
          </React.Fragment>
        ))}
      </tbody>
    </table>
    <ConfirmDialog
      open={Boolean(deleteBot)}
      danger
      busy={Boolean(deleteBot && busyBot === deleteBot.id)}
      title={`Delete ${deleteBot?.name || "this watcher"}?`}
      description="The watcher configuration will be removed. Existing captured tracking jobs are preserved."
      confirmLabel="Delete watcher"
      onCancel={() => setDeleteBot(null)}
      onConfirm={() => deleteBot && botAction(deleteBot, "delete")}
    />
    </>
  );
}
