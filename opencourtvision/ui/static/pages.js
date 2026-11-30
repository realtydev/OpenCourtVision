/* OCV — multi-page routing + page renderers (phase 2).
   Plain JS, no framework, no external resources. Hash routing only:
   #/ (Library), #/match/<id>[?tab=overview|points|review|highlights],
   #/highlights, #/trainer, #/skills, #/settings. Deep links and browser
   back/forward work through the hashchange event. All data comes from the
   same local server as app.js; no network calls besides same-origin fetch. */

"use strict";

window.OCVPages = (function () {
  var PAGES = ["library", "match", "highlights", "trainer", "skills", "settings"];
  var TABS = ["overview", "points", "review", "highlights"];
  var current = "library";

  function $(id) { return document.getElementById(id); }

  function parseHash() {
    var raw = (location.hash || "").replace(/^#\/?/, "");
    var parts = raw.split("?");
    var segs = parts[0].split("/").filter(function (s) { return s !== ""; });
    var query = {};
    if (parts[1]) {
      parts[1].split("&").forEach(function (kv) {
        var pair = kv.split("=");
        if (pair[0]) query[decodeURIComponent(pair[0])] = decodeURIComponent(pair[1] || "");
      });
    }
    if (segs.length === 0) return { page: "library", matchId: null, tab: null, query: query };
    if (segs[0] === "match") {
      return { page: "match", matchId: segs[1] ? decodeURIComponent(segs[1]) : null, tab: query.tab || null, query: query };
    }
    if (PAGES.indexOf(segs[0]) !== -1) return { page: segs[0], matchId: null, tab: null, query: query };
    return { page: "library", matchId: null, tab: null, query: query };
  }

  function currentPage() { return current; }

  function showPage(page) {
    current = page;
    PAGES.forEach(function (p) {
      var el = $("page-" + p);
      if (el) el.hidden = (p !== page);
    });
    Array.prototype.forEach.call(document.querySelectorAll(".app-nav a"), function (a) {
      a.setAttribute("aria-current", a.getAttribute("data-page") === page ? "page" : "false");
    });
    if (page === "match") updateNavMatch();
    window.scrollTo(0, 0);
  }

  function updateNavMatch() {
    var nav = $("navMatch");
    if (!nav) return;
    nav.setAttribute("href", state.matchId ? "#/match/" + encodeURIComponent(state.matchId) : "#/match");
  }

  function isMatchPageActive() { return current === "match"; }

  /* ---------- Match tabs ---------- */

  function setMatchTab(tab) {
    if (TABS.indexOf(tab) === -1) tab = "overview";
    TABS.forEach(function (t) {
      var panel = $("tab-" + t);
      if (panel) panel.hidden = (t !== tab);
      var btn = $("tabBtn-" + t);
      if (btn) btn.setAttribute("aria-selected", t === tab ? "true" : "false");
    });
    return tab;
  }

  function setTabInHash(tab) {
    if (current !== "match" || !state.matchId) return;
    var target = "#/match/" + encodeURIComponent(state.matchId) + "?tab=" + tab;
    if (location.hash !== target) location.hash = target;
  }

  /* ---------- Router ---------- */

  function route() {
    var r = parseHash();
    if (r.page === "match") {
      if (r.matchId && r.matchId !== state.matchId) {
        showPage("match");
        setMatchTab(r.tab || "overview");
        selectMatch(r.matchId);
        return;
      }
      showPage("match");
      setMatchTab(r.tab || "overview");
      if (!r.matchId && state.matchId) updateNavMatch();
      return;
    }
    showPage(r.page);
    if (r.page !== "trainer") pauseTrainerVideo();
    if (r.page === "library") loadMatches();
    if (r.page === "highlights") loadHighlightsPage();
    if (r.page === "trainer") loadTrainerPage();
    if (r.page === "skills") loadSkillsPage();
    if (r.page === "settings") loadSettingsPage();
  }

  function initRouter() {
    window.addEventListener("hashchange", route);
    initTrainer();
    var search = $("librarySearch");
    if (search) search.addEventListener("input", function () {
      state.libraryQuery = search.value;
      renderMatches();
    });
    var sort = $("librarySort");
    if (sort) sort.addEventListener("change", function () {
      state.librarySort = sort.value;
      renderMatches();
    });
    var openBtn = $("importOpenBtn");
    if (openBtn) openBtn.addEventListener("click", openImportModal);
    var closeBtn = $("importCloseBtn");
    if (closeBtn) closeBtn.addEventListener("click", closeImportModal);
    var modal = $("importModal");
    if (modal) modal.addEventListener("click", function (e) {
      if (e.target === modal) closeImportModal();
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape") closeImportModal();
    });
    TABS.forEach(function (t) {
      var btn = $("tabBtn-" + t);
      if (btn) btn.addEventListener("click", function () {
        setMatchTab(t);
        setTabInHash(t);
      });
    });
    updateNavMatch();
    route();
  }

  /* ---------- Import modal ---------- */

  function openImportModal() {
    var modal = $("importModal");
    if (modal) { modal.hidden = false; }
  }

  function closeImportModal() {
    var modal = $("importModal");
    if (modal) { modal.hidden = true; }
  }

  /* ---------- Match summary (Overview tab) ---------- */

  function renderMatchSummary(data) {
    var dl = $("matchSummary");
    var empty = $("summaryEmpty");
    if (!dl || !data) return;
    var meta = (data.result && data.result.meta) || {};
    var teams = meta.teams || (data.labels && data.labels.match && data.labels.match.teams) || null;
    var rows = [
      ["Name", data.name || data.id],
      ["Status", data.status || ""],
      ["Created", data.created ? new Date(data.created).toLocaleString() : ""],
      ["Duration", data.duration ? fmtTime(data.duration) : ""],
      ["Points", (data.n_points !== undefined && data.n_points !== null) ? String(data.n_points) : "not analyzed yet"],
      ["Final score", data.final_score || "—"],
      ["Teams", teams ? teams.join(" vs ") : "—"],
      ["Source", (data.video_name || "") + (data.source_kind ? " (" + data.source_kind + ")" : "")],
      ["Labels confirmed", String(data.labels_confirmed || 0)],
    ];
    dl.innerHTML = "";
    rows.forEach(function (row) {
      var dt = document.createElement("dt");
      dt.textContent = row[0];
      var dd = document.createElement("dd");
      dd.textContent = row[1];
      dl.appendChild(dt);
      dl.appendChild(dd);
    });
    dl.hidden = false;
    if (empty) empty.hidden = true;
  }

  /* ---------- Highlights page ---------- */

  function clipTitle(c) {
    return c.title || c.label || c.name || ("Clip" + (c.point !== undefined ? " — point " + c.point : ""));
  }

  function clipStart(c) { return c.start !== undefined ? c.start : (c.a !== undefined ? c.a : c.first_hit); }
  function clipEnd(c) { return c.end !== undefined ? c.end : (c.b !== undefined ? c.b : c.last_hit); }

  function goToClip(matchId, start) {
    navigateToMatch(matchId);
    if (start === undefined || start === null) return;
    setTimeout(function () { seekTo(Number(start)); }, 700);
  }

  async function loadHighlightsPage() {
    var empty = $("allHighlightsEmpty");
    var list = $("allHighlightsList");
    if (!list) return;
    list.innerHTML = "";
    var data;
    try {
      data = await apiGet("/api/highlights");
    } catch (err) {
      if (empty) { empty.hidden = false; empty.textContent = "Could not load highlights: " + err.message; }
      return;
    }
    var total = (data && data.total_clips) || 0;
    if (empty) empty.hidden = total !== 0 || ((data.matches || []).length !== 0 && (data.total_reel_clips || 0) !== 0);
    if (total === 0 && (data.total_reel_clips || 0) === 0) {
      if (empty) { empty.hidden = false; empty.textContent = "No highlights yet — analyze a match first."; }
      return;
    }
    (data.matches || []).forEach(function (m) {
      if (!m.clips || m.clips.length === 0) return;
      var panel = document.createElement("section");
      panel.className = "panel";
      var h = document.createElement("h2");
      h.textContent = m.name || m.match_id;
      panel.appendChild(h);
      if (m.reel_clips) {
        var rp = document.createElement("p");
        rp.className = "muted";
        rp.textContent = "Reel plan: " + m.reel_clips + " clips planned.";
        panel.appendChild(rp);
      }
      var ul = document.createElement("ul");
      ul.className = "highlights-list";
      m.clips.forEach(function (c) {
        var li = document.createElement("li");
        var start = clipStart(c);
        var end = clipEnd(c);
        li.innerHTML =
          '<span class="point-body"><strong>' + esc(clipTitle(c)) + "</strong>" +
          (c.reason ? '<br><span class="muted">' + esc(c.reason) + "</span>" : "") +
          "</span><span class=\"point-times\">" + esc(fmtTime(start)) +
          ((end !== undefined && end !== null) ? " – " + esc(fmtTime(end)) : "") + "</span>";
        li.style.cursor = "pointer";
        li.addEventListener("click", function () { goToClip(m.match_id, start); });
        ul.appendChild(li);
      });
      panel.appendChild(ul);
      list.appendChild(panel);
    });
  }

  function fixOptionLabel(value) {
    var labels = { A: "A won", B: "B won", skip: "Skip / unsure", none: "No bounce", ok: "Score OK", wrong: "Score wrong" };
    return labels[value] || String(value);
  }

  /* ---------- Trainer page: fix queue (correction mode) ---------- */

  async function loadTrainerFixQueue() {
    var empty = $("trainerEmpty");
    var list = $("trainerList");
    if (!list) return;
    list.innerHTML = "";
    setStatus($("trainerStatus"), "", "info");
    var data;
    try {
      data = await apiGet("/api/trainer-queue");
    } catch (err) {
      if (empty) { empty.hidden = false; empty.textContent = "Could not load the fix queue: " + err.message; }
      return;
    }
    var items = (data && data.items) || [];
    if (empty) empty.hidden = items.length !== 0;
    items.forEach(function (item) {
      var panel = document.createElement("section");
      panel.className = "panel queue-card";
      var prompt = document.createElement("p");
      prompt.textContent = item.prompt || item.question || item.text || item.message ||
        ("Point " + (item.point !== undefined ? item.point : "?") + " needs a second look.");
      panel.appendChild(prompt);
      var meta = document.createElement("p");
      meta.className = "muted mono";
      var bits = [];
      if (item.match_name) bits.push(String(item.match_name));
      if (item.point !== undefined && item.point !== null) bits.push("point " + item.point);
      if (item.kind) bits.push(String(item.kind));
      if (item.confidence !== undefined && item.confidence !== null) bits.push(Math.round(Number(item.confidence) * 100) + "% confidence");
      meta.textContent = bits.join(" · ");
      panel.appendChild(meta);
      var opts = document.createElement("div");
      opts.className = "queue-options";
      var options = item.options || item.choices || null;
      if (!options || options.length === 0) {
        options = defaultFixOptions(item.kind);
      }
      if (options.length === 0) {
        var note = document.createElement("p");
        note.className = "muted";
        note.textContent = "This fix needs the match review — open the match below.";
        panel.appendChild(note);
      }
      options.forEach(function (opt) {
        var value = (opt && typeof opt === "object") ? (opt.value !== undefined ? opt.value : opt.label) : opt;
        var label = (opt && typeof opt === "object") ? (opt.label || opt.value) : fixOptionLabel(opt);
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "btn btn-secondary";
        btn.textContent = label;
        btn.addEventListener("click", function () { submitTrainerFix(item, value); });
        opts.appendChild(btn);
      });
      panel.appendChild(opts);
      var viewBtn = document.createElement("button");
      viewBtn.type = "button";
      viewBtn.className = "btn btn-ghost";
      viewBtn.textContent = "Open match";
      viewBtn.addEventListener("click", function () { navigateToMatch(item.match_id); });
      panel.appendChild(viewBtn);
      list.appendChild(panel);
    });
  }

  async function submitTrainerFix(item, value) {
    if (!item.match_id) return;
    var correction = {
      item_id: item.id !== undefined ? item.id : (item.item_id !== undefined ? item.item_id : null),
      kind: item.kind || "point_winner",
      point: item.point !== undefined ? item.point : (item.point_idx !== undefined ? item.point_idx : null),
      value: value,
    };
    setStatus($("trainerStatus"), "Sending correction…", "info");
    try {
      await apiPostJson(
        "/api/matches/" + encodeURIComponent(item.match_id) + "/reinfer",
        { corrections: [correction] }
      );
      setStatus($("trainerStatus"), "Correction applied — result updated.", "ok");
      await loadTrainerFixQueue();
      if (state.matchId === item.match_id) await loadMatchDetail();
    } catch (err) {
      setStatus($("trainerStatus"), "Correction failed: " + err.message, "error");
    }
  }

  /* ---------- Trainer page: mode switch ---------- */

  var trainerMode = "label";
  var trainerLabelsLoaded = false;

  function loadTrainerPage() {
    applyTrainerMode();
    if (trainerMode === "fix") {
      loadTrainerFixQueue();
    } else if (!trainerLabelsLoaded) {
      loadTrainerLabels();
    } else {
      renderTrainerStage();
      renderTrainerQueue();
      updateTrainerProgress();
    }
  }

  function applyTrainerMode() {
    var labelBtn = $("trainerModeLabelBtn");
    var fixBtn = $("trainerModeFixBtn");
    var labelWrap = $("trainerLabelWrap");
    var fixWrap = $("trainerFixWrap");
    if (labelBtn) labelBtn.setAttribute("aria-pressed", trainerMode === "label" ? "true" : "false");
    if (fixBtn) fixBtn.setAttribute("aria-pressed", trainerMode === "fix" ? "true" : "false");
    if (labelWrap) labelWrap.hidden = trainerMode !== "label";
    if (fixWrap) fixWrap.hidden = trainerMode !== "fix";
    if (trainerMode !== "label") pauseTrainerVideo();
  }

  function setTrainerMode(mode) {
    if (mode !== "label" && mode !== "fix") return;
    trainerMode = mode;
    loadTrainerPage();
  }

  function initTrainer() {
    var labelBtn = $("trainerModeLabelBtn");
    if (labelBtn) labelBtn.addEventListener("click", function () { setTrainerMode("label"); });
    var fixBtn = $("trainerModeFixBtn");
    if (fixBtn) fixBtn.addEventListener("click", function () { setTrainerMode("fix"); });
    var callA = $("trainerCallA");
    if (callA) callA.addEventListener("click", function () { callTrainerWinner("A"); });
    var callB = $("trainerCallB");
    if (callB) callB.addEventListener("click", function () { callTrainerWinner("B"); });
    var sugg = $("trainerSuggestion");
    if (sugg) sugg.addEventListener("click", acceptTrainerSuggestion);
    var skip = $("trainerSkipBtn");
    if (skip) skip.addEventListener("click", skipTrainerPoint);
    var replay = $("trainerReplayBtn");
    if (replay) replay.addEventListener("click", playTrainerClip);
    var fav = $("trainerFavBtn");
    if (fav) fav.addEventListener("click", toggleTrainerFavourite);
    var prev = $("trainerPrevBtn");
    if (prev) prev.addEventListener("click", function () { stepTrainer(-1); });
    var next = $("trainerNextBtn");
    if (next) next.addEventListener("click", function () { stepTrainer(1); });
    var video = $("trainerVideo");
    if (video) video.addEventListener("timeupdate", function () {
      if (tq.clipEnd !== null && video.currentTime >= tq.clipEnd) {
        video.pause();
        tq.clipEnd = null;
      }
    });
    document.addEventListener("keydown", trainerKeydown);
  }

  function pauseTrainerVideo() {
    var video = $("trainerVideo");
    if (video && !video.paused) video.pause();
  }

  function trainerKeydown(e) {
    if (current !== "trainer" || trainerMode !== "label") return;
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (isEditingTarget(e.target)) return;
    var tag = e.target && e.target.tagName;
    var key = e.key;
    if ((key === " " || key === "Enter") && tag === "BUTTON") return;
    if (key === " " || key === "Spacebar") {
      e.preventDefault();
      var video = $("trainerVideo");
      if (video) {
        if (video.paused) { var pr = video.play(); if (pr && pr.catch) pr.catch(function () {}); }
        else video.pause();
      }
      return;
    }
    var k = key && key.length === 1 ? key.toLowerCase() : key;
    if (k === "a") callTrainerWinner("A");
    else if (k === "b") callTrainerWinner("B");
    else if (key === "Enter") acceptTrainerSuggestion();
    else if (k === "s") skipTrainerPoint();
    else if (k === "r") playTrainerClip();
    else if (k === "f") toggleTrainerFavourite();
    else if (k === "n") stepTrainer(1);
    else if (k === "p") stepTrainer(-1);
  }

  /* ---------- Trainer: call-the-point labeling ----------
     One point at a time across every analyzed match: the clip plays,
     the human taps the winner, the label saves through the existing
     POST /labels endpoint (ocv.point_labels.v1) and the next point
     rolls in. Points the engine could not call come first. */

  var tq = {
    entries: {},       // matchId -> { summary, points, labels, detail, timeline }
    order: [],         // matchIds with points, in queue order
    items: [],         // [{ matchId, idx }] — session queue, unsure first per match
    loadErrors: [],    // entries whose saved labels could not be read (kept out of the queue)
    pos: -1,
    clipEnd: null,
    saving: false,
    videoMatchId: null,
    showToken: 0,
  };

  function enginePointStart(p) {
    var v = p ? (p.start !== undefined && p.start !== null ? p.start : p.first_hit) : null;
    return v === undefined || v === null ? null : Number(v);
  }

  function enginePointEnd(p) {
    var v = p ? (p.end !== undefined && p.end !== null ? p.end : p.last_hit) : null;
    return v === undefined || v === null ? null : Number(v);
  }

  function trainerClipBounds(entry, idx) {
    var p = entry.points[idx] || {};
    var lp = entry.labels && entry.labels.points ? entry.labels.points[idx] : null;
    var start = lp && lp.start !== null && lp.start !== undefined ? Number(lp.start) : enginePointStart(p);
    var end = lp && lp.end !== null && lp.end !== undefined ? Number(lp.end) : enginePointEnd(p);
    return { start: start, end: end };
  }

  function trainerLabelPoint(points, idx) {
    var p = points[idx] || {};
    return {
      idx: idx,
      start: enginePointStart(p),
      end: enginePointEnd(p),
      kind: "point",
      winner: p.winner !== undefined && p.winner !== null ? p.winner : null,
      winner_src: null,
      server: null,
      side: null,
      score_before: null,
      notes: "",
      favorite: !!p.favorite,
      fav_seen: false,
    };
  }

  function buildTrainerLabels(summary, points) {
    var teams = (summary && summary.teams) || ["A", "B"];
    return {
      schema: "ocv.point_labels.v1",
      video: {
        name: (summary && summary.video_name) || "",
        duration: summary && summary.duration !== undefined ? summary.duration : null,
      },
      match: { teams: [String(teams[0] || "A"), String(teams[1] || "B")], first_server: "A" },
      points: points.map(function (p, i) { return trainerLabelPoint(points, i); }),
      decoded: {},
      labeler: {},
    };
  }

  async function loadTrainerEntry(summary) {
    var id = summary.id;
    var points;
    try {
      var data = await apiGet("/api/matches/" + encodeURIComponent(id) + "/points");
      points = data && Array.isArray(data.points) ? data.points : [];
    } catch (err) { return null; }
    if (!points.length) return null;
    var labels = null;
    try {
      labels = await apiGet("/api/matches/" + encodeURIComponent(id) + "/labels");
      if (!labels || !Array.isArray(labels.points)) {
        // A stored document that does not parse as a labels doc: never
        // invent a replacement for it — the next save would silently
        // erase the real labels. Keep the match out of the queue.
        return { summary: summary, points: points, labels: null, labelsError: true, detail: null, timeline: null };
      }
    } catch (err) {
      if (err && err.status === 404) {
        // The server reports no saved labels for this match, so starting
        // a fresh document from the detected points is the intended flow.
        labels = buildTrainerLabels(summary, points);
      } else {
        // A failed read (network error, 500, …) must not be mistaken for
        // "no labels yet": synthesized defaults here would let the next
        // save overwrite labels that really are on the server.
        return { summary: summary, points: points, labels: null, labelsError: true, detail: null, timeline: null };
      }
    }
    points.forEach(function (p, i) {
      if (!labels.points[i]) labels.points[i] = trainerLabelPoint(points, i);
    });
    return { summary: summary, points: points, labels: labels, dirtyPoints: {}, detail: null, timeline: null };
  }

  async function loadTrainerLabels() {
    setStatus($("trainerLabelStatus"), "Loading points to label…", "info");
    var matches;
    try {
      matches = await apiGet("/api/matches");
    } catch (err) {
      setStatus($("trainerLabelStatus"), "Could not load matches: " + err.message, "error");
      return;
    }
    tq.entries = {}; tq.order = []; tq.items = []; tq.loadErrors = [];
    var summaries = (Array.isArray(matches) ? matches : []).filter(function (m) { return (m.n_points || 0) > 0; });
    for (var s = 0; s < summaries.length; s++) {
      var entry = await loadTrainerEntry(summaries[s]);
      if (!entry) continue;
      if (entry.labelsError) { tq.loadErrors.push(entry); continue; }
      tq.entries[summaries[s].id] = entry;
      tq.order.push(summaries[s].id);
      var unsure = [], suggested = [];
      entry.points.forEach(function (p, i) {
        var lp = entry.labels.points[i];
        if (lp && lp.winner_src === "user") return;
        if (!p.winner) unsure.push(i); else suggested.push(i);
      });
      var mid = summaries[s].id;
      unsure.concat(suggested).forEach(function (i) { tq.items.push({ matchId: mid, idx: i }); });
    }
    trainerLabelsLoaded = true;
    tq.pos = tq.items.length ? 0 : -1;
    renderTrainerStats();
    renderTrainerQueue();
    updateTrainerProgress();
    if (tq.loadErrors.length) {
      var failedNames = tq.loadErrors.map(function (e) {
        return (e.summary && (e.summary.name || e.summary.video_name)) || e.summary.id;
      }).join(", ");
      setStatus($("trainerLabelStatus"),
        "Could not load saved labels for " + failedNames +
        " — left out of the queue so nothing gets overwritten. Reload the Trainer to retry.",
        "error");
    } else {
      setStatus($("trainerLabelStatus"), "", "info");
    }
    showTrainerItem(tq.pos, true);
  }

  function trainerTotals() {
    var total = 0, labelled = 0;
    tq.order.forEach(function (id) {
      var entry = tq.entries[id];
      if (!entry) return;
      total += entry.points.length;
      entry.points.forEach(function (p, i) {
        var lp = entry.labels.points[i];
        if (lp && lp.winner_src === "user") labelled++;
      });
    });
    return { total: total, labelled: labelled, toGo: total - labelled, matches: tq.order.length };
  }

  function renderTrainerStats() {
    var t = trainerTotals();
    var grid = $("trainerStats");
    if (grid) grid.hidden = t.total === 0;
    if ($("trainerStatLabelled")) $("trainerStatLabelled").textContent = String(t.labelled);
    if ($("trainerStatToGo")) $("trainerStatToGo").textContent = String(t.toGo);
    if ($("trainerStatMatches")) $("trainerStatMatches").textContent = String(t.matches);
  }

  function updateTrainerProgress() {
    var t = trainerTotals();
    var hero = $("trainerProgress");
    if (hero) hero.textContent = t.total > 0 ? "— " + t.labelled + " of " + t.total + " points reviewed" : "";
    var bar = $("trainerProgressBar");
    var pct = t.total > 0 ? Math.round((t.labelled / t.total) * 100) : 0;
    if (bar) { bar.max = 100; bar.value = pct; bar.textContent = pct + "%"; }
    var text = $("trainerProgressText");
    if (text) text.textContent = t.total > 0 ? t.labelled + " labelled · " + t.toGo + " to go" : "";
    renderTrainerStats();
  }

  function trainerTeamName(entry, id) {
    if (!id) return "";
    if (entry) {
      var result = entry.detail && entry.detail.result;
      var players = result && result.players;
      if (Array.isArray(players)) {
        for (var i = 0; i < players.length; i++) {
          if (players[i] && players[i].id === id && players[i].team) return String(players[i].team);
        }
      }
      var teamLists = [
        result && result.meta && result.meta.teams,
        entry.labels && entry.labels.match && entry.labels.match.teams,
        entry.summary && entry.summary.teams,
      ];
      for (var j = 0; j < teamLists.length; j++) {
        var teams = teamLists[j];
        if (Array.isArray(teams) && teams.length) {
          if (id === "A") return String(teams[0] || "A");
          if (id === "B") return String(teams[1] || "B");
        }
      }
    }
    return String(id);
  }

  function trainerScoreText(st) {
    if (!st) return "";
    if (typeof fmtScoreState === "function") {
      try {
        var f = fmtScoreState(st);
        if (f && f.call && f.call !== "–") return String(f.call);
      } catch (err) { /* fall back to the raw call */ }
    }
    return st.call ? String(st.call) : "";
  }

  function trainerConfidence(p) {
    if (!p || p.winner_confidence === null || p.winner_confidence === undefined) return "";
    if (typeof fmtPct === "function") return fmtPct(p.winner_confidence);
    return Math.round(Number(p.winner_confidence) * 100) + "%";
  }

  function currentTrainerItem() {
    if (tq.pos < 0 || tq.pos >= tq.items.length) return null;
    var item = tq.items[tq.pos];
    var entry = tq.entries[item.matchId];
    if (!entry) return null;
    return { item: item, entry: entry, point: entry.points[item.idx] || {}, label: entry.labels.points[item.idx] || null };
  }

  function trainerItemCalled(item) {
    var entry = tq.entries[item.matchId];
    var lp = entry && entry.labels.points[item.idx];
    return !!(lp && lp.winner_src === "user");
  }

  async function showTrainerItem(pos, autoplay) {
    var stage = $("trainerStage");
    var empty = $("trainerLabelEmpty");
    if (pos < 0 || pos >= tq.items.length) {
      tq.pos = -1;
      if (stage) stage.hidden = true;
      renderTrainerEmpty();
      return;
    }
    tq.pos = pos;
    var item = tq.items[pos];
    var entry = tq.entries[item.matchId];
    var token = ++tq.showToken;
    if (entry && !entry.detail) {
      try {
        entry.detail = await apiGet("/api/matches/" + encodeURIComponent(item.matchId));
      } catch (err) { entry.detail = {}; }
      entry.timeline = (entry.detail && entry.detail.result && entry.detail.result.score_timeline) || [];
      if (token !== tq.showToken) return;
    }
    if (empty) empty.hidden = true;
    if (stage) stage.hidden = false;
    renderTrainerStage();
    renderTrainerQueue();
    if (autoplay) playTrainerClip();
  }

  function renderTrainerEmpty() {
    var empty = $("trainerLabelEmpty");
    if (!empty) return;
    var total = trainerTotals().total;
    empty.hidden = false;
    if (total === 0 && tq.loadErrors.length) {
      $("trainerLabelEmptyTitle").textContent = "Saved labels could not be loaded";
      $("trainerLabelEmptyText").textContent = "One or more matches were left out of the queue because their saved labels could not be read — nothing was overwritten. Reload the Trainer to retry.";
      return;
    }
    $("trainerLabelEmptyTitle").textContent = total > 0 ? "All caught up" : "No points to label yet";
    $("trainerLabelEmptyText").textContent = total > 0
      ? "Every point across your analyzed matches has a call. Analyze another match to keep going."
      : "Analyze a match and its points land here, ready to call.";
  }

  function renderTrainerStage() {
    var cur = currentTrainerItem();
    if (!cur) return;
    var entry = cur.entry, idx = cur.item.idx, p = cur.point, lp = cur.label || {};
    $("trainerPointLabel").textContent = "Point " + (idx + 1);
    var matchName = (entry.detail && entry.detail.name) || entry.summary.name || entry.summary.id;
    $("trainerPointSub").textContent = matchName + " · " + (tq.pos + 1) + " of " + tq.items.length + " to call";
    var row = entry.timeline && entry.timeline[idx] ? entry.timeline[idx] : null;
    var scoreText = "";
    if (lp.score_before !== null && lp.score_before !== undefined && lp.score_before !== "") {
      scoreText = typeof lp.score_before === "object" ? (lp.score_before.call || "") : String(lp.score_before);
    }
    if (!scoreText && row && row.before) scoreText = trainerScoreText(row.before);
    var scoreChip = $("trainerCtxScore");
    if (scoreChip) {
      scoreChip.hidden = !scoreText;
      scoreChip.textContent = scoreText ? "Score " + scoreText : "";
    }
    var serverId = lp.server || (row && row.before && row.before.server) || p.server || null;
    var serverChip = $("trainerCtxServer");
    if (serverChip) {
      serverChip.hidden = !serverId;
      serverChip.textContent = serverId ? trainerTeamName(entry, serverId) + " to serve" : "";
    }
    var bounds = trainerClipBounds(entry, idx);
    var timeChip = $("trainerCtxTime");
    if (timeChip) {
      timeChip.hidden = bounds.start === null;
      timeChip.textContent = bounds.start !== null
        ? fmtTime(bounds.start) + (bounds.end !== null ? " – " + fmtTime(bounds.end) : "")
        : "";
    }
    var sugg = $("trainerSuggestion");
    var hasSuggestion = !!p.winner && lp.winner_src !== "user";
    if (sugg) {
      sugg.hidden = !hasSuggestion;
      sugg.disabled = tq.saving;
      if (hasSuggestion) {
        var conf = trainerConfidence(p);
        sugg.textContent = "OCV thinks " + trainerTeamName(entry, p.winner) + " won" +
          (conf ? " (" + conf + ")" : "") + " — accept";
      }
    }
    $("trainerCallAName").textContent = trainerTeamName(entry, "A");
    $("trainerCallBName").textContent = trainerTeamName(entry, "B");
    var callA = $("trainerCallA"), callB = $("trainerCallB");
    callA.setAttribute("aria-pressed", lp.winner === "A" ? "true" : "false");
    callB.setAttribute("aria-pressed", lp.winner === "B" ? "true" : "false");
    callA.disabled = tq.saving;
    callB.disabled = tq.saving;
    var fav = $("trainerFavBtn");
    fav.setAttribute("aria-pressed", lp.favorite ? "true" : "false");
    fav.textContent = (lp.favorite ? "★" : "☆") + " Favourite (F)";
    var video = $("trainerVideo");
    if (video && tq.videoMatchId !== cur.item.matchId) {
      tq.videoMatchId = cur.item.matchId;
      video.src = "/api/matches/" + encodeURIComponent(cur.item.matchId) + "/video";
    }
    updateTrainerProgress();
  }

  function playTrainerClip() {
    var cur = currentTrainerItem();
    var video = $("trainerVideo");
    if (!cur || !video) return;
    var bounds = trainerClipBounds(cur.entry, cur.item.idx);
    if (bounds.start === null) return;
    tq.clipEnd = bounds.end !== null ? bounds.end + 0.4 : null;
    try { video.currentTime = bounds.start; } catch (err) { /* metadata not loaded yet */ }
    var played = video.play();
    if (played && played.catch) played.catch(function () {});
  }

  async function persistTrainerLabels(entry) {
    var statusEl = $("trainerLabelStatus");
    if (!entry || entry.labelsError || !entry.labels) {
      setStatus(statusEl,
        "This match's saved labels could not be loaded, so saving is disabled for it — reload the Trainer to retry.", "error");
      return false;
    }
    var path = "/api/matches/" + encodeURIComponent(entry.summary.id) + "/labels";
    // Re-read the server's current document before saving. The cached
    // copy goes stale whenever labels are saved elsewhere (e.g. Match
    // Review) after this page loaded, and posting it would silently
    // revert those edits. Merge only the fields the Trainer owns
    // (winner call, winner source, favourite) for the points it changed
    // onto the fresh document; everything else keeps the server's values.
    var fresh = null;
    try {
      fresh = await apiGet(path);
    } catch (err) {
      if (err && err.status === 404) {
        fresh = null; // nothing saved yet — post our document as-is
      } else {
        setStatus(statusEl,
          "Save failed: could not re-check the saved labels (" + err.message + ") — nothing was overwritten; tap the winner again to retry.", "error");
        return false;
      }
    }
    var doc = entry.labels;
    if (fresh !== null) {
      if (!fresh || !Array.isArray(fresh.points)) {
        setStatus(statusEl,
          "Save failed: the saved labels for this match could not be read back — nothing was overwritten. Reload the Trainer and try again.", "error");
        return false;
      }
      doc = fresh;
      Object.keys(entry.dirtyPoints || {}).forEach(function (k) {
        var i = Number(k);
        var mine = entry.labels.points[i];
        if (!mine) return;
        var cur = doc.points[i];
        if (cur) {
          cur.winner = mine.winner;
          cur.winner_src = mine.winner_src;
          cur.favorite = mine.favorite;
        } else {
          doc.points[i] = mine;
        }
      });
    }
    try {
      await apiPostJson(path, doc);
    } catch (err) {
      setStatus(statusEl,
        "Save failed: " + err.message + " — your call is still on screen; tap the winner again to retry.", "error");
      return false;
    }
    entry.labels = doc;
    entry.dirtyPoints = {};
    return true;
  }

  async function callTrainerWinner(winner) {
    var cur = currentTrainerItem();
    if (!cur || !cur.label || tq.saving) return;
    cur.label.winner = winner;
    cur.label.winner_src = "user";
    cur.point.winner = winner;
    cur.entry.dirtyPoints[cur.item.idx] = true;
    tq.saving = true;
    renderTrainerStage();
    var ok = await persistTrainerLabels(cur.entry);
    tq.saving = false;
    if (!ok) { renderTrainerStage(); return; }
    setStatus($("trainerLabelStatus"),
      "Point " + (cur.item.idx + 1) + " called for " + trainerTeamName(cur.entry, winner) + " — saved.", "ok");
    updateTrainerProgress();
    renderTrainerQueue();
    var next = -1, i;
    for (i = tq.pos + 1; i < tq.items.length && next === -1; i++) {
      if (!trainerItemCalled(tq.items[i])) next = i;
    }
    if (next === -1) {
      for (i = 0; i < tq.pos && next === -1; i++) {
        if (!trainerItemCalled(tq.items[i])) next = i;
      }
    }
    if (next !== -1) showTrainerItem(next, true);
    else showTrainerItem(-1, false);
  }

  function acceptTrainerSuggestion() {
    var cur = currentTrainerItem();
    if (!cur || !cur.point.winner) return;
    if (cur.label && cur.label.winner_src === "user") return;
    callTrainerWinner(cur.point.winner);
  }

  function skipTrainerPoint() {
    if (tq.pos < 0) return;
    if (tq.pos + 1 < tq.items.length) showTrainerItem(tq.pos + 1, true);
    else setStatus($("trainerLabelStatus"), "Last point in the queue — press P to go back, or call this one.", "info");
  }

  function stepTrainer(delta) {
    if (tq.pos < 0) {
      if (tq.items.length) showTrainerItem(0, true);
      return;
    }
    var next = tq.pos + delta;
    if (next < 0 || next >= tq.items.length) return;
    showTrainerItem(next, true);
  }

  async function toggleTrainerFavourite() {
    var cur = currentTrainerItem();
    if (!cur || !cur.label || tq.saving) return;
    cur.label.favorite = !cur.label.favorite;
    cur.point.favorite = cur.label.favorite;
    cur.entry.dirtyPoints[cur.item.idx] = true;
    tq.saving = true;
    renderTrainerStage();
    var ok = await persistTrainerLabels(cur.entry);
    tq.saving = false;
    if (ok) {
      setStatus($("trainerLabelStatus"),
        cur.label.favorite ? "Marked as a favourite — saved." : "Favourite removed — saved.", "ok");
    }
    renderTrainerStage();
    renderTrainerQueue();
  }

  function renderTrainerQueue() {
    var panel = $("trainerQueuePanel");
    var list = $("trainerQueueList");
    if (!panel || !list) return;
    panel.hidden = tq.items.length === 0;
    list.innerHTML = "";
    tq.items.forEach(function (item, pos) {
      var entry = tq.entries[item.matchId];
      if (!entry) return;
      var p = entry.points[item.idx] || {};
      var lp = entry.labels.points[item.idx] || {};
      var bounds = trainerClipBounds(entry, item.idx);
      var li = document.createElement("li");
      li.setAttribute("aria-current", pos === tq.pos ? "true" : "false");
      var stateHtml;
      if (lp.winner_src === "user") {
        stateHtml = '<span class="badge" data-tone="success">You called ' + esc(trainerTeamName(entry, lp.winner)) + "</span>";
      } else if (p.winner) {
        var conf = trainerConfidence(p);
        stateHtml = '<span class="badge" data-tone="accent">OCV: ' + esc(trainerTeamName(entry, p.winner)) +
          (conf ? " " + esc(conf) : "") + "</span>";
      } else {
        stateHtml = '<span class="badge" data-tone="warn">Unsure — needs a call</span>';
      }
      li.innerHTML =
        '<span class="point-num">#' + (item.idx + 1) + "</span>" +
        '<span class="point-body"><strong>' + esc((entry.summary && entry.summary.name) || item.matchId) + "</strong>" +
        (lp.favorite ? ' <span class="fav-star" title="Favourite">★</span>' : "") +
        "<br>" + stateHtml + "</span>" +
        '<span class="point-times">' + (bounds.start !== null ? esc(fmtTime(bounds.start)) : "") + "</span>";
      li.addEventListener("click", function () { showTrainerItem(pos, true); });
      list.appendChild(li);
    });
  }

  /* ---------- Skills page ---------- */

  function statTile(label, value, sub) {
    var tile = document.createElement("div");
    tile.className = "stat-tile";
    var v = document.createElement("div");
    v.className = "stat-value";
    v.textContent = value;
    var l = document.createElement("div");
    l.className = "stat-label";
    l.textContent = label;
    tile.appendChild(v);
    tile.appendChild(l);
    if (sub) {
      var s = document.createElement("div");
      s.className = "muted";
      s.textContent = sub;
      tile.appendChild(s);
    }
    return tile;
  }

  async function loadSkillsPage() {
    var empty = $("skillsEmpty");
    var grid = $("skillsGrid");
    var panel = $("skillsPerMatchPanel");
    var body = $("skillsTableBody");
    var source = $("skillsSource");
    if (!grid) return;
    grid.innerHTML = "";
    if (body) body.innerHTML = "";
    var data;
    try {
      data = await apiGet("/api/skills");
    } catch (err) {
      if (empty) { empty.hidden = false; empty.textContent = "Could not load skills: " + err.message; }
      return;
    }
    var analyzed = (data && data.matches_analyzed) || 0;
    if (empty) empty.hidden = analyzed !== 0;
    if (grid) grid.hidden = analyzed === 0;
    if (panel) panel.hidden = analyzed === 0;
    if (analyzed === 0) return;
    var winners = data.winners || { A: 0, B: 0, unsure: 0 };
    var verifiedPct = data.timeline_points
      ? Math.round((data.verified_points / data.timeline_points) * 100) + "%"
      : "—";
    grid.appendChild(statTile("Matches analyzed", String(analyzed), ""));
    grid.appendChild(statTile("Points analyzed", String(data.total_points || 0), ""));
    grid.appendChild(statTile("Points won — A", String(winners.A || 0), ""));
    grid.appendChild(statTile("Points won — B", String(winners.B || 0), ""));
    grid.appendChild(statTile("Unsure winners", String(winners.unsure || 0), "points with no winner yet"));
    grid.appendChild(statTile("Favourites", String(data.favorites || 0), ""));
    grid.appendChild(statTile("Verified score points", verifiedPct, (data.verified_points || 0) + " of " + (data.timeline_points || 0)));
    grid.appendChild(statTile("Longest rally", data.longest_rally_hits !== null && data.longest_rally_hits !== undefined ? String(data.longest_rally_hits) + " hits" : "—",
      data.longest_rally_seconds !== null && data.longest_rally_seconds !== undefined ? fmtTime(data.longest_rally_seconds) : ""));
    grid.appendChild(statTile("Uncertain calls left", String(data.uncertain_remaining || 0), "fix queue across matches"));
    grid.appendChild(statTile("Labels confirmed", String(data.labels_confirmed || 0), "reviewed points saved"));
    (data.per_match || []).forEach(function (m) {
      var tr = document.createElement("tr");
      tr.innerHTML =
        "<td>" + esc(m.name || m.match_id) + "</td>" +
        "<td class=\"num\">" + esc(m.points) + "</td>" +
        "<td class=\"num\">" + esc(m.winners.A) + "</td>" +
        "<td class=\"num\">" + esc(m.winners.B) + "</td>" +
        "<td class=\"num\">" + esc(m.winners.unsure) + "</td>" +
        "<td class=\"num\">" + esc(m.favorites) + "</td>" +
        "<td class=\"num\">" + esc(m.verified) + " / " + esc(m.timeline_points) + "</td>" +
        "<td class=\"num\">" + esc(m.longest_rally_hits !== null && m.longest_rally_hits !== undefined ? m.longest_rally_hits + " hits" : "—") + "</td>";
      tr.style.cursor = "pointer";
      tr.addEventListener("click", function () { navigateToMatch(m.match_id); });
      body.appendChild(tr);
    });
    if (source) {
      source.textContent = "Measured from: " + (data.measured_from || []).join("; ") +
        ". Not shown (not measured yet): " + (data.not_measured || []).join(", ") + ".";
    }
  }

  /* ---------- Settings page ---------- */

  async function loadSettingsPage() {
    var list = $("settingsList");
    if (!list) return;
    var data;
    try {
      data = await apiGet("/api/status");
    } catch (err) {
      list.innerHTML = "";
      var dt = document.createElement("dt");
      dt.textContent = "Server";
      var dd = document.createElement("dd");
      dd.textContent = "Could not reach the local server: " + err.message;
      list.appendChild(dt);
      list.appendChild(dd);
      return;
    }
    var rows = [
      ["Server", (data.ok ? "online" : "unexpected response") + " — http://127.0.0.1 (local only)"],
      ["Data folder", data.data_dir || "—"],
      ["Engine", data.engine || "—"],
      ["Matches", String(data.matches !== undefined ? data.matches : "—")],
      ["AI assistant", data.ai ? ((data.ai.enabled ? "enabled" : "off") + (data.ai.reason ? " — " + data.ai.reason : "")) : "—"],
    ];
    list.innerHTML = "";
    rows.forEach(function (row) {
      var dt = document.createElement("dt");
      dt.textContent = row[0];
      var dd = document.createElement("dd");
      dd.textContent = row[1];
      list.appendChild(dt);
      list.appendChild(dd);
    });
  }

  return {
    initRouter: initRouter,
    route: route,
    showPage: showPage,
    currentPage: currentPage,
    isMatchPageActive: isMatchPageActive,
    updateNavMatch: updateNavMatch,
    openImportModal: openImportModal,
    closeImportModal: closeImportModal,
    renderMatchSummary: renderMatchSummary,
    loadHighlightsPage: loadHighlightsPage,
    loadTrainerPage: loadTrainerPage,
    loadSkillsPage: loadSkillsPage,
    loadSettingsPage: loadSettingsPage,
  };
})();
