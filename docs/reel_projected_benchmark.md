# Projected ball tracking for the 9:16 reel

When the legacy color detector loses a pale, distant, or blurred ball, the reel centers on player activity. The opt-in `--ball-tracker projected` mode uses the fixed-camera tracker’s TrackNetV3 peaks, trajectory recovery, and local crops to supply ball positions. It uses the existing camera limits and player-motion fallback.

## Rendered comparison

Both sides are frames from the encoded 1080 × 1920 synthetic reels. The yellow ring marks the known ball center where it is visible.

![A dim ball is outside the legacy crop and inside the projected crop](media/reel-projected-comparison.png)

| Synthetic scene | Labeled ball in the legacy crop | Labeled ball in the projected crop |
|---|---:|---:|
| Clean control | 150/150 | 150/150 |
| Near-white ball | 60/150 | 150/150 |
| Near-white ball with occlusion | 60/93 | 93/93 |
| **Pooled** | **270/393 (68.70%)** | **393/393 (100.00%)** |

The gain is **31.30 percentage points**. Both paths stayed within the configured horizontal pan limit. The benchmark decoded the final MP4s and verified 391 projected centers within 0.45 output pixels. The two remaining in-crop centers were close enough to a crop boundary for the ball to be partially visible.

```sh
python -m benchmarks.reel_projected_bench \
  --tracknet-weights /path/to/TrackNet_best.pt \
  --render --work work/projected-reel --json work/projected-reel/metrics.json
```

On Apple Silicon, pass `--tracknet-coreml-cache /path/to/cache` to use the Core ML backend. See the [fixed-camera benchmark setup](../benchmarks/fixed_camera_ball/README.md#reproduce) for checkpoint provenance and installation.

## Real-footage check

All four clips were rendered through `ocv-reel` at their native frame rates, with both paths on the same clock and the vertical crop forced. Legacy uses the standard color-and-motion detector. Each run counted labeled, visible ball centers inside the exported crop on both axes, including frames where the tracker had no position. Coverage uses the sparse publisher labels. Singles are fresh to this project comparison. The doubles had already been used in tracker development. [RacketVision test videos](https://huggingface.co/datasets/linfeng302/RacketVision/tree/85157ca21faa2abca96d837dd2b963738029bcc8/tennis/videos)

| Clip | Set | Legacy | Projected | Gain |
|---|---|---:|---:|---:|
| match107 | Fresh singles | 47/49 | 47/49 | 0.0 pp |
| match134 | Fresh singles | 27/41 | 41/41 | +34.1 pp |
| match109 | Archived doubles | 32/34 | 33/34 | +2.9 pp |
| match129 | Archived doubles | 35/40 | 40/40 | +12.5 pp |
| **Pooled** | **4 clips** | **141/164 (86.0%)** | **161/164 (98.2%)** | **+12.2 pp** |

With a 20 px position tolerance after normalizing to 1920 × 1080, ball F1 was 38.10% for aligned legacy and 97.58% for projected. A wrong position counts as both a miss and a false positive. Float horizontal jerk p95 went down on each clip. The current timing pass with fresh processes and alternating mode order took 16.0 s for legacy and 28.1 s for projected across the four clips. The previous projected run took 28.5 s. Both passes include decode, model startup, tracking, planning and encoding with VideoToolbox. The projected measurements used a warm Core ML export cache on Apple M4.

| Doubles comparison against the previous projected mode | Ball F1 before → after | Ball centers in crop before → after |
|---|---:|---:|
| match166, development clip | 90.00% → 97.50% | 35/39 → 38/39 |
| match174, separate test clip | 90.70% → 90.70% | 42/42 → 42/42 |
| match187, separate test clip | 96.55% → 96.55% | 38/43 → 38/43 |

The recovery pass finds compact moving ball pixels near contact and rejects detections between a supported offscreen exit and return. With no verified contacts, the camera can anticipate a measured excursion. It accepts a correction only when it retains prior observations inside the crop, passes the camera motion limits, and preserves the player-framing counts of the input camera path. On match166, the correction keeps the labeled leftward flight at frames 210, 215, and 220 in frame. The ball is tracked at frame 192 and remains outside the crop. In the seven-clip comparison, no previously retained labeled ball centers were cut. Player-edge slicing went up by two frames on match107 and one frame on match174, and down by ten frames on match166. These counts use motion boxes as a proxy for player positions. [RacketVision match166](https://huggingface.co/datasets/linfeng302/RacketVision/blob/85157ca21faa2abca96d837dd2b963738029bcc8/tennis/videos/match166_000.mp4)

The benchmark with the original five synthetic scenes gives the same default-mode metrics as upstream `7316497`. On the clean control in the added stress panel, localization within 5 source pixels goes from 148/150 to 149/150, and both renders keep all 150 visible centers inside the crop.
