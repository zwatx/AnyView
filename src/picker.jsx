// src/picker.jsx — searchable popover combobox + domain variants
//
// Replaces native <select> anywhere the option list is long, needs search,
// or deserves real typography (alliance colors, status dots). Options come
// in groups; rows are rendered by the caller. Same visual language as the
// command palette.

import React from "react";
import { Icon } from "./icons.jsx";
import { useData } from "./store.jsx";
import { teamNickname } from "./util.js";

const FOCUSABLE_SELECTOR = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

// groups: [{ label?, items: [{ id, ... }] }]
export function Picker({
  value,
  onChange,
  groups,
  renderRow,
  renderValue,
  searchText,           // (item) => string used for filtering
  placeholder = "Select…",
  searchPlaceholder = "Type to filter…",
  clearLabel = null,    // when set, a "none" row is offered and value can clear
  disabled = false,
  ariaLabel,
  className = "",
  style,
  maxVisible = 100,
}) {
  const [open, setOpen] = React.useState(false);
  const [q, setQ] = React.useState("");
  const [idx, setIdx] = React.useState(0);
  const [pos, setPos] = React.useState(null);
  const triggerRef = React.useRef(null);
  const popRef = React.useRef(null);
  const listRef = React.useRef(null);
  const listId = React.useId();

  const selected = React.useMemo(() => {
    for (const g of groups) {
      const hit = g.items.find((it) => it.id === value);
      if (hit) return hit;
    }
    return null;
  }, [groups, value]);

  // Filtered groups + a flat list for keyboard navigation.
  const { shown, flat, totalMatches } = React.useMemo(() => {
    const needle = q.trim().toLowerCase();
    const seen = new Set();
    const out = [];
    const flatItems = [];
    let total = 0;
    const visibleLimit = needle ? Number.POSITIVE_INFINITY : maxVisible;
    for (const g of groups) {
      const matches = g.items.filter((it) => {
        if (seen.has(it.id)) return false;
        if (needle && !searchText(it).toLowerCase().includes(needle)) return false;
        seen.add(it.id);
        return true;
      });
      total += matches.length;
      const remaining = Math.max(0, visibleLimit - flatItems.length);
      const items = matches.slice(0, remaining);
      if (items.length) {
        out.push({ label: g.label, items });
        flatItems.push(...items);
      }
    }
    return { shown: out, flat: flatItems, totalMatches: total };
  }, [groups, maxVisible, q, searchText]);
  const flatIndexById = React.useMemo(
    () => new Map(flat.map((item, index) => [item.id, index])),
    [flat],
  );

  const openPop = () => {
    if (disabled) return;
    const r = triggerRef.current.getBoundingClientRect();
    const below = window.innerHeight - r.bottom;
    const up = below < 280 && r.top > below;
    const edge = 12;
    const availableWidth = Math.max(0, window.innerWidth - edge * 2);
    const width = Math.min(Math.max(r.width, 340), availableWidth);
    const availableHeight = (up ? r.top : below) - edge;
    setPos({
      left: Math.max(edge, Math.min(r.left, window.innerWidth - width - edge)),
      width,
      ...(up ? { bottom: window.innerHeight - r.top + 4 } : { top: r.bottom + 4 }),
      maxHeight: Math.max(100, availableHeight),
    });
    setQ("");
    setIdx(0);
    setOpen(true);
  };
  const close = React.useCallback((restoreFocus = true) => {
    setOpen(false);
    if (restoreFocus) triggerRef.current?.focus();
  }, []);

  const focusAfterTrigger = React.useCallback(() => {
    const trigger = triggerRef.current;
    if (!trigger) return;
    const focusable = [...document.querySelectorAll(FOCUSABLE_SELECTOR)]
      .filter((element) => element.getClientRects().length > 0 && !popRef.current?.contains(element));
    const next = focusable[focusable.indexOf(trigger) + 1];
    setOpen(false);
    window.requestAnimationFrame(() => (next || trigger).focus());
  }, []);

  React.useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => {
      if (!popRef.current?.contains(e.target) && !triggerRef.current?.contains(e.target)) {
        const shouldRestore = popRef.current?.contains(document.activeElement)
          && !e.target.closest?.(FOCUSABLE_SELECTOR);
        close(shouldRestore);
      }
    };
    // Any scroll outside the popover invalidates the fixed position — dismiss.
    const onScroll = (e) => {
      if (!popRef.current?.contains(e.target)) close(popRef.current?.contains(document.activeElement));
    };
    document.addEventListener("mousedown", onDown);
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", onScroll);
    return () => {
      document.removeEventListener("mousedown", onDown);
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", onScroll);
    };
  }, [close, open]);

  React.useEffect(() => {
    if (!open) return;
    listRef.current?.querySelector(".pk-item.active")?.scrollIntoView({ block: "nearest" });
  }, [idx, open, q]);

  const pick = (item) => {
    onChange(item ? item.id : null);
    setOpen(false);
    triggerRef.current?.focus();
  };

  const onKey = (e) => {
    if (e.key === "ArrowDown") { setIdx((i) => flat.length ? Math.min(flat.length - 1, i + 1) : 0); e.preventDefault(); }
    else if (e.key === "ArrowUp") { setIdx((i) => flat.length ? Math.max(0, i - 1) : 0); e.preventDefault(); }
    else if (e.key === "Home") { setIdx(0); e.preventDefault(); }
    else if (e.key === "End") { setIdx(Math.max(0, flat.length - 1)); e.preventDefault(); }
    else if (e.key === "Enter") { if (flat[idx]) pick(flat[idx]); e.preventDefault(); }
    else if (e.key === "Escape") { close(); e.preventDefault(); e.stopPropagation(); }
    else if (e.key === "Tab") {
      if (!e.shiftKey && selected && clearLabel) return;
      e.preventDefault();
      if (e.shiftKey) close(); else focusAfterTrigger();
    }
  };

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className={`picker-trigger ${selected ? "" : "is-empty"} ${className}`}
        style={style}
        disabled={disabled}
        aria-label={ariaLabel || placeholder}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        onClick={() => (open ? setOpen(false) : openPop())}
        onKeyDown={(e) => {
          if (!open && (e.key === "ArrowDown" || e.key === "Enter" || e.key === " ")) { openPop(); e.preventDefault(); }
        }}
      >
        <span className="pk-value">{selected ? renderValue(selected) : placeholder}</span>
        <Icon name="chevr" size={10} className="pk-chev" />
      </button>
      {open && (
        <div className="pk-pop" ref={popRef} style={pos}>
          <div className="pk-search">
            <Icon name="search" size={12} />
            <input
              autoFocus
              role="combobox"
              aria-label="Filter options"
              aria-autocomplete="list"
              aria-expanded="true"
              aria-controls={listId}
              aria-activedescendant={flat[idx] ? `${listId}-${String(flat[idx].id)}` : undefined}
              value={q}
              placeholder={searchPlaceholder}
              onChange={(e) => { setQ(e.target.value); setIdx(0); }}
              onKeyDown={onKey}
            />
            {selected && clearLabel && (
              <button
                type="button"
                className="pk-clear"
                onClick={() => pick(null)}
                onKeyDown={(event) => {
                  if (event.key === "Escape") { event.preventDefault(); close(); }
                  else if (event.key === "Tab" && !event.shiftKey) { event.preventDefault(); focusAfterTrigger(); }
                }}
              >
                {clearLabel}
              </button>
            )}
          </div>
          <div className="pk-list" ref={listRef} id={listId} role="listbox">
            {flat.length === 0 && <div className="pk-none">Nothing matches “{q}”</div>}
            {shown.map((g, gi) => (
              <React.Fragment key={g.label || gi}>
                {g.label && <div className="pk-group">{g.label}</div>}
                {g.items.map((it) => {
                  const i = flatIndexById.get(it.id);
                  return (
                    <button
                      key={it.id}
                      id={`${listId}-${String(it.id)}`}
                      type="button"
                      role="option"
                      tabIndex={-1}
                      aria-selected={it.id === value}
                      className={`pk-item ${i === idx ? "active" : ""} ${it.id === value ? "selected" : ""}`}
                      onMouseEnter={() => setIdx(i)}
                      onClick={() => pick(it)}
                    >
                      {renderRow(it)}
                      {it.id === value && <Icon name="check" size={11} className="pk-check" />}
                    </button>
                  );
                })}
              </React.Fragment>
            ))}
            {totalMatches > flat.length && (
              <div className="pk-more" role="status">
                Showing {flat.length} of {totalMatches}. Type to narrow the list.
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}

// ─── Match picker ────────────────────────────────────────────
//
// Groups are the bloat control: callers pass only the matches that make
// sense, already grouped by what the user is doing (upcoming to plan,
// untracked to track, …). Search covers label, event, and team numbers.

const matchSearch = (m) => `${m.label} ${m._ev || ""} ${m.red.join(" ")} ${m.blue.join(" ")}`;

function MatchRow({ m, showEvent }) {
  return (
    <span className="pk-row">
      <span className="mono pk-strong">{m.label}</span>
      {showEvent && <span className="mono pk-dim">{m._ev}</span>}
      <span className="pk-alliances mono">
        <span className="pk-red">{m.red.join(" ")}</span>
        <span className="pk-dim">v</span>
        <span className="pk-blue">{m.blue.join(" ")}</span>
      </span>
      <span className="pk-tail">
        {m.tracked
          ? <span className="pk-ok">tracked</span>
          : m.played
            ? <span className="pk-dim">played</span>
            : <span className="pk-dim">{m.time}</span>}
      </span>
    </span>
  );
}

// groups: [{ label, matches }]
export function MatchPicker({ value, onChange, groups, placeholder = "Pick a match…", clearLabel = "No match", ariaLabel = "Match", ...rest }) {
  const data = useData();
  const multiEvent = React.useMemo(() => {
    const evs = new Set(groups.flatMap((g) => g.matches.map((m) => m.event_id)));
    return evs.size > 1;
  }, [groups]);
  const pGroups = React.useMemo(() => groups.map((g) => ({
    label: g.label,
    items: g.matches.map((m) => ({ ...m, _ev: data.getEvent(m.event_id)?.code || "" })),
  })), [groups, data]);
  return (
    <Picker
      value={value}
      onChange={onChange}
      groups={pGroups}
      ariaLabel={ariaLabel}
      searchText={matchSearch}
      placeholder={placeholder}
      searchPlaceholder="Match number or team…"
      clearLabel={clearLabel}
      renderRow={(m) => <MatchRow m={m} showEvent={multiEvent} />}
      renderValue={(m) => (
        <span className="pk-row">
          <span className="mono pk-strong">{m.label}</span>
          {multiEvent && <span className="mono pk-dim">{m._ev}</span>}
          <span className="pk-alliances mono">
            <span className="pk-red">{m.red.join(" ")}</span>
            <span className="pk-dim">v</span>
            <span className="pk-blue">{m.blue.join(" ")}</span>
          </span>
        </span>
      )}
      {...rest}
    />
  );
}

// ─── Event picker ────────────────────────────────────────────
// Followed events only (data.eventChoices already enforces that).

export function EventPicker({ value, onChange, events, allEvents = null, placeholder = "No event", clearLabel = "No event", ariaLabel = "Event", ...rest }) {
  const groups = React.useMemo(() => {
    const followed = events.map((e) => ({ ...e }));
    const followedIds = new Set(followed.map((e) => e.id));
    const rest_ = (allEvents || []).filter((e) => !followedIds.has(e.id));
    return [
      { label: allEvents ? "Followed" : null, items: followed },
      ...(rest_.length ? [{ label: "Rest of season", items: rest_ }] : []),
    ];
  }, [events, allEvents]);
  return (
    <Picker
      value={value}
      onChange={onChange}
      groups={groups}
      ariaLabel={ariaLabel}
      searchText={(e) => `${e.code} ${e.name} ${e.city}`}
      placeholder={placeholder}
      searchPlaceholder="Event code or name…"
      clearLabel={clearLabel}
      renderRow={(e) => (
        <span className="pk-row">
          <span className="mono pk-strong pk-accent">{e.code}</span>
          <span className="pk-name">{e.name}</span>
          <span className="pk-tail pk-dim mono">
            {e.matches_total ? `${e.matches_played}/${e.matches_total}` : e.start}
          </span>
        </span>
      )}
      renderValue={(e) => (
        <span className="pk-row">
          <span className="mono pk-strong pk-accent">{e.code}</span>
          <span className="pk-name">{e.name}</span>
        </span>
      )}
      {...rest}
    />
  );
}

// ─── Team picker ─────────────────────────────────────────────
// Teams with tracked data surface first — those are the ones worth looking at.

export function TeamPicker({ value, onChange, placeholder = "Pick a team…", exclude = null, ariaLabel = "Team", ...rest }) {
  const data = useData();
  const groups = React.useMemo(() => {
    const trackedNums = new Set(
      data.matches.filter((m) => m.tracked).flatMap((m) => [...m.red, ...m.blue]),
    );
    const pool = data.teams.filter((t) => t.num !== exclude);
    const withData = pool.filter((t) => trackedNums.has(t.num));
    const others = pool.filter((t) => !trackedNums.has(t.num));
    return [
      ...(withData.length ? [{ label: "With tracked data", items: withData.map((t) => ({ ...t, id: t.num })) }] : []),
      { label: withData.length ? "No tracked data" : null, items: others.map((t) => ({ ...t, id: t.num })) },
    ];
  }, [data.matches, data.teams, exclude]);
  return (
    <Picker
      value={value}
      onChange={onChange}
      groups={groups}
      ariaLabel={ariaLabel}
      searchText={(t) => `${t.num} ${t.name} ${t.city}`}
      placeholder={placeholder}
      searchPlaceholder="Team number or name…"
      renderRow={(t) => (
        <span className="pk-row">
          <span className="mono pk-strong">{t.num}</span>
          <span className="pk-name">{teamNickname(t)}</span>
          <span className="pk-tail pk-dim">{t.city}</span>
        </span>
      )}
      renderValue={(t) => (
        <span className="pk-row">
          <span className="mono pk-strong">{t.num}</span>
          <span className="pk-name">{teamNickname(t)}</span>
        </span>
      )}
      {...rest}
    />
  );
}
