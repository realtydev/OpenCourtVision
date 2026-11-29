"""Mixed-language callouts and legal score checks on synthetic transcript text."""

import pytest

from benchmarks.eval_callouts import CALLS, CONTROLS, evaluate, timeline_case
from opencourtvision.scoring.callouts import parse_callout, score_timeline


@pytest.mark.parametrize(("text", "expected"), CALLS)
def test_adjacent_score_grammar(text, expected):
    assert parse_callout(text) == expected


@pytest.mark.parametrize("text", CONTROLS)
def test_incidental_tokens_do_not_become_score_calls(text):
    assert parse_callout(text) is None


@pytest.mark.parametrize(("text", "expected"), [
    ("15. Love", ("pts", (15, 0))),
    ("40. Love", ("pts", (40, 0))),
    ("Ventaja, resto.", ("ad", "resto")),
    ("advantage two, receiver", ("ad_n", (2, "receiver"))),
    ("15.Love", None),
    ("0.40", None),
    ("Ventaja, luego cambio de lado.", None),
])
def test_transcription_punctuation_around_explicit_score_tokens(text, expected):
    assert parse_callout(text) == expected


def test_fixed_transcript_benchmark_includes_legal_and_impossible_paths():
    report = evaluate()
    assert report["parse_accuracy"] >= 0.95
    assert report["false_parses"] == []
    assert report["legal_calls_assigned"] == report["legal_calls_expected"]
    assert report["false_discrepancies"] == 0
    assert report["impossible_flagged"] == report["impossible_transitions"]


def test_extra_rallies_in_a_merged_clip_count_and_later_calls_stay_in_their_owner():
    segs, cache = timeline_case(["fifteen love", "forty nada", None])
    segs[0]["rallies"].append(dict(t0=12.0, hits=5))
    cache["inside first clip"] = dict(a=11.0, b=11.85, first_hit=12.0, text="thirty love")
    # One clip can have two ordinary rallies. This later call cannot become
    # the score at the next clipped point just because its padding overlaps.
    rows = score_timeline(segs, cache, 0.0)
    assert [row["callout"] for row in rows] == ["fifteen love", "forty nada", ""]
    assert not rows[1]["flag"]


def test_single_hit_may_be_a_fault_or_a_scored_point():
    segs, cache = timeline_case(["fifteen love", "quince cero", "thirty love"])
    segs[0]["serve_only"] = True
    segs[1]["rallies"][0]["hits"] = 1
    rows = score_timeline(segs, cache, 0.0)
    assert not any(row["flag"] for row in rows)


def test_ambiguous_advantage_and_numbered_padel_calls_keep_their_existing_shapes():
    segs, cache = timeline_case(["cuarenta iguales", "ventaja", "deuce", "deuce 2", "punto estrella", "love all"])
    rows = score_timeline(segs, cache, 0.0)
    assert [row["score_before"] for row in rows] == ["deuce", "ad", "deuce", "deuce 2", "star point", "0-0 (server first)"]
    assert not any(row["flag"] for row in rows)


def test_call_inside_two_clips_is_used_once_at_its_first_hit():
    segs, cache = timeline_case([None, "15-0", None])
    rows = score_timeline(segs, cache, 0.0)
    assert [row["callout"] for row in rows] == ["", "15-0", ""]


@pytest.mark.parametrize("call", ["40-40", "punto de oro"])
def test_golden_point_callout_ends_the_game_in_one_point(call):
    from opencourtvision.scoring.formats import get_format

    fmt = get_format("padel", "golden_point")
    good, good_calls = timeline_case([call, "0-0", "15-0"])
    bad, bad_calls = timeline_case([call, "15-0"])
    rows = score_timeline(good, good_calls, 0.0, fmt=fmt)
    assert rows[0]["callout"] == call
    assert not any(row["flag"] for row in rows)
    assert score_timeline(bad, bad_calls, 0.0, fmt=fmt)[1]["flag"].startswith("discrepancy")


def test_golden_point_may_be_replayed_after_a_fault():
    from opencourtvision.scoring.formats import get_format

    segs, cache = timeline_case(["punto de oro", "40-40", "0-0"])
    segs[0]["fault_like"] = True
    rows = score_timeline(segs, cache, 0.0, fmt=get_format("padel", "golden_point"))
    assert not any(row["flag"] for row in rows)
