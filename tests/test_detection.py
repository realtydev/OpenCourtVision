import json

import numpy as np
import pytest

from benchmarks.run_eval import match_hits
from opencourtvision.detection.audio import detect_hits, group_rallies, load_audio, loudness
from opencourtvision.detection.match_start import estimate_match_start, warmup_cutoff


def _detect(path):
    sr, x = load_audio(path)
    le, bg, _ = loudness(sr, x)
    t, amp = detect_hits(le, bg)
    return t, group_rallies(t, amp)


def test_group_rallies_keeps_twenty_second_pause_between_rallies():
    times = np.array([1.0, 2.5, 4.0, 24.0, 25.5, 27.0])
    amplitudes = np.full(times.shape, 20.0)

    rallies = group_rallies(times, amplitudes)

    assert [(rally["t0"], rally["t1"], rally["hits"]) for rally in rallies] == [(1.0, 4.0, 3), (24.0, 27.0, 3)]
    assert [rally["times"] for rally in rallies] == [[1.0, 2.5, 4.0], [24.0, 25.5, 27.0]]
    assert rallies[0]["pause_after"] == rallies[1]["pause_before"] == 20.0


def test_hits_clean_precision_recall_timing(clips):
    gt = json.load(open(clips["hits_clean"]["gt"]))
    t, R = _detect(clips["hits_clean"]["mp4"])
    tp, fp, fn, errs = match_hits(list(t), gt["hits"], 0.05)
    assert tp / (tp + fp) >= 0.95 and tp / (tp + fn) >= 0.95
    assert max(errs) <= 0.02
    assert len(R) == len(gt["rallies"])


def test_wav_and_mp4_agree(clips):
    t_wav, _ = _detect(clips["hits_clean"]["wav"])
    t_mp4, _ = _detect(clips["hits_clean"]["mp4"])
    assert len(t_wav) == len(t_mp4)


def test_warmup_cutoff_finds_first_serve(clips):
    gt = json.load(open(clips["match_sim"]["gt"]))
    _, R = _detect(clips["match_sim"]["wav"])
    start, ev = warmup_cutoff(R)
    assert abs(start - gt["match_start_s"]) < 1.0
    assert ev["confidence"] >= 0.85 and ev["confidence_label"] == "high"
    start_ov, ev_ov = warmup_cutoff(R, override=12.5)
    assert start_ov == 12.5 and ev_ov["method"] == "override" and ev_ov["confidence"] == 1.0


def _synth_rally(t0, times, amax=20.0):
    times = [float(t) for t in times]
    return dict(t0=float(t0), t1=float(times[-1]), hits=len(times), amax=amax, times=times)


def _warmup_rallies(t_end=600.0, step=55.0, span=50.0, n=40):
    """Near-continuous hitting: long rallies with short ball-pickup breaks."""
    out, t = [], 0.0
    while t < t_end:
        out.append(_synth_rally(t, [t + i * span / (n - 1) for i in range(n)]))
        t += step
    return out


def _match_rallies(t0, n_points=30, gap=25.0, n=5, ih=1.5):
    out, t = [], t0
    for _ in range(n_points):
        times = [t + i * ih for i in range(n)]
        out.append(_synth_rally(t, times))
        t = times[-1] + gap
    return out


def test_warmup_cutoff_warmup_reset_fault_then_match():
    """Round 1(b) shape: warmup, a reset pause, a first-serve fault, then match rhythm. The detector must
    step back to the fault (not start ~10 minutes late) and must not need a 20 s pause after the fault."""
    R = _warmup_rallies()                       # last warmup rally ends at 600 s
    R.append(_synth_rally(628, [628], amax=20.0))          # first-serve fault, single hit
    R.append(_synth_rally(640, [640 + i * 1.75 for i in range(5)]))
    R.extend(_match_rallies(665))
    start, ev = warmup_cutoff(R)
    assert start == pytest.approx(628, abs=0.01)
    assert ev["confidence"] >= 0.85
    assert ev["stepped_back_to_fault"] is True
    assert ev["first_rally_s"] == pytest.approx(640, abs=0.01)


def test_warmup_cutoff_rejects_practice_serve_cluster():
    """Practice serves (one cluster, 4.5 s apart) after the reset pause must not be picked as the match start."""
    R = _warmup_rallies(t_end=270.0)            # last warmup rally ends at 270 s
    R.append(_synth_rally(310, [310 + i * 4.5 for i in range(5)]))   # practice serves, median 4.5 s
    R.append(_synth_rally(360, [360 + i * 1.75 for i in range(5)]))
    R.extend(_match_rallies(392))
    start, ev = warmup_cutoff(R)
    assert start == pytest.approx(360, abs=0.01)
    assert any(round(t) == 310 for t, _ in ev["rejected_before"])


def test_warmup_cutoff_accepts_slow_first_rally():
    """A slow first rally (6 hits, 3.0 s median spacing) is still the match start, at lower confidence,
    when it opens a run of match-spaced points after it -- rather than skipping to a much later rally."""
    R = _warmup_rallies(t_end=270.0)
    R.append(_synth_rally(310, [310 + i * 3.0 for i in range(6)]))
    R.extend(_match_rallies(335, n_points=20))
    start, ev = warmup_cutoff(R)
    assert start == pytest.approx(310, abs=0.01)
    assert ev["tier"] == 2 and ev["confidence"] == pytest.approx(0.7)
    assert ev["run_points"] >= 4


def _warmup_rallies_from(t_start, t_end, step=55.0, span=50.0, n=40):
    """Near-continuous hitting starting at t_start (same shape as _warmup_rallies)."""
    out, t = [], float(t_start)
    while t < t_end:
        out.append(_synth_rally(t, [t + i * span / (n - 1) for i in range(n)]))
        t += step
    return out


def test_warmup_cutoff_late_start_warmup_after_reset_pause():
    """Round 1(d) late-start failure mode: the warmup core must end at the FIRST reset pause, even when
    warmup-like hitting resumes after it. The start must be the first match point after that pause, not
    minutes late when the resumed warmup finally ends."""
    R = _warmup_rallies(t_end=600.0)                     # last warmup rally ends at 600 s
    R.extend(_warmup_rallies_from(628, 880.0))           # warmup resumes after a 28 s reset pause
    R.append(_synth_rally(928, [928], amax=20.0))        # first-serve fault, single hit
    R.append(_synth_rally(940, [940 + i * 1.75 for i in range(5)]))
    R.extend(_match_rallies(965))
    start, ev = warmup_cutoff(R)
    assert start == pytest.approx(928, abs=0.01)
    assert ev["confidence"] >= 0.85
    assert ev["stepped_back_to_fault"] is True
    assert ev["first_rally_s"] == pytest.approx(940, abs=0.01)
    assert ev["run_points"] >= 4


def test_warmup_cutoff_early_start_slow_warmup_rally_rejected():
    """Round 1(d) early-start failure mode: a slow/long rally during warmup (~74 s, 8 hits at 3.2 s spacing)
    must never be taken as the match start when the match actually begins ~15 minutes later. The warmup here
    is sparse, so no warmup core is found -- the old first-rally fallback took the 74 s rally as the start;
    the run rule requires 4 straight match-spaced points, which only the real match provides."""
    R = [_synth_rally(74, [74 + i * 3.2 for i in range(8)])]          # slow/long warmup rally
    for t in (200, 320, 440, 560, 680, 800):                           # sparse warmup hitting, no core
        R.append(_synth_rally(t, [t + i * 1.5 for i in range(5)]))
    R.append(_synth_rally(928, [928], amax=20.0))                     # first-serve fault, single hit
    R.append(_synth_rally(940, [940 + i * 1.75 for i in range(5)]))
    R.extend(_match_rallies(965))
    start, ev = warmup_cutoff(R)
    assert start == pytest.approx(928, abs=0.01)
    assert ev["first_rally_s"] == pytest.approx(940, abs=0.01)
    assert ev["confidence"] >= 0.85
    assert ev["run_points"] >= 4


def test_warmup_cutoff_warmup_block_never_counts_as_points():
    """Owner priority: warmup rallies (no serve routine, cross-court baseline hitting, no deuce/ad
    alternation -- here: near-continuous long rallies a few seconds apart) must never be counted as match
    points. With a warmup block before the first real serve, the start is the first match serve and the
    evidence run is match-spaced points only."""
    R = _warmup_rallies(t_end=270.0)
    R.append(_synth_rally(310, [310 + i * 1.75 for i in range(5)]))
    R.extend(_match_rallies(335, n_points=12))
    start, ev = warmup_cutoff(R)
    assert start == pytest.approx(310, abs=0.01)
    assert ev["run_points"] >= 4
    assert all(10.0 <= gap <= 60.0 for gap in ev["run_spacing_s"])
    assert ev["tier"] == 1 and ev["confidence"] >= 0.85


def test_warmup_cutoff_no_warmup_starts_at_first_rally():
    """A recording that starts with the match (no warmup core) starts at the first rally."""
    R = _match_rallies(10)
    start, ev = warmup_cutoff(R)
    assert start == pytest.approx(10, abs=0.01)
    assert 0.0 < ev["confidence"] <= 1.0


def test_rhythm_estimator_runs(clips):
    res = estimate_match_start(clips["match_sim"]["wav"])
    assert res["n_hits"] > 200 and res.get("estimate_s") is not None
