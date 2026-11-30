// src/views/settings.jsx — TBA, model, inference defaults, storage, appearance

import React from "react";
import { toast } from "sonner";
import { Icon } from "../icons.jsx";
import { apiGet, apiPost, apiPut } from "../api.js";
import { Status, Checkbox, Segmented, ConfirmDialog } from "../primitives.jsx";
import { useTheme } from "../appearance.js";
import { useMyTeam, setMyTeam } from "../team.js";
import { useData } from "../store.jsx";
import { formatBytes } from "../util.js";

function supportedTbaOptions(options = {}) {
  return {
    auto_create_match_slots: options.auto_create_match_slots !== false,
    pull_youtube_urls: options.pull_youtube_urls !== false,
  };
}

export function SettingsView() {
  const data = useData();
  const [theme, setTheme] = useTheme();
  const myTeam = useMyTeam();
  const [tbaKey, setTbaKey] = React.useState("");
  const [storageRows, setStorageRows] = React.useState([]);
  const [savingSettings, setSavingSettings] = React.useState(false);
  const [cleaningOrphans, setCleaningOrphans] = React.useState(false);
  const [confirmAction, setConfirmAction] = React.useState(null);
  const [savedSettings, setSavedSettings] = React.useState(null);
  const [tbaOptions, setTbaOptions] = React.useState({
    auto_create_match_slots: true,
    pull_youtube_urls: true,
  });
  const [inferenceDefaults, setInferenceDefaults] = React.useState({
    confidence: 0.5,
    iou_threshold: 0.55,
    max_width: 960,
    max_fps: 20,
  });
  const [modelInfo, setModelInfo] = React.useState({ model_path: "data/cache/models/model.onnx", model_exists: false });
  const [tbaState, setTbaState] = React.useState({
    configured: false,
    testing: false,
    syncing: false,
    lastTest: null,
    lastSync: null,
  });

  React.useEffect(() => {
    let cancelled = false;
    apiGet("/api/settings")
      .then((d) => {
        if (cancelled) return;
        setTbaState((prev) => ({
          ...prev,
          configured: !!d.tba?.tba_key_configured,
          lastTest: d.tba?.last_test || null,
          lastSync: d.tba?.last_sync || null,
        }));
        const nextTba = supportedTbaOptions(d.tba?.options);
        const nextInference = {
          confidence: 0.5,
          iou_threshold: 0.55,
          max_width: 960,
          max_fps: 20,
          ...(d.inference_defaults || {}),
        };
        setTbaOptions(nextTba);
        setInferenceDefaults(nextInference);
        setSavedSettings(JSON.stringify({ tba: nextTba, inference: nextInference }));
        setStorageRows(d.storage || []);
        setModelInfo((prev) => ({ ...prev, ...(d.model || {}) }));
      })
      .catch((error) => toast.error("Could not load settings", { description: String(error.message || error) }));
    return () => { cancelled = true; };
  }, []);

  const saveTbaKey = async () => {
    const key = tbaKey.trim();
    if (!key) {
      toast.error("Enter a TBA key first");
      return false;
    }
    try {
      const d = await apiPut("/api/settings/tba", { auth_key: key });
      setTbaState((prev) => ({ ...prev, configured: !!d.tba?.tba_key_configured }));
      setTbaKey("");
      toast.success("TBA key saved locally");
      return true;
    } catch (error) {
      toast.error("Could not save TBA key", { description: String(error.message || error) });
      return false;
    }
  };

  const testTba = async () => {
    setTbaState((prev) => ({ ...prev, testing: true }));
    try {
      const d = await apiPost("/api/tba/test", { auth_key: tbaKey.trim() || null });
      setTbaState((prev) => ({ ...prev, testing: false, lastTest: d }));
      if (d.ok) toast.success("TBA connection works", { description: `Season ${d.current_season ?? "unknown"}` });
      else toast.error("TBA connection failed", { description: d.message || "Check the auth key" });
    } catch (error) {
      setTbaState((prev) => ({ ...prev, testing: false }));
      toast.error("TBA connection failed", { description: String(error.message || error) });
    }
  };

  const persistSettings = async () => {
    const key = tbaKey.trim();
    if (key) {
      const keyResult = await apiPut("/api/settings/tba", { auth_key: key });
      setTbaState((prev) => ({ ...prev, configured: !!keyResult.tba?.tba_key_configured }));
      setTbaKey("");
    }
    const d = await apiPut("/api/settings", {
      tba: tbaOptions,
      inference_defaults: inferenceDefaults,
    });
    const nextTba = supportedTbaOptions(d.tba?.options);
    const nextInference = { ...inferenceDefaults, ...(d.inference_defaults || {}) };
    setTbaOptions(nextTba);
    setInferenceDefaults(nextInference);
    setStorageRows(d.storage || []);
    setSavedSettings(JSON.stringify({ tba: nextTba, inference: nextInference }));
    return d;
  };

  const syncTba = async () => {
    setTbaState((prev) => ({ ...prev, syncing: true }));
    try {
      await persistSettings();
      const d = await apiPost("/api/tba/sync", { year: new Date().getFullYear() });
      setTbaState((prev) => ({ ...prev, syncing: false, lastSync: d, configured: d.ok ? true : prev.configured }));
      if (d.ok) {
        toast.success("TBA sync complete", { description: `${d.events} events pulled for ${d.year}` });
        data.refresh();
      } else {
        toast.error("TBA sync failed", { description: d.message || "Check the auth key" });
      }
    } catch (error) {
      setTbaState((prev) => ({ ...prev, syncing: false }));
      toast.error("TBA sync failed", { description: String(error.message || error) });
    }
  };

  const saveSettings = async () => {
    setSavingSettings(true);
    try {
      await persistSettings();
      toast.success("Settings saved");
    } catch (error) {
      toast.error("Could not save settings", { description: String(error.message || error) });
    } finally {
      setSavingSettings(false);
    }
  };

  const performStorageAction = async (row) => {
    const isClean = row.mode !== "open";
    try {
      const action = isClean ? "clean" : "open";
      const body = isClean ? { confirm: `clean-${row.key}` } : undefined;
      const d = await apiPost(`/api/storage/${row.key}/${action}`, body);
      if (d.storage) setStorageRows(d.storage);
      toast.success(isClean ? "Storage cleaned" : "Opened folder", { description: row.label });
    } catch (error) {
      toast.error("Storage action failed", { description: String(error.message || error) });
    }
  };

  const storageAction = (row) => {
    if (row.mode === "open") {
      performStorageAction(row);
      return;
    }
    setConfirmAction({ kind: "storage", row });
  };

  const performCleanOrphans = async () => {
    setCleaningOrphans(true);
    try {
      const d = await apiPost("/api/storage/cleanup/orphans", { confirm: "clean-orphans" });
      if (d.storage) setStorageRows(d.storage);
      toast.success("Unused artifacts removed", {
        description: `${d.removed_files} files · ${formatBytes(d.removed_bytes)}`,
      });
    } catch (error) {
      toast.error("Storage cleanup failed", { description: String(error.message || error) });
    } finally {
      setCleaningOrphans(false);
    }
  };

  const cleanOrphans = () => setConfirmAction({ kind: "orphans" });

  const runConfirmedAction = async () => {
    const action = confirmAction;
    setConfirmAction(null);
    if (action?.kind === "storage") await performStorageAction(action.row);
    if (action?.kind === "orphans") await performCleanOrphans();
  };

  const tbaConnected = tbaState.lastTest?.ok || tbaState.configured;
  const settingsSnapshot = JSON.stringify({ tba: tbaOptions, inference: inferenceDefaults });
  const settingsDirty = Boolean(tbaKey.trim()) || (
    savedSettings !== null && settingsSnapshot !== savedSettings
  );
  const lastSyncText = tbaState.lastSync?.ok
    ? `last sync ${new Date(tbaState.lastSync.synced_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} · ${tbaState.lastSync.events} events cached`
    : tbaState.lastTest?.message || "No successful TBA sync yet";

  return (
    <>
      <div className="view-head">
        <div>
          <h1>Settings</h1>
          <div className="lede">API keys, model, defaults, storage</div>
        </div>
        <div className="tail">
          <button className="btn primary" onClick={saveSettings} disabled={savingSettings || !settingsDirty}>
            <Icon name="check" size={12} /> {savingSettings ? "Saving…" : settingsDirty ? "Save" : "Saved"}
          </button>
        </div>
      </div>

      <div className="view-body">
        <div className="form-page">
          <nav className="settings-nav" aria-label="Settings sections">
            <a href="#settings-scouting">Scouting</a>
            <a href="#settings-appearance">Appearance</a>
            <a href="#settings-tba">TBA</a>
            <a href="#settings-model">Model</a>
            <a href="#settings-inference">Inference</a>
            <a href="#settings-storage">Storage</a>
            <a href="#settings-about">About</a>
          </nav>
          <div className="form-sec" id="settings-scouting">
            <div className="t">Scouting</div>
            <div className="d">Your team number drives the next-match view on Overview and the planner&apos;s quick picks. Saved in this browser only.</div>
            <label className="field" style={{ maxWidth: 240 }}>
              <span className="l">Your team</span>
              <input
                className="input mono"
                inputMode="numeric"
                placeholder="e.g. 2468"
                value={myTeam || ""}
                onChange={(e) => setMyTeam(e.target.value.replace(/\D/g, ""))}
              />
              {myTeam > 0 && (
                <span className="help">
                  {data.getTeam(myTeam)?.name || "Not on any synced schedule yet"}
                </span>
              )}
            </label>
          </div>

          <div className="form-sec" id="settings-appearance">
            <div className="t">Appearance</div>
            <div className="d">Saved in this browser only.</div>
            <div className="field" style={{ maxWidth: 240 }}>
              <span className="l">Theme</span>
              <Segmented label="Theme" value={theme} onChange={setTheme} items={[
                { id: "dark", label: "Dark" },
                { id: "light", label: "Light" },
              ]} />
            </div>
          </div>

          <div className="form-sec" id="settings-tba">
            <div className="t">The Blue Alliance</div>
            <div className="d">Schedules, teams, and scores come from the TBA read API.</div>
            <div className="col" style={{ gap: 12 }}>
              <label className="field">
                <span className="l">X-TBA-Auth-Key</span>
                <input
                  className="input"
                  type="password"
                  value={tbaKey}
                  placeholder={tbaState.configured ? "Saved locally · enter a new key to replace" : "Paste your TBA read API key"}
                onChange={(e) => setTbaKey(e.target.value)}
              />
              {tbaKey.trim() && <span className="help" style={{ color: "var(--warn)" }}>Unsaved key — save it, test it, or sync now.</span>}
                <span className="help">From your account at thebluealliance.com/account</span>
              </label>
              <div className="row">
                <Status kind={tbaConnected ? "ok" : "gray"}>{tbaConnected ? "configured" : "not configured"}</Status>
                <span className="muted mono" style={{ fontSize: 11 }}>{lastSyncText}</span>
                <span className="grow" />
                <button className="btn sm" onClick={saveTbaKey} disabled={!tbaKey.trim()}>Save key</button>
                <button className="btn sm" onClick={testTba} disabled={tbaState.testing || (!tbaKey.trim() && !tbaState.configured)}>
                  {tbaState.testing ? "Testing…" : "Test connection"}
                </button>
                <button className="btn sm" onClick={syncTba} disabled={tbaState.syncing || (!tbaKey.trim() && !tbaState.configured)}>
                  <Icon name="reload" size={11} /> {tbaState.syncing ? "Syncing…" : "Sync now"}
                </button>
              </div>
              <div className="col" style={{ gap: 8 }}>
                <Checkbox checked={tbaOptions.auto_create_match_slots} onChange={(v) => setTbaOptions((p) => ({ ...p, auto_create_match_slots: v }))}>
                  Auto-create match slots from the schedule when an event is added
                </Checkbox>
                <Checkbox checked={tbaOptions.pull_youtube_urls} onChange={(v) => setTbaOptions((p) => ({ ...p, pull_youtube_urls: v }))}>
                  Pull YouTube URLs from <code>match.youtube_videos</code> for tracking
                </Checkbox>
              </div>
            </div>
          </div>

          <div className="form-sec" id="settings-model">
            <div className="t">Recorded-match detector</div>
            <div className="d">{modelInfo.detectors?.find((detector) => detector.id === modelInfo.default_detector)?.name || "Local ONNX model"}</div>
            <div className="row">
              <Status kind={modelInfo.model_exists ? "ok" : "warn"}>{modelInfo.model_exists ? "model found" : "model missing"}</Status>
              <span className="muted mono" style={{ fontSize: 11.5 }}>{modelInfo.model_path}</span>
            </div>
          </div>

          <div className="form-sec" id="settings-inference">
            <div className="t">Inference defaults</div>
            <div className="d">Starting values for new tracking jobs — each job can override them.</div>
            <div className="form-grid">
              <label className="field">
                <span className="l">Confidence threshold</span>
                <div className="row">
                  <input type="range" min="0" max="1" step="0.01" value={inferenceDefaults.confidence}
                    onChange={(e) => setInferenceDefaults((p) => ({ ...p, confidence: +e.target.value }))} />
                  <span className="mono" style={{ minWidth: 36 }}>{inferenceDefaults.confidence.toFixed(2)}</span>
                </div>
              </label>
              <label className="field">
                <span className="l">NMS IoU threshold</span>
                <div className="row">
                  <input type="range" min="0" max="1" step="0.01" value={inferenceDefaults.iou_threshold}
                    onChange={(e) => setInferenceDefaults((p) => ({ ...p, iou_threshold: +e.target.value }))} />
                  <span className="mono" style={{ minWidth: 36 }}>{inferenceDefaults.iou_threshold.toFixed(2)}</span>
                </div>
              </label>
              <label className="field">
                <span className="l">Working resolution</span>
                <select className="input" value={inferenceDefaults.max_width} onChange={(e) => setInferenceDefaults((p) => ({ ...p, max_width: +e.target.value }))}>
                  <option value={960}>960px (recommended)</option>
                  <option value={1280}>1280px</option>
                  <option value={1920}>1920px</option>
                </select>
              </label>
              <label className="field">
                <span className="l">FPS cap</span>
                <select className="input" value={inferenceDefaults.max_fps} onChange={(e) => setInferenceDefaults((p) => ({ ...p, max_fps: +e.target.value }))}>
                  <option value={5}>5 fps</option>
                  <option value={10}>10 fps</option>
                  <option value={20}>20 fps</option>
                  <option value={30}>30 fps</option>
                  <option value={60}>60 fps</option>
                </select>
              </label>
            </div>
          </div>

          <div className="form-sec danger-zone" id="settings-storage">
            <div style={{ display: "flex", alignItems: "start", justifyContent: "space-between", gap: 16 }}>
              <div>
                <div className="t">Storage</div>
                <div className="d">Local folders under <code>data/</code>.</div>
              </div>
              <button className="btn sm" onClick={cleanOrphans} disabled={cleaningOrphans}>
                <Icon name="trash" size={11} /> {cleaningOrphans ? "Cleaning…" : "Remove unused"}
              </button>
            </div>
            <table className="tbl">
              <thead><tr>
                <th>Path</th>
                <th style={{ width: 90 }}>Size</th>
                <th style={{ width: 80 }}>Files</th>
                <th style={{ width: 110 }} className="r">Action</th>
              </tr></thead>
              <tbody>
                {storageRows.map((row) => (
                  <tr key={row.key}>
                    <td><span className="mono">{row.label}</span></td>
                    <td><span className="mono">{formatBytes(row.bytes)}</span></td>
                    <td><span className="mono">{row.files}</span></td>
                    <td className="r">
                      <button className="btn sm" onClick={() => storageAction(row)}>
                        {row.mode !== "open" && <Icon name="trash" size={11} />}
                        {row.mode === "clear" ? "Clear" : row.mode === "clean" ? "Clean" : "Open"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="form-sec" id="settings-about">
            <div className="t">About</div>
            <div className="kv" style={{ marginTop: 10 }}>
              <span className="k">App</span><span className="v">AnyView</span>
              <span className="k">Backend</span><span className="v">FastAPI on :8000</span>
              <span className="k">Frontend</span><span className="v">React 19 + Vite</span>
              <span className="k">Database</span><span className="v">SQLite · data/app.sqlite3</span>
            </div>
          </div>
        </div>
      </div>
      <ConfirmDialog
        open={Boolean(confirmAction)}
        danger
        title={confirmAction?.kind === "storage" ? `Clean ${confirmAction.row.label}?` : "Remove unused artifacts?"}
        description={confirmAction?.kind === "storage"
          ? "This permanently removes every file in this workspace folder. Current jobs may need to regenerate their outputs."
          : "Unreferenced uploads and generated outputs will be deleted. Files used by current jobs and cached matches are preserved."}
        confirmLabel={confirmAction?.kind === "storage" ? "Clean folder" : "Remove unused"}
        onCancel={() => setConfirmAction(null)}
        onConfirm={runConfirmedAction}
      />
    </>
  );
}
