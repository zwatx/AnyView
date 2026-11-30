// src/views/track.jsx — new analysis
//
// One column in workflow order: match → video → (advanced)
// detection settings. Defaults come from /api/settings; most jobs only need a
// match with a TBA video, or a file. ?from=<job> re-analyzes an earlier job's
// video (e.g. after building a calibration from it) without re-uploading.

import React from "react";
import { toast } from "sonner";
import { Icon } from "../icons.jsx";
import { Link, useRoute } from "../router.jsx";
import { apiGet, apiPost, apiUpload } from "../api.js";
import { Segmented, Checkbox, StatusOf, ConfirmDialog } from "../primitives.jsx";
import { MatchFlow } from "../flow.jsx";
import { EventPicker, MatchPicker } from "../picker.jsx";
import { useData, deployWatchBot } from "../store.jsx";

export function TrackView() {
  const data = useData();
  const { query, navigate } = useRoute();

  const fromJob = query.from ? data.jobs.find((j) => j.id === query.from) || null : null;
  const routedMatchKey = query.match || fromJob?.match;
  const routedMatch = data.matches.find((m) => m.id === routedMatchKey || m.key === routedMatchKey) || null;
  const [sourceChoice, setSourceChoice] = React.useState(() => {
    if (["tba", "upload", "youtube", "watch"].includes(query.source)) return query.source;
    if (query.from) return "reuse";
    return routedMatch?.has_video ? "tba" : "upload";
  });
  const [sourceWasChosen, setSourceWasChosen] = React.useState(
    () => ["tba", "upload", "youtube", "watch"].includes(query.source),
  );
  const setSourceManual = (s) => { setSourceWasChosen(true); setSourceChoice(s); };
  const usesSourceMatch = !query.match || query.match === fromJob?.match;
  const presetEvent = routedMatch?.event_id || query.event || (usesSourceMatch && fromJob?.event) || "";
  const presetMatch = routedMatch?.id || "";
  const [eventId, setEventId] = React.useState(presetEvent);
  const [selectedMatchId, setMatchId] = React.useState(presetMatch);
  const [pairingEdited, setPairingEdited] = React.useState(false);
  const appliedPairing = React.useRef({ event: presetEvent, match: presetMatch });
  const [calMode, setCalMode] = React.useState(query.calibration ? "existing" : "auto");
  const [calIdChoice, setCalId] = React.useState(query.calibration || "");
  const [sideIdChoice, setSideIds] = React.useState(() => query.sides?.split(",") || null);
  const [confirmedCrossEventCalId, setConfirmedCrossEventCalId] = React.useState("");
  const [pendingCalibration, setPendingCalibration] = React.useState(null);
  const [detect, setDetect] = React.useState(true);
  const [keepSavedStart, setKeepSavedStart] = React.useState(true);
  const [autoPair, setAutoPair] = React.useState(true);
  const [conf, setConf] = React.useState(0.5);
  const [iou, setIou] = React.useState(0.55);
  const [maxFps, setMaxFps] = React.useState(20);
  const [maxW, setMaxW] = React.useState(960);
  const [detectors, setDetectors] = React.useState([]);
  const [detector, setDetector] = React.useState("");
  const [defaultDetector, setDefaultDetector] = React.useState("");
  const [advanced, setAdvanced] = React.useState(Boolean(query.calibration));
  const [selectedFile, setSelectedFile] = React.useState(null);
  const [sourceUrl, setSourceUrl] = React.useState("");
  const [dragOver, setDragOver] = React.useState(false);
  const [queueState, setQueueState] = React.useState({ busy: false, error: "" });
  const selectedDetector = detector || defaultDetector || detectors[0]?.id;

  const ev = data.getEvent(eventId);
  const eventMatches = data.matchesOf(eventId);
  const selectedMatch = selectedMatchId ? data.getMatch(selectedMatchId) : null;
  const matchObj = selectedMatch && (!eventId || selectedMatch.event_id === eventId) ? selectedMatch : null;
  const matchId = matchObj?.id || "";
  const matchHasVideo = !!matchObj?.has_video;
  const calibrations = data.calibrations.filter((c) => !c.draft && c.camera_role !== "side");
  const matchingCalibrations = eventId ? calibrations.filter((c) => c.event_id === eventId) : [];
  const otherCalibrations = eventId ? calibrations.filter((c) => c.event_id !== eventId) : calibrations;
  const hasCalibrations = calibrations.length > 0;
  const calId = calIdChoice;
  const selectedCalibration = calibrations.find((c) => c.id === calId) || null;
  const sideOptions = selectedCalibration?.section_of_interest
    ? data.calibrations.filter((c) => c.camera_role === "side" && c.homography && c.section_of_interest && c.event_id === selectedCalibration.event_id)
    : [];
  const previousSides = fromJob?.calibration_id === calId ? fromJob?.params?.side_calibration_ids : [];
  const sideIds = calMode === "existing"
    ? (sideIdChoice || previousSides || []).filter((id) => sideOptions.some((c) => c.id === id))
    : [];
  const newSideView = `/calibrations/new?${new URLSearchParams({
    view: "side",
    ...(fromJob ? { job: fromJob.id, main: calId, sides: sideIds.join(",") } : {}),
  })}`;
  const autoSource = sourceChoice === "reuse" ? "reuse"
    : matchHasVideo ? "tba" : (sourceChoice === "tba" ? "upload" : sourceChoice);
  const source = sourceWasChosen ? sourceChoice : autoSource;
  const reuseJob = source === "reuse" ? fromJob : null;
  const savedStart = fromJob?.params?.match_start_video_ts;
  const keepsSavedPairing = source === "reuse" && fromJob && !pairingEdited && usesSourceMatch
    && (!query.event || query.event === fromJob.event);
  const sameMatch = keepsSavedPairing || fromJob?.match === matchId
    || (fromJob?.match === "unpaired" && !matchId && (fromJob.event || "") === eventId);
  const canKeepStart = source === "reuse" && fromJob?.status === "complete" && sameMatch && Number.isFinite(savedStart) && savedStart >= 0;
  const usesSavedStart = canKeepStart && keepSavedStart;
  const readinessIssues = [
    ...(source === "tba" && !matchId ? ["Pick a match with a TBA video"] : []),
    ...(source === "tba" && matchId && !matchHasVideo ? ["This match has no TBA video; choose another source"] : []),
    ...(source === "upload" && !selectedFile ? ["Choose a video file"] : []),
    ...(source === "reuse" && !fromJob ? ["The earlier job is no longer available; choose another source"] : []),
    ...(source === "youtube" && !sourceUrl.trim() ? ["Paste a YouTube URL"] : []),
    ...(source === "watch" && !sourceUrl.trim() ? ["Paste a stream URL"] : []),
    ...(calMode === "existing" && !calId ? ["Choose a calibration or use no top-down"] : []),
  ];
  const outputSummary = calMode === "none" ? "Video replay and robot tracks"
    : calMode === "existing" ? "Video and field replay, robot tracks, and heatmaps"
      : "Video and robot tracks. AprilTags enable field replay and heatmaps.";

  // Saved match and event metadata may arrive after the form opens.
  React.useEffect(() => {
    if (!pairingEdited && (appliedPairing.current.event !== presetEvent || appliedPairing.current.match !== presetMatch)) {
      const timer = window.setTimeout(() => {
        appliedPairing.current = { event: presetEvent, match: presetMatch };
        setEventId(presetEvent);
        setMatchId(presetMatch);
      }, 0);
      return () => window.clearTimeout(timer);
    }
    return undefined;
  }, [pairingEdited, presetEvent, presetMatch]);

  React.useEffect(() => {
    let cancelled = false;
    apiGet("/api/settings")
      .then((d) => {
        if (cancelled) return;
        const defaults = d.inference_defaults || {};
        setDetectors(d.model?.detectors || []);
        setDefaultDetector(d.model?.default_detector || "");
        if (typeof defaults.confidence === "number") setConf(defaults.confidence);
        if (typeof defaults.iou_threshold === "number") setIou(defaults.iou_threshold);
        if (typeof defaults.max_fps === "number") setMaxFps(defaults.max_fps);
        if (typeof defaults.max_width === "number") setMaxW(defaults.max_width);
      })
      .catch(() => {});
    return () => { cancelled = true; };
  }, []);
  const pickFile = (file) => {
    if (!file) return;
    setSelectedFile(file);
    setQueueState({ busy: false, error: "" });
  };

  const chooseCalibration = (calibration) => {
    const mismatched = eventId && calibration.event_id !== eventId;
    if (mismatched) {
      setPendingCalibration(calibration);
      return;
    }
    setCalMode("existing");
    setCalId(calibration.id);
    setConfirmedCrossEventCalId("");
  };

  const confirmCalibrationReuse = () => {
    if (!pendingCalibration) return;
    setCalMode("existing");
    setCalId(pendingCalibration.id);
    setConfirmedCrossEventCalId(pendingCalibration.id);
    setPendingCalibration(null);
  };

  const queueJob = async () => {
    setQueueState({ busy: true, error: "" });
    try {
      if (calMode === "existing" && !calId) throw new Error("Choose a calibration or switch to no top-down.");
      if (calMode === "existing" && eventId && selectedCalibration?.event_id !== eventId && confirmedCrossEventCalId !== calId) {
        throw new Error("Confirm and reselect the cross-event calibration before starting this job.");
      }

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
            auto_pair_schedule: autoPair,
            calibration_mode: calMode,
            ...(calMode === "existing" && calId ? { calibration_id: calId } : {}),
            ...(sideIds.length ? { side_calibration_ids: sideIds } : {}),
          },
        });
        toast.success("Watch bot deployed", { description: "Watching the stream for match starts" });
        data.refresh();
        navigate("/watchers");
        return;
      }

      if (source === "tba") {
        if (!matchId) throw new Error("Pick a match so its TBA video can be used.");
        if (!matchHasVideo) throw new Error("This match has no TBA video link — choose Upload or YouTube.");
      }

      let uploadPath = null;
      let uploadName = null;
      const sourceType = source === "reuse" ? "upload" : source;
      let endpoint = "/api/jobs";
      if (source === "reuse") {
        if (!fromJob) throw new Error("The earlier job is no longer available. Choose another source.");
        endpoint = `/api/jobs/${encodeURIComponent(fromJob.id)}/reanalyze`;
      } else if (source === "upload") {
        if (!selectedFile) throw new Error("Choose a video file first.");
        const form = new FormData();
        form.append("file", selectedFile);
        const upload = await apiUpload("/api/uploads", form);
        uploadPath = upload.path;
        uploadName = upload.filename;
      } else if (source === "youtube" && !sourceUrl.trim()) {
        throw new Error("Paste a YouTube URL first.");
      }

      const res = await apiPost(endpoint, {
        source_type: sourceType,
        ...(!keepsSavedPairing ? { event_key: eventId || null, match_key: matchId || null } : {}),
        source_url: sourceType === "upload" ? uploadName : source === "youtube" ? sourceUrl.trim() : null,
        upload_path: uploadPath,
        calibration_id: calMode === "existing" ? calId || null : null,
        side_calibration_ids: sideIds,
        model_id: selectedDetector || null,
        params: {
          confidence: conf,
          iou_threshold: iou,
          max_fps: maxFps,
          max_width: maxW,
          ...(usesSavedStart ? {} : { detect_match_bounds: detect }),
          calibration_mode: calMode,
        },
      });
      toast.success("Analysis queued", { description: res.job_id || undefined });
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
          <h1>{source === "reuse" ? "Re-analyze recording" : "New analysis"}</h1>
          <div className="lede">Detect and track the six robots in one match video. Robot paths, replay, and heatmaps come from this.</div>
        </div>
      </div>
      {matchObj && (
        <MatchFlow match={matchObj} reuseJob={reuseJob} currentStep={reuseJob ? "analysis" : "video"}
          mapping={{ mode: calMode, calibrationId: selectedCalibration?.id }} />
      )}

      <div className="view-body">
        <div className="form-page">
          <div className="form-sec">
            <div className="t">Match</div>
            <div className="d">Pairing a match gives the robots their team numbers and feeds team pages, autos, and heatmaps. Skip it for a replay you will pair later.</div>
            <div className="form-grid">
              <label className="field">
                <span className="l">Event</span>
                <EventPicker
                  value={eventId || null}
                  onChange={(id) => {
                    setPairingEdited(true);
                    const next = id || "";
                    if (next !== eventId) {
                      setMatchId("");
                      setCalId("");
                      setConfirmedCrossEventCalId("");
                    }
                    setEventId(next);
                  }}
                  events={data.eventChoices(eventId)}
                  placeholder="No event — pair later"
                  clearLabel="No event"
                />
                <span className="help">{ev ? `${ev.matches_played}/${ev.matches_total} matches played · ${ev.tracked} tracked` : "You can queue without event metadata and pair it later"}</span>
              </label>
              <label className="field">
                <span className="l">Match</span>
                <MatchPicker
                  value={matchId || null}
                  onChange={(id) => { setPairingEdited(true); setMatchId(id || ""); }}
                  disabled={!eventId}
                  groups={[
                    { label: "Played · not tracked yet", matches: eventMatches.filter((m) => m.played && !m.tracked) },
                    { label: "Already tracked", matches: eventMatches.filter((m) => m.tracked) },
                    { label: "Upcoming", matches: eventMatches.filter((m) => !m.played) },
                  ]}
                  placeholder={keepsSavedPairing && fromJob.match !== "unpaired" ? fromJob.match : eventId ? "Pair later from the schedule" : "Select an event first"}
                  clearLabel="Pair later"
                />
              </label>
            </div>
          </div>

          <div className="form-sec">
            <div className="t">Video</div>
            <div className="d">Use the match&apos;s TBA video, upload a recording, link a YouTube VOD, or watch a live stream.</div>
            <div className="col" style={{ gap: 12 }}>
              <Segmented label="Video source" value={source} onChange={setSourceManual} items={[
                ...(query.from ? [{ id: "reuse", label: "Same video" }] : []),
                { id: "tba", label: "TBA video" },
                { id: "upload", label: "Upload file" },
                { id: "youtube", label: "YouTube link" },
                { id: "watch", label: "Watch a stream" },
              ]} />
              {source === "tba" && (
                matchHasVideo ? (
                  <div className="note">
                    <Icon name="link" size={16} />
                    <div>
                      <strong>Using the TBA video for {matchObj.label}</strong>
                      <p>
                        The YouTube VOD linked on The Blue Alliance is downloaded at up to 1080p and cached locally,
                        so event + match number is all you need. Enable match-bounds detection below to trim pre-match padding.
                      </p>
                    </div>
                  </div>
                ) : (
                  <div className="note">
                    <Icon name="info" size={16} />
                    <div>
                      <strong>{matchId ? "No TBA video for this match" : "Pick a match below"}</strong>
                      <p>
                        {matchId
                          ? "The Blue Alliance has no video link for this match yet. Upload a file or paste a YouTube URL instead."
                          : "Choose an event and match with a TBA video link below, or switch to Upload / YouTube."}
                      </p>
                    </div>
                  </div>
                )
              )}
              {source === "reuse" && (
                <div className="note">
                  <Icon name="reload" size={16} />
                  <div>
                    <strong>{fromJob ? `Re-analyzing ${fromJob.filename}` : "Earlier job not found"}</strong>
                    <p>
                      {fromJob
                        ? <>Starts a new job using the video from <Link className="link" to={`/jobs/${fromJob.id}`}>job {fromJob.id}</Link>.{usesSavedStart && ` Keeps the saved match start at ${savedStart.toFixed(2)} s.`}</>
                        : "The job may have been deleted. Choose another video source."}
                    </p>
                  </div>
                </div>
              )}
              {source === "upload" && (
                <label
                  className={`dropzone ${dragOver ? "over" : ""}`}
                  onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
                  onDragLeave={() => setDragOver(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDragOver(false);
                    pickFile(e.dataTransfer.files?.[0]);
                  }}
                >
                  <input
                    type="file"
                    className="sr-only"
                    accept="video/mp4,video/quicktime,video/x-msvideo,video/x-matroska,.mp4,.mov,.avi,.mkv"
                    onChange={(e) => pickFile(e.target.files?.[0])}
                    aria-describedby="upload-video-help"
                  />
                  <Icon name="upload" size={18} />
                  <span style={{ display: "block", marginTop: 8 }}>
                    <strong>{selectedFile ? selectedFile.name : "Drop a video here"}</strong>
                    {!selectedFile && <> or <span className="browse">browse</span></>}
                  </span>
                  <span id="upload-video-help" style={{ display: "block", fontSize: 11.5, marginTop: 4 }}>mp4 · mov · avi · mkv — up to 2 GB, stored locally in <code>data/uploads</code></span>
                </label>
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
            <button type="button" className={`disclosure ${advanced ? "open" : ""}`} aria-expanded={advanced} onClick={() => setAdvanced((a) => !a)}>
              <Icon name="chevr" size={11} /> Advanced settings
              <span className="muted">— {conf.toFixed(2)} conf · {maxW}px · {maxFps} fps</span>
              {source !== "watch" && selectedDetector && (
                <span className="muted"> · {detectors.find((item) => item.id === selectedDetector)?.name}</span>
              )}
            </button>
            {advanced && (
              <div className="form-grid" style={{ marginTop: 14 }}>
                {source !== "watch" && detectors.some((item) => item.id !== "onnx-local") && (
                  <label className="field span2">
                    <span className="l">Detector</span>
                    <select className="input" value={selectedDetector} onChange={(event) => setDetector(event.target.value)}>
                      {detectors.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                    </select>
                  </label>
                )}
                <label className="field">
                  <span className="l">Confidence threshold</span>
                  <div className="row">
                    <input type="range" min="0" max="1" step="0.01" value={conf} onChange={(e) => setConf(+e.target.value)} />
                    <span className="mono" style={{ minWidth: 36 }}>{conf.toFixed(2)}</span>
                  </div>
                  <span className="help">Minimum detector confidence used to build robot tracks</span>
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
                    <option value={20}>20 fps</option>
                    <option value={10}>10 fps</option>
                    <option value={5}>5 fps</option>
                  </select>
                </label>
                <details className="span2 detail-disclosure" open={calMode !== "auto" || undefined}>
                <summary className="muted">{calMode === "auto" ? "Field mapping · Automatic" : "Field mapping · Override"}</summary>
                <div className="col" style={{ gap: 10 }}>
                  <Segmented label="Calibration choice" value={calMode} onChange={(mode) => {
                    setCalMode(mode);
                    if (mode === "existing" && !calIdChoice) {
                      setCalId(calId || matchingCalibrations[0]?.id || "");
                      setConfirmedCrossEventCalId("");
                    }
                  }} items={[
                    { id: "auto", label: "Automatic" },
                    { id: "existing", label: "Saved calibration", count: calibrations.length },
                    { id: "none", label: "Video only" },
                  ]} />
                  {calMode === "auto" && <p className="muted">{source === "watch"
                    ? "AprilTags are scanned when each recording is refined."
                    : "AnyView scans this recording for AprilTags before tracking. Video analysis still runs if the field can’t be mapped."}</p>}
                  {calMode === "none" && (
                    <div className="row muted" style={{ fontSize: 12, justifyContent: "space-between" }}>
                      <span>The job will run without field projection. You can create a calibration from this job&apos;s video afterwards.</span>
                      <Link className="btn sm" to="/calibrations/new"><Icon name="plus" size={11} /> New calibration</Link>
                    </div>
                  )}
                  {calMode === "existing" && (
                    hasCalibrations ? (
                      <div className="col" style={{ gap: 8 }}>
                      {eventId && matchingCalibrations.length === 0 && (
                        <div className="muted" style={{ fontSize: 12 }}>
                          No calibration matches {ev?.code || eventId}. Other-event calibrations require an explicit reuse confirmation.
                        </div>
                      )}
                      <table className="tbl">
                        <thead><tr>
                          <th style={{ width: 26 }} />
                          <th>ID / camera</th>
                          <th style={{ width: 86 }}>Anchors</th>
                          <th style={{ width: 80 }}>Fit error</th>
                          <th style={{ width: 100 }}>Status</th>
                        </tr></thead>
                        <tbody>
                          {[...matchingCalibrations, ...otherCalibrations].map((c) => (
                            <tr key={c.id} className={calId === c.id ? "selected" : ""}>
                              <td>
                                <input
                                  type="radio"
                                  name="calibration"
                                  checked={calId === c.id}
                                  aria-label={`Use calibration ${c.id}`}
                                  onChange={() => chooseCalibration(c)}
                                  onClick={(event) => event.stopPropagation()}
                                />
                              </td>
                              <td>
                                <span className="mono primary">{c.id}</span>
                                <div className="sub">{c.camera} · {c.venue}</div>
                              </td>
                              <td><span className="mono">{c.tag_fit ? `${c.tag_fit.ids.length} tags` : c.points}</span></td>
                              <td><span className="mono">{c.rms?.toFixed(2) ?? "—"} px</span></td>
                              <td><StatusOf status={eventId && c.event_id !== eventId ? "other event" : c.verified ? "verified" : "unverified"} /></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      {selectedCalibration && (
                        <div className="col" role="group" aria-label="Side cameras" style={{ gap: 6 }}>
                          <strong>Side views</strong>
                          {selectedCalibration.section_of_interest ? (
                            <>
                              <span className="muted">Add up to two calibrated side views from the same fixed broadcast layout.</span>
                              {sideOptions.map((camera) => {
                                const selected = sideIds.includes(camera.id);
                                return (
                                  <label className="row" key={camera.id} style={{ gap: 6 }}>
                                    <input type="checkbox" checked={selected} disabled={!selected && sideIds.length >= 2}
                                      onChange={() => setSideIds(selected ? sideIds.filter((id) => id !== camera.id) : [...sideIds, camera.id])} />
                                    <span>{camera.camera} <span className="mono muted">{camera.id}</span></span>
                                  </label>
                                );
                              })}
                              {sideIds.length < 2 && <div><Link className="btn sm" to={newSideView}>Calibrate a side view</Link></div>}
                            </>
                          ) : <span className="muted">Set a field area on the main calibration before adding side views.</span>}
                        </div>
                      )}
                      </div>
                    ) : (
                      <div className="row muted" style={{ fontSize: 12, justifyContent: "space-between" }}>
                        <span>No saved calibrations yet.</span>
                        <Link className="btn sm" to="/calibrations/new"><Icon name="plus" size={11} /> New calibration</Link>
                      </div>
                    )
                  )}
                </div>
                </details>
                <div className="col span2" style={{ gap: 8 }}>
                  {canKeepStart && (
                    <Checkbox checked={keepSavedStart} onChange={setKeepSavedStart}>Keep saved match start ({savedStart.toFixed(2)} s)</Checkbox>
                  )}
                  {source !== "watch" && !usesSavedStart && (
                    <Checkbox checked={detect} onChange={setDetect}>Detect match start &amp; stop, trim output</Checkbox>
                  )}
                  <span className="help">Uses the configured local ONNX model. Source video and detections JSON are retained; overlays render in the review player.</span>
                </div>
              </div>
            )}
          </div>

          <div className="form-actions">
            <div className={`queue-readiness ${readinessIssues.length ? "warn" : "ready"}`} aria-live="polite">
              <strong>{readinessIssues.length ? "Not ready" : source === "watch" ? "Ready to deploy" : "Ready to start"}</strong>
              <span>{readinessIssues.length ? readinessIssues.join(" · ") : outputSummary}</span>
            </div>
            {queueState.error && <span className="err-msg" role="alert">{queueState.error}</span>}
            <Link className="btn" to="/jobs">Cancel</Link>
            <button className="btn primary" onClick={queueJob} disabled={queueState.busy || readinessIssues.length > 0}>
              <Icon name={source === "watch" ? "bot" : "play"} size={11} />{" "}
              {queueState.busy ? "Working…" : source === "watch" ? "Deploy watcher" : source === "reuse" ? "Re-analyze" : "Start analysis"}
            </button>
          </div>
        </div>
      </div>
      <ConfirmDialog
        open={Boolean(pendingCalibration)}
        title="Reuse calibration from another event?"
        description={`${pendingCalibration?.id || "This calibration"} belongs to ${pendingCalibration?.venue || pendingCalibration?.event_id || "another event"}, not ${ev?.code || eventId}. Reuse it only when the camera position and crop are genuinely identical.`}
        confirmLabel="Reuse calibration"
        onConfirm={confirmCalibrationReuse}
        onCancel={() => setPendingCalibration(null)}
      />
    </>
  );
}
