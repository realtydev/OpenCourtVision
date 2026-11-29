"""Story ranking from synthetic rally segments without video rendering."""

import numpy as np
import pytest

from opencourtvision.story.ranking import build


def _segment(times, *, tail=1.0, serve_only=False, fault_like=False):
    rally = {"t0": times[0], "t1": times[-1], "times": times, "hits": len(times), "amax": 20.0}
    return {
        "A": times[0] - 0.5,
        "B": times[-1] + tail,
        "rallies": [rally],
        "hits": len(times),
        "serve_only": serve_only,
        "fault_like": fault_like,
    }


def _story(segments):
    return build(segments, np.full(8000, -40.0), 0.0)


def test_longest_rally_prefers_more_hits_over_a_longer_rally():
    story = _story([
        _segment([4.0, 8.0, 12.0]),
        _segment([20.0, 21.0, 22.0, 23.0, 24.0]),
        _segment([40.0, 42.0, 44.0, 46.0]),
    ])

    beats = [beat for beat in story["beats"] if beat["beat"] == "longest rally"]
    assert [(beat["point"], beat["start"], beat["end"]) for beat in beats] == [(2, 19.5, 25.0)]


def test_longest_rally_breaks_equal_hit_counts_by_active_span_then_input_order():
    story = _story([
        _segment([8.0, 9.0, 10.0, 11.0], tail=10.0),
        _segment([24.0, 26.0, 28.0, 30.0]),
        _segment([43.0, 45.0, 47.0, 49.0]),
    ])

    assert [beat["point"] for beat in story["beats"] if beat["beat"] == "longest rally"] == [2]


def test_story_has_no_longest_rally_when_every_point_is_excluded():
    story = _story([_segment([4.0], serve_only=True), _segment([20.0, 21.0], fault_like=True)])

    assert story["n_points"] == 2
    assert "longest rally" not in {beat["beat"] for beat in story["beats"]}
    assert "close" in {beat["beat"] for beat in story["beats"]}


def test_empty_story_has_no_beats():
    assert build([], [], 0.0) == {}


def test_difficult_story_signals_distinguish_isolated_contacts():
    from opencourtvision.story.difficulty import fast_finish, isolated_reflex, long_gap_contact, reply_after_strong_contact

    assert isolated_reflex([0.93, 0.47, 1.2], 2) == pytest.approx(1.39)
    assert isolated_reflex([0.45, 0.47, 0.42], 2) == 0
    assert isolated_reflex([1.2, 0.47, 0.42], 2) == 0
    assert reply_after_strong_contact([1, 1, 1], [15, 30, 20, 15], 15, 2) == pytest.approx(1.65)
    assert reply_after_strong_contact([0.45, 1, 1], [15, 30, 20, 15], 15, 2) == 0
    assert reply_after_strong_contact([1, 1, 1], [15, 30, 10, 15], 15, 2) == 0
    assert long_gap_contact([1, 2.3, 1], [15, 15, 10, 15], 2) == 0
    assert long_gap_contact([1, 2.3, 1], [15, 15, 20, 15], 2) == 0.5
    assert fast_finish([1, 1, 1, 1, 0.85], 5) == 0.6
    assert fast_finish([1, 1, 1, 0.85], 4) == 0


def test_contact_contrast_is_gain_invariant_and_discounts_sustained_noise():
    from opencourtvision.story.difficulty import contact_strength

    audio = np.full(400, -70.0)
    audio[99:102] = -44.0
    audio[185:216] = -35.0
    expected = [0, 26, 0, 0]
    times = [0.03, 1.0, 2.0, 3.95]
    np.testing.assert_array_equal(contact_strength(times, audio), expected)
    np.testing.assert_array_equal(contact_strength(times, audio + 12), expected)


@pytest.mark.parametrize("seed", [None, 17, 41])
def test_difficult_shots_recover_labelled_contacts_among_distractors(seed):
    from benchmarks.story_difficulty_bench import evaluate

    report = evaluate(seed)
    assert report["precision_at_5"] >= 0.6
    assert len(report["top"]) == 5
    assert all(set(row) == {"point", "t", "score", "why"} for row in report["top"])
    assert all(row["point"] != 8 for row in report["top"])


def test_running_contact_requires_unique_verified_hitter():
    from opencourtvision.events import Event

    times = [4.0, 5.0, 6.0, 7.0]
    segments = [_segment(times)]
    loudness = np.full(8000, -40.0)
    moving = Event("contact", 5.0, "near", verified=True, attrs={"precontact_displacement_m": 2.4})
    other = Event("contact", 5.01, "far", verified=True)
    assert build(segments, loudness, 0.0)["difficult_shots"] == []
    shots = build(segments, loudness, 0.0, pose_events=[moving])["difficult_shots"]
    assert [s["t"] for s in shots] == [5.0]
    assert shots[0]["movement_m"] == 2.4
    assert build(segments, loudness, 0.0, pose_events=[moving, other])["difficult_shots"] == []
    moving.verified = False
    assert build(segments, loudness, 0.0, pose_events=[moving])["difficult_shots"] == []
