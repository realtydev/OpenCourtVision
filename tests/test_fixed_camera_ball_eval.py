import pytest

from benchmarks.eval_fixed_camera_ball import ball_labels, measure_bounces, pool


@pytest.mark.parametrize("count", [3, 4])
def test_coreml_native_median_matches_tracknet_for_odd_and_even_samples(count):
    import numpy as np

    from opencourtvision.ball._fixed_camera.coreml_tracknet import _median_background
    from opencourtvision.ball.tracknet3 import TrackNetV3

    detector = object.__new__(TrackNetV3)
    detector.input_size = (24, 16)
    rng = np.random.default_rng(32)
    frames = rng.integers(0, 256, (count, 30, 44, 3), dtype=np.uint8)
    detector.set_background(frames)
    result = _median_background(frames, detector.input_size)
    assert result.dtype == np.float32
    np.testing.assert_array_equal(result, detector.bg)


@pytest.mark.parametrize(("size", "height", "width"), [((24, 16), 30, 44), ((512, 288), 540, 960)])
def test_coreml_packing_matches_tracknet_fp16_values_with_partial_window(size, height, width):
    import numpy as np

    from opencourtvision.ball._fixed_camera.coreml_tracknet import _pack_input
    from opencourtvision.ball.tracknet3 import SEQ_LEN, TrackNetV3

    detector = object.__new__(TrackNetV3)
    detector.input_size = size
    rng = np.random.default_rng(31)
    frames = rng.integers(0, 256, (3, height, width, 3), dtype=np.uint8)
    detector.set_background(frames[:2])
    padded = [*frames, *([frames[-1]] * (SEQ_LEN - len(frames)))]
    channels = [detector.bg, *map(detector._prep, padded)]
    expected = (np.concatenate([rgb.transpose(2, 0, 1) for rgb in channels])[None] / 255).astype(np.float16)
    np.testing.assert_array_equal(_pack_input(frames, detector.bg, detector.input_size), expected)


def test_ball_labels_scale_sparse_coordinates(tmp_path):
    path = tmp_path / "ball.csv"
    path.write_text("Frame,Visibility,X,Y\n3,1,200,400\n8,0,0,0\n")
    assert ball_labels(path, (960, 540), (1920, 1080), 10) == {3: (100, 200), 8: None}
    with pytest.raises(ValueError, match="invalid or duplicate"):
        ball_labels(path, (960, 540), (1920, 1080), 8)


def test_bounce_matching_censors_unreviewed_frames_and_reports_offsets():
    clip = dict(id="clip", frames=100, fps=25, bounce_frames=[25, 50], bounce_review_windows=[[20, 30], [47, 55], [80, 95]])
    result = measure_bounces([dict(frame=f) for f in (10, 23, 25, 52, 82)], clip, tolerance_s=0.08)
    assert (result["tp"], result["fp"], result["fn"]) == (2, 2, 0)
    assert result["offsets_ms"] == [0, 80]
    assert result["predicted_frames"] == [23, 25, 52, 82]


def test_pool_uses_frame_weighted_latency_and_total_counts():
    first = dict(frames=100, tracking_s=[1, 1, 4], tracknet_windows=10, label_frames=8, visible_frames=7,
                 ball=dict(tp=4, fp=0, fn=3), bounce=dict(tp=0, fp=1, fn=2, offsets_ms=[]),
                 localization_errors_px=[1, 2, 3, 4], bounce_review_seconds=1)
    second = dict(first, frames=200, tracking_s=[2, 2, 8], ball=dict(tp=3, fp=2, fn=4),
                  bounce=dict(tp=1, fp=0, fn=0, offsets_ms=[-40]))
    pooled = pool([first, second])
    assert pooled["fps"] == 100
    assert pooled["ball"]["tp"] == 7
    assert pooled["ball"]["reviewed_frames"] == 16
    assert pooled["bounce"]["matched_mae_ms"] == 40


def test_roi_attribution_partitions_baseline_losses_and_reports_gains():
    import numpy as np

    from benchmarks.eval_fixed_camera_ball import attribute_roi_losses
    from opencourtvision.ball.live import tracklets

    hit, wrong, blank = [10, 10], [30, 20], [np.nan, np.nan]
    baseline = np.array([hit, hit, hit, hit, hit, wrong])
    raw = np.array([wrong, blank, wrong, hit, hit, hit])
    live = np.array([blank, blank, wrong, blank, hit, hit])
    tracks = tracklets(raw)
    tracks[0].reasons = ["no_contact"]
    trace = dict(raw=raw, pos=live, tracknet_top=np.array([blank, blank, hit, hit, hit, wrong]),
                 tracknet_sampled=np.array([False, True, True, True, True, True]),
                 hsv=np.array([wrong, blank, blank, hit, blank, hit]),
                 tracknet=np.array([blank, blank, wrong, blank, hit, blank]), tracklets=tracks)
    result = attribute_roi_losses(baseline, trace, {i: hit for i in range(len(raw))}, 6)
    counts = result["counts"]
    assert (counts["baseline_correct"], counts["baseline_kept"]) == (5, 1)
    assert counts["tracknet_not_run"] == counts["window_top_incorrect"] == counts["window_top_not_selected"] == 1
    assert counts["wrong_hsv_on_baseline_lost_before_filter"] == counts["absent_at_fusion"] == 1
    assert counts["baseline_correct_removed_by_live_filter"] == counts["all_raw_correct_removed_by_live_filter"] == 1
    assert counts["raw_gains_over_baseline"] == counts["live_gains_over_baseline"] == 1
    assert result["live_filter_reasons"] == {"no_contact": 1}


def test_external_harness_compares_generic_and_rallyvision_exports(tmp_path):
    import json

    import numpy as np

    from benchmarks.eval_fixed_camera_ball import run, sha256

    data = tmp_path / "data"
    generic = tmp_path / "generic"
    rallyvision = tmp_path / "rallyvision"
    clips = []
    for match_format in ("singles", "doubles"):
        source = data / match_format
        source.mkdir(parents=True)
        video = source / "clip.mp4"
        video.write_bytes(b"external-only scoring does not decode video")
        labels = source / "ball.csv"
        labels.write_text("Frame,Visibility,X,Y\n0,1,160,180\n1,1,160,180\n2,0,0,0\n3,1,160,180\n4,0,0,0\n")
        clips.append(dict(id=match_format, format=match_format, frames=6, fps=30, video_sha256=sha256(video),
                          ball_sha256=sha256(labels), bounce_frames=[1, 5], bounce_review_windows=[[0, 5]]))

        exported = generic / match_format
        exported.mkdir(parents=True)
        (exported / "track.csv").write_text("frame,x,y\n1,320,180\n2,320,180\n3,30,20\n")
        (exported / "bounces.json").write_text("[]" if match_format == "singles" else "[1]")

        exported = rallyvision / match_format
        exported.mkdir(parents=True)
        ball = np.array([[320, 180], [10, 20], [np.nan, np.nan], [320, 180], [np.nan, np.nan], [10, 20]])
        np.savez(exported / "analysis.npz", fps=30, ball=ball)
        if match_format == "singles":
            (exported / "bounces.json").write_text(json.dumps(dict(fps=30, bounces=[
                dict(video_frame=1, ball_frame=None, valid=False), dict(video_frame=4, ball_frame=0, valid=True),
            ])))

    manifest = dict(size=[640, 360], source_size=[320, 360], ball_tolerance_px=6, bounce_tolerance_ms=80, clips=clips)
    report = run(manifest, data, None, None, 3, (), reference="generic",
                 external={"generic": (generic, False), "rallyvision": (rallyvision, True)})
    assert report["coverage_reference"] == "generic"
    assert report["coverage_vs_reference_by_clip"]["singles"]["rallyvision"] == {
        "ball": {"gained_frames": [0, 3], "lost_frames": [1]}, "bounce": {"gained_frames": [1, 5], "lost_frames": []},
    }
    assert report["coverage_vs_reference_by_clip"]["doubles"]["rallyvision"]["bounce"] is None
    summary = report["summary"]["all"]["rallyvision"]
    assert summary["fps"] is None
    assert summary["ball"]["outcomes"] == {
        "correct": 4, "mislocalized": 2, "missed": 0, "false_detection": 0, "correctly_absent": 4,
    }
    assert summary["bounce"]["tp"] == 2
    assert summary["bounce"]["scored_clips"] == 1
    assert report["summary"]["all"]["generic"]["ball"]["outcomes"]["false_detection"] == 2
    singles = next(row for row in report["per_clip"] if row["clip"] == "singles" and row["variant"] == "rallyvision")
    assert singles["bounce"]["matches"][0] == {"reference_frame": 1, "predicted_frame": 1, "offset_ms": 0}
    assert len(singles["coverage"]["reviewed"]) == 5


def test_external_export_rejects_duplicate_detections(tmp_path):
    from benchmarks.tracker_coverage import load_external

    (tmp_path / "track.csv").write_text("frame,x,y\n1,50,40\n1,60,20\n")
    with pytest.raises(ValueError, match="duplicate detection"):
        load_external(tmp_path, dict(frames=2, fps=30), (320, 240), (320, 240))


def test_gap_recovery_distinguishes_motion_estimates_from_pixel_support():
    import numpy as np

    from opencourtvision.ball.gap_estimate import estimate_short_gaps, support_estimates_with_image

    positions = np.array([[50 + 4 * i, 55 + i] for i in range(15)], float)
    positions[6:9] = np.nan
    observed = positions.copy()
    filled, estimated = estimate_short_gaps(positions, fps=30, image_size=(960, 540))
    assert np.flatnonzero(estimated).tolist() == [6, 7, 8]
    np.testing.assert_allclose(filled[6:9], [[74, 61], [78, 62], [82, 63]])
    np.testing.assert_array_equal(positions, observed)

    frames = [np.zeros((100, 120, 3), np.uint8) for _ in positions]
    frames[7][61:64, 77:80] = (150, 240, 240)
    # Frame 8 contains a persistent spot, so ±3-frame evidence excludes it.
    frames[8][62:65, 81:84] = 255
    frames[11][62:65, 81:84] = 255
    refined, supported = support_estimates_with_image(frames, positions, filled, estimated)
    assert np.flatnonzero(supported).tolist() == [7]
    np.testing.assert_array_equal(refined[7], [78, 62])
    assert np.isnan(refined[[6, 8]]).all()


def test_gap_estimation_preserves_an_empty_track():
    import numpy as np

    from opencourtvision.ball.gap_estimate import estimate_short_gaps

    positions = np.full((12, 2), np.nan)
    result, estimated = estimate_short_gaps(positions, fps=60, image_size=(960, 540))
    assert np.isnan(result).all()
    assert not estimated.any()


def test_center_crop_bounce_uses_only_a_coherent_observed_rebound():
    import numpy as np

    from opencourtvision.ball._fixed_camera.crop_recovery import recover_from_center_crop

    class CropDetector:
        bg = "full-frame background"
        ys = [32, 33, 34, 35, 34, 33, 32, 31]

        def set_background(self, frames):
            assert frames[0].shape == (288, 512, 3)
            self.bg = "crop background"

        def detect(self, frames):
            for frame in frames:
                index = int(frame[0, 0, 0])
                yield [(40 + index, self.ys[index - 4], 0.8)] if 4 <= index < 12 else []

    model = CropDetector()
    positions = np.array([[index, 1] for index in range(16)], float)
    positions[4:12] = np.nan
    frames = [np.broadcast_to(index, (540, 960, 3)) for index in range(16)]
    completed, recovered, bounces = recover_from_center_crop(model, frames, positions, [], fps=60)
    assert np.isnan(completed[7]).all()  # Eight missing frames do not cross the 150 ms re-inference threshold.
    assert not recovered.any()
    assert bounces == []

    positions[12] = np.nan
    completed, recovered, bounces = recover_from_center_crop(model, frames, positions, [], fps=60)
    assert np.flatnonzero(recovered).tolist() == list(range(4, 12))
    np.testing.assert_array_equal(completed[7], [271, 161])
    assert [bounce["frame"] for bounce in bounces] == [7]
    assert model.bg == "full-frame background"
