// src/appearance.js — theme preference (dark / light), persisted locally

import React from "react";

const STORAGE_KEY = "anyview.theme";

function load() {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    return stored === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

export const ThemeContext = React.createContext(["dark", () => {}]);

export function useThemeState() {
  const [theme, setTheme] = React.useState(load);
  React.useEffect(() => {
    document.body.dataset.theme = theme;
    try {
      localStorage.setItem(STORAGE_KEY, theme);
    } catch {
      // private browsing etc. — theme just won't persist
    }
  }, [theme]);
  return [theme, setTheme];
}

export function useTheme() {
  return React.useContext(ThemeContext);
}
