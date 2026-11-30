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

## Distinguish a crop limit from a tracker miss

Run the crop audit with the publisher CSV on the same zero-based frame grid as the exported moment. Supply an upper pan bound for that continuous shot. The audit checks both crop axes and measures detector error independently. Its optional conflict witness proves that two visible ball centers require more horizontal travel than the widest crop and the pan cap can allow, with four source pixels of tolerance for renderer rounding.

```sh
python -m benchmarks.reel_crop_audit \
  --trajectory work/reel-projected/crop_trajectory.json \
  --moment match166 --labels /path/to/000_ball.csv \
  --pan-limit 0.5 --acceleration-limit 1.35
```

On match166, the tracker locates frame 192 within **3.2 source pixels**. Keeping its ball center and frame 210's ball center in the same uninterrupted 9:16 shot would require bridging **832 px**. The 608 px viewport, 18 frames of maximum pan at 25 fps, and rounding allowance give **830.88 px**. The acceleration check allows maximum width throughout the shot and retains all 38 previously framed labels. Even with those relaxed width bounds, the right edge at frame 192 reaches only **x=1629.6** against the label at **x=1658**. A missing witness leaves the cause unresolved. The test applies to continuous crops at the supplied motion bounds. [Publisher's clip](https://huggingface.co/datasets/linfeng302/RacketVision/blob/85157ca21faa2abca96d837dd2b963738029bcc8/tennis/videos/match166_000.mp4)

Add `--retention-bound` with `--acceleration-limit` to bound how many labeled centers any continuous horizontal path could retain. This solve allows full-height crop width at every frame and relaxes player framing, zoom and vertical constraints. A bound below the label count proves a loss under the supplied caps. A bound equal to the full count leaves the real shot's feasibility unresolved. With 0.5 crop widths/s and 1.35 crop widths/s², match25 and match309 each have 44 recorded visible centers and an upper bound of 43. This bound applies even if the camera can choose which center to omit.

[Related work on ball tracking and virtual camera paths](reel_tracking_prior_art.md)

## Faint-flight and repeat-render checks

The faint-ball pass tests localized brightness changes against short flight hypotheses and requires nearby detector support before replacing an existing observation. It recovered all four remaining visible-position errors on the two development doubles clips, bringing match174 to **96.55% F1** and match187 to **97.73%**. It uses existing analysis frames and adds no TrackNet windows.

Four other clips were selected by camera view and match format before checking tracker output. The change leaves their reviewed positions and crop results unchanged. The doubles results below remain below the target. [RacketVision source folder, pinned revision](https://huggingface.co/datasets/linfeng302/RacketVision/tree/85157ca21faa2abca96d837dd2b963738029bcc8/tennis/videos)

| Independently selected clip | Ball F1 | Labeled ball centers in crop |
|---|---:|---:|
| match22 doubles | 89.80% | 43/50 |
| match213 doubles | 71.64% | 31/31 |
| match200 singles | 96.00% | 50/50 |
| match212 singles | 98.99% | 49/49 |

A follow-up diagnostic supplied hand-selected source-resolution tiles for 12 missed visible positions on the two doubles clips. The same checkpoint produced a candidate within 20 source pixels on **1/12** using its eight strongest components above 0.15. That diagnostic uses known failure regions and is separate from the independent scores.

On the four-clip timing panel, rebuilding the same moments with `--projected-track-cache` took **14.2 s**, compared with **15.8 s** for aligned legacy in the same pass. The first projected run with an empty position cache took **26.9 s** on Apple M4 with exported Core ML models available. The cold and warm projected runs produced identical ball positions and crop transforms. The cache fingerprints source footage, checkpoint, tracker code, decode settings and analysis frame timing. The warm result applies to repeat edits of the same moments.

## Reconnected flights and audited crop bounds

The projected mode now checks both directions when a track abruptly changes object. A repair requires the two paths to meet on measured, moving pixels. A separate check removes apparent detections during a visible offscreen flight when both the exit and reentry are supported. The reel can also adjust tilt for consecutive ball observations near a vertical edge, subject to its motion bounds and the vertical player framing of the original path.

| Clip and reference | Previous ball F1 | New ball F1 | Labeled centers in crop |
|---|---:|---:|---:|
| match22, publisher | 89.80% | 95.92% | 43/50 → 50/50 |
| match129, publisher | 95.00% | 96.30% | 40/40 → 40/40 |
| match213, publisher | 71.64% | 81.36% | 31/31 → 30/31 |
| match213, provisional source audit | 85.25% | 98.11% | 24/26 → 26/26 |

On match129, several measured flight chords converge on the same bright, desaturated pixel in frame 209. The neutral-ball pass fills that short positional gap.

The frozen match213 reference contains seven visible positions that follow a racket, hand or shoe. The source audit corrects or excludes those rows and adds the visible return at frame 70. The publisher reference remains the frozen comparison. Use `--reviewed-labels` on the crop audit to score a separate CSV and report both reference hashes. Match22 retained the same count of vertical player cuts. Its horizontal motion-box proxy showed one extra far-side exclusion and three extra frames with any exclusion, alongside ten fewer frames with an edge slicing a box.

A second group was selected before viewing tracker output. Exact positions and crop counts were unchanged by this update.

| Fresh to OpenCourtVision | Ball F1 | Labeled ball centers in crop |
|---|---:|---:|
| match303 doubles | 96.00% | 45/50 |
| match309 doubles | 82.98% | 41/44 |
| match326 doubles | 87.91% | 40/46 |
| match25 singles, low angle | 70.97% | 36/44 |

The fixed-camera pilot and holdout retained the same scored positions and bounce predictions. Prefetching analysis frames during first model startup reduced the median for the paired four-clip first-render panel from 28.5 to 26.8 seconds, with identical crop trajectories in the prefetch comparison. First render still takes longer than legacy.

On Apple M4, limiting the projected VideoToolbox crop filters to two threads lowered the median combined segment and mux time from 8.67 to 8.53 seconds over three alternating repeats on the same four clips. Decoded video and audio hashes matched. That run isolated the renderer with the same camera commands and encoder settings. The first-pass tracking and render speed gap remains open.

## Offline flight repair and camera steering

Use `--ball-tracker projected --offline-switch-recovery` to export a second pass for abrupt switches to court markings or other objects. The pass measures moving pixels along locally supported flights. When two paths compete, it prefers the one that crosses fewer discontinuities. It records measured replacements and abstentions separately. The steering track feeds the crop planner, and the offline track feeds the exported ball positions and ball statistics.

| Source | Ball F1 before → after | Visible truth in final crop |
|---|---:|---:|
| match84, zooming singles | 51.11% → 53.33% | 22/44 |
| match25, low-angle singles | 70.97% → 73.91% | 36/44 |
| match309, doubles | 82.98% → 93.48% | 41/44 |
| match240, 60 fps transfer clip | 77.89% → 84.21% | 49/49 |

Full source renders on both cold and warm position caches produced the same crop transforms as the preceding projected mode on those four clips. The tracker and repair share a decoded frame stream. Paired cache entries store both tracks atomically. A replay on 12 clips unseen during OCV development moved pooled F1 from 90.97% to 91.52%. It recovered three positions on match240 and preserved every previously correct reviewed position. The 12 clips come from the publisher's train split and the replay uses frozen detector outputs. [Independent replay and source hashes](../benchmarks/fixed_camera_ball/tracknet_comparison_m4/independent-reels.json) A source audit flagged three match309 publisher rows for independent review, so the displayed scores use the publisher CSV. [RacketVision dataset at the recorded revision](https://huggingface.co/datasets/linfeng302/RacketVision/tree/85157ca21faa2abca96d837dd2b963738029bcc8/tennis/videos)

## Native Core ML first renders

On Apple M4, the optional native Core ML runtime reduced the median of two clean, alternating four-clip first-render passes from **28.34 s to 21.65 s**. Both used the same TrackNetV3 checkpoint, full/detail exports, input packing, camera commands, and VideoToolbox settings. The benchmark produced byte-identical trajectory JSON and camera commands, plus identical decoded video and audio hashes over all 1,390 frames.

The timed runs used existing model exports and a previously compiled helper, with an empty reel position cache. Building the helper and creating initial exports are separate setup costs. The normal CLI using the locally built runtime also reproduced the four decoded outputs. See [the native runtime setup](../README.md#ocv-reel-ball-follow-916-reel-wip) for the optional macOS path. The earlier aligned legacy run completed in 15.8 s. [Paired first-render measurements](../benchmarks/fixed_camera_ball/tracknet_comparison_m4/native-first-render-m4.json)
