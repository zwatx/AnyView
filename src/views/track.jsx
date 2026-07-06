// src/views/track.jsx — track-a-match flow
//
// One column: source → pairing → calibration → (advanced) inference settings.
// Defaults come from /api/settings; most jobs only need a source.

import React from "react";
import { toast } from "sonner";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { apiGet, apiPost, apiUpload } from "../api.js";
import { Segmented, Checkbox, StatusOf } from "../primitives.jsx";
import { useData, deployWatchBot } from "../store.jsx";

export function TrackView() {
  const data = useData();
  const { query, navigate } = useRoute();

  const routedMatch = query.match ? data.matches.find((m) => m.id === query.match || m.key === query.match) : null;
  const [source, setSource] = React.useState(() =>
    (["upload", "youtube", "watch"].includes(query.source) ? query.source : "upload"));
  const [eventId, setEventId] = React.useState(query.event || routedMatch?.event_id || "");
  const [matchId, setMatchId] = React.useState(routedMatch?.id || "");
  const [calMode, setCalMode] = React.useState("none");
  const [calId, setCalId] = React.useState("");
  const [detect, setDetect] = React.useState(true);
  const [autoPair, setAutoPair] = React.useState(true);
  const [writeAnnotated, setWriteAnnotated] = React.useState(true);
  const [saveRaw, setSaveRaw] = React.useState(false);
  const [conf, setConf] = React.useState(0.5);
  const [iou, setIou] = React.useState(0.55);
  const [maxFps, setMaxFps] = React.useState(20);
  const [maxW, setMaxW] = React.useState(960);
  const [advanced, setAdvanced] = React.useState(false);
  const [selectedFile, setSelectedFile] = React.useState(null);
  const [sourceUrl, setSourceUrl] = React.useState("");
  const [dragOver, setDragOver] = React.useState(false);
  const [queueState, setQueueState] = React.useState({ busy: false, error: "" });
  const fileInputRef = React.useRef(null);

  const ev = data.getEvent(eventId);
  const eventMatches = data.matchesOf(eventId);
  const calibrations = data.calibrations.filter((c) => !c.draft);
  const hasCalibrations = calibrations.length > 0;

  // Routed match/event may arrive after the snapshot loads.
  React.useEffect(() => {
    if (routedMatch && !matchId) {
      setEventId(routedMatch.event_id);
      setMatchId(routedMatch.id);
    }
  }, [routedMatch, matchId]);

  React.useEffect(() => {
    let cancelled = false;
    apiGet("/api/settings")
      .then((d) => {
        if (cancelled) return;
        const defaults = d.inference_defaults || {};
        if (typeof defaults.confidence === "number") setConf(defaults.confidence);
        if (typeof defaults.iou_threshold === "number") setIou(defaults.iou_threshold);
        if (typeof defaults.max_fps === "number") setMaxFps(defaults.max_fps);
        if (typeof defaults.max_width === "number") setMaxW(defaults.max_width);
      })
      .catch(() => {});
    return () => { cancelled = true; };
  }, []);
  React.useEffect(() => {
    if (calMode === "existing" && !hasCalibrations) setCalMode("none");
    if (calMode === "existing" && !calId && hasCalibrations) setCalId(calibrations[0].id);
  }, [calMode, hasCalibrations, calId, calibrations]);
  React.useEffect(() => {
    if (matchId && eventId && !eventMatches.some((m) => m.id === matchId)) setMatchId("");
  }, [eventMatches, matchId, eventId]);

  const pickFile = (file) => {
    if (!file) return;
    setSelectedFile(file);
    setQueueState({ busy: false, error: "" });
  };

  const queueJob = async () => {
    setQueueState({ busy: true, error: "" });
    try {
      if (calMode === "existing" && !calId) throw new Error("Choose a calibration or switch to no top-down.");

      if (source === "watch") {
        if (!sourceUrl.trim()) throw new Error("Paste a stream URL first.");
        await deployWatchBot({
          name: ev ? `${ev.code} stream` : sourceUrl.trim().replace(/^https?:\/\/(www\.)?/i, "").slice(0, 40),
          streamUrl: sourceUrl.trim(),
          eventKey: eventId || null,
          autoTrack: detect,
          settings: {
            confidence: conf,
            iou_threshold: iou,
            infer_fps: maxFps,
            max_width: maxW,
            ...(calMode === "existing" && calId ? { calibration_id: calId } : {}),
          },
        });
        toast.success("Watch bot deployed", { description: "Watching the stream for match starts" });
        data.refresh();
        navigate("/watchers");
        return;
      }

      let uploadPath = null;
      let uploadName = null;
      if (source === "upload") {
        if (!selectedFile) throw new Error("Choose a video file first.");
        const form = new FormData();
        form.append("file", selectedFile);
        const upload = await apiUpload("/api/uploads", form);
        uploadPath = upload.path;
        uploadName = upload.filename;
      } else if (!sourceUrl.trim()) {
        throw new Error("Paste a YouTube URL first.");
      }

      const res = await apiPost("/api/jobs", {
        source_type: source,
        event_key: eventId || null,
        match_key: matchId || null,
        source_url: source === "upload" ? uploadName : sourceUrl.trim(),
        upload_path: uploadPath,
        calibration_id: calMode === "existing" ? calId || null : null,
        model_id: "yolo11m",
        params: {
          confidence: conf,
          iou_threshold: iou,
          max_fps: maxFps,
          max_width: maxW,
          detect_match_bounds: detect,
          auto_pair_schedule: autoPair,
          write_annotated_mp4: writeAnnotated,
          save_raw_detections_json: saveRaw,
          calibration_mode: calMode,
        },
      });
      toast.success("Job queued", { description: res.job_id || undefined });
      data.refresh();
      navigate(res.job_id ? `/jobs/${res.job_id}` : "/jobs");
    } catch (err) {
      setQueueState({ busy: false, error: err instanceof Error ? err.message : "Could not queue job." });
    }
  };

  return (
    <>
      <div className="view-head">
        <div>
          <h1>Track a match</h1>
          <div className="lede">Run robot detection over one match video — paths, replay, and heatmaps come from this</div>
        </div>
      </div>

      <div className="view-body">
        <div className="form-page">
          <div className="form-sec">
            <div className="t">Video source</div>
            <div className="d">Upload a recording, point at a YouTube VOD, or watch a live stream for match starts.</div>
            <div className="col" style={{ gap: 12 }}>
              <Segmented value={source} onChange={setSource} items={[
                { id: "upload", label: "Upload file" },
                { id: "youtube", label: "YouTube link" },
                { id: "watch", label: "Watch a stream" },
              ]} />
              {source === "upload" && (
                <div
                  className={`dropzone ${dragOver ? "over" : ""}`}
                  onClick={() => fileInputRef.current?.click()}
                  onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
                  onDragLeave={() => setDragOver(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDragOver(false);
                    pickFile(e.dataTransfer.files?.[0]);
                  }}
                >
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept="video/mp4,video/quicktime,video/x-msvideo,video/x-matroska,.mp4,.mov,.avi,.mkv"
                    onChange={(e) => pickFile(e.target.files?.[0])}
                    hidden
                  />
                  <Icon name="upload" size={18} />
                  <div style={{ marginTop: 8 }}>
                    <strong>{selectedFile ? selectedFile.name : "Drop a video here"}</strong>
                    {!selectedFile && <> or <span className="browse">browse</span></>}
                  </div>
                  <div style={{ fontSize: 11.5, marginTop: 4 }}>mp4 · mov · avi · mkv — up to 2 GB, stored locally in <code>data/uploads</code></div>
                </div>
              )}
              {source === "youtube" && (
                <label className="field">
                  <span className="l">YouTube URL</span>
                  <input className="input" value={sourceUrl} onChange={(e) => setSourceUrl(e.target.value)} placeholder="https://youtu.be/…" />
                  <span className="help">A single-match VOD works best; enable match-bounds detection below to trim padding.</span>
                </label>
              )}
              {source === "watch" && (
                <div className="col" style={{ gap: 8 }}>
                  <label className="field">
                    <span className="l">Stream URL</span>
                    <input className="input" value={sourceUrl} onChange={(e) => setSourceUrl(e.target.value)} placeholder="twitch.tv/…  ·  youtube.com/live/…  ·  rtsp://…" />
                  </label>
                  <Checkbox checked={detect} onChange={setDetect}>Watch indefinitely and auto-queue matches as they start</Checkbox>
                  <Checkbox checked={autoPair} onChange={setAutoPair}>Auto-pair with the TBA schedule by start time</Checkbox>
                </div>
              )}
            </div>
          </div>

          <div className="form-sec">
            <div className="t">Match &amp; event</div>
            <div className="d">Pairing a match labels the robots with team numbers and feeds team pages, autos, and heatmaps.</div>
            <div className="form-grid">
              <label className="field">
                <span className="l">Event</span>
                <select className="input" value={eventId} onChange={(e) => setEventId(e.target.value)}>
                  <option value="">— no event selected —</option>
                  {data.events.map((e) => <option key={e.id} value={e.id}>{e.code} — {e.name}</option>)}
                </select>
                <span className="help">{ev ? `${ev.matches_played}/${ev.matches_total} matches played · ${ev.tracked} tracked` : "You can queue without event metadata and pair it later"}</span>
              </label>
              <label className="field">
                <span className="l">Match</span>
                <select className="input" value={matchId} onChange={(e) => setMatchId(e.target.value)} disabled={!eventId}>
                  <option value="">{eventId ? "— pair later from the schedule —" : "— select an event first —"}</option>
                  {eventMatches.map((m) => (
                    <option key={m.id} value={m.id}>{m.label} · R {m.red.join(", ")} · B {m.blue.join(", ")}</option>
                  ))}
                </select>
              </label>
            </div>
          </div>

          <div className="form-sec">
            <div className="t">Calibration</div>
            <div className="d">Maps camera pixels to field positions — required for top-down replay, autos, and heatmaps.</div>
            <div className="col" style={{ gap: 10 }}>
              <Segmented value={calMode} onChange={setCalMode} items={[
                { id: "none", label: "No top-down" },
                { id: "existing", label: "Use existing", count: calibrations.length },
              ]} />
              {calMode === "none" && (
                <div className="row muted" style={{ fontSize: 12, justifyContent: "space-between" }}>
                  <span>The job will run without field projection. You can create a calibration from this job&apos;s video afterwards.</span>
                  <Link className="btn sm" to="/calibrations/new"><Icon name="plus" size={11} /> New calibration</Link>
                </div>
              )}
              {calMode === "existing" && (
                hasCalibrations ? (
                  <table className="tbl">
                    <thead><tr>
                      <th style={{ width: 26 }} />
                      <th>ID / camera</th>
                      <th style={{ width: 70 }}>Points</th>
                      <th style={{ width: 80 }}>Fit error</th>
                      <th style={{ width: 100 }}>Status</th>
                    </tr></thead>
                    <tbody>
                      {calibrations.map((c) => (
                        <tr key={c.id} className={`rowlink ${calId === c.id ? "selected" : ""}`} onClick={() => setCalId(c.id)}>
                          <td>
                            <span style={{
                              width: 12, height: 12, display: "inline-block", borderRadius: "50%",
                              border: `1.5px solid ${calId === c.id ? "var(--accent)" : "var(--border-2)"}`,
                              background: calId === c.id ? "var(--accent)" : "transparent",
                            }} />
                          </td>
                          <td>
                            <span className="mono primary">{c.id}</span>
                            <div className="sub">{c.camera} · {c.venue}</div>
                          </td>
                          <td><span className="mono">{c.points}</span></td>
                          <td><span className="mono">{c.rms?.toFixed(2) ?? "—"} px</span></td>
                          <td><StatusOf status={c.verified ? "verified" : "unverified"} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                ) : (
                  <div className="row muted" style={{ fontSize: 12, justifyContent: "space-between" }}>
                    <span>No saved calibrations yet.</span>
                    <Link className="btn sm" to="/calibrations/new"><Icon name="plus" size={11} /> New calibration</Link>
                  </div>
                )
              )}
            </div>
          </div>

          <div className="form-sec">
            <button type="button" className={`disclosure ${advanced ? "open" : ""}`} onClick={() => setAdvanced((a) => !a)}>
              <Icon name="chevr" size={11} /> Inference settings
              <span className="muted">— {conf.toFixed(2)} conf · {maxW}px · {maxFps} fps</span>
            </button>
            {advanced && (
              <div className="form-grid" style={{ marginTop: 14 }}>
                <label className="field">
                  <span className="l">Confidence threshold</span>
                  <div className="row">
                    <input type="range" min="0" max="1" step="0.01" value={conf} onChange={(e) => setConf(+e.target.value)} />
                    <span className="mono" style={{ minWidth: 36 }}>{conf.toFixed(2)}</span>
                  </div>
                  <span className="help">Can be re-filtered per frame in the review player</span>
                </label>
                <label className="field">
                  <span className="l">NMS IoU threshold</span>
                  <div className="row">
                    <input type="range" min="0" max="1" step="0.01" value={iou} onChange={(e) => setIou(+e.target.value)} />
                    <span className="mono" style={{ minWidth: 36 }}>{iou.toFixed(2)}</span>
                  </div>
                </label>
                <label className="field">
                  <span className="l">Working resolution cap</span>
                  <select className="input" value={maxW} onChange={(e) => setMaxW(+e.target.value)}>
                    <option value={1920}>1920px (native)</option>
                    <option value={1280}>1280px</option>
                    <option value={960}>960px (recommended)</option>
                    <option value={720}>720px</option>
                  </select>
                </label>
                <label className="field">
                  <span className="l">FPS cap</span>
                  <select className="input" value={maxFps} onChange={(e) => setMaxFps(+e.target.value)}>
                    <option value={60}>60 fps</option>
                    <option value={30}>30 fps</option>
                    <option value={20}>20 fps (recommended)</option>
                    <option value={10}>10 fps</option>
                  </select>
                </label>
                <div className="col span2" style={{ gap: 8 }}>
                  {source !== "watch" && (
                    <Checkbox checked={detect} onChange={setDetect}>Detect match start &amp; stop, trim output</Checkbox>
                  )}
                  <Checkbox checked={writeAnnotated} onChange={setWriteAnnotated}>Write annotated mp4 to <code>data/outputs</code></Checkbox>
                  <Checkbox checked={saveRaw} onChange={setSaveRaw}>Save raw detections JSON</Checkbox>
                </div>
              </div>
            )}
          </div>

          <div className="form-actions">
            {queueState.error && <span className="err-msg">{queueState.error}</span>}
            <Link className="btn" to="/jobs">Cancel</Link>
            <button className="btn primary" onClick={queueJob} disabled={queueState.busy}>
              <Icon name={source === "watch" ? "bot" : "play"} size={11} />{" "}
              {queueState.busy ? "Working…" : source === "watch" ? "Deploy watcher" : "Queue job"}
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
