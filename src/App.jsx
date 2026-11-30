// src/App.jsx — route table and shell
//
// Pages own the full width. The only persistent chrome is a compact glass
// dock floating at the bottom centre (the "wayfinder"): the five areas a
// scout lives in as real links, Search (the switcher: every destination plus
// teams, matches, events and jobs), and More for the remaining pages
// (events, calibrations, watchers, settings). Pages below an area root get a
// quiet text trail above their title.

import React from "react";
import { Toaster } from "sonner";
import { Icon } from "./icons.jsx";
import { RouterProvider, Link, useRoute } from "./router.jsx";
import { ThemeContext, useThemeState } from "./appearance.js";
import { ReplayDockContext } from "./replay-dock.js";
import { DataProvider, useData, useSyncStatus, isActiveJob } from "./store.jsx";
import { teamNickname } from "./util.js";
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

const SHORTCUT_MODIFIER = /Mac|iPhone|iPad|iPod/i.test(navigator.platform) ? "⌘" : "Ctrl ";

// Keeps a closing surface mounted long enough for its exit transition.
// While closing it is inert, so it never holds focus or takes clicks.
const EXIT_MS = 180;
function usePresence(open) {
  const [mounted, setMounted] = React.useState(open);
  if (open && !mounted) setMounted(true);
  React.useEffect(() => {
    if (open || !mounted) return undefined;
    const t = window.setTimeout(() => setMounted(false), EXIT_MS);
    return () => window.clearTimeout(t);
  }, [open, mounted]);
  return mounted;
}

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
  const route = useRoute();
  const [switcherOpen, setSwitcherOpen] = React.useState(false);
  const [replayDock, setReplayDock] = React.useState(null);
  const switcherMounted = usePresence(switcherOpen);
  // Each open is a fresh switcher (empty query), even mid-exit.
  const [switcherSession, setSwitcherSession] = React.useState(0);
  // Focus returns to the dock control or the shortcut's previous focus.
  const openerRef = React.useRef(null);
  const focusReturn = React.useRef(null);
  // The More menu is open for the page it was opened on, so any navigation
  // closes it without an effect.
  const [moreAt, setMoreAt] = React.useState(null);
  const moreOpen = moreAt === route.path;
  const setMoreOpen = React.useCallback((open) => setMoreAt(open ? route.path : null), [route.path]);

  const openSwitcher = React.useCallback(() => {
    if (focusReturn.current === null) {
      const active = document.activeElement;
      openerRef.current = active?.closest("#wf-more") ? document.querySelector(".wf-more") : active;
    } else {
      window.cancelAnimationFrame(focusReturn.current);
      focusReturn.current = null;
    }
    setMoreAt(null);
    setSwitcherSession((n) => n + 1);
    setSwitcherOpen(true);
  }, []);

  const closeSwitcher = React.useCallback((restoreFocus = true) => {
    setSwitcherOpen(false);
    if (restoreFocus) {
      window.cancelAnimationFrame(focusReturn.current);
      focusReturn.current = window.requestAnimationFrame(() => {
        focusReturn.current = null;
        const opener = openerRef.current;
        if (opener?.isConnected && !opener.closest("[inert]")) opener.focus();
        else document.getElementById("main-content")?.focus({ preventScroll: true });
      });
    }
  }, []);

  // ⌘K toggles from anywhere. Escape is owned by the switcher dialog itself
  // so it never reaches page-level handlers (replay focus) underneath.
  React.useEffect(() => {
    const onKey = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (switcherOpen) closeSwitcher();
        else openSwitcher();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [switcherOpen, closeSwitcher, openSwitcher]);

  React.useEffect(() => {
    window.requestAnimationFrame(() => document.getElementById("main-content")?.focus({ preventScroll: true }));
  }, [route.path]);

  return (
    <div className="shell">
      <div className="frame" inert={switcherOpen} aria-hidden={switcherOpen ? "true" : undefined}>
        <ReplayDockContext.Provider value={replayDock}>
          <a className="skip-link" href="#main-content">Skip to main content</a>
          <div className="work">
            <StatusLine />
            <Trail />
            <main className="view" id="main-content" tabIndex={-1}>
              <RouteView />
            </main>
          </div>
          <Wayfinder searchOpen={switcherOpen} onSearch={openSwitcher} moreOpen={moreOpen}
            onMoreChange={setMoreOpen} onReplayDock={setReplayDock} />
        </ReplayDockContext.Provider>
      </div>
      {switcherMounted && <Switcher session={switcherSession} open={switcherOpen} onClose={closeSwitcher} />}
      <Toaster
        theme={theme}
        position="bottom-right"
        offset={{ bottom: 68, right: 16 }}
        mobileOffset={{ bottom: 84 }}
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
          action={<Link className="btn" to="/">Back to today</Link>}
        />
      );
  }
}

// ─── Destinations ────────────────────────────────────────────
//
// Every canonical route, grouped the way a scout works: scouting (what is
// happening and who is playing) and analysis (turning video into robot
// paths). `routes` decides which destination is marked as "here".

const DESTINATIONS = [
  {
    group: "Scouting",
    items: [
      { to: "/", label: "Today", routes: ["home"] },
      { to: "/matches", label: "Matches", routes: ["matches", "match", "match-heatmap"] },
      { to: "/events", label: "Events", routes: ["events", "event", "event-tab"] },
      { to: "/teams", label: "Teams", routes: ["teams", "team", "team-autos"] },
      { to: "/heatmaps", label: "Heatmaps", routes: ["heatmaps"] },
      { to: "/plan", label: "Plan a match", short: "Plan", routes: ["plan"] },
    ],
  },
  {
    group: "Analysis",
    items: [
      {
        to: "/jobs", label: "Analysis jobs", short: "Analysis", routes: ["jobs", "job", "job-video", "identity-review"],
        meta: (d) => {
          const running = d.jobs.filter(isActiveJob).length;
          const failed = d.jobs.filter((j) => j.status === "failed").length;
          return [running && `${running} running`, failed && `${failed} failed`].filter(Boolean).join(" · ");
        },
      },
      { to: "/track", label: "New analysis", routes: ["track"] },
      { to: "/watchers", label: "Stream watchers", short: "Watchers", routes: ["watchers"], meta: (d) => (d.watchBots.length ? String(d.watchBots.length) : "") },
    ],
  },
  {
    group: "Setup",
    items: [
      { to: "/calibrations", label: "Calibrations", routes: ["calibrations", "calibration"], keywords: "calibration camera overrides field mapping apriltags" },
      { to: "/settings", label: "Settings", routes: ["settings"], meta: (d) => (d.error ? "backend unreachable" : "") },
    ],
  },
];

// ─── Wayfinder ───────────────────────────────────────────────
// A glass dock at the bottom centre. The five areas a scout moves between
// are always visible as links; one glass lens sits under the area you're in
// (or below) and glides to the next one when you move. Search and More sit
// apart in a recessed well so they read as tools, not places; the lens
// drops into the well when you're on a page that lives under More. Live
// signals ride on the control they belong to: running jobs on Analysis, a
// dead backend on More (where Settings lives).

const TABS = [
  { to: "/", label: "Today", icon: "home", routes: ["home"] },
  { to: "/matches", label: "Matches", icon: "match", routes: ["matches", "match", "match-heatmap"] },
  { to: "/teams", label: "Teams", icon: "team", routes: ["teams", "team", "team-autos"] },
  { to: "/plan", label: "Plan", icon: "topdown", routes: ["plan"] },
  { to: "/jobs", label: "Analysis", icon: "job", routes: ["jobs", "job", "job-video", "identity-review", "track"] },
];
const TAB_PATHS = new Set(TABS.map((t) => t.to));
const MORE_GROUPS = DESTINATIONS
  .map((g) => ({ group: g.group, items: g.items.filter((it) => !TAB_PATHS.has(it.to)) }))
  .filter((g) => g.items.length > 0);

// Moves the lens under `target` (a control inside `bar`). Measured from
// layout boxes rather than transformed rects, so a pressed tab mid-scale
// can't skew it. The first placement and resizes snap; route changes glide.
function useLens(barRef, lensRef, targetKey) {
  const size = React.useRef(null);
  const place = React.useCallback((animate) => {
    const bar = barRef.current;
    const lens = lensRef.current;
    if (!bar || !lens) return;
    const target = bar.querySelector("[data-lens-target]");
    if (!target || target.offsetWidth === 0) {
      lens.style.opacity = "0";
      size.current = null;
      return;
    }
    const b = bar.getBoundingClientRect();
    const t = target.getBoundingClientRect();
    // Undo any press scale on the target: centre stays put, size comes from layout.
    const w = target.offsetWidth;
    const h = target.offsetHeight;
    const x = t.left + t.width / 2 - b.left - bar.clientLeft - w / 2;
    const y = t.top + t.height / 2 - b.top - bar.clientTop - h / 2;
    const glide = animate && size.current;
    if (!glide) {
      lens.style.transition = "none";
      lens.style.width = `${w}px`;
      lens.style.height = `${h}px`;
      size.current = { w, h };
    }
    lens.style.transform = `translate(${x}px, ${y}px) scale(${w / size.current.w}, ${h / size.current.h})`;
    lens.style.opacity = "1";
    if (!glide) {
      void lens.offsetWidth; // commit the snap before transitions return
      lens.style.transition = "";
    }
  }, [barRef, lensRef]);

  React.useLayoutEffect(() => { place(true); }, [place, targetKey]);
  React.useEffect(() => {
    const bar = barRef.current;
    if (!bar || typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(() => place(false));
    ro.observe(bar);
    return () => ro.disconnect();
  }, [barRef, place]);
}

function Wayfinder({ searchOpen, onSearch, moreOpen, onMoreChange, onReplayDock }) {
  const route = useRoute();
  const data = useData();
  const rootRef = React.useRef(null);
  const barRef = React.useRef(null);
  const lensRef = React.useRef(null);
  const moreRef = React.useRef(null);
  const popMounted = usePresence(moreOpen);
  const running = data.jobs.filter(isActiveJob).length;
  const tab = TABS.find((t) => t.routes.includes(route.name));
  const moreHere = tab ? null : MORE_GROUPS.flatMap((g) => g.items).find((it) => it.routes.includes(route.name));
  useLens(barRef, lensRef, tab ? tab.to : moreHere ? "more" : "none");
  React.useLayoutEffect(() => {
    const dock = rootRef.current;
    const frame = dock.closest(".frame");
    if (typeof ResizeObserver === "undefined") return undefined;
    const observer = new ResizeObserver(() => {
      if (dock.offsetHeight) {
        const inset = Number.parseFloat(getComputedStyle(dock).bottom) || 0;
        frame.style.setProperty("--replay-dock-clear", `${dock.offsetHeight + inset + 10}px`);
      }
    });
    observer.observe(dock);
    return () => {
      observer.disconnect();
      frame.style.removeProperty("--replay-dock-clear");
    };
  }, []);

  // Opening More moves focus to its first entry; a click anywhere else closes it.
  React.useEffect(() => {
    if (!moreOpen) return undefined;
    const frame = window.requestAnimationFrame(() => {
      rootRef.current?.querySelector(".wf-pop-item")?.focus();
    });
    return () => window.cancelAnimationFrame(frame);
  }, [moreOpen]);
  React.useEffect(() => {
    if (!moreOpen) return undefined;
    const onPointer = (e) => { if (!rootRef.current?.contains(e.target)) onMoreChange(false); };
    document.addEventListener("pointerdown", onPointer);
    return () => document.removeEventListener("pointerdown", onPointer);
  }, [moreOpen, onMoreChange]);

  const onKeyDown = (e) => {
    if (e.key !== "Escape" || !moreOpen) return;
    e.preventDefault();
    e.stopPropagation();
    onMoreChange(false);
    moreRef.current?.focus();
  };
  // Tabbing out of the bar closes the menu behind you.
  const onBlur = (e) => {
    if (moreOpen && e.relatedTarget && !rootRef.current?.contains(e.relatedTarget)) onMoreChange(false);
  };
  const moreLabel = [
    "More pages",
    moreHere && `now in ${moreHere.label}`,
    data.error && "backend unreachable",
  ].filter(Boolean).join(", ");

  return (
    <div ref={rootRef} className="wayfinder" onKeyDown={onKeyDown} onBlur={onBlur}>
      <div className="wf-surface">
        <div className="wf-replay-slot" ref={onReplayDock} />
        <nav aria-label="Main">
          {popMounted && (
            <div id="wf-more" className="wf-pop" data-state={moreOpen ? "open" : "closed"} inert={!moreOpen}>
              {MORE_GROUPS.map((g) => (
                <div key={g.group} className="wf-pop-group">
                  <div className="wf-pop-h" id={`wf-more-${g.group}`}>{g.group}</div>
                  <ul aria-labelledby={`wf-more-${g.group}`}>
                    {g.items.map((it) => {
                      const meta = it.meta ? it.meta(data) : "";
                      const err = it.to === "/settings" && data.error;
                      return (
                        <li key={it.to}>
                          <Link
                            to={it.to}
                            className={`wf-pop-item${err ? " err" : ""}`}
                            aria-current={it.routes.includes(route.name) ? "page" : undefined}
                            onClick={() => {
                              if (it.to === route.path) moreRef.current?.focus();
                              onMoreChange(false);
                            }}
                          >
                            <span className="wf-pop-label">{it.label}</span>
                            {meta && <span className="wf-pop-meta">{meta}</span>}
                          </Link>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ))}
            </div>
          )}
          <div ref={barRef} className="wf-bar">
            <span ref={lensRef} className="wf-lens" aria-hidden="true" />
            <ul className="wf-tabs">
              {TABS.map((t) => {
                const current = t === tab;
                const badge = t.to === "/jobs" ? running : 0;
                return (
                  <li key={t.to}>
                    <Link
                      to={t.to}
                      className="wf-tab"
                      data-lens-target={current ? "" : undefined}
                      // "page" on the area root itself, "true" anywhere below it.
                      aria-current={current ? (route.name === t.routes[0] ? "page" : "true") : undefined}
                      aria-label={badge ? `${t.label}, ${badge} running` : undefined}
                      onClick={moreOpen ? () => onMoreChange(false) : undefined}
                    >
                      <Icon name={t.icon} size={18} className="wf-icon" />
                      <span className="wf-label">{t.label}</span>
                      {badge > 0 && <span className="wf-badge mono" aria-hidden="true">{badge}</span>}
                    </Link>
                  </li>
                );
              })}
            </ul>
            <div className="wf-util">
              <button
                type="button"
                className="wf-tab wf-search"
                aria-haspopup="dialog"
                aria-expanded={searchOpen}
                aria-label={`Search pages, teams, matches, events and jobs (${SHORTCUT_MODIFIER.trim()}K)`}
                onClick={onSearch}
              >
                <Icon name="search" size={14} className="wf-search-icon" />
                <span className="wf-label">Search</span>
                <span className="wf-kbd" aria-hidden="true">{SHORTCUT_MODIFIER}K</span>
              </button>
              <button
                ref={moreRef}
                type="button"
                className={`wf-tab wf-more${moreHere ? " here" : ""}`}
                data-lens-target={moreHere ? "" : undefined}
                aria-expanded={moreOpen}
                aria-controls={popMounted ? "wf-more" : undefined}
                aria-label={moreLabel}
                onClick={() => onMoreChange(!moreOpen)}
              >
                <Icon name="more" size={18} className="wf-icon" />
                <span className="wf-label">More</span>
                {data.error && <span className="wf-dot" aria-hidden="true" />}
                <Icon name="chevu" size={12} className="wf-chev" />
              </button>
            </div>
          </div>
        </nav>
      </div>
    </div>
  );
}

// ─── Trail ───────────────────────────────────────────────────
// Text-only path for pages below an area root; area roots need none.

function Trail() {
  const route = useRoute();
  const data = useData();
  const crumbs = buildCrumbs(route, data);
  const listRef = React.useRef(null);
  const trailKey = crumbs.map((c) => c.label).join("/");
  // On narrow screens the trail scrolls sideways; keep the current page
  // (the last crumb) in view instead of clipping it off the right edge.
  React.useLayoutEffect(() => {
    const list = listRef.current;
    if (list) list.scrollLeft = list.scrollWidth;
  }, [trailKey]);
  if (crumbs.length < 2) return null;
  return (
    <nav className="trail" aria-label="Breadcrumb">
      <ol ref={listRef}>
        {crumbs.map((c, i) => {
          const last = i === crumbs.length - 1;
          return (
            <li key={i}>
              {c.to && !last
                ? <Link to={c.to}>{c.label}</Link>
                : <span aria-current={last ? "page" : undefined}>{c.label}</span>}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

function buildCrumbs(route, data) {
  const { name, params } = route;
  const matchTrail = (matchKey, leaf) => {
    const m = data.getMatch(matchKey);
    const ev = data.getEvent(m?.event_id);
    return [
      { label: "Matches", to: "/matches" },
      ...(ev ? [{ label: ev.code, to: `/events/${ev.id}` }] : []),
      { label: m?.label || matchKey, to: `/matches/${matchKey}` },
      ...(leaf ? [{ label: leaf }] : []),
    ];
  };
  // Jobs paired to a match read as part of that match's trail.
  const jobTrail = (id, leaf) => {
    const job = data.jobs.find((j) => j.id === id);
    const m = job && job.match !== "unpaired"
      ? data.getMatch(job.match) || data.matches.find((x) => x.key === job.match)
      : null;
    return [
      { label: "Analysis", to: "/jobs" },
      ...(m ? [{ label: `${data.getEvent(m.event_id)?.code || ""} ${m.label}`.trim(), to: `/matches/${m.id}` }] : []),
      { label: `Job ${String(id).replace(/^job_/, "")}`, to: `/jobs/${id}` },
      ...(leaf ? [{ label: leaf }] : []),
    ];
  };
  switch (name) {
    case "event":
    case "event-tab":
      return [{ label: "Events", to: "/events" }, { label: data.getEvent(params.eventKey)?.code || params.eventKey }];
    case "match": return matchTrail(params.matchKey);
    case "match-heatmap": return matchTrail(params.matchKey, "Heatmap");
    case "team": return [{ label: "Teams", to: "/teams" }, { label: String(params.num) }];
    case "team-autos": return [{ label: "Teams", to: "/teams" }, { label: String(params.num), to: `/teams/${params.num}` }, { label: "Autos" }];
    case "track": return [{ label: "Analysis", to: "/jobs" }, { label: "New analysis" }];
    case "job": return jobTrail(params.id);
    case "job-video": return jobTrail(params.id, "Replay");
    case "identity-review": return jobTrail(params.id, "Identity check");
    case "calibration": return [
      { label: "Calibrations", to: "/calibrations" },
      { label: params.id === "new" ? "New calibration" : data.calibrations.find((c) => c.id === params.id)?.camera || params.id },
    ];
    case "not-found": return [{ label: "Today", to: "/" }, { label: "Not found" }];
    default: return [];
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

// ─── Switcher ────────────────────────────────────────────────
//
// Navigation and search share one surface. With an empty query it is a
// map of the workspace: every destination, the way back up from the current
// page, and the events being followed. Typing turns it into search across
// teams, matches, events, jobs and those same destinations.

function buildIndex({ q, data, route }) {
  const ql = q.trim().toLowerCase();
  const sections = [];

  if (!ql) {
    const up = buildCrumbs(route, data).slice(0, -1).filter((c) => c.to).reverse();
    const following = [...data.followedEvents]
      .sort((a, b) => Number(b.status === "live") - Number(a.status === "live") || String(b.start || "").localeCompare(String(a.start || "")))
      .slice(0, 4);
    sections.push(...DESTINATIONS.map((g) => ({
      title: g.group,
      layout: "dest",
      items: g.items.map((it) => ({
        kind: "dest",
        primary: it.label,
        secondary: it.meta ? it.meta(data) : "",
        to: it.to,
        current: it.routes.includes(route.name),
        tone: it.to === "/settings" && data.error ? "err" : undefined,
      })),
    })));
    if (up.length) {
      sections.push({
        title: "Up from here",
        layout: "list",
        items: up.map((c) => ({ kind: "up", primary: c.label, to: c.to })),
      });
    }
    if (following.length) {
      sections.push({
        title: "Following",
        layout: "list",
        items: following.map((e) => ({
          kind: "event",
          primary: e.name,
          code: e.code,
          secondary: e.status === "live" ? `live · ${e.matches_played}/${e.matches_total}` : e.start || "",
          live: e.status === "live",
          to: `/events/${e.id}`,
        })),
      });
    }
    return sections;
  }

  const results = [];
  const digits = ql.replace(/\D/g, "");
  if (/^(q|qm)?\s*\d+$/i.test(ql)) {
    data.matches.filter((m) => String(m.number).startsWith(digits)).slice(0, 6).forEach((m) => {
      results.push({
        kind: "match",
        primary: m.label,
        code: data.getEvent(m.event_id)?.code,
        secondary: `${m.red.join(" ")}  ·  ${m.blue.join(" ")}`,
        to: `/matches/${m.id}`,
      });
    });
  }
  data.teams
    .filter((t) => (digits && String(t.num).startsWith(digits)) || t.name.toLowerCase().includes(ql))
    .slice(0, 6)
    .forEach((t) => results.push({ kind: "team", primary: teamNickname(t) || `Team ${t.num}`, code: String(t.num), secondary: t.city, to: `/teams/${t.num}` }));
  data.events
    .filter((e) => e.name.toLowerCase().includes(ql) || e.code.toLowerCase().includes(ql))
    .slice(0, 4)
    .forEach((e) => results.push({ kind: "event", primary: e.name, code: e.code, secondary: e.start, to: `/events/${e.id}` }));
  data.jobs
    .filter((j) => j.id.toLowerCase().includes(ql) || j.filename.toLowerCase().includes(ql))
    .slice(0, 4)
    .forEach((j) => results.push({ kind: "job", primary: j.filename, code: j.id, secondary: j.status, to: `/jobs/${j.id}` }));
  DESTINATIONS.flatMap((g) => g.items)
    .filter((it) => `${it.label} ${it.keywords || ""}`.toLowerCase().includes(ql))
    .forEach((it) => results.push({ kind: "page", primary: it.label, to: it.to }));
  if (results.length) sections.push({ title: "Results", layout: "list", items: results });
  return sections;
}

const KIND_LABEL = { match: "Match", team: "Team", event: "Event", job: "Job", page: "Page", up: "Up" };

function Switcher({ session, open, onClose }) {
  const route = useRoute();
  const { navigate } = route;
  const data = useData();
  const [q, setQ] = React.useState("");
  const [idx, setIdx] = React.useState(-1);
  const [previousSession, setPreviousSession] = React.useState(session);
  if (session !== previousSession) {
    setPreviousSession(session);
    setQ("");
    setIdx(-1);
  }
  const dialogRef = React.useRef(null);
  const inputRef = React.useRef(null);
  React.useLayoutEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  const sections = React.useMemo(() => buildIndex({ q, data, route }), [q, data, route]);
  const flat = React.useMemo(() => sections.flatMap((s) => s.items), [sections]);
  // Empty query: highlight the page you're on so arrows start from "here".
  const activeIdx = idx >= 0 ? Math.min(idx, flat.length - 1) : q ? 0 : Math.max(0, flat.findIndex((it) => it.current));

  React.useEffect(() => {
    document.getElementById(`switcher-item-${activeIdx}`)?.scrollIntoView({ block: "nearest" });
  }, [activeIdx]);

  // Navigating moves focus to the new page; choosing the page you're already
  // on changes nothing, so focus goes back to whatever opened the switcher.
  const isHere = (to) => new URL(to, window.location.href).pathname === route.path;
  const exec = (it) => {
    const same = isHere(it.to);
    navigate(it.to);
    onClose(same);
  };

  // The dialog owns Escape and Tab: handled here and stopped so page-level
  // listeners (replay focus mode traps Tab and exits on Escape) never see them.
  const onDialogKey = (e) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      onClose();
      return;
    }
    if (e.key !== "Tab") return;
    e.stopPropagation();
    // Options are reached with the arrow keys (tabIndex -1); Tab cycles only
    // between the search field and Close.
    const focusable = [...dialogRef.current.querySelectorAll("input, button:not([disabled])")]
      .filter((el) => el.tabIndex >= 0);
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

  const renderItem = (it) => {
    const i = flat.indexOf(it);
    const active = i === activeIdx;
    return (
      <Link
        key={`${it.kind}-${it.to}-${i}`}
        id={`switcher-item-${i}`}
        to={it.to}
        role="option"
        tabIndex={-1}
        aria-selected={active}
        aria-current={it.current ? "page" : undefined}
        className={`sw-item ${it.kind} ${active ? "active" : ""} ${it.current ? "here" : ""} ${it.tone || ""}`}
        onClick={(event) => {
          if (event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
            onClose(isHere(it.to));
          }
        }}
        onMouseMove={() => setIdx(i)}
      >
        {it.kind === "up" && <Icon name="arrow_r" size={11} className="sw-up" />}
        {it.code && <span className="sw-code mono">{it.code}</span>}
        <span className="sw-primary">{it.primary}</span>
        {it.live && <span className="sw-live" aria-hidden="true" />}
        {it.secondary && <span className="sw-secondary">{it.secondary}</span>}
        {q && KIND_LABEL[it.kind] && <span className="sw-kind">{KIND_LABEL[it.kind]}</span>}
      </Link>
    );
  };

  const destSections = sections.filter((s) => s.layout === "dest");
  const listSections = sections.filter((s) => s.layout !== "dest");

  return (
    <div
      className="sw-scrim"
      data-state={open ? "open" : "closed"}
      inert={!open}
      onMouseDown={(e) => { if (open && e.target === e.currentTarget) onClose(); }}
    >
      <div
        ref={dialogRef}
        className="switcher"
        role="dialog"
        aria-modal="true"
        aria-label="Go to or search"
        onKeyDown={onDialogKey}
      >
        <div className="sw-input">
          <Icon name="search" size={14} />
          <input
            ref={inputRef}
            role="combobox"
            aria-label="Go to a page or search teams, matches, events and jobs"
            aria-autocomplete="list"
            aria-controls="switcher-results"
            aria-expanded="true"
            aria-activedescendant={flat[activeIdx] ? `switcher-item-${activeIdx}` : undefined}
            placeholder="Go to, or search teams and matches"
            value={q}
            onChange={(e) => { setQ(e.target.value); setIdx(-1); }}
            onKeyDown={(e) => {
              if (e.key === "ArrowDown") { setIdx(Math.min(flat.length - 1, activeIdx + 1)); e.preventDefault(); }
              else if (e.key === "ArrowUp") { setIdx(Math.max(0, activeIdx - 1)); e.preventDefault(); }
              else if (e.key === "Enter") { if (flat[activeIdx]) exec(flat[activeIdx]); e.preventDefault(); }
            }}
          />
          <button type="button" className="sw-close" onClick={() => onClose()} aria-label="Close">esc</button>
        </div>
        <div id="switcher-results" className="sw-body" role="listbox" aria-label={q ? "Search results" : "Destinations"}>
          {flat.length === 0 && <Empty title="Nothing found" sub="Try a team number, a match number like 45, or an event code" />}
          {destSections.length > 0 && (
            <div className="sw-map">
              {destSections.map((s) => (
                <div key={s.title} className="sw-group" role="group" aria-label={s.title}>
                  <div className="sw-group-h">{s.title}</div>
                  {s.items.map(renderItem)}
                </div>
              ))}
            </div>
          )}
          {listSections.map((s) => (
            <div key={s.title} className="sw-group sw-list" role="group" aria-label={s.title}>
              <div className="sw-group-h">{s.title}</div>
              {s.items.map(renderItem)}
            </div>
          ))}
        </div>
        <div className="sw-foot" aria-hidden="true">
          <span><span className="kbd">↑↓</span> move</span>
          <span><span className="kbd">↵</span> open</span>
          <span><span className="kbd">esc</span> close</span>
          <span className="grow" />
          <span><span className="kbd">{SHORTCUT_MODIFIER}K</span> from anywhere</span>
        </div>
      </div>
    </div>
  );
}
