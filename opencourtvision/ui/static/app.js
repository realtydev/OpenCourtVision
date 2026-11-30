/* OCV — phase 1 local-only UI logic.
   Plain JS, no framework, no external resources. All network calls are
   same-origin fetch/XHR to the local OCV server (see API contract). */

"use strict";

/* ---------- Errors + fetch wrapper ---------- */

class ApiError extends Error {
  constructor(status, code, message) {
    super(message || ("Request failed" + (status ? " (" + status + ")" : "")));
    this.name = "ApiError";
    this.status = status || 0;
    this.code = code || "";
  }
}

async function apiFetch(path, options) {
  const opts = Object.assign({ headers: {} }, options || {});
  let res;
  try {
    res = await fetch(path, opts);
  } catch (err) {
    throw new ApiError(0, "network_error", "Could not reach the local server: " + err.message);
  }
  let body = null;
  const text = await res.text();
  if (text) {
    try { body = JSON.parse(text); } catch (_e) { body = { error: text }; }
  }
  if (!res.ok) {
    const code = (body && (body.code || body.error)) || res.statusText || "request_failed";
    const message = (body && (body.message || body.error || body.detail)) || res.statusText || "Request failed";
    throw new ApiError(res.status, String(code), String(message));
  }
  return body;
}

function apiGet(path) { return apiFetch(path, { method: "GET" }); }

function apiPostJson(path, payload) {
  return apiFetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload === undefined ? {} : payload),
  });
}

/* ---------- Small helpers ---------- */

function $(id) { return document.getElementById(id); }

function esc(value) {
  return String(value === null || value === undefined ? "" : value)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

function fmtTime(seconds) {
  if (seconds === null || seconds === undefined || !isFinite(seconds)) return "0:00.0";
  const s = Math.max(0, Number(seconds));
  const m = Math.floor(s / 60);
  const rest = (s - m * 60).toFixed(1).padStart(4, "0");
  return m + ":" + rest;
}

function fmtPct(conf) {
  if (conf === null || conf === undefined || !isFinite(conf)) return "";
  return Math.round(Number(conf) * 100) + "%";
}

/* Display name for team A/B ("A" wins reads badly once teams are named). */
function teamName(id) {
  if (!id) return "";
  const result = state.match && state.match.result;
  const players = result && result.players;
  if (Array.isArray(players)) {
    const found = players.find(function (pl) { return pl.id === id; });
    if (found && found.team) return String(found.team);
  }
  const meta = result && result.meta;
  if (meta && Array.isArray(meta.teams)) {
    if (id === "A") return String(meta.teams[0] || "A");
    if (id === "B") return String(meta.teams[1] || "B");
  }
  if (id === "A") return $("teamAInput").value || "A";
  if (id === "B") return $("teamBInput").value || "B";
  return String(id);
}

/* A score_timeline before/after state {sets, games, call, server, done}
   renders as a call ("30-15", "deuce", "ad in") plus sets/games detail. */
function fmtScoreState(s) {
  if (!s || typeof s !== "object") return { call: "–", sub: "" };
  const call = s.call || (s.done ? "Match" : "–");
  const bits = [];
  if (Array.isArray(s.sets)) bits.push("Sets " + s.sets.join("–"));
  if (Array.isArray(s.games)) bits.push("Games " + s.games.join("–"));
  return { call: String(call), sub: bits.join(" · ") };
}

function setStatus(el, message, kind) {
  if (!el) return;
  el.textContent = message || "";
  el.setAttribute("data-kind", kind || "info");
}

function isEditingTarget(target) {
  if (!target) return false;
  const tag = (target.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") return true;
  return !!target.isContentEditable;
}

/* ---------- State ---------- */

const state = {
  matches: [],
  matchId: null,
  match: null,
  points: [],        // from GET /points: {id, first_hit, last_hit, winner, winner_confidence, favorite}
  labels: null,      // ocv.point_labels.v1 doc (in-memory working copy)
  labelsLoaded: false,
  labelsError: false, // saved labels exist but could not be read — editing/saving disabled
  dirtyLabelPoints: {}, // label point indexes edited this session (a save merges only these)
  selectedIdx: -1,   // index into state.points / state.labels.points
  jobId: null,
  jobTimer: null,
  dirty: false,      // unsaved label edits
  libraryQuery: "",
  librarySort: "newest",
  filter: "all",     // points filter: all | favorites | unsure
  timeline: [],      // score_timeline rows from the current result
  deepLink: null,    // {match, point} from ?match=&point=, consumed once
};

const video = $("video");

/* ---------- Health + matches ---------- */

async function checkHealth() {
  const pill = $("healthPill");
  try {
    const data = await apiGet("/api/health");
    const ok = !!(data && data.ok);
    pill.textContent = ok ? "Server: online" : "Server: unexpected response";
    pill.setAttribute("data-state", ok ? "ok" : "down");
  } catch (_err) {
    pill.textContent = "Server: offline";
    pill.setAttribute("data-state", "down");
  }
}

async function loadMatches() {
  try {
    const data = await apiGet("/api/matches");
    state.matches = Array.isArray(data) ? data : (data && data.matches) || [];
  } catch (err) {
    state.matches = [];
    setStatus($("importStatus"), "Could not list matches: " + err.message, "error");
    renderMatches();
    return;
  }
  renderMatches();
}

function renderMatches() {
  const list = $("matchList");
  const empty = $("matchesEmpty");
  const noResult = $("matchesNoResult");
  list.innerHTML = "";
  let shown = state.matches.slice();
  const q = (state.libraryQuery || "").trim().toLowerCase();
  if (q) {
    shown = shown.filter(function (m) {
      const hay = [m.name, m.id, m.status, m.final_score].join(" ").toLowerCase();
      return hay.indexOf(q) !== -1;
    });
  }
  const sort = state.librarySort || "newest";
  shown.sort(function (a, b) {
    if (sort === "oldest") return String(a.created || "").localeCompare(String(b.created || ""));
    if (sort === "name") return String(a.name || a.id).localeCompare(String(b.name || b.id));
    if (sort === "points") return (b.n_points || 0) - (a.n_points || 0);
    return String(b.created || "").localeCompare(String(a.created || ""));
  });
  empty.hidden = state.matches.length !== 0;
  if (noResult) noResult.hidden = !(state.matches.length !== 0 && shown.length === 0);
  shown.forEach(function (m) {
    const li = document.createElement("li");
    li.setAttribute("aria-current", m.id === state.matchId ? "true" : "false");
    const btn = document.createElement("button");
    btn.type = "button";
    const date = m.created
      ? new Date(m.created).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" })
      : "";
    const displayStatus = (m.labels_confirmed || 0) > 0 ? "reviewed"
      : m.status === "done" ? "analyzed" : (m.status || "");
    const tone = displayStatus === "analyzed" || displayStatus === "reviewed" ? "success"
      : m.status === "analyzing" ? "warn" : m.status === "failed" ? "danger" : "info";
    const meta = [date,
      (m.teams && m.teams.length === 2) ? m.teams.join(" vs ") : null,
      (m.n_points !== undefined && m.n_points !== null) ? m.n_points + " points" : null,
      m.final_score ? "Score " + m.final_score : null,
      m.labels_confirmed ? m.labels_confirmed + " labels confirmed" : null
    ].filter(Boolean).join(" \u00b7 ");
    btn.innerHTML =
      '<span class="match-name">' + esc(m.name || m.id) + "</span> " +
      '<span class="badge" data-tone="' + tone + '">' + esc(displayStatus) + "</span><br>" +
      '<span class="match-meta">' + esc(meta) + "</span>";
    btn.addEventListener("click", function () { navigateToMatch(m.id); });
    li.appendChild(btn);
    list.appendChild(li);
  });
}

function navigateToMatch(matchId) {
  const target = "#/match/" + encodeURIComponent(matchId);
  if (state.matchId !== matchId) {
    selectMatch(matchId);
  } else if (window.OCVPages) {
    window.OCVPages.showPage("match");
  }
  if (location.hash !== target) location.hash = target;
}

async function selectMatch(matchId) {
  state.matchId = matchId;
  state.selectedIdx = -1;
  state.labels = null;
  state.labelsLoaded = false;
  state.labelsError = false;
  state.dirtyLabelPoints = {};
  state.dirty = false;
  stopJobPolling();
  $("jobStatus").hidden = true;
  $("jobError").textContent = "";
  setStatus($("jobStatusLine"), "", "info");
  renderMatches();
  if (window.OCVPages) window.OCVPages.updateNavMatch();
  await loadMatchDetail();
}

/* ---------- Match detail / points / labels ---------- */

async function loadMatchDetail() {
  if (!state.matchId) return;
  let data;
  try {
    data = await apiGet("/api/matches/" + encodeURIComponent(state.matchId));
  } catch (err) {
    setStatus($("jobStatusLine"), "Could not load match: " + err.message, "error");
    return;
  }
  state.match = data;
  $("matchTitle").textContent = data.name || data.id || "Match";
  if (window.OCVPages && window.OCVPages.renderMatchSummary) window.OCVPages.renderMatchSummary(data);
  $("analyzeBtn").disabled = false;
  $("jobHint").textContent = "Match: " + (data.name || data.id) +
    (data.status ? " — " + data.status : "") +
    (data.duration ? " · " + fmtTime(data.duration) : "");
  if (data.video_name || data.duration) {
    video.src = "/api/matches/" + encodeURIComponent(state.matchId) + "/video";
    $("videoHint").textContent = "Video: " + (data.video_name || "source video") +
      (data.duration ? " · " + fmtTime(data.duration) : "");
  }
  renderResult(data.result || null);
  await loadPoints();
  await loadLabels();
}

async function loadPoints() {
  if (!state.matchId) return;
  try {
    const data = await apiGet("/api/matches/" + encodeURIComponent(state.matchId) + "/points");
    state.points = Array.isArray(data && data.points) ? data.points : [];
  } catch (err) {
    state.points = [];
    setStatus($("jobStatusLine"), "Could not load points: " + err.message, "error");
  }
  renderPoints();
}

function pointStart(p) { return (p && (p.start !== undefined ? p.start : p.first_hit)); }
function pointEnd(p) { return (p && (p.end !== undefined ? p.end : p.last_hit)); }

function renderPoints() {
  const list = $("pointsList");
  const empty = $("pointsEmpty");
  const shown = state.points.filter(pointMatchesFilter);
  list.innerHTML = "";
  $("pointsCount").textContent = state.points.length ? "(" + state.points.length + ")" : "";
  empty.hidden = shown.length !== 0;
  if (shown.length === 0 && state.points.length !== 0) {
    empty.textContent = state.filter === "favorites"
      ? "No favourites yet — press F on a point you love."
      : "No points need review — every winner is called.";
  } else if (state.points.length === 0) {
    empty.textContent = "No points yet — run analysis on a match.";
  }
  $("pointsEmptyAction").hidden = !(state.points.length === 0 && !!state.matchId);
  shown.forEach(function (p) {
    const i = state.points.indexOf(p);
    const li = document.createElement("li");
    li.setAttribute("aria-current", i === state.selectedIdx ? "true" : "false");
    li.tabIndex = 0;
    const winnerHtml = p.winner === null || p.winner === undefined
      ? '<span class="unsure">unsure — no winner yet</span>'
      : "Winner " + esc(teamName(p.winner)) + (p.winner_confidence !== undefined && p.winner_confidence !== null ? " · " + esc(fmtPct(p.winner_confidence)) : "");
    li.innerHTML =
      '<span class="point-num">#' + esc(i + 1) + "</span>" +
      '<span class="point-body"><span class="point-times">' + esc(fmtTime(pointStart(p))) + " – " + esc(fmtTime(pointEnd(p))) + "</span><br>" +
      '<span class="point-winner">' + winnerHtml + "</span></span>" +
      (p.favorite ? '<span class="fav-star" title="Favourite">★</span>' : "");
    li.addEventListener("click", function () { selectPoint(i, true); });
    li.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectPoint(i, true); }
    });
    list.appendChild(li);
  });
  renderTrust();
  renderFavs();
  updateSteps();
  consumeDeepLink();
}

function pointMatchesFilter(p) {
  if (state.filter === "favorites") return !!p.favorite;
  if (state.filter === "unsure") return p.winner === null || p.winner === undefined;
  return true;
}

/* Honest trust summary: how much of the score the engine stands behind. */
function renderTrust() {
  const line = $("trustLine");
  const actions = $("trustActions");
  if (!state.points.length) { line.hidden = true; actions.hidden = true; return; }
  const unsure = state.points.filter(function (p) { return p.winner === null || p.winner === undefined; }).length;
  const verified = state.timeline.filter(function (r) { return r.verified; }).length;
  line.hidden = false;
  line.textContent = state.points.length + " points · " + verified + " score-verified · " + unsure + " unsure";
  actions.hidden = unsure === 0;
}

/* Favourites collected in one place, so marking one is worth doing. */
function renderFavs() {
  const list = $("favsList");
  const empty = $("favsEmpty");
  const favs = state.points.filter(function (p) { return p.favorite; });
  list.innerHTML = "";
  empty.hidden = favs.length !== 0;
  favs.forEach(function (p) {
    const i = state.points.indexOf(p);
    const li = document.createElement("li");
    li.innerHTML =
      '<span class="fav-star" title="Favourite">★</span>' +
      '<span class="point-body"><strong>Point ' + esc(i + 1) + "</strong>" +
      (p.winner ? " · " + esc(teamName(p.winner)) + " won" : "") +
      "</span><span class=\"point-times\">" + esc(fmtTime(pointStart(p))) + " – " + esc(fmtTime(pointEnd(p))) + "</span>";
    li.style.cursor = "pointer";
    li.addEventListener("click", function () { selectPoint(i, true); });
    list.appendChild(li);
  });
}

/* Big current score under the video: the score after the selected point,
   or the latest score when nothing is selected. */
function renderScoreStrip() {
  const strip = $("scoreStrip");
  const tl = state.timeline;
  if (!tl.length) { strip.hidden = true; return; }
  const hasSel = state.selectedIdx >= 0 && !!tl[state.selectedIdx];
  const row = hasSel ? tl[state.selectedIdx] : tl[tl.length - 1];
  const after = fmtScoreState(row.after);
  $("scoreLabel").textContent = hasSel
    ? "Score after point " + (state.selectedIdx + 1)
    : "Latest score";
  $("scoreCall").textContent = after.call;
  $("scoreSub").textContent = after.sub;
  $("scoreServer").textContent = row.after && row.after.server
    ? teamName(row.after.server) + " to serve" : "";
  const badge = $("scoreVerified");
  if (row.verified) {
    badge.textContent = "score verified";
    badge.setAttribute("data-tone", "success");
  } else {
    badge.textContent = "score unsure";
    badge.setAttribute("data-tone", "warn");
  }
  strip.hidden = false;
}

/* Stepper: 1 import, 2 analyze, 3 review — driven by what exists so far. */
function updateSteps() {
  const step = !state.matchId ? 1 : (state.points.length ? 3 : 2);
  [1, 2, 3].forEach(function (n) {
    const el = $("step" + n);
    if (n === step) el.setAttribute("aria-current", "step");
    else el.removeAttribute("aria-current");
  });
}

function consumeDeepLink() {
  if (!state.deepLink || !state.deepLink.point || state.points.length === 0) return;
  const idx = state.deepLink.point - 1;
  state.deepLink = null;
  if (idx >= 0 && idx < state.points.length) selectPoint(idx, true);
}

function renderResult(result) {
  // Score timeline
  const timeline = (result && result.score_timeline) || [];
  state.timeline = timeline;
  const body = $("timelineBody");
  const table = $("timelineTable");
  body.innerHTML = "";
  $("timelineEmpty").hidden = timeline.length !== 0;
  table.hidden = timeline.length === 0;
  timeline.forEach(function (row, i) {
    const tr = document.createElement("tr");
    tr.setAttribute("aria-current", i === state.selectedIdx ? "true" : "false");
    const before = fmtScoreState(row.before);
    const after = fmtScoreState(row.after);
    tr.innerHTML =
      "<td class=\"num\">" + esc(row.point) + "</td>" +
      "<td class=\"num\">" + esc(fmtTime(row.t)) + "</td>" +
      "<td>" + (row.winner === null || row.winner === undefined ? '<span class="unsure">unsure</span>' : esc(teamName(row.winner))) + "</td>" +
      "<td class=\"num\"><strong>" + esc(before.call) + "</strong><br><span class=\"muted\">" + esc(before.sub) + "</span></td>" +
      "<td class=\"num\"><strong>" + esc(after.call) + "</strong><br><span class=\"muted\">" + esc(after.sub) + "</span></td>" +
      "<td>" + (row.verified
        ? '<span class="badge" data-tone="success">verified</span>'
        : '<span class="badge" data-tone="warn">unverified</span>') + "</td>";
    tr.addEventListener("click", function () {
      const idx = state.points.findIndex(function (p) { return p.id === row.point; });
      if (idx >= 0) selectPoint(idx, true);
      else if (row.t !== undefined && row.t !== null) seekTo(Number(row.t));
    });
    body.appendChild(tr);
  });
  renderScoreStrip();

  // Highlights (clips)
  const clips = (result && result.clips) || [];
  const hlList = $("highlightsList");
  hlList.innerHTML = "";
  $("highlightsEmpty").hidden = clips.length !== 0;
  // Clips that only name a point (no start/end of their own, as the stub
  // produces) fall back to that point's times, so the clip shows a real
  // range and clicking it seeks to the point instead of doing nothing.
  const resultPoints = (result && result.points) || [];
  clips.forEach(function (c) {
    const li = document.createElement("li");
    const title = c.title || c.label || c.name || ("Clip" + (c.point !== undefined ? " — point " + c.point : ""));
    let start = c.start !== undefined ? c.start : (c.a !== undefined ? c.a : c.first_hit);
    let end = c.end !== undefined ? c.end : (c.b !== undefined ? c.b : c.last_hit);
    if ((start === undefined || start === null) && c.point !== undefined) {
      const pt = resultPoints.find(function (p) { return p.id === c.point; }) || resultPoints[c.point - 1];
      if (pt) { start = pointStart(pt); end = pointEnd(pt); }
    }
    li.innerHTML =
      '<span class="point-body"><strong>' + esc(title) + "</strong>" +
      (c.reason ? '<br><span class="muted">' + esc(c.reason) + "</span>" : "") +
      "</span><span class=\"point-times\">" + esc(fmtTime(start)) +
      (end !== undefined && end !== null ? " – " + esc(fmtTime(end)) : "") + "</span>";
    li.style.cursor = "pointer";
    li.addEventListener("click", function () { if (start !== undefined && start !== null) seekTo(Number(start)); });
    hlList.appendChild(li);
  });

  // Reel plan (may be null)
  const reel = $("reelPlanText");
  if (result && result.reel_plan) {
    reel.hidden = false;
    if (typeof result.reel_plan === "string") reel.textContent = "Reel plan: " + result.reel_plan;
    else if (Array.isArray(result.reel_plan.clips)) reel.textContent = "Reel plan: " + result.reel_plan.clips.length + " clips planned.";
    else if (result.reel_plan.title) reel.textContent = "Reel plan: " + result.reel_plan.title;
    else reel.textContent = "Reel plan available.";
  } else {
    reel.hidden = true;
    reel.textContent = "";
  }

  // Correction queue — first item only
  renderQueue((result && result.uncertain_queue) || []);
  updateSteps();
}

function defaultFixOptions(kind) {
  // One-tap values the correction API accepts per kind (see api/types valid_value).
  if (kind === "bounce") return [{ value: "none", label: "No bounce" }];
  if (kind === "score_check") return [{ value: "ok", label: "Score OK" }, { value: "wrong", label: "Score wrong" }];
  if (kind === "cut_off") return [{ value: true, label: "Cut off" }, { value: false, label: "Not cut off" }];
  if (kind === "player_id") return []; // needs a near/far mapping; fix in the match review
  return [
    { value: "A", label: "A won" },
    { value: "B", label: "B won" },
    { value: "skip", label: "Skip / unsure" },
  ];
}

function renderQueue(queue) {
  const empty = $("queueEmpty");
  const box = $("queueItem");
  const optsEl = $("queueOptions");
  optsEl.innerHTML = "";
  setStatus($("queueStatus"), "", "info");
  if (!queue || queue.length === 0) {
    empty.hidden = false;
    box.hidden = true;
    return;
  }
  const item = queue[0];
  empty.hidden = true;
  box.hidden = false;
  const prompt = item.prompt || item.question || item.text || item.message ||
    ("Point " + (item.point !== undefined ? item.point : "?") + " needs a second look.");
  $("queuePrompt").textContent = prompt;
  const meta = [];
  if (item.point !== undefined && item.point !== null) meta.push("point " + item.point);
  if (item.kind) meta.push(String(item.kind));
  if (item.id !== undefined || item.item_id !== undefined) meta.push("id " + (item.id || item.item_id));
  $("queueMeta").textContent = meta.join(" · ") + (queue.length > 1 ? " · +" + (queue.length - 1) + " more in queue" : "");

  let options = item.options || item.choices || null;
  if (!options || options.length === 0) {
    options = defaultFixOptions(item.kind);
  }
  options.forEach(function (opt) {
    const value = (opt && typeof opt === "object") ? (opt.value !== undefined ? opt.value : opt.label) : opt;
    const label = (opt && typeof opt === "object") ? (opt.label || opt.value) : String(opt);
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-secondary";
    btn.textContent = label;
    btn.addEventListener("click", function () { submitQueueCorrection(item, value); });
    optsEl.appendChild(btn);
  });
}

async function submitQueueCorrection(item, value) {
  if (!state.matchId) return;
  const correction = {
    item_id: item.id !== undefined ? item.id : (item.item_id !== undefined ? item.item_id : null),
    kind: item.kind || "point_winner",
    point: item.point !== undefined ? item.point : (item.point_idx !== undefined ? item.point_idx : null),
    value: value,
  };
  setStatus($("queueStatus"), "Sending correction…", "info");
  try {
    const data = await apiPostJson(
      "/api/matches/" + encodeURIComponent(state.matchId) + "/reinfer",
      { corrections: [correction] }
    );
    setStatus($("queueStatus"), "Correction applied — result updated.", "ok");
    const result = (data && data.result) || data || null;
    if (result && (result.score_timeline || result.points || result.uncertain_queue || result.clips)) {
      renderResult(result);
    } else {
      await loadMatchDetail();
    }
  } catch (err) {
    setStatus($("queueStatus"), "Correction failed: " + err.message, "error");
  }
}

/* ---------- Labels ---------- */

function buildLabelsFromPoints() {
  const match = state.match || {};
  const points = state.points.map(function (p, i) {
    return {
      idx: i,
      start: pointStart(p) !== undefined && pointStart(p) !== null ? Number(pointStart(p)) : null,
      end: pointEnd(p) !== undefined && pointEnd(p) !== null ? Number(pointEnd(p)) : null,
      kind: "point",
      winner: p.winner !== undefined ? p.winner : null,
      winner_src: null,
      server: null,
      side: null,
      score_before: null,
      notes: "",
      favorite: !!p.favorite,
      fav_seen: false,
    };
  });
  return {
    schema: "ocv.point_labels.v1",
    video: { name: match.video_name || match.name || "", duration: match.duration || null },
    match: { teams: [$("teamAInput").value || "A", $("teamBInput").value || "B"], first_server: $("firstServerSelect").value || "A" },
    points: points,
    decoded: {},
    labeler: {},
  };
}

// Fields Match Review owns on a label point. A save merges only these,
// and only for the points edited this session, onto the server's current
// document — everything else keeps the server's values, so edits saved
// through other surfaces (e.g. the Trainer) after this page loaded are
// never reverted by a Match Review save.
const REVIEW_LABEL_FIELDS = ["start", "end", "kind", "side", "notes", "winner", "winner_src", "favorite"];

async function loadLabels() {
  if (!state.matchId) return;
  state.labelsError = false;
  state.dirtyLabelPoints = {};
  try {
    const data = await apiGet("/api/matches/" + encodeURIComponent(state.matchId) + "/labels");
    if (!data || !Array.isArray(data.points)) {
      // A stored document that does not parse as a labels doc: never
      // invent a replacement for it — the next save would silently
      // erase the real labels. Disable editing for this match instead.
      state.labels = null;
      state.labelsLoaded = false;
      state.labelsError = true;
      setStatus($("labelsStatus"), "Could not load labels — the saved labels for this match could not be read, so editing is disabled to keep them from being overwritten. Reload the match to retry.", "error");
    } else {
      state.labels = data;
      state.labelsLoaded = true;
      setStatus($("labelsStatus"), "Labels loaded.", "info");
    }
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      // The server reports no saved labels for this match, so starting
      // a fresh document from the detected points is the intended flow.
      state.labels = buildLabelsFromPoints();
      state.labelsLoaded = false;
      setStatus($("labelsStatus"), "No labels yet — a new label set was started from the detected points. Save to keep it.", "info");
    } else {
      // A failed read (network error, 500, …) must not be mistaken for
      // "no labels yet": synthesized defaults here would let the next
      // save overwrite labels that really are on the server.
      state.labels = null;
      state.labelsLoaded = false;
      state.labelsError = true;
      setStatus($("labelsStatus"), "Could not load labels (" + err.message + ") — editing is disabled so the saved labels are not overwritten. Reload the match to retry.", "error");
    }
  }
  $("saveLabelsBtn").disabled = !state.matchId || state.labelsError;
  $("exportLabelsBtn").disabled = !state.matchId;
  syncReviewPanel();
}

function labelPoint(idx) {
  if (!state.labels || !Array.isArray(state.labels.points)) return null;
  return state.labels.points[idx] || null;
}

function syncReviewFromInputs() {
  const lp = labelPoint(state.selectedIdx);
  if (!lp) return;
  const start = parseFloat($("reviewStart").value);
  const end = parseFloat($("reviewEnd").value);
  if (isFinite(start)) lp.start = start;
  if (isFinite(end)) lp.end = end;
  lp.kind = $("reviewKind").value === "" ? null : $("reviewKind").value;
  lp.side = $("reviewSide").value === "" ? null : $("reviewSide").value;
  lp.notes = $("reviewNotes").value || "";
  state.dirty = true;
  state.dirtyLabelPoints[state.selectedIdx] = true;
}

function syncReviewPanel() {
  const form = $("reviewForm");
  const lp = labelPoint(state.selectedIdx);
  const p = state.points[state.selectedIdx];
  if (!lp || !p) {
    form.hidden = true;
    $("reviewPointLabel").textContent = "— none selected";
    $("reviewHint").textContent = "Click a point in the list to review it here.";
    $("suggestionText").textContent = "";
    return;
  }
  form.hidden = false;
  $("reviewPointLabel").textContent = "point " + (state.selectedIdx + 1) + " of " + state.points.length;
  $("reviewHint").textContent = "";
  $("reviewStart").value = lp.start !== null && lp.start !== undefined ? lp.start : (pointStart(p) || 0);
  $("reviewEnd").value = lp.end !== null && lp.end !== undefined ? lp.end : (pointEnd(p) || 0);
  $("reviewKind").value = lp.kind || "";
  $("reviewSide").value = lp.side || "";
  $("reviewNotes").value = lp.notes || "";
  $("winnerAName").textContent = teamName("A");
  $("winnerBName").textContent = teamName("B");
  setWinnerButtons(lp.winner);
  setFavButton(!!lp.favorite);
  const suggested = (lp.winner_src !== "user" && p.winner !== null && p.winner !== undefined) ? p.winner : null;
  $("suggestionText").textContent = suggested
    ? "Suggested winner: " + teamName(suggested) + (p.winner_confidence !== undefined && p.winner_confidence !== null ? " (" + fmtPct(p.winner_confidence) + " confidence)" : "") + " — press Enter to accept."
    : (lp.winner_src === "user" ? "Winner set by you." : "No winner suggested — winner is unsure.");
}

function setWinnerButtons(winner) {
  $("winnerABtn").setAttribute("aria-pressed", winner === "A" ? "true" : "false");
  $("winnerBBtn").setAttribute("aria-pressed", winner === "B" ? "true" : "false");
  $("winnerSkipBtn").setAttribute("aria-pressed", (winner === null || winner === undefined) ? "true" : "false");
}

function setFavButton(on) {
  const btn = $("favBtn");
  btn.setAttribute("aria-pressed", on ? "true" : "false");
  btn.textContent = (on ? "★" : "☆") + " Favourite (F)";
}

function setWinner(winner) {
  const lp = labelPoint(state.selectedIdx);
  if (!lp) return;
  lp.winner = winner;
  if (winner === null) lp.winner_src = null;
  state.dirty = true;
  state.dirtyLabelPoints[state.selectedIdx] = true;
  setWinnerButtons(winner);
  // Keep the points list in sync (display only; server copy updates on save/reload).
  if (state.points[state.selectedIdx]) state.points[state.selectedIdx].winner = winner;
  renderPoints();
  syncReviewPanel();
  setStatus($("labelsStatus"), "Edited — save labels to keep the change.", "info");
}

function toggleFavorite() {
  const lp = labelPoint(state.selectedIdx);
  if (!lp) return;
  lp.favorite = !lp.favorite;
  if (state.points[state.selectedIdx]) state.points[state.selectedIdx].favorite = lp.favorite;
  state.dirty = true;
  state.dirtyLabelPoints[state.selectedIdx] = true;
  setFavButton(!!lp.favorite);
  renderPoints();
  setStatus($("labelsStatus"), "Edited — save labels to keep the change.", "info");
}

function acceptSuggestion() {
  const lp = labelPoint(state.selectedIdx);
  const p = state.points[state.selectedIdx];
  if (!lp || !p) return false;
  if (p.winner !== null && p.winner !== undefined && lp.winner_src !== "user") {
    lp.winner = p.winner;
    lp.winner_src = "user";
    state.dirty = true;
    state.dirtyLabelPoints[state.selectedIdx] = true;
    syncReviewPanel();
    setStatus($("labelsStatus"), "Suggestion accepted — save labels to keep it.", "ok");
    return true;
  }
  return false;
}

function markReviewed() {
  const lp = labelPoint(state.selectedIdx);
  if (!lp) return;
  syncReviewFromInputs();
  if (lp.winner !== null && lp.winner !== undefined) lp.winner_src = "user";
  state.dirty = true;
  state.dirtyLabelPoints[state.selectedIdx] = true;
  syncReviewPanel();
  setStatus($("labelsStatus"), "Marked reviewed (winner_src=user) — save labels to keep it.", "ok");
  // Review loop: move on to the next point so a pass through the match is one key per point.
  if (state.selectedIdx >= 0 && state.selectedIdx + 1 < state.points.length) {
    selectPoint(state.selectedIdx + 1, true);
  }
}

async function saveLabels() {
  if (!state.matchId) return;
  if (state.labelsError || !state.labels) {
    setStatus($("labelsStatus"), "This match's saved labels could not be loaded, so saving is disabled for it — reload the match to retry.", "error");
    return;
  }
  syncReviewFromInputs();
  const path = "/api/matches/" + encodeURIComponent(state.matchId) + "/labels";
  setStatus($("labelsStatus"), "Saving…", "info");
  // Re-read the server's current document before saving. The cached
  // copy goes stale whenever labels are saved elsewhere (e.g. the
  // Trainer) after this page loaded, and posting it would silently
  // revert those edits. Merge only the fields Match Review owns
  // (REVIEW_LABEL_FIELDS) for the points edited this session onto the
  // fresh document; everything else keeps the server's values.
  let fresh = null;
  try {
    fresh = await apiGet(path);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      fresh = null; // nothing saved yet — post our document as-is
    } else {
      setStatus($("labelsStatus"), "Save failed: could not re-check the saved labels (" + err.message + ") — nothing was overwritten.", "error");
      return;
    }
  }
  let doc = state.labels;
  if (fresh !== null) {
    if (!fresh || !Array.isArray(fresh.points)) {
      setStatus($("labelsStatus"), "Save failed: the saved labels for this match could not be read back — nothing was overwritten. Reload the match and try again.", "error");
      return;
    }
    doc = fresh;
    Object.keys(state.dirtyLabelPoints).forEach(function (k) {
      const i = Number(k);
      const mine = state.labels.points[i];
      if (!mine) return;
      const cur = doc.points[i];
      if (cur) {
        REVIEW_LABEL_FIELDS.forEach(function (f) { cur[f] = mine[f]; });
      } else {
        doc.points[i] = mine;
      }
    });
  }
  try {
    const data = await apiPostJson(path, doc);
    state.labels = doc;
    state.dirty = false;
    state.dirtyLabelPoints = {};
    state.labelsLoaded = true;
    setStatus($("labelsStatus"), "Labels saved" + (data && data.path ? " to " + data.path : "") + ".", "ok");
  } catch (err) {
    setStatus($("labelsStatus"), "Save failed: " + err.message, "error");
  }
}

async function exportLabels() {
  if (!state.matchId) return;
  setStatus($("labelsStatus"), "Exporting…", "info");
  try {
    const res = await fetch("/api/matches/" + encodeURIComponent(state.matchId) + "/labels/export");
    if (!res.ok) {
      let msg = res.statusText;
      try { const b = await res.json(); msg = b.error || b.message || msg; } catch (_e) { /* keep status text */ }
      throw new ApiError(res.status, "", String(msg));
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = (state.match && state.match.name ? state.match.name : state.matchId) + "-events.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 5000);
    setStatus($("labelsStatus"), "Export downloaded.", "ok");
  } catch (err) {
    setStatus($("labelsStatus"), "Export failed: " + err.message, "error");
  }
}

/* ---------- Import ---------- */

function uploadFile(file) {
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  const wrap = $("uploadProgressWrap");
  const bar = $("uploadProgress");
  const text = $("uploadProgressText");
  wrap.hidden = false;
  bar.value = 0;
  text.textContent = "0%";
  setStatus($("importStatus"), "Uploading " + file.name + "…", "info");

  const xhr = new XMLHttpRequest();
  xhr.open("POST", "/api/matches");
  xhr.upload.addEventListener("progress", function (e) {
    if (e.lengthComputable) {
      const pct = Math.round((e.loaded / e.total) * 100);
      bar.value = pct;
      text.textContent = pct + "%";
    }
  });
  xhr.addEventListener("load", function () {
    wrap.hidden = true;
    let body = null;
    try { body = JSON.parse(xhr.responseText || "null"); } catch (_e) { body = null; }
    if (xhr.status === 201 || xhr.status === 200) {
      setStatus($("importStatus"), "Imported: " + ((body && body.name) || file.name) + ".", "ok");
      loadMatches().then(function () {
        if (window.OCVPages) window.OCVPages.closeImportModal();
        if (body && body.id) selectMatch(body.id);
      });
    } else {
      const msg = (body && (body.error || body.message)) || xhr.statusText || "Upload failed";
      setStatus($("importStatus"), "Upload failed (" + xhr.status + "): " + msg, "error");
    }
  });
  xhr.addEventListener("error", function () {
    wrap.hidden = true;
    setStatus($("importStatus"), "Upload failed: could not reach the local server.", "error");
  });
  xhr.send(form);
}

async function registerPath(path) {
  setStatus($("importStatus"), "Registering path…", "info");
  try {
    const data = await apiPostJson("/api/matches", { path: path });
    setStatus($("importStatus"), "Registered: " + ((data && data.name) || path) + ".", "ok");
    await loadMatches();
    if (window.OCVPages) window.OCVPages.closeImportModal();
    if (data && data.id) selectMatch(data.id);
  } catch (err) {
    setStatus($("importStatus"), "Register failed (" + (err.status || "?") + "): " + err.message, "error");
  }
}

/* ---------- Analyze job ---------- */

async function startAnalyze() {
  if (!state.matchId) return;
  const finalScore = $("finalInput").value.trim();
  const payload = {
    mode: $("modeSelect").value,
    sport: $("sportSelect").value,
    teams: [$("teamAInput").value || "A", $("teamBInput").value || "B"],
    first_server: $("firstServerSelect").value,
  };
  if (finalScore) payload.final = finalScore;
  setStatus($("jobStatusLine"), "Starting analysis…", "info");
  $("analyzeBtn").disabled = true;
  try {
    const data = await apiPostJson(
      "/api/matches/" + encodeURIComponent(state.matchId) + "/analyze",
      payload
    );
    state.jobId = data.job_id || data.id || null;
    if (!state.jobId) throw new ApiError(0, "no_job_id", "Server did not return a job id.");
    $("jobStatus").hidden = false;
    $("cancelJobBtn").disabled = false;
    setStatus($("jobStatusLine"), "Job " + state.jobId + " queued.", "ok");
    pollJobNow();
    state.jobTimer = setInterval(pollJobNow, 1000);
  } catch (err) {
    $("analyzeBtn").disabled = false;
    if (err instanceof ApiError && err.status === 409) {
      setStatus($("jobStatusLine"), "A job is already running for this match (409). Wait for it to finish or cancel it.", "error");
    } else {
      setStatus($("jobStatusLine"), "Could not start analysis: " + err.message, "error");
    }
  }
}

function stopJobPolling() {
  if (state.jobTimer) { clearInterval(state.jobTimer); state.jobTimer = null; }
}

async function pollJobNow() {
  if (!state.jobId) return;
  let data;
  try {
    data = await apiGet("/api/jobs/" + encodeURIComponent(state.jobId));
  } catch (err) {
    setStatus($("jobStatusLine"), "Job poll failed: " + err.message, "error");
    return;
  }
  const status = data.status || "unknown";
  const badge = $("jobStatusBadge");
  badge.textContent = status;
  badge.setAttribute("data-tone",
    status === "done" ? "success" :
    status === "failed" ? "danger" :
    status === "cancelled" ? "warn" : "info");
  $("jobStageText").textContent = data.stage ? String(data.stage) : "";
  const pct = (data.progress !== undefined && data.progress !== null)
    ? Math.round(Number(data.progress) * (Number(data.progress) <= 1 ? 100 : 1))
    : (status === "done" ? 100 : 0);
  $("jobProgress").value = Math.max(0, Math.min(100, pct));
  $("jobProgressText").textContent = Math.max(0, Math.min(100, pct)) + "%";
  $("jobError").textContent = data.error ? String(data.error) : "";

  if (status === "done" || status === "failed" || status === "cancelled") {
    stopJobPolling();
    $("analyzeBtn").disabled = false;
    $("cancelJobBtn").disabled = true;
    if (status === "done") {
      setStatus($("jobStatusLine"), "Analysis done — loading results.", "ok");
      await loadMatchDetail();
    } else if (status === "failed") {
      setStatus($("jobStatusLine"), "Analysis failed" + (data.error ? ": " + data.error : "."), "error");
    } else {
      setStatus($("jobStatusLine"), "Job cancelled.", "info");
    }
  }
}

async function cancelJob() {
  if (!state.jobId) return;
  try {
    await apiPostJson("/api/jobs/" + encodeURIComponent(state.jobId) + "/cancel", {});
    setStatus($("jobStatusLine"), "Cancel requested.", "info");
    await pollJobNow();
  } catch (err) {
    setStatus($("jobStatusLine"), "Cancel failed: " + err.message, "error");
  }
}

/* ---------- Video + point selection ---------- */

function seekTo(seconds) {
  if (!isFinite(seconds)) return;
  try { video.currentTime = Math.max(0, seconds); } catch (_e) { /* video not ready */ }
}

function selectPoint(idx, seek) {
  if (idx < 0 || idx >= state.points.length) return;
  state.selectedIdx = idx;
  renderPoints();
  syncReviewPanel();
  renderScoreStrip();
  const body = $("timelineBody");
  Array.prototype.forEach.call(body.children, function (tr, i) { tr.setAttribute("aria-current", i === idx ? "true" : "false"); });
  if (seek) {
    const start = pointStart(state.points[idx]);
    if (start !== undefined && start !== null) seekTo(Number(start));
  }
}

function stepPoint(delta) {
  if (!state.points.length) return;
  const next = state.selectedIdx < 0
    ? (delta > 0 ? 0 : state.points.length - 1)
    : Math.max(0, Math.min(state.points.length - 1, state.selectedIdx + delta));
  selectPoint(next, true);
}

function setBoundToPlayhead(which) {
  const lp = labelPoint(state.selectedIdx);
  if (!lp) {
    setStatus($("labelsStatus"), "Select a point first, then use [ / ] to set its bounds.", "info");
    return;
  }
  const t = video.currentTime;
  if (!isFinite(t)) return;
  if (which === "start") {
    lp.start = Number(t.toFixed(1));
    $("reviewStart").value = lp.start;
  } else {
    lp.end = Number(t.toFixed(1));
    $("reviewEnd").value = lp.end;
  }
  state.dirty = true;
  state.dirtyLabelPoints[state.selectedIdx] = true;
  setStatus($("labelsStatus"), "Point " + (state.selectedIdx + 1) + " " + which + " set to " + fmtTime(t) + " — save labels to keep it.", "info");
}

/* ---------- Wiring ---------- */

function init() {
  // Deep link: ?match=<id>&point=<n> opens a match (and a point) directly,
  // so a link to a match can be shared and screenshots can target a state.
  const params = new URLSearchParams(window.location.search);
  const matchParam = params.get("match");
  const pointParam = params.get("point");
  if (matchParam) state.deepLink = { match: matchParam, point: pointParam ? parseInt(pointParam, 10) : null };
  checkHealth();
  loadMatches().then(function () {
    if (state.deepLink && state.deepLink.match) {
      const found = state.matches.find(function (m) { return m.id === state.deepLink.match; });
      if (found) selectMatch(found.id);
    }
  });

  // Stepper: jump to the panel for that step.
  [["step1", "importPanel"], ["step2", "jobPanel"], ["step3", "videoPanel"]].forEach(function (pair) {
    $(pair[0]).addEventListener("click", function () {
      $(pair[1]).scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });

  // Points filters.
  $("pointsFilters").addEventListener("click", function (e) {
    const btn = e.target.closest("[data-filter]");
    if (!btn) return;
    state.filter = btn.getAttribute("data-filter");
    Array.prototype.forEach.call($("pointsFilters").children, function (c) {
      c.setAttribute("aria-pressed", c === btn ? "true" : "false");
    });
    renderPoints();
  });
  $("reviewUnsureBtn").addEventListener("click", function () {
    const idx = state.points.findIndex(function (p) { return p.winner === null || p.winner === undefined; });
    if (idx >= 0) {
      selectPoint(idx, true);
      $("reviewHeading").scrollIntoView({ behavior: "smooth", block: "start" });
    }
  });
  $("analyzeCtaBtn").addEventListener("click", function () {
    $("jobPanel").scrollIntoView({ behavior: "smooth", block: "start" });
    $("analyzeBtn").focus();
  });

  // Import: file picker + drag & drop
  const dropzone = $("dropzone");
  const fileInput = $("fileInput");
  $("browseBtn").addEventListener("click", function () { fileInput.click(); });
  dropzone.addEventListener("click", function (e) {
    if (e.target === dropzone) fileInput.click();
  });
  dropzone.addEventListener("keydown", function (e) {
    if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); }
  });
  fileInput.addEventListener("change", function () {
    if (fileInput.files && fileInput.files[0]) uploadFile(fileInput.files[0]);
    fileInput.value = "";
  });
  ["dragenter", "dragover"].forEach(function (evt) {
    dropzone.addEventListener(evt, function (e) { e.preventDefault(); dropzone.classList.add("drag-over"); });
  });
  ["dragleave", "drop"].forEach(function (evt) {
    dropzone.addEventListener(evt, function (e) { e.preventDefault(); dropzone.classList.remove("drag-over"); });
  });
  dropzone.addEventListener("drop", function (e) {
    const files = e.dataTransfer && e.dataTransfer.files;
    if (files && files[0]) uploadFile(files[0]);
  });

  $("pathForm").addEventListener("submit", function (e) {
    e.preventDefault();
    const path = $("pathInput").value.trim();
    if (!path) { setStatus($("importStatus"), "Enter a video path first.", "error"); return; }
    registerPath(path);
  });
  $("refreshMatchesBtn").addEventListener("click", loadMatches);

  // Analyze / job
  $("analyzeForm").addEventListener("submit", function (e) { e.preventDefault(); startAnalyze(); });
  $("cancelJobBtn").addEventListener("click", cancelJob);

  // Video
  video.addEventListener("timeupdate", function () {
    $("timeCurrent").textContent = fmtTime(video.currentTime);
    const scrub = $("scrubber");
    if (document.activeElement !== scrub) scrub.value = video.currentTime;
  });
  video.addEventListener("loadedmetadata", function () {
    $("timeDuration").textContent = fmtTime(video.duration);
    $("scrubber").max = isFinite(video.duration) ? video.duration : 0;
  });
  video.addEventListener("play", function () { $("playPauseBtn").textContent = "Pause"; });
  video.addEventListener("pause", function () { $("playPauseBtn").textContent = "Play"; });
  $("scrubber").addEventListener("input", function () { seekTo(Number($("scrubber").value)); });
  $("playPauseBtn").addEventListener("click", function () {
    if (video.paused) video.play(); else video.pause();
  });
  $("prevPointBtn").addEventListener("click", function () { stepPoint(-1); });
  $("nextPointBtn").addEventListener("click", function () { stepPoint(1); });
  $("setStartBtn").addEventListener("click", function () { setBoundToPlayhead("start"); });
  $("setEndBtn").addEventListener("click", function () { setBoundToPlayhead("end"); });

  // Review panel
  $("winnerABtn").addEventListener("click", function () { setWinner("A"); });
  $("winnerBBtn").addEventListener("click", function () { setWinner("B"); });
  $("winnerSkipBtn").addEventListener("click", function () { setWinner(null); });
  $("favBtn").addEventListener("click", toggleFavorite);
  $("markReviewedBtn").addEventListener("click", markReviewed);
  ["reviewStart", "reviewEnd", "reviewKind", "reviewSide", "reviewNotes"].forEach(function (id) {
    $(id).addEventListener("change", function () {
      syncReviewFromInputs();
      setStatus($("labelsStatus"), "Edited — save labels to keep the change.", "info");
    });
  });
  $("saveLabelsBtn").addEventListener("click", saveLabels);
  $("exportLabelsBtn").addEventListener("click", exportLabels);

  // Keyboard shortcuts (ignored while typing in a field)
  document.addEventListener("keydown", function (e) {
    if (isEditingTarget(e.target)) return;
    if (window.OCVPages && window.OCVPages.currentPage() !== "match") return;
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    const tag = (e.target.tagName || "").toLowerCase();
    if (tag === "button" && (e.key === " " || e.key === "Enter")) return; // let the focused button work
    switch (e.key) {
      case " ":
        e.preventDefault();
        if (video.paused) video.play(); else video.pause();
        break;
      case "a": case "A":
        setWinner("A");
        break;
      case "b": case "B":
        setWinner("B");
        break;
      case "n": case "N":
        stepPoint(1);
        break;
      case "p": case "P":
        stepPoint(-1);
        break;
      case "[":
        setBoundToPlayhead("start");
        break;
      case "]":
        setBoundToPlayhead("end");
        break;
      case "f": case "F":
        toggleFavorite();
        break;
      case "Enter":
        if (!acceptSuggestion()) markReviewed();
        break;
      default:
        break;
    }
  });
  if (window.OCVPages) window.OCVPages.initRouter();
}

document.addEventListener("DOMContentLoaded", init);
