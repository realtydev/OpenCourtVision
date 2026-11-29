"""Exposure bounds for a caller-identified optical synchronization edge."""

import numpy as np
import pytest

from opencourtvision.research.unconstrained.clock_bound import VisualSyncEvent, bound_visual_sync
from opencourtvision.research.unconstrained.visual_markers import MarkerSample, bracket_visual_transition

DARK = 24
BRIGHT = 224
LEVELS = dict(off_max=40, on_min=208)


def exposed_sample(t_s, transition_s, *, duration_s=0.003, readout_s=0.0, uncertainty_s=0.0, edge="rising"):
    starts = t_s + np.linspace(0, readout_s, 11)
    lit = np.clip((starts + duration_s - transition_s) / duration_s, 0, 1)
    if edge == "falling":
        lit = 1 - lit
    rows = np.rint(DARK + lit * (BRIGHT - DARK)).astype(np.uint8)
    return MarkerSample((t_s - uncertainty_s, t_s + readout_s + duration_s + uncertainty_s),
                        np.repeat(rows[:, None], 7, axis=1))


@pytest.mark.parametrize("fps", [60, 120])
@pytest.mark.parametrize("readout_s", [0.0, 0.004])
@pytest.mark.parametrize("edge", ["rising", "falling"])
def test_brackets_include_true_edges_throughout_the_capture_phase(fps, readout_s, edge):
    starts = np.arange(-3, 4) / fps
    for phase in np.linspace(0, 1 / fps, 41):
        samples = [exposed_sample(t, phase, readout_s=readout_s, uncertainty_s=0.0015, edge=edge) for t in starts]
        window = bracket_visual_transition(samples, edge=edge, **LEVELS)

        assert window is not None
        assert window[0] <= phase <= window[1]
        assert window[0] in [sample.exposure_window_s[0] for sample in samples]
        assert window[1] in [sample.exposure_window_s[1] for sample in samples]


@pytest.mark.parametrize("transition_s", [1.0079, 1.0101])
def test_timing_uses_outer_edges_even_when_a_confident_frame_contains_the_change(transition_s):
    samples = [exposed_sample(t, transition_s, duration_s=0.008) for t in (1.000, 1.010)]
    window = bracket_visual_transition(samples, edge="rising", **LEVELS)

    assert window == pytest.approx((1.000, 1.018))
    assert window[0] <= transition_s <= window[1]
    assert not 1.008 <= transition_s <= 1.010  # The inner window excludes the real edge.


def samples_for(levels):
    return [MarkerSample((i / 120, i / 120 + .004), np.full((8, 12), level, dtype=np.uint8))
            for i, level in enumerate(levels)]


def test_uses_the_last_old_and_first_new_outer_bounds_through_uncertain_exposure():
    samples = samples_for([DARK, DARK, 100, 150, 170, BRIGHT, BRIGHT])
    expected = samples[1].exposure_window_s[0], samples[5].exposure_window_s[1]
    assert bracket_visual_transition(iter(samples), edge="rising", **LEVELS) == expected


@pytest.mark.parametrize("levels", [
    [], [DARK], [BRIGHT, BRIGHT], [DARK, 110], [110, BRIGHT],
    [BRIGHT, DARK], [DARK, BRIGHT, DARK], [DARK, BRIGHT, DARK, BRIGHT],
    [DARK, 130, DARK, BRIGHT], [DARK, BRIGHT, 130, BRIGHT],
])
def test_abstains_without_one_supported_edge(levels):
    assert bracket_visual_transition(samples_for(levels), edge="rising", **LEVELS) is None


def test_an_roi_with_mixed_pixels_cannot_supply_a_confident_steady_state():
    old, new = samples_for([DARK, BRIGHT])
    masked_new = new.roi.copy()
    masked_new[:, :2] = DARK
    assert bracket_visual_transition(
        [old, MarkerSample(new.exposure_window_s, masked_new)], edge="rising", **LEVELS,
    ) is None


@pytest.mark.parametrize("roi", [np.empty((0, 3), np.uint8), np.zeros((3, 3, 3), np.uint8), np.zeros((3, 3), float)])
def test_unsupported_roi_cannot_supply_a_transition(roi):
    old, new = samples_for([DARK, BRIGHT])
    assert bracket_visual_transition([old, MarkerSample(new.exposure_window_s, roi)], edge="rising", **LEVELS) is None


def test_a_changed_roi_size_invalidates_the_sampled_marker():
    old, new, later = samples_for([DARK, BRIGHT, BRIGHT])
    shifted_crop = MarkerSample(later.exposure_window_s, later.roi[:, :-1])
    assert bracket_visual_transition([old, new, shifted_crop], edge="rising", **LEVELS) is None


def test_ordered_time_uncertainty_windows_can_overlap_without_narrowing_the_bound():
    old, new = samples_for([DARK, BRIGHT])
    samples = [MarkerSample((1.000, 1.012), old.roi), MarkerSample((1.008, 1.021), new.roi)]
    assert bracket_visual_transition(samples, edge="rising", **LEVELS) == (1.000, 1.021)


@pytest.mark.parametrize("window", [(0.020, 0.019), (0.020, float("nan")), (-0.001, 0.030), (0.002, 0.003)])
def test_rejects_invalid_or_unordered_exposure_windows(window):
    old, new = samples_for([DARK, BRIGHT])
    with pytest.raises(ValueError, match="exposure windows"):
        bracket_visual_transition([old, MarkerSample(window, new.roi)], edge="rising", **LEVELS)


@pytest.mark.parametrize("settings", [
    dict(edge="either", **LEVELS), dict(edge="rising", off_max=209, on_min=208),
    dict(edge="rising", min_steady_fraction=.5, **LEVELS),
])
def test_rejects_ambiguous_marker_settings(settings):
    with pytest.raises(ValueError):
        bracket_visual_transition(samples_for([DARK, BRIGHT]), **settings)


def test_one_confirmed_shared_marker_can_supply_the_existing_clock_bound():
    transition = 2.0
    source_to_match = -0.63
    views = []
    for fps, camera_delay in ((120, 0), (60, -source_to_match)):
        exposures = [exposed_sample(transition + camera_delay - .002 + i / fps, transition + camera_delay,
                                    readout_s=.002, uncertainty_s=.001) for i in range(-3, 4)]
        views.append(bracket_visual_transition(exposures, edge="rising", **LEVELS))

    match_window, source_window = views
    result = bound_visual_sync([VisualSyncEvent(match_window, source_window)],
                               source_interval_s=(2.5, 2.75), max_relative_drift=0.0)
    assert result is not None
    assert abs(result.offset_s - source_to_match) <= result.sync_error_bound_s
    assert result.sync_error_bound_s >= 0.005  # Exposures do not justify a tighter stereo budget.
