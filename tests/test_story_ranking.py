"""Story ranking from synthetic rally segments without video rendering."""

import numpy as np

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
