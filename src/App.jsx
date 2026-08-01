// src/App.jsx — route table, shell (sidebar / topbar / status line), command palette

import React from "react";
import { Toaster } from "sonner";
import { Icon } from "./icons.jsx";
import { RouterProvider, Link, useRoute } from "./router.jsx";
import { ThemeContext, useThemeState } from "./appearance.js";
import { DataProvider, useData, useSyncStatus, isActiveJob } from "./store.jsx";
import { Empty } from "./primitives.jsx";
import { HomeView } from "./views/home.jsx";
import { EventsView, EventDetailView } from "./views/events.jsx";
import { MatchesView } from "./views/matches.jsx";
import { ReviewView } from "./views/review.jsx";
import { TeamsView, TeamDetailView, TeamAutosView } from "./views/teams.jsx";
import { HeatmapExplorerView } from "./views/heatmap.jsx";
import { PlanView } from "./views/plan.jsx";
import { TrackView } from "./views/track.jsx";
import { IdentityReviewView } from "./views/identityReview.jsx";
import { JobsView, JobDetailView } from "./views/jobs.jsx";
import { WatchersView } from "./views/watchers.jsx";
import { CalibrationsView, CalibrationEditorView } from "./views/calibration.jsx";
import { SettingsView } from "./views/settings.jsx";

const ROUTES = [
  { name: "home", path: "/" },
  { name: "events", path: "/events" },
  { name: "event", path: "/events/:eventKey" },
  { name: "event-tab", path: "/events/:eventKey/:tab" },
  { name: "matches", path: "/matches" },
  { name: "match", path: "/matches/:matchKey" },
  { name: "match-heatmap", path: "/matches/:matchKey/heatmap" },
  { name: "teams", path: "/teams" },
  { name: "team", path: "/teams/:num" },
  { name: "team-autos", path: "/teams/:num/autos" },
  { name: "plan", path: "/plan" },
  { name: "track", path: "/track" },
  { name: "jobs", path: "/jobs" },
  { name: "job", path: "/jobs/:id" },
  { name: "job-video", path: "/jobs/:id/video" },
  { name: "identity-review", path: "/jobs/:id/identity-review" },
  { name: "watchers", path: "/watchers" },
  { name: "calibrations", path: "/calibrations" },
  { name: "calibration", path: "/calibrations/:id" },
  { name: "heatmaps", path: "/heatmaps" },
  { name: "settings", path: "/settings" },
];

const SHORTCUT_MODIFIER = /Mac|iPhone|iPad|iPod/i.test(navigator.platform) ? "⌘" : "Ctrl+";

export default function App() {
  const themeState = useThemeState();
  return (
    <ThemeContext.Provider value={themeState}>
      <RouterProvider routes={ROUTES}>
        <DataProvider>
          <Shell theme={themeState[0]} />
        </DataProvider>
      </RouterProvider>
    </ThemeContext.Provider>
  );
}

function Shell({ theme }) {
  const [cmdOpen, setCmdOpen] = React.useState(false);
  const [navOpen, setNavOpen] = React.useState(false);
  const navButtonRef = React.useRef(null);
  const commandButtonRef = React.useRef(null);
  const navRef = React.useRef(null);

  const closeNavigation = React.useCallback((restoreFocus = true) => {
    setNavOpen(false);
    if (restoreFocus) {
      window.requestAnimationFrame(() => navButtonRef.current?.focus());
    }
  }, []);

  const openNavigation = React.useCallback(() => {
    setCmdOpen(false);
    setNavOpen(true);
    window.requestAnimationFrame(() => navRef.current?.querySelector(".rail-close")?.focus());
  }, []);

  const closeCommandPalette = React.useCallback((restoreFocus = true) => {
    setCmdOpen(false);
    if (restoreFocus) {
      window.requestAnimationFrame(() => commandButtonRef.current?.focus());
    }
  }, []);

  React.useEffect(() => {
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        if (navOpen) closeNavigation(false);
        if (cmdOpen) closeCommandPalette();
        else setCmdOpen(true);
      } else if (e.key === "Escape") {
        if (navOpen) closeNavigation();
        if (cmdOpen) closeCommandPalette();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [cmdOpen, navOpen, closeCommandPalette, closeNavigation]);

  React.useEffect(() => {
    const onPopState = () => {
      if (navOpen) closeNavigation(false);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [navOpen, closeNavigation]);

  React.useEffect(() => {
    const desktop = window.matchMedia("(min-width: 768px)");
    const onBreakpoint = (event) => {
      if (event.matches) setNavOpen(false);
    };
    desktop.addEventListener("change", onBreakpoint);
    return () => desktop.removeEventListener("change", onBreakpoint);
  }, []);

  const trapNavigationFocus = (e) => {
    if (!navOpen || e.key !== "Tab") return;
    const focusable = [...navRef.current.querySelectorAll(
      'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])',
    )];
    if (focusable.length === 0) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  };

  const onNavigation = () => {
    if (navOpen) closeNavigation();
  };

  return (
    <div className="shell">
      <a className="skip-link" href="#main-content">Skip to main content</a>
      <Sidebar
        open={navOpen}
        navRef={navRef}
        onClose={() => closeNavigation()}
        onNavigate={onNavigation}
        onKeyDown={trapNavigationFocus}
      />
      {navOpen && (
        <button
          type="button"
          className="nav-scrim"
          tabIndex={-1}
          aria-label="Close navigation"
          onClick={() => closeNavigation()}
        />
      )}
      <div className="work" inert={navOpen || cmdOpen} aria-hidden={navOpen || cmdOpen ? "true" : undefined}>
        <Topbar
          navOpen={navOpen}
          navButtonRef={navButtonRef}
          commandButtonRef={commandButtonRef}
          onOpenNav={openNavigation}
          onOpenCmd={() => { closeNavigation(false); setCmdOpen(true); }}
        />
        <StatusLine />
        <main className="view" id="main-content" tabIndex={-1}>
          <RouteView />
        </main>
      </div>
      {cmdOpen && <CommandPalette onClose={closeCommandPalette} />}
      <Toaster
        theme={theme}
        richColors
        position="bottom-right"
        closeButton
        toastOptions={{
          classNames: {
            toast: "app-toast",
            title: "app-toast-title",
            description: "app-toast-description",
            actionButton: "app-toast-action",
            cancelButton: "app-toast-cancel",
            closeButton: "app-toast-close",
          },
        }}
      />
    </div>
  );
}

function RouteView() {
  const route = useRoute();
  const { name, params } = route;
  switch (name) {
    case "home":          return <HomeView />;
    case "events":        return <EventsView />;
    case "event":         return <EventDetailView eventKey={params.eventKey} tab="matches" />;
    case "event-tab":     return <EventDetailView eventKey={params.eventKey} tab={params.tab} />;
    case "matches":       return <MatchesView />;
    case "match":         return <ReviewView matchKey={params.matchKey} />;
    // Old heatmap deep links land in the workspace with the heatmap panel up.
    case "match-heatmap": return <ReviewView matchKey={params.matchKey} defaultPanels={["heatmap"]} />;
    case "teams":         return <TeamsView />;
    case "team":          return <TeamDetailView num={Number(params.num)} />;
    case "team-autos":    return <TeamAutosView num={Number(params.num)} />;
    case "plan":          return <PlanView />;
    case "track":         return <TrackView />;
    case "jobs":          return <JobsView />;
    case "job":           return <JobDetailView id={params.id} />;
    case "job-video":     return <ReviewView jobId={params.id} />;
    case "identity-review": return <IdentityReviewView jobId={params.id} />;
    case "watchers":      return <WatchersView />;
    case "calibrations":  return <CalibrationsView />;
    case "calibration":   return <CalibrationEditorView id={params.id} />;
    case "heatmaps":      return <HeatmapExplorerView />;
    case "settings":      return <SettingsView />;
    default:
      return (
        <Empty
          icon="warn"
          title="Page not found"
          sub={`Nothing lives at ${route.path}`}
          action={<Link className="btn" to="/">Back to overview</Link>}
        />
      );
  }
}

// ─── Sidebar ─────────────────────────────────────────────────

const NAV = [
  { to: "/", icon: "home", label: "Overview", match: (r) => r.name === "home" },
  { to: "/plan", icon: "splitview", label: "Plan a match", match: (r) => r.name === "plan" },
  { to: "/events", icon: "events", label: "Events", count: (d) => d.followedEvents.length, match: (r) => ["events", "event", "event-tab"].includes(r.name) },
  { to: "/matches", icon: "match", label: "Matches", count: (d) => d.matches.filter((m) => m.played).length, match: (r) => ["matches", "match", "match-heatmap"].includes(r.name) },
  { to: "/teams", icon: "team", label: "Teams", count: (d) => d.teams.length, match: (r) => ["teams", "team", "team-autos", "heatmaps"].includes(r.name) },
];
const PIPELINE = [
  { to: "/jobs", icon: "job", label: "Tracking jobs", count: (d) => d.jobs.filter(isActiveJob).length || undefined, dot: (d) => d.jobs.some(isActiveJob), match: (r) => ["jobs", "job", "job-video", "track"].includes(r.name) },
  { to: "/watchers", icon: "bot", label: "Stream watchers", count: (d) => d.watchBots.length, match: (r) => r.name === "watchers" },
  { to: "/calibrations", icon: "calibrate", label: "Calibrations", count: (d) => d.calibrations.filter((c) => !c.draft).length, match: (r) => ["calibrations", "calibration"].includes(r.name) },
];

function Sidebar({ open, navRef, onClose, onNavigate, onKeyDown }) {
  const route = useRoute();
  const data = useData();
  const liveEvent = data.followedEvents.find((e) => e.status === "live");

  const item = (it) => {
    const count = it.count ? it.count(data) : undefined;
    const dot = it.dot ? it.dot(data) : false;
    return (
      <Link key={it.to} to={it.to} onClick={onNavigate} className={`nav-item ${it.match(route) ? "active" : ""}`}>
        <Icon name={it.icon} size={14} className="ico" />
        <span>{it.label}</span>
        {dot ? <span className="dot" /> : (count != null && count !== 0 && <span className="count">{count}</span>)}
      </Link>
    );
  };

  return (
    <aside
      ref={navRef}
      id="primary-navigation"
      className={`rail ${open ? "open" : ""}`}
      aria-label="Primary navigation"
      onKeyDown={onKeyDown}
    >
      <div className="brand">
        <span className="name">AnyView</span>
        <span className="ver">v0.5</span>
        <button type="button" className="icon-btn rail-close" aria-label="Close navigation" onClick={onClose}>
          <Icon name="x" size={15} />
        </button>
      </div>
      <nav className="rail-scroll" aria-label="Main pages">
        <div className="rail-section">{NAV.map(item)}</div>
        <div className="rail-section">
          <div className="hd">Video pipeline</div>
          {PIPELINE.map(item)}
        </div>

        {liveEvent && (
          <Link className="rail-live" to={`/events/${liveEvent.id}`} onClick={onNavigate}>
            <span className="row" style={{ gap: 6 }}>
              <span className="live-mark" />
              <span className="live-code mono">{liveEvent.code}</span>
              <span className="live-word">live now</span>
            </span>
            <span className="live-name">{liveEvent.name}</span>
            <span className="live-meta mono">
              {liveEvent.matches_played}/{liveEvent.matches_total} played · {liveEvent.tracked} tracked
            </span>
            <span className="live-bar">
              <i style={{ width: `${(liveEvent.matches_played / Math.max(1, liveEvent.matches_total)) * 100}%` }} />
            </span>
          </Link>
        )}

        <div className="rail-spacer" />
        <div className="rail-section">
          {item({ to: "/settings", icon: "settings", label: "Settings", match: (r) => r.name === "settings" })}
        </div>
      </nav>
      <div className="rail-foot">
        <span className="pill">
          <span className={`pdot ${data.error ? "err" : ""}`} />
          {data.error ? "backend unreachable" : "local backend"}
        </span>
      </div>
    </aside>
  );
}

// ─── Topbar ──────────────────────────────────────────────────

// Routes that surface their own context-aware track action, so the global
// button would just be a redundant second "track" control.
const CONTEXT_TRACK_ROUTES = new Set(["match", "match-heatmap", "job-video", "track"]);

function Topbar({ onOpenCmd, onOpenNav, navOpen, navButtonRef, commandButtonRef }) {
  const route = useRoute();
  return (
    <header className="topbar">
      <button
        ref={navButtonRef}
        type="button"
        className="nav-toggle"
        aria-label="Open navigation"
        aria-controls="primary-navigation"
        aria-expanded={navOpen}
        onClick={onOpenNav}
      >
        <span className="nav-toggle-mark" aria-hidden="true"><i /><i /><i /></span>
        <span>Menu</span>
      </button>
      <Crumbs />
      <button ref={commandButtonRef} type="button" className="search" onClick={onOpenCmd}>
        <Icon name="search" size={13} />
        <span className="placeholder">Search teams, matches, events, jobs…</span>
        <span className="kbd">{SHORTCUT_MODIFIER}K</span>
      </button>
      {!CONTEXT_TRACK_ROUTES.has(route.name) && (
        <Link className="btn topbar-track" to="/track">
          <Icon name="plus" size={12} /> <span>Track a match</span>
        </Link>
      )}
    </header>
  );
}

function Crumbs() {
  const route = useRoute();
  const data = useData();
  const crumbs = buildCrumbs(route, data);
  return (
    <nav className="crumbs" aria-label="Breadcrumb">
      {crumbs.map((c, i) => {
        const last = i === crumbs.length - 1;
        return (
          <React.Fragment key={i}>
            {c.to && !last
              ? <Link className="crumb" to={c.to}>{c.label}</Link>
              : <span className={`crumb ${last ? "now" : ""}`}>{c.label}</span>}
            {!last && <span className="sep"><Icon name="chevr" size={10} /></span>}
          </React.Fragment>
        );
      })}
    </nav>
  );
}

function buildCrumbs(route, data) {
  const { name, params } = route;
  const matchTrail = (matchKey, leaf) => {
    const m = data.getMatch(matchKey);
    const ev = data.getEvent(m?.event_id);
    return [
      { label: "Events", to: "/events" },
      ...(ev ? [{ label: ev.code, to: `/events/${ev.id}` }] : []),
      ...(m ? [{ label: m.label, to: `/matches/${m.id}` }] : []),
      ...(leaf ? [{ label: leaf }] : []),
    ];
  };
  switch (name) {
    case "home": return [{ label: "Overview" }];
    case "events": return [{ label: "Events" }];
    case "event":
    case "event-tab":
      return [{ label: "Events", to: "/events" }, { label: data.getEvent(params.eventKey)?.code || params.eventKey }];
    case "matches": return [{ label: "Matches" }];
    case "match": return matchTrail(params.matchKey);
    case "match-heatmap": return matchTrail(params.matchKey, "Heatmap");
    case "teams": return [{ label: "Teams" }];
    case "team": return [{ label: "Teams", to: "/teams" }, { label: String(params.num) }];
    case "team-autos": return [{ label: "Teams", to: "/teams" }, { label: String(params.num), to: `/teams/${params.num}` }, { label: "Autos" }];
    case "plan": return [{ label: "Match planner" }];
    case "track": return [{ label: "Tracking jobs", to: "/jobs" }, { label: "Track a match" }];
    case "jobs": return [{ label: "Tracking jobs" }];
    case "job": return [{ label: "Tracking jobs", to: "/jobs" }, { label: params.id }];
    case "job-video": return [{ label: "Tracking jobs", to: "/jobs" }, { label: params.id, to: `/jobs/${params.id}` }, { label: "Video" }];
    case "identity-review": return [{ label: "Tracking jobs", to: "/jobs" }, { label: params.id, to: `/jobs/${params.id}` }, { label: "Identity review" }];
    case "watchers": return [{ label: "Stream watchers" }];
    case "calibrations": return [{ label: "Calibrations" }];
    case "calibration": return [{ label: "Calibrations", to: "/calibrations" }, { label: params.id === "new" ? "New calibration" : params.id }];
    case "heatmaps": return [{ label: "Teams", to: "/teams" }, { label: "Heatmap explorer" }];
    case "settings": return [{ label: "Settings" }];
    default: return [{ label: "Not found" }];
  }
}

// ─── Status line (sync freshness + empty backend) ────────────

function StatusLine() {
  const data = useData();
  const sync = useSyncStatus();

  if (data.error) {
    return (
      <div className="statusline err" role="alert" aria-live="assertive">
        <Icon name="warn" size={13} />
        <span>Cannot reach the local backend: {data.error}</span>
      </div>
    );
  }
  if (!sync.loading && sync.stale) {
    return (
      <div className="statusline warn" role="status" aria-live="polite">
        <Icon name="warn" size={13} />
        <span>{sync.stale_reason || "Local data may be behind the server"}</span>
        {sync.pending_local_changes > 0 && (
          <span className="mono">{sync.pending_local_changes} queued local change{sync.pending_local_changes === 1 ? "" : "s"}</span>
        )}
      </div>
    );
  }
  const total = data.events.length + data.jobs.length + data.calibrations.length + data.watchBots.length;
  if (data.loaded && total === 0) {
    return (
      <div className="statusline info" role="status" aria-live="polite">
        <Icon name="info" size={13} />
        <span>
          Connected. Nothing synced yet — add a TBA key in{" "}
          <Link className="link accent" to="/settings">Settings</Link> to pull this season&apos;s schedule.
        </span>
      </div>
    );
  }
  return null;
}

// ─── Command palette ─────────────────────────────────────────

function CommandPalette({ onClose }) {
  const { navigate } = useRoute();
  const data = useData();
  const [q, setQ] = React.useState("");
  const [idx, setIdx] = React.useState(0);
  const dialogRef = React.useRef(null);

  const results = React.useMemo(() => {
    const items = [];
    const ql = q.toLowerCase();
    if (q && /^q?\d+$/i.test(q.replace(/\s/g, ""))) {
      const n = q.match(/\d+/)?.[0];
      data.matches.filter((m) => String(m.number).startsWith(n)).slice(0, 6).forEach((m) => {
        items.push({
          kind: "match",
          primary: `${data.getEvent(m.event_id)?.code} · ${m.label}`,
          secondary: `R ${m.red.join(",")} · B ${m.blue.join(",")}`,
          to: `/matches/${m.id}`,
        });
      });
    }
    data.teams
      .filter((t) => !q || String(t.num).startsWith(q.replace(/\D/g, "")) || t.name.toLowerCase().includes(ql))
      .slice(0, 6)
      .forEach((t) => items.push({ kind: "team", primary: `${t.num} — ${t.name}`, secondary: t.city, to: `/teams/${t.num}` }));
    data.events
      // Typing searches the whole season (that's how you find new events);
      // the empty state only surfaces the events being followed.
      .filter((e) => (q ? e.name.toLowerCase().includes(ql) || e.code.toLowerCase().includes(ql) : e.followed))
      .slice(0, 4)
      .forEach((e) => items.push({ kind: "event", primary: `${e.code} — ${e.name}`, secondary: e.start, to: `/events/${e.id}` }));
    data.jobs
      .filter((j) => !q || j.id.includes(q) || j.filename.toLowerCase().includes(ql))
      .slice(0, 4)
      .forEach((j) => items.push({ kind: "job", primary: `${j.id} · ${j.filename}`, secondary: j.status, to: `/jobs/${j.id}` }));
    [
      { label: "Go to Overview", to: "/" },
      { label: "Go to Tracking jobs", to: "/jobs" },
      { label: "Go to Stream watchers", to: "/watchers" },
      { label: "Go to Calibrations", to: "/calibrations" },
      { label: "Go to Heatmaps", to: "/heatmaps" },
      { label: "Go to Settings", to: "/settings" },
      { label: "Plan a match", to: "/plan" },
      { label: "Track a match", to: "/track" },
    ]
      .filter((c) => !q || c.label.toLowerCase().includes(ql))
      .forEach((c) => items.push({ kind: "cmd", primary: c.label, to: c.to }));
    return items;
  }, [q, data]);

  const exec = (it) => {
    navigate(it.to);
    onClose();
  };

  const trapFocus = (e) => {
    if (e.key !== "Tab") return;
    const focusable = [...dialogRef.current.querySelectorAll(
      'input, a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])',
    )];
    if (focusable.length === 0) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  };

  return (
    <div className="cmd-overlay" onClick={onClose}>
      <div
        ref={dialogRef}
        className="cmd"
        role="dialog"
        aria-modal="true"
        aria-label="Search and commands"
        onKeyDown={trapFocus}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="cmd-input">
          <Icon name="search" size={14} />
          <input
            autoFocus
            role="combobox"
            aria-label="Search teams, matches, events, jobs, and commands"
            aria-autocomplete="list"
            aria-controls="command-results"
            aria-expanded="true"
            aria-activedescendant={results[idx] ? `command-result-${idx}` : undefined}
            placeholder="Search teams, matches, events, jobs… or type a command"
            value={q}
            onChange={(e) => { setQ(e.target.value); setIdx(0); }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { setIdx((i) => Math.min(results.length - 1, i + 1)); e.preventDefault(); }
              else if (e.key === "ArrowUp") { setIdx((i) => Math.max(0, i - 1)); e.preventDefault(); }
              else if (e.key === "Enter") { if (results[idx]) exec(results[idx]); e.preventDefault(); }
            }}
          />
          <span className="kbd">esc</span>
        </div>
        <div id="command-results" className="cmd-results" role="listbox" aria-label="Search results">
          {results.length === 0 && <Empty title="No results" sub="Try a team number or match key" />}
          {results.map((it, i) => (
            <Link
              key={`${it.kind}-${it.to}-${i}`}
              id={`command-result-${i}`}
              to={it.to}
              role="option"
              aria-selected={i === idx}
              className={`cmd-item ${i === idx ? "active" : ""}`}
              onClick={onClose}
              onMouseEnter={() => setIdx(i)}
            >
              <span className="kind">{it.kind}</span>
              <span className="p">{it.primary}</span>
              <span className="s">{it.secondary}</span>
              {i === idx && <Icon name="arrow_r" size={12} />}
            </Link>
          ))}
        </div>
        <div className="cmd-foot">
          <span><span className="kbd">↑↓</span> navigate</span>
          <span><span className="kbd">↵</span> open</span>
          <span><span className="kbd">esc</span> dismiss</span>
          <span className="grow" />
          <span className="mono">{results.length} results</span>
        </div>
      </div>
    </div>
  );
}
