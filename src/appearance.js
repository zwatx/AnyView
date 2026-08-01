// src/appearance.js — theme preference (dark / light), persisted locally

import React from "react";

const STORAGE_KEY = "anyview.theme";
const DENSITY_KEY = "anyview.density";

export function getInitialTheme() {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    return stored === "light" ? "light" : "dark";
  } catch {
    return "dark";
  }
}

export function getInitialDensity() {
  try {
    return localStorage.getItem(DENSITY_KEY) === "comfortable" ? "comfortable" : "compact";
  } catch {
    return "compact";
  }
}

export const ThemeContext = React.createContext(["dark", () => {}]);

export function useThemeState() {
  const [theme, setTheme] = React.useState(getInitialTheme);
  React.useEffect(() => {
    const root = document.documentElement;
    root.classList.add("theme-switching");
    root.dataset.theme = theme;
    root.dataset.density = getInitialDensity();
    document.body.dataset.theme = theme;
    try {
      localStorage.setItem(STORAGE_KEY, theme);
    } catch {
      // private browsing etc. — theme just won't persist
    }
    let secondFrame;
    const firstFrame = window.requestAnimationFrame(() => {
      secondFrame = window.requestAnimationFrame(() => root.classList.remove("theme-switching"));
    });
    return () => {
      window.cancelAnimationFrame(firstFrame);
      if (secondFrame) window.cancelAnimationFrame(secondFrame);
      root.classList.remove("theme-switching");
    };
  }, [theme]);
  return [theme, setTheme];
}

export function useTheme() {
  return React.useContext(ThemeContext);
}
