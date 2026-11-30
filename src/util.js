// src/util.js — shared formatting helpers

// Synced teams without a nickname carry their key ("frc4191") as the name;
// don't repeat the number back. Returns "" when there's no real nickname.
export function teamNickname(team, num) {
  const name = team?.name;
  return name && name !== `frc${num ?? team?.num}` ? name : "";
}

export function fmtTime(s) {
  const sec = Math.max(0, s);
  const mm = Math.floor(sec / 60);
  const ss = (sec - mm * 60).toFixed(1).padStart(4, "0");
  return `${mm}:${ss}`;
}

export function formatLogTime(value) {
  if (!value) return "--:--:--";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value).slice(11, 19) || String(value);
  return date.toLocaleTimeString([], { hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function normalizeLogLevel(level) {
  const normalized = String(level || "info").toLowerCase();
  if (normalized === "error") return "err";
  if (normalized === "warning") return "warn";
  return ["info", "warn", "err", "ok"].includes(normalized) ? normalized : "info";
}

// "2026txdri_qm3" → "QM3" (the event is visible elsewhere); unpaired stays as-is.
export function shortMatchKey(matchKey) {
  if (!matchKey || matchKey === "unpaired") return "unpaired";
  const tail = String(matchKey).split("_").pop();
  return tail ? tail.toUpperCase() : matchKey;
}

export function formatJobTime(value) {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

export function formatBytes(bytes = 0) {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value >= 10 || unit === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[unit]}`;
}
