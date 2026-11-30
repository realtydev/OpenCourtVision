# Projected ball tracking for the 9:16 reel

When the legacy color detector loses a pale, distant, or blurred ball, the reel centers on player activity. The opt-in `--ball-tracker projected` mode uses the fixed-camera tracker’s TrackNetV3 peaks, trajectory recovery, and local crops to supply ball positions. It uses the existing camera limits and player-motion fallback.

## Rendered comparison

Both sides are frames from the encoded 1080 × 1920 synthetic reels. The yellow ring marks the known ball center where it is visible.

![A dim ball is outside the legacy crop and inside the projected crop](media/reel-projected-comparison.png)

| Synthetic scene | Labeled ball in the legacy crop | Labeled ball in the projected crop |
|---|---:|---:|
| Clean control | 150/150 | 150/150 |
| Near-white ball | 60/150 | 150/150 |
| Near-white ball with occlusion | 60/93 | 73/93 |
| **Pooled** | **270/393 (68.70%)** | **373/393 (94.91%)** |

The gain is **26.21 percentage points**. Both paths stayed within the configured horizontal pan limit. The projected path's highest measured ratio was 0.996 of that limit. The benchmark also decoded the final MP4s and checked that the visible ball agreed with the recorded crop on unambiguous frames. All 373 in-frame projected centers agreed within 0.45 output pixels.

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

With a 20 px position tolerance after normalizing to 1920 × 1080, ball F1 was 38.10% for aligned legacy and 97.58% for projected. A wrong position counts as both a miss and a false positive. Float horizontal jerk p95 went down on each clip. One dedicated timing pass with fresh processes and alternating mode order took 15.8 s for legacy and 28.5 s for projected across the four clips, including decode, model startup, tracking, planning and encoding with VideoToolbox. The projected measurements used a warm Core ML export cache on Apple M4.

The benchmark with the original five synthetic scenes gives the same default-mode metrics as upstream `7316497`. On the clean control in the added stress panel, localization within 5 source pixels moves from 148/150 to 145/150, while both renders keep all 150 visible centers inside the crop.
