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
    if (r.page === "library") loadMatches();
    if (r.page === "highlights") loadHighlightsPage();
    if (r.page === "trainer") loadTrainerPage();
    if (r.page === "skills") loadSkillsPage();
    if (r.page === "settings") loadSettingsPage();
  }

  function initRouter() {
    window.addEventListener("hashchange", route);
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

  /* ---------- Trainer page ---------- */

  async function loadTrainerPage() {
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
      await loadTrainerPage();
      if (state.matchId === item.match_id) await loadMatchDetail();
    } catch (err) {
      setStatus($("trainerStatus"), "Correction failed: " + err.message, "error");
    }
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
