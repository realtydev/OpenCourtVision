"""Warmup -> match transition.

Two detectors:
* `warmup_cutoff` (used by the main pipeline): find the warmup core (near-continuous hitting), then the first
  serve that opens a run of >= 4 straight match-spaced points (rally rhythm, ~20-25 s apart, the first after
  a reset pause), stepping back to a first-serve fault if present. A single slow/long rally is never a start
  on its own, so warmup rallies and practice serves cannot be mistaken for the first point.
* `estimate_match_start` (standalone CLI): rolling 5-minute rhythm table plus, optionally, the first cluster of
  spoken score callouts in a whisper transcript.

Confidence scale (0-1, on every result): 0.9+ means the start is a rally after a clear reset pause with rally
rhythm; ~0.7 means the first rally was slow but still rhythmic; ~0.45 means no rally had rally rhythm and the
least-bad candidate was taken; ~0.3 means no candidate rally was found at all and the warmup-core edge is
returned. The UI applies the coach bars to these numbers; the engine never invents a start it did not measure.
"""
import json
import os
import re
import subprocess
import tempfile

import numpy as np

from ..ffmpeg import default_font, ffmpeg_bin, fontfile_opt
from .audio import detect_hits, load_audio, loudness, time_groups

# Rally rhythm: a real rally has a median inter-hit gap of at most this (s). Practice serves are spaced 3-6 s
# apart, so a cluster at > 3.5 s median spacing is rejected as practice, not a rally.
RHYTHM_MED_IH_S = 2.5
# Second tier: a long rally (many hits) may legitimately be slower (moonballs, long points). Accept it, with a
# lower confidence, rather than skipping the first real points of the match.
SLOW_RALLY_MIN_HITS = 5
SLOW_RALLY_MED_IH_S = 3.5
RESET_PAUSE_S = 20.0
FAULT_LOOKBACK_S = 15.0
# Match-start run rule: the start opens >= RUN_POINTS straight points from the same server.
# Consecutive rallies with rally rhythm, starting RUN_SPACING_MIN_S..RUN_SPACING_MAX_S apart
# (a between-point pause of >= RUN_MIN_PAUSE_S after each short rally), the first after the
# reset pause that ends the warmup. Warmup rallies are near-continuous hitting (a few seconds
# between long rallies), so they can never open or extend a run; neither can practice serves.
RUN_POINTS = 4
RUN_MIN_PAUSE_S = 10.0
RUN_SPACING_MIN_S = 10.0
RUN_SPACING_MAX_S = 60.0
CHANGEOVER_GAP_S = 60.0
WARMUP_COVERAGE = 0.45
WARMUP_WINDOW_S = 120.0


def _coverage_windows(S, half):
    """(window start, coverage) for 2-minute windows stepped every 10 s over the first half of the recording."""
    rows = []
    for t0 in np.arange(0, half, 10):
        gs = [r for r in S if t0 <= r["t0"] < t0 + WARMUP_WINDOW_S and r["hits"] >= 2]
        cov = sum(min(r["t1"], t0 + WARMUP_WINDOW_S) - r["t0"] for r in gs) / WARMUP_WINDOW_S
        rows.append((float(t0), cov))
    return rows


def warmup_cutoff(R, override=None):
    """Match start = first serve after the continuous-hitting warmup ends.
    1) warmup core: the run of 2-min windows (first half of video) whose hit coverage >= 0.45 (near-continuous
       hitting). The core ends at the first reset pause (>= 20 s with no rally) after it: later high-coverage
       windows belong to the match (back-to-back early points), not to the warmup, so they must not drag the
       core -- and the start -- minutes late.
    2) after the core, the first serve that opens a run of >= 4 straight points from the same server:
       consecutive rallies (>= 3 hits) with rally rhythm (median inter-hit <= 2.5 s; the first may be a slow
       long rally, >= 5 hits at <= 3.5 s, at lower confidence), starting 10-60 s apart with a >= 10 s pause
       before each, the first after the reset pause. Practice serves are spaced 3-6 s apart and are rejected;
       warmup rallies are near-continuous (a few seconds between long rallies) and can neither open nor extend
       a run, so a single slow/long rally during warmup is never taken as the start.
    3) step back to a serve-only hit <= 15 s before it (first-serve fault), if any.
    Returns (start_s, evidence) where evidence carries a numeric `confidence` (0-1) and a `confidence_label`.
    Does not rely on changeover gaps (early games are often quick)."""
    if override is not None:
        return override, {"method": "override", "confidence": 1.0, "confidence_label": "high"}
    if not R:
        return 0.0, {"warmup_core_window_start_s": None, "confidence": 0.0, "confidence_label": "low",
                     "reason": "no rallies"}
    S = [r for r in R if r["amax"] >= 16]
    for i, r in enumerate(S):
        r["pb"] = r["t0"] - S[i - 1]["t1"] if i else r["t0"]
    half = R[-1]["t1"] / 2
    windows = _coverage_windows(S, half)
    high = [t0 for t0, cov in windows if cov >= WARMUP_COVERAGE]
    # First reset pause after the warmup began: the warmup core cannot extend past it.
    reset_t0 = None
    if high:
        first_high = high[0]
        for r in S:
            if r["t0"] > first_high and r["pb"] >= RESET_PAUSE_S:
                reset_t0 = r["t0"]
                break
    if reset_t0 is not None:
        core = max((t0 for t0 in high if t0 < reset_t0), default=None)
    else:
        core = None
        for t0, cov in windows:
            if cov >= WARMUP_COVERAGE:
                core = t0
            elif core is not None and t0 > core + 180:
                break  # warmup = the opening run of near-continuous hitting
    lo = core if core is not None else 0
    # Search floor: the first reset pause after the warmup began. A rally before it is warmup, however slow or
    # long -- the old floor (the core window start) let a warmup rally minutes before the match count as the
    # start when the warmup was sparse enough that no core was found, or when the window started early.
    floor_t = reset_t0 if reset_t0 is not None else lo

    def med_ih(r):
        d = np.diff(r["times"])
        return float(np.median(d)) if len(d) else 99

    def eff_pb(r):
        """Pause before this rally measured from the last multi-hit rally, ignoring a serve-only hit in between:
        a first-serve fault just before the first rally must not hide the reset pause that precedes it."""
        return r.get("pb_eff", r["pb"])

    for i, r in enumerate(S):
        prev_multi = [q for q in S[:i] if q["hits"] >= 2]
        r["pb_eff"] = r["t0"] - prev_multi[-1]["t1"] if prev_multi else r["t0"]

    def member_tier(r, first):
        """Rally-rhythm tier of a run member (None = not a point): 1 = rally rhythm, 2 = slow opening rally."""
        if r["hits"] < 3:
            return None
        if med_ih(r) <= RHYTHM_MED_IH_S:
            return 1
        if first and r["hits"] >= SLOW_RALLY_MIN_HITS and med_ih(r) <= SLOW_RALLY_MED_IH_S:
            return 2
        return None

    def find_run():
        """First run of >= RUN_POINTS consecutive rallies, each with rally rhythm, starting 10-60 s apart with
        a >= 10 s pause before each, the first after the reset pause. A serve-only hit between members is a
        first-serve fault, not a run breaker. Returns (members, tier, rejected) or (None, None, rejected)."""
        rejected = []
        for i, r0 in enumerate(S):
            if r0["t0"] < floor_t or r0["hits"] < 3:
                continue
            if core is not None:
                if eff_pb(r0) < RESET_PAUSE_S:
                    continue
            elif r0 is not S[0] and eff_pb(r0) < RUN_MIN_PAUSE_S:
                continue
            tier = member_tier(r0, first=True)
            if tier is None:
                rejected.append((round(r0["t0"], 1), f"median inter-hit {med_ih(r0):.1f}s (practice serves?)"))
                continue
            members = [r0]
            for j in range(i + 1, len(S)):
                rj = S[j]
                if rj["hits"] < 3:
                    continue  # serve-only hit between points: a first-serve fault, not a run breaker
                if not (RUN_SPACING_MIN_S <= rj["t0"] - members[-1]["t0"] <= RUN_SPACING_MAX_S):
                    break
                if eff_pb(rj) < RUN_MIN_PAUSE_S or member_tier(rj, first=False) is None:
                    break
                members.append(rj)
                if len(members) >= RUN_POINTS:
                    break
            if len(members) >= RUN_POINTS:
                return members, tier, rejected
        return None, None, rejected

    members, tier, rejected = find_run()
    start = why = None
    if members is not None:
        start, why = members[0]["t0"], members[0]
    elif core is None:
        # No warmup core was found: the recording starts with the match, so the first rally is the start.
        for r in S:
            if r["hits"] >= 3:
                start, why, tier = r["t0"], r, 0
                break
    if start is None and core is not None:
        # No run of match-spaced points was found: take the first rally after the reset pause anyway, at low
        # confidence, rather than dropping the opening points of the match.
        for r in S:
            if r["t0"] >= floor_t and r["hits"] >= 3 and eff_pb(r) >= RESET_PAUSE_S:
                start, why, tier = r["t0"], r, 3
                break
    if start is None:
        return lo, {"warmup_core_window_start_s": core, "confidence": 0.3, "confidence_label": "low",
                    "reason": "no rally after a reset pause", "rejected_before": rejected,
                    "reset_pause_s": reset_t0}
    stepped_back = False
    prev = [r for r in S if start - FAULT_LOOKBACK_S <= r["t0"] < start and r["hits"] == 1]
    if prev:
        start = prev[0]["t0"]
        stepped_back = True
    conf = {0: 0.7, 1: 0.9, 2: 0.7, 3: 0.45}[tier]
    if tier == 1 and eff_pb(why) >= 30:
        conf = 0.95
    label = "high" if conf >= 0.85 else ("medium" if conf >= 0.6 else "low")
    changeover = False
    if members is not None:
        nxt = next((r for r in S if r["t0"] > members[RUN_POINTS - 1]["t1"]), None)
        changeover = nxt is not None and nxt["t0"] - members[RUN_POINTS - 1]["t1"] >= CHANGEOVER_GAP_S
    ev = {"warmup_core_window_start_s": core, "first_rally_s": why["t0"], "pause_before_s": round(eff_pb(why), 1),
          "median_interhit_s": round(med_ih(why), 2), "hits": why["hits"], "rejected_before": rejected,
          "confidence": conf, "confidence_label": label, "tier": tier, "reset_pause_s": reset_t0,
          "stepped_back_to_fault": stepped_back,
          "run_points": len(members) if members is not None else 0,
          "run_spacing_s": [round(members[k + 1]["t0"] - members[k]["t0"], 1) for k in range(len(members) - 1)] if members else [],
          "changeover_after_game1": changeover}
    return start, ev


def rhythm(groups, dur, win):
    """Per 30 s step, over the following `win` seconds: hit-coverage fraction, median pause, longest rally."""
    rows = []
    for t0 in np.arange(0, max(dur - win, 1), 30):
        gs = [g for g in groups if t0 <= g[0] < t0 + win]
        if len(gs) < 3:
            rows.append((t0, 0, 0, 0, len(gs)))
            continue
        cover = sum(g[-1] - g[0] for g in gs) / win
        pauses = [b[0] - a[-1] for a, b in zip(gs, gs[1:])]
        rows.append((t0, cover, float(np.median(pauses)), max(g[-1] - g[0] for g in gs), len(gs)))
    return rows


def match_like(r):  # tuned on a fixed-camera doubles recording: warmup cover ~0.5-0.9, match ~0.1-0.3
    t0, cover, med_pause, longest, n = r
    return n >= 4 and cover < 0.40 and med_pause >= 9 and longest < 60


def rhythm_start(rows, groups):
    ok = [match_like(r) for r in rows]
    for i in range(len(ok)):
        if all(ok[i:i + 6]) and len(ok[i:i + 6]) == 6:  # match-like for >= 3 consecutive minutes of window starts
            t0 = rows[i][0]
            # first rally start at/after t0 that is preceded by a pause >= 9 s
            for a, b in zip(groups, groups[1:]):
                if b[0] >= t0 and b[0] - a[-1] >= 9:
                    return b[0], i
            return t0, i
    return None, None


SCORE = re.compile(r"\b(love|fifteen|thirty|forty|deuce|ad(vantage)? (in|out)|game|set point|break point|\d+\s*-\s*\d+|15|30|40)\b", re.I)


def first_callouts(transcript_path):
    """(start_s, text) of whisper transcript segments that look like score callouts."""
    segs = json.load(open(transcript_path))["segments"]
    found = []
    for s in segs:
        txt = s["text"]
        if SCORE.findall(txt) and not re.search(r"(minutes?|years?|euros?|dollars?|times)", txt, re.I):
            found.append((s["start"], txt.strip()))
    return found


def estimate_match_start(src, transcript=None, gap=6.0, win=300.0):
    sr, x = load_audio(src)
    dur = len(x) / sr
    le, bg, _ = loudness(sr, x)
    t, _ = detect_hits(le, bg)
    groups = time_groups(t, gap)
    rows = rhythm(groups, dur, win)
    rs, _ = rhythm_start(rows, groups)
    res = {"duration_s": dur, "n_hits": int(len(t)), "n_rallies": len(groups), "rhythm_start_s": rs}
    res["rhythm_table"] = [dict(t=float(r[0]), cover=round(r[1], 2), med_pause=round(r[2], 1), longest=round(r[3], 1),
                                n=r[4], match_like=match_like(r)) for r in rows[:40]]
    if transcript and os.path.exists(transcript):
        c = first_callouts(transcript)
        res["callouts_first10"] = c[:10]
        # first callout cluster: >= 3 score callouts within 5 min
        cs = [c_[0] for c_ in c]
        res["callout_start_s"] = next((v for i, v in enumerate(cs) if len([w for w in cs[i:] if w - v < 300]) >= 3), None)
    est = [v for v in (res.get("rhythm_start_s"), res.get("callout_start_s")) if v is not None]
    if est:
        # callouts come just BEFORE the serve of a point; take the first rally start at or after (min estimate - 15 s)
        lo = min(est) - 15
        res["estimate_s"] = next((g[0] for g in groups if g[0] >= lo), None)
        res["spread_s"] = (max(est) - min(est)) if len(est) > 1 else None
        res["confidence"] = "high" if len(est) > 1 and res["spread_s"] < 90 else (
            "medium" if len(est) > 1 and res["spread_s"] < 240 else "low")
    res["_groups"] = groups
    return res


def contact_sheet(src, groups, estimate, out, font=None):
    """6x4 tile of frames at rally starts within +-4 min of the estimate, labelled with their time."""
    font = font or default_font()
    starts = [g[0] for g in groups if estimate - 240 <= g[0] <= estimate + 240][:24]
    tmpd = tempfile.mkdtemp()
    for i, s in enumerate(starts):
        subprocess.run([ffmpeg_bin(), "-nostdin", "-loglevel", "error", "-y", "-ss", f"{max(0, s - 0.3):.2f}", "-i", src, "-frames:v", "1", "-vf",
                        f"scale=400:-2,drawtext={fontfile_opt(font)}text='{int(s // 60)}m{int(s % 60):02d}s':x=4:y=4:fontsize=18:fontcolor=yellow:box=1:boxcolor=black",
                        f"{tmpd}/{i:02d}.jpg"])
    subprocess.run([ffmpeg_bin(), "-nostdin", "-loglevel", "error", "-y", "-i", f"{tmpd}/%02d.jpg", "-vf", "tile=6x4", "-frames:v", "1", "-q:v", "4", out])
