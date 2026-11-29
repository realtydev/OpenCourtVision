import numpy as np

from benchmarks.reel_tracking_bench import evaluate_scene, rendered_centers, score_tracking


def test_scoring_separates_detected_estimated_and_cropped_frames():
    truth = np.array([[50.0, 50.0], [500, 50], [60, 2000], [60, 60], [60, 70]])
    tracked = np.array([[53.0, 54.0], [np.nan, np.nan], [60, 2000], [60, 60], [70, 70]])
    observed = np.array([True, False, True, False, True])
    plan = dict(win_x=np.zeros(5), sw=np.full(5, 1080), cw0=1080, sh=np.full(5, 2160),
                ox=np.zeros(5), oy=np.zeros(5))
    output_centers = rendered_centers(truth, plan, source_height=2160)
    result = score_tracking(truth, tracked, observed, output_centers)

    assert result["ball_present_frames"] == 5
    assert result["candidate_backed_frames"] == 3
    assert result["estimated_frames"] == 1
    assert result["matched_frames"] == 2
    assert result["detection_rate_pct"] == 40.0
    assert result["mean_matched_error_px"] == 2.5
    assert result["true_crop_coverage_pct"] == 80.0


def test_occluded_scene_uses_production_tracker_and_reel_planner():
    result = evaluate_scene("reel_occluded")

    assert result["ball_present_frames"] == 150
    assert 0 < result["matched_frames"] < result["ball_present_frames"]
    assert result["mean_matched_error_px"] <= 5.0
    assert 0 < result["true_crop_coverage_pct"] <= 100.0
    assert not result["wide"]
    assert result["pan_cap_pass"]
