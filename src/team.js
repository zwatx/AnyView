// src/team.js — "my team" number, persisted locally
//
// The scouted team drives the next-match hero on Overview and the quick
// picks on the planner. Stored per browser, like the theme.

import React from "react";

const STORAGE_KEY = "anyview.team";

let current = load();
const listeners = new Set();

function load() {
  try {
    const n = Number(localStorage.getItem(STORAGE_KEY));
    return Number.isFinite(n) && n > 0 ? n : 0;
  } catch {
    return 0;
  }
}

export function setMyTeam(num) {
  const n = Number(num);
  current = Number.isFinite(n) && n > 0 ? n : 0;
  try {
    if (current) localStorage.setItem(STORAGE_KEY, String(current));
    else localStorage.removeItem(STORAGE_KEY);
  } catch {
    // private browsing etc. — just won't persist
  }
  listeners.forEach((fn) => fn());
}

function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

// Returns 0 when unset.
export function useMyTeam() {
  return React.useSyncExternalStore(subscribe, () => current);
}
