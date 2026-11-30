// src/flow.jsx — the match workflow spine
//
// One ordered path every match takes: match → video → calibration → analysis
// → identities → team paths. Each step is derived from real snapshot/job/
// identity state and links to the page where that step is done, so a scout
// can always see what is finished and what to do next.

import { Icon } from "./icons.jsx";
import { Link } from "./router.jsx";
import { useIdentity, hasJobCalibration, isActiveJob } from "./store.jsx";

const SOURCE_LABELS = {
  tba: "TBA video",
  upload: "Uploaded file",
  youtube: "YouTube link",
  video_path: "Local file",
  watch: "Stream capture",
  stream: "Stream capture",
};

function sourceLabel(job) {
  if (job.watch_bot_id) return "Stream capture";
  return SOURCE_LABELS[job.source] || job.source || "Video";
}

// Pure: returns [{ id, title, detail, state, to }] where state is one of
// done | current | warn | error | todo. `reuseJob` is the earlier job whose
// recording a re-analysis (/track?from=) uses before the new job exists.
export function buildMatchFlow({ match, job, identity, identityLoading, reuseJob, mapping }) {
  const complete = job?.status === "complete";
  const steps = [];

  steps.push(match
    ? { id: "match", title: "Match", detail: match.label, state: "done", to: `/matches/${match.id}` }
    : job
      ? { id: "match", title: "Match", detail: "Not paired", state: "warn", to: null }
      : { id: "match", title: "Match", detail: "Pick a match", state: "current", to: "/matches" });

  if (job) {
    steps.push({ id: "video", title: "Video", detail: sourceLabel(job), state: "done", to: `/jobs/${job.id}` });
  } else if (reuseJob) {
    steps.push({ id: "video", title: "Video", detail: "Same recording", state: "done", to: `/jobs/${reuseJob.id}` });
  } else if (match && !match.played) {
    steps.push({ id: "video", title: "Video", detail: "After it is played", state: "todo", to: null });
  } else {
    steps.push({
      id: "video",
      title: "Video",
      detail: match?.has_video ? "TBA video ready" : "Upload or link",
      state: match ? "current" : "todo",
      to: match ? `/track?match=${encodeURIComponent(match.id)}` : "/track",
    });
  }

  if (job && hasJobCalibration(job)) {
    steps.push({ id: "calibration", title: "Field mapping", detail: job.calibration, state: "done", to: job.calibration_id ? `/calibrations/${encodeURIComponent(job.calibration_id)}` : null });
  } else if (mapping?.mode === "existing") {
    const id = mapping.calibrationId;
    steps.push({
      id: "calibration", title: "Field mapping", detail: id ? "Saved calibration" : "Choose a calibration",
      state: id ? "done" : "todo", to: id ? `/calibrations/${encodeURIComponent(id)}` : null,
    });
  } else if (complete) {
    steps.push({
      id: "calibration",
      title: "Field mapping",
      detail: "No field view",
      state: "warn",
      to: `/calibrations/new?job=${encodeURIComponent(job.id)}`,
    });
  } else {
    const videoOnly = (mapping?.mode ?? job?.params?.calibration_mode) === "none";
    steps.push({ id: "calibration", title: "Field mapping", detail: videoOnly ? "Video only" : "Automatic AprilTags", state: "todo", to: null });
  }

  if (!job) {
    steps.push({ id: "analysis", title: "Analysis", detail: "Not started", state: "todo", to: null });
  } else if (job.status === "failed") {
    steps.push({ id: "analysis", title: "Analysis", detail: "Failed · retry", state: "error", to: `/jobs/${job.id}` });
  } else if (isActiveJob(job)) {
    steps.push({
      id: "analysis",
      title: "Analysis",
      detail: job.status === "processing" ? `${Math.round(job.progress * 100)}% processed` : "Queued",
      state: "current",
      to: `/jobs/${job.id}`,
    });
  } else if (complete) {
    steps.push({ id: "analysis", title: "Analysis", detail: "Tracked", state: "done", to: `/jobs/${job.id}` });
  } else {
    steps.push({ id: "analysis", title: "Analysis", detail: job.status, state: "todo", to: `/jobs/${job.id}` });
  }

  let identitiesDone = false;
  if (!complete) {
    steps.push({ id: "identities", title: "Identities", detail: "After analysis", state: "todo", to: null });
  } else if (!match) {
    steps.push({ id: "identities", title: "Identities", detail: "Match required", state: "warn", to: `/track?from=${encodeURIComponent(job.id)}` });
  } else if (!identity) {
    steps.push({
      id: "identities",
      title: "Identities",
      detail: identityLoading ? "Checking…" : "Unavailable",
      state: "todo",
      to: `/jobs/${job.id}/identity-review`,
    });
  } else {
    const lineup = identity.lineup || [];
    const pending = (identity.clusters || []).filter((cluster) => cluster.status === "needs_review").length;
    const confirmed = lineup.filter((row) => row.manual_team_key && row.manual_team_key === row.team_key).length;
    const lineupOpen = lineup.length > 0 && confirmed < lineup.length;
    identitiesDone = lineup.length > 0 && !lineupOpen && pending === 0;
    const parts = [];
    if (lineup.length) parts.push(`${confirmed}/${lineup.length} lineup`);
    if (pending) parts.push(`${pending} to check`);
    steps.push({
      id: "identities",
      title: "Identities",
      detail: identitiesDone ? "Reviewed" : parts.join(" · ") || "No opening tracks",
      state: identitiesDone ? "done" : parts.length ? "current" : "warn",
      to: lineupOpen ? `/jobs/${job.id}/video?lineup=1` : `/jobs/${job.id}/identity-review`,
    });
  }

  const pathsAvailable = complete && match && job.has_projection;
  steps.push({
    id: "results",
    title: "Team paths",
    detail: pathsAvailable ? (identitiesDone ? "Ready" : "Provisional")
      : !complete ? "After analysis" : !match ? "Match required" : "No field tracks",
    state: pathsAvailable && identitiesDone ? "done" : "todo",
    to: pathsAvailable ? `/matches/${match.id}` : null,
  });

  return steps;
}

function StepMark({ state, index }) {
  if (state === "done") return <Icon name="check" size={11} strokeWidth={2.2} />;
  if (state === "error" || state === "warn") return <Icon name="warn" size={11} strokeWidth={1.8} />;
  return <span className="mono">{index + 1}</span>;
}

// `identity` may be passed by pages that already loaded it; otherwise the
// spine fetches it once the job is complete.
export function MatchFlow({ match, job, reuseJob, mapping, identity, identityLoading = false, currentStep, label = "Match workflow" }) {
  const needsFetch = identity === undefined && job?.status === "complete";
  const fetched = useIdentity(needsFetch ? job.id : null);
  const steps = buildMatchFlow({
    match,
    job,
    identity: identity === undefined ? fetched.data : identity,
    identityLoading: identity === undefined ? fetched.loading : identityLoading,
    reuseJob,
    mapping,
  });
  return (
    <nav className="flow" aria-label={label}>
      <ol>
        {steps.map((step, index) => {
          const here = step.id === currentStep;
          const inner = (
            <>
              <span className="flow-mark" aria-hidden="true"><StepMark state={step.state} index={index} /></span>
              <span className="flow-text">
                <span className="flow-title">{step.title}</span>
                <span className="flow-detail">{step.detail}</span>
              </span>
            </>
          );
          return (
            <li key={step.id} className={`flow-step ${step.state} ${here ? "here" : ""}`}>
              {step.to && !here
                ? <Link to={step.to} aria-label={`${step.title}: ${step.detail}`}>{inner}</Link>
                : <span aria-current={here ? "step" : undefined}>{inner}</span>}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
