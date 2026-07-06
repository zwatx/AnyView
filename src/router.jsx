// src/router.jsx — hand-rolled history-API router
//
// Route patterns are plain paths with :param segments. Matching returns
// { name, params }; the query string is parsed separately and merged into the
// route object so views can treat ?filters as first-class state.

import React from "react";

function compilePattern(pattern) {
  const parts = pattern.split("/").filter(Boolean);
  return (path) => {
    const segs = path.split("/").filter(Boolean);
    if (segs.length !== parts.length) return null;
    const params = {};
    for (let i = 0; i < parts.length; i++) {
      if (parts[i].startsWith(":")) {
        params[parts[i].slice(1)] = decodeURIComponent(segs[i]);
      } else if (parts[i] !== segs[i]) {
        return null;
      }
    }
    return params;
  };
}

function parseQuery(search) {
  const query = {};
  for (const [key, value] of new URLSearchParams(search)) query[key] = value;
  return query;
}

function resolve(routes, location) {
  const path = location.pathname.replace(/\/+$/, "") || "/";
  for (const route of routes) {
    const params = route.match(path);
    if (params) return { name: route.name, params, path, query: parseQuery(location.search) };
  }
  return { name: "not-found", params: {}, path, query: parseQuery(location.search) };
}

const RouterContext = React.createContext(null);

export function RouterProvider({ routes, children }) {
  const compiled = React.useMemo(
    () => routes.map((r) => ({ name: r.name, match: compilePattern(r.path) })),
    [routes],
  );
  const [route, setRoute] = React.useState(() => resolve(compiled, window.location));

  React.useEffect(() => {
    const onPop = () => setRoute(resolve(compiled, window.location));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, [compiled]);

  const navigate = React.useCallback((to, { replace = false } = {}) => {
    if (to === window.location.pathname + window.location.search) return;
    window.history[replace ? "replaceState" : "pushState"]({}, "", to);
    setRoute(resolve(compiled, window.location));
  }, [compiled]);

  // Merge a patch into the current query string in place (replaceState so
  // filter tweaks don't pollute history). null/undefined/"" removes the key.
  const setQuery = React.useCallback((patch) => {
    const params = new URLSearchParams(window.location.search);
    for (const [key, value] of Object.entries(patch)) {
      if (value === null || value === undefined || value === "") params.delete(key);
      else params.set(key, String(value));
    }
    const search = params.toString();
    const to = window.location.pathname + (search ? `?${search}` : "");
    window.history.replaceState({}, "", to);
    setRoute(resolve(compiled, window.location));
  }, [compiled]);

  const value = React.useMemo(() => ({ ...route, navigate, setQuery }), [route, navigate, setQuery]);
  return <RouterContext.Provider value={value}>{children}</RouterContext.Provider>;
}

export function useRoute() {
  return React.useContext(RouterContext);
}

// Real anchor: middle-click / cmd-click / copy-link all work. Plain left
// clicks are intercepted and routed client-side.
export function Link({ to, replace = false, children, onClick, ...rest }) {
  const { navigate } = useRoute();
  const handleClick = (e) => {
    onClick?.(e);
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    navigate(to, { replace });
  };
  return (
    <a href={to} onClick={handleClick} {...rest}>
      {children}
    </a>
  );
}

// Build a query string from an object, skipping empty values.
export function qs(params) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === null || value === undefined || value === "") continue;
    search.set(key, String(value));
  }
  const str = search.toString();
  return str ? `?${str}` : "";
}
