// src/api.js — fetch helpers with uniform error extraction

async function request(path, { method = "GET", body, form } = {}) {
  const opts = { method };
  if (form) {
    opts.body = form;
  } else if (body !== undefined) {
    opts.headers = { "Content-Type": "application/json" };
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  if (!res.ok) {
    let detail = "";
    try {
      const text = await res.text();
      try {
        detail = JSON.parse(text).detail || text;
      } catch {
        detail = text;
      }
    } catch {
      // response body unavailable; fall through to the generic message
    }
    throw new Error(String(detail || `${method} ${path} failed (${res.status})`).slice(0, 200));
  }
  const type = res.headers.get("content-type") || "";
  return type.includes("json") ? res.json() : res.text();
}

export const apiGet = (path) => request(path);
export const apiPost = (path, body) => request(path, { method: "POST", body });
export const apiPut = (path, body) => request(path, { method: "PUT", body });
export const apiDelete = (path) => request(path, { method: "DELETE" });
export const apiUpload = (path, form) => request(path, { method: "POST", form });
