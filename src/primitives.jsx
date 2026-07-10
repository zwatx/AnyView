// src/primitives.jsx — shared small components

import React from "react";
import { Icon } from "./icons.jsx";
import { Link } from "./router.jsx";

// Status marker: colored dot + plain text.
export function Status({ kind = "gray", pulse = false, children }) {
  return (
    <span className={`status ${kind}`}>
      <span className={`pd ${pulse ? "pulse" : ""}`} />
      {children}
    </span>
  );
}

const STATUS_KINDS = {
  complete:   { kind: "ok",   label: "complete" },
  processing: { kind: "info", label: "processing", pulse: true },
  queued:     { kind: "gray", label: "queued" },
  failed:     { kind: "err",  label: "failed" },
  cancelled:  { kind: "gray", label: "cancelled" },
  watching:   { kind: "ok",   label: "watching", pulse: true },
  match:      { kind: "err",  label: "match live", pulse: true },
  connecting: { kind: "info", label: "connecting" },
  idle:       { kind: "gray", label: "idle" },
  error:      { kind: "err",  label: "error" },
  live:       { kind: "err",  label: "live", pulse: true },
  upcoming:   { kind: "info", label: "upcoming" },
  tracked:    { kind: "ok",   label: "tracked" },
  untracked:  { kind: "warn", label: "untracked" },
  scheduled:  { kind: "gray", label: "scheduled" },
  verified:   { kind: "ok",   label: "verified" },
  unverified: { kind: "gray", label: "unverified" },
  draft:      { kind: "warn", label: "draft" },
};

export function StatusOf({ status }) {
  const m = STATUS_KINDS[status] || { kind: "gray", label: status };
  return <Status kind={m.kind} pulse={m.pulse}>{m.label}</Status>;
}

export function TeamChip({ num, alliance }) {
  return (
    <span className={`teamchip ${alliance || ""}`}>
      <span className="sw" />{num}
    </span>
  );
}

// Alliance lineup as team-number links (red/blue tinted).
export function AllianceRow({ alliance, teams }) {
  return (
    <span className={`alliance ${alliance}`}>
      {teams.map((n, i) => (
        <React.Fragment key={`${n}-${i}`}>
          <Link className="team-link" to={`/teams/${n}`} onClick={(e) => e.stopPropagation()}>{n}</Link>
          {i < teams.length - 1 && <span className="mid">·</span>}
        </React.Fragment>
      ))}
    </span>
  );
}

export function ScoreCell({ r, b, played = true }) {
  if (!played || r == null) return <span className="dash">—</span>;
  const rWins = r > b;
  const bWins = b > r;
  return (
    <span className="score">
      <span className={`r ${rWins ? "win" : ""}`}>{r}</span>
      <span className="x">–</span>
      <span className={`b ${bWins ? "win" : ""}`}>{b}</span>
    </span>
  );
}

export function Meter({ value, tone, width = 80 }) {
  const percent = Math.round((value || 0) * 100);
  return (
    <span className={`meter ${tone || ""}`} style={{ width }} role="progressbar"
      aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent}>
      <i style={{ width: `${percent}%` }} />
    </span>
  );
}

// Route-aware tabs: items are { to, label, count?, active }.
export function LinkTabs({ items }) {
  return (
    <nav className="tabs" aria-label="Sections">
      {items.map((it) => (
        <Link key={it.to} to={it.to} replace className={`tab ${it.active ? "active" : ""}`}
          aria-current={it.active ? "page" : undefined}>
          {it.label}
          {typeof it.count === "number" && <span className="count">{it.count}</span>}
        </Link>
      ))}
    </nav>
  );
}

export function Segmented({ items, value, onChange, label = "View options" }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {items.map((it) => (
        <button
          key={it.id}
          type="button"
          className={value === it.id ? "active" : ""}
          aria-pressed={value === it.id}
          onClick={() => onChange(it.id)}
        >
          {it.label}
          {typeof it.count === "number" && <span className="count">{it.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Checkbox({ checked, onChange, children }) {
  return (
    <label className={`chk ${checked ? "on" : ""}`}>
      <input
        type="checkbox"
        checked={Boolean(checked)}
        onChange={(event) => onChange(event.target.checked)}
      />
      <span className="bx" aria-hidden="true">
        <Icon name="check" size={10} strokeWidth={2.2} />
      </span>
      {children}
    </label>
  );
}

export function ToggleRow({ on, onChange, children }) {
  return (
    <button
      type="button"
      className="toggle-row"
      aria-pressed={Boolean(on)}
      onClick={() => onChange(!on)}
    >
      <span>{children}</span>
      <span className={`toggle ${on ? "on" : ""}`} aria-hidden="true" />
    </button>
  );
}

export function Empty({ title, sub, icon = "info", action }) {
  return (
    <div className="empty">
      <Icon name={icon} size={20} />
      <div className="t">{title}</div>
      {sub && <div className="s">{sub}</div>}
      {action && <div className="a">{action}</div>}
    </div>
  );
}

// Dashed note for "this needs tracking/inference first" states.
export function Note({ icon = "bot", title, detail, action }) {
  return (
    <div className="note">
      <Icon name={icon} size={16} />
      <div>
        <strong>{title}</strong>
        <p>{detail}</p>
        {action && <div style={{ marginTop: 8 }}>{action}</div>}
      </div>
    </div>
  );
}

// Flat section: title row over a hairline, content underneath.
export function Section({ title, meta, tail, children }) {
  return (
    <section className="sec">
      <div className="sec-head">
        <h2>{title}</h2>
        {meta && <span className="meta">{meta}</span>}
        {tail && <span className="tail">{tail}</span>}
      </div>
      {children}
    </section>
  );
}
