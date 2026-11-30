import numpy as np

from opencourtvision.ball._fixed_camera.disrupted_flights import repair_track_switches, suppress_visible_edge_crossings


def test_reconnects_two_measured_flights_across_a_distant_track_switch():
    truth = np.column_stack((150 + np.arange(25) * 7., np.full(25, 120.)))
    frames = []
    for x, y in truth.astype(int):
        frame = np.zeros((200, 960, 3), np.uint8)
        frame[y-1:y+2, x-1:x+2] = 180
        frames.append(frame)
    pos = truth.copy()
    pos[7:16] = [710, 20]
    result, repaired = repair_track_switches(frames, pos, 25.)
    np.testing.assert_array_equal(np.flatnonzero(repaired), np.arange(7, 16))
    np.testing.assert_allclose(result, truth)
    # An image gap prevents the two measured paths from meeting.
    frames[11] = np.zeros_like(frames[11])
    result, repaired = repair_track_switches(frames, pos, 25.)
    assert not repaired.any()
    np.testing.assert_equal(result, pos)


def test_requires_visible_outgoing_and_returning_flanks_before_suppressing_distractors():
    pos = np.full((36, 2), np.nan)
    truth = {}
    for i in range(8):
        truth[i] = [330 + i, 45 - 6*i]
    for i in range(27, 36):
        truth[i] = [330 + i, 5 + 7*(i-27)]
    frames = []
    for i in range(len(pos)):
        frame = np.zeros((200, 960, 3), np.uint8)
        if i in truth:
            x, y = truth[i]
            frame[y-1:y+2, x-1:x+2] = 190
            pos[i] = [x,y]
        frames.append(frame)
    pos[6:24] = [395, 105]  # detection jumps to a shoe before the outgoing ball reaches the edge
    out, rejected = suppress_visible_edge_crossings(frames, pos, 25.)
    assert rejected[12:24].all() and not rejected[27:].any()
    assert np.isnan(out[12:24]).all()
    frames[6:8] = [np.zeros_like(frames[0]) for _ in range(2)]
    _, rejected = suppress_visible_edge_crossings(frames, pos, 25.)
    assert not rejected.any()
