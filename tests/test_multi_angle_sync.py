"""Stored-template sync with synthetic mono samples and capture timestamps."""

from datetime import datetime, timedelta, timezone

import numpy as np
import pytest
from scipy.signal import chirp

from opencourtvision.multi_angle import sync
from opencourtvision.multi_angle.sync import compute_sync_offset, match_chirp

SAMPLE_RATE = 8000
PRIMARY_CAPTURED_AT = datetime(2026, 11, 28, 14, 2, 11, tzinfo=timezone.utc)


@pytest.fixture
def template():
    times = np.arange(1379) / SAMPLE_RATE
    return chirp(times, f0=500, t1=times[-1], f1=2500) * np.hanning(times.size)


def test_match_chirp_recovers_start_with_overlapping_noise_and_inverted_gain(template):
    rng = np.random.default_rng(84)
    start = 9137
    recording = rng.normal(0.2, 0.01, SAMPLE_RATE * 3)
    recording[start:start + len(template)] -= 0.13 * template

    hit = match_chirp(recording, template, SAMPLE_RATE)

    assert hit == pytest.approx(start / SAMPLE_RATE, abs=0.020)


def test_match_chirp_accepts_last_complete_window(template):
    recording = np.r_[np.zeros(251), template]

    assert match_chirp(recording, template, SAMPLE_RATE) == 251 / SAMPLE_RATE
    assert match_chirp(template[:-1], template, SAMPLE_RATE) is None


def test_match_chirp_ignores_silence_and_noise(template):
    noise = np.random.default_rng(91).normal(0, 0.1, SAMPLE_RATE * 2)

    assert match_chirp(np.zeros_like(noise), template, SAMPLE_RATE) is None
    assert match_chirp(noise, template, SAMPLE_RATE) is None


def test_match_chirp_abstains_on_two_equally_good_template_hits(template):
    recording = np.r_[template, np.zeros(SAMPLE_RATE), template / 2]

    assert match_chirp(recording, template, SAMPLE_RATE) is None


def test_match_chirp_finds_a_window_that_crosses_a_block_boundary(template, monkeypatch):
    monkeypatch.setattr(sync, "_MATCH_BLOCK_SIZE", 2048)
    start = 1920
    recording = np.zeros(7000, dtype=np.float32)
    recording[start:start + len(template)] = template

    assert match_chirp(recording, template, SAMPLE_RATE) == start / SAMPLE_RATE


def test_match_chirp_abstains_on_hits_in_different_blocks(template, monkeypatch):
    monkeypatch.setattr(sync, "_MATCH_BLOCK_SIZE", 512)
    recording = np.r_[np.zeros(91), template, np.zeros(500), template / 2]

    assert match_chirp(recording, template, SAMPLE_RATE) is None


def test_match_chirp_rejects_invalid_samples(template):
    with pytest.raises(ValueError, match="one-dimensional"):
        match_chirp(np.zeros((4000, 2)), template, SAMPLE_RATE)
    with pytest.raises(ValueError, match="distinct"):
        match_chirp(template, np.zeros(160), SAMPLE_RATE)
    with pytest.raises(ValueError, match="finite"):
        match_chirp([float("nan")], template, SAMPLE_RATE)


def test_match_chirp_rejects_invalid_rate_and_score(template):
    with pytest.raises(ValueError, match="sample_rate"):
        match_chirp(template, template, 0)
    with pytest.raises(ValueError, match="min_score"):
        match_chirp(template, template, SAMPLE_RATE, min_score=1.0)


@pytest.mark.parametrize(("primary_hit", "source_hit"), [(None, None), (2.5, None), (None, 0.3)])
def test_capture_offset_without_two_hits_uses_capture_time(primary_hit, source_hit):
    source_captured_at = datetime(2026, 11, 28, 8, 2, 13, 250000, tzinfo=timezone(timedelta(hours=-6)))

    result = compute_sync_offset(PRIMARY_CAPTURED_AT, source_captured_at, primary_hit_s=primary_hit, source_hit_s=source_hit)

    assert result.coarse_offset_s == result.offset_s == 2.25
    assert result.residual_s is None


@pytest.mark.parametrize(("source_capture_delta", "expected_residual"), [(2.0, 0.125), (-2.0, -0.125)])
def test_capture_offset_aligns_two_independent_chirp_hits(template, source_capture_delta, expected_residual):
    earlier_hit = match_chirp(np.r_[np.zeros(int(0.375 * SAMPLE_RATE)), template], template, SAMPLE_RATE)
    later_hit = match_chirp(np.r_[np.zeros(int(2.5 * SAMPLE_RATE)), template], template, SAMPLE_RATE)
    primary_hit, source_hit = (later_hit, earlier_hit) if source_capture_delta > 0 else (earlier_hit, later_hit)
    source_capture = PRIMARY_CAPTURED_AT + timedelta(seconds=source_capture_delta)

    result = compute_sync_offset(PRIMARY_CAPTURED_AT, source_capture, primary_hit_s=primary_hit, source_hit_s=source_hit)

    assert result.coarse_offset_s == source_capture_delta
    assert result.residual_s == expected_residual
    assert primary_hit == source_hit + result.offset_s


def test_capture_offset_rejects_naive_timestamps():
    with pytest.raises(ValueError, match="timezone-aware"):
        compute_sync_offset(PRIMARY_CAPTURED_AT, PRIMARY_CAPTURED_AT.replace(tzinfo=None))


@pytest.mark.parametrize("bad_hit", [-0.5, float("inf"), float("nan")])
def test_capture_offset_rejects_impossible_media_hit_times(bad_hit):
    with pytest.raises(ValueError, match="nonnegative media seconds"):
        compute_sync_offset(PRIMARY_CAPTURED_AT, PRIMARY_CAPTURED_AT, source_hit_s=bad_hit)
