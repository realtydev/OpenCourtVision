# Fixed-camera tennis ball benchmark

This pilot freezes four 25 fps clips from the published RacketVision tennis test split. Each clip comes from a different publisher match ID. Singles clips cover a hard and a grass court. Doubles clips cover two hard courts. The camera stays on the same wide end-court view throughout each clip. All four are professional broadcast excerpts, so the pilot measures fixed-camera performance within that domain. A club-phone release evaluation still needs its own cohort. [RacketVision dataset and data terms](https://huggingface.co/datasets/linfeng302/RacketVision/tree/85157ca21faa2abca96d837dd2b963738029bcc8)

| Clip | Format | Surface | Frames | Reviewed ball frames | Floor bounces in reviewed windows |
|---|---|---|---:|---:|---:|
| match100 | Singles | Hard | 250 | 50 | 6 |
| match105 | Singles | Grass | 249 | 50 | 1 |
| match109 | Doubles | Hard | 240 | 50 | 0 |
| match11 | Doubles | Hard | 249 | 50 | 3 |

The [canonical pilot manifest](manifest.json) pins the original videos, sparse publisher ball labels, exact file hashes, and source-audited bounce references. For `match100`, it scores the floor rebound at frame 153 and reviews frames 148–168, including the subsequent racket strike around frames 164–165. The [original frozen manifest](pilot_frozen_manifest.json) preserves the reference at frame 165 and the original review window for historical comparisons. The canonical manifest records the audit and the frozen manifest's SHA-256.

Bounce precision and recall are limited to the reviewed windows, which include selected contact-only sequences. Ball scoring uses the publisher's 200 labeled frames, including 21 marked invisible. No footage or checkpoint is bundled.

## Protocol

- Both variants decode the same source frames at their native 25 fps and run on the same 960×540 frames. Both use the official, hash-checked badminton TrackNetV3 checkpoint. The OCV variant uses its HSV/Kalman ROI tracker, TrackNet reacquisition and live filter. The full-frame baseline evaluates each eight-frame window and reports the highest-scored blob. These choices compare OCV against running the same network on every frame. [TrackNetV3 checkpoint source](https://github.com/qaz812345/TrackNetV3#pretrained-weights)
- Ball TP requires a visible label and a prediction at most 6 px away. A prediction on an invisible frame is an FP. A visible prediction outside tolerance is both an FP and an FN. The localization percentiles use every visible frame with a finite prediction, including predictions outside tolerance.
- OCV reports its native bounce output. TrackNet emits ball positions, so the baseline applies OCV's image-space rebound rule and temporal deduplication to its tracks. No audio or court calibration is provided to either variant. Bounce matching is one-to-one within each reviewed interval at ±80 ms (two frames). Matched mean absolute timing error uses true positives.
- Each variant includes tracking and bounce postprocessing. The harness alternates variant order across warm repeats. The aggregate divides total frames by the sum of median per-clip runtimes. Video decode, shared median-background preparation, model loading, warm-up and scoring are excluded. TrackNet receives 512×288 inputs in both original variants.

## Original comparison on Apple M4

Measured on November 29, 2026 using Apple MPS, PyTorch 2.15.0, and the [original frozen pilot reference](pilot_frozen_manifest.json). [Raw measurements](results_m4.json)

| Cohort | Tracker | Ball P / R / F1 | Ball position error p50 / p90 | Bounces found | Bounce F1 | Matched bounce MAE | Tracking FPS |
|---|---|---:|---:|---:|---:|---:|---:|
| All | OpenCourtVision | 44.4% / 28.5% / 34.7% | 38.5 / 309.44 px | 4/10 | 47.1% | 30 ms | 144.1 |
| All | Full-frame TrackNetV3 | 91.5% / 72.1% / 80.6% | 1.9 / 4.27 px | 7/10 | 77.8% | 22.86 ms | 45.1 |
| Singles | OpenCourtVision | 56.4% / 31.3% / 40.3% | 1.97 / 296.76 px | 4/7 | 61.5% | 30 ms | 153.8 |
| Singles | Full-frame TrackNetV3 | 90.3% / 65.7% / 76.0% | 2.21 / 5.74 px | 5/7 | 83.3% | 24 ms | 42.9 |
| Doubles | OpenCourtVision | 33.3% / 25.0% / 28.6% | 65.24 / 386.21 px | 0/3 | 0.0% | — | 135.4 |
| Doubles | Full-frame TrackNetV3 | 92.8% / 80.0% / 85.9% | 1.79 / 3.63 px | 2/3 | 66.7% | 20 ms | 47.6 |

OpenCourtVision ran 3.19× as fast using 38 TrackNet windows out of the baseline's 126. Full-frame TrackNetV3 recovered 129 of 179 visible ball locations within 6 px. OpenCourtVision recovered 51. The bounce score covers 4.88 seconds across the selected windows. The three doubles bounces are from one clip. Timing error is conditional on a match, so the detection counts belong alongside it.

## Full-frame mode and ROI ablation

The five-way run uses the same frozen pilot reference, clips, checkpoint, and scoring tolerances as the original comparison.

- `ocv` is the original ROI cascade with live filtering.
- `ocv_roi_raw` scores the fused ROI track before live filtering and applies the baseline bounce heuristic to it.
- `tracknet_full` is the independent, full-frame top-peak baseline.
- `ocv_full` runs `BallEngine(tracking_mode="tracknet_full")`, preserving accepted TrackNet peaks as position anchors.
- `ocv_full_live` adds the existing live filter to those full-frame peaks.

Each mode is timed independently over three warm repeats per clip with rotating mode order. An untimed trace records which frames the ROI cascade submitted to TrackNet, the strongest peak before chain selection, the selected TrackNet peak and HSV fill, the raw fused track, and the live track. Loss accounting starts from frames where the full-frame baseline was correct. The pre-filter diagnostic partitions raw misses into unsampled, sampled with a missing or wrong top peak, and sampled with a correct top peak that failed to survive chain selection and fusion. Filter reasons can overlap for a given lost frame.

### Results

Measured on Apple M4 with MPS over 988 decoded frames. Ball position tolerance was 6 px and bounce tolerance was ±80 ms. [Raw ablation measurements](ablation_m4.json)

| Mode | Ball P / R / F1 | Ball position error p50 / p90 | Bounces matched | Bounce F1 | Matched bounce MAE | Tracking FPS |
|---|---:|---:|---:|---:|---:|---:|
| Original ROI + live filter | 44.4% / 28.5% / 34.7% | 38.5 / 309.44 px | 4/10 | 47.1% | 30 ms | 149.3 |
| ROI before live filter | 40.0% / 35.8% / 37.8% | 44.77 / 309.21 px | 4/10 | 47.1% | 30 ms | 157.1 |
| Full-frame TrackNetV3 baseline | 91.5% / 72.1% / 80.6% | 1.9 / 4.27 px | 7/10 | 77.8% | 22.86 ms | 52.5 |
| OCV full-frame | 91.5% / 72.1% / 80.6% | 1.9 / 4.27 px | 7/10 | 77.8% | 22.86 ms | 51.7 |
| OCV full-frame + live filter | 95.0% / 63.1% / 75.8% | 1.94 / 3.84 px | 6/10 | 70.6% | 26.67 ms | 49.6 |

| Cohort | Mode | Ball F1 | Bounces matched | Bounce F1 | Matched bounce MAE | Tracking FPS |
|---|---|---:|---:|---:|---:|---:|
| Singles | Original ROI + live filter | 40.3% | 4/7 | 61.5% | 30 ms | 213.8 |
| Singles | ROI before live filter | 39.6% | 4/7 | 61.5% | 30 ms | 243.8 |
| Singles | Full-frame TrackNetV3 baseline | 76.0% | 5/7 | 83.3% | 24 ms | 63.6 |
| Singles | OCV full-frame | 76.0% | 5/7 | 83.3% | 24 ms | 63.7 |
| Singles | OCV full-frame + live filter | 70.4% | 4/7 | 72.7% | 30 ms | 55.5 |
| Doubles | Original ROI + live filter | 28.6% | 0/3 | 0.0% | — | 114.2 |
| Doubles | ROI before live filter | 35.7% | 0/3 | 0.0% | — | 115.3 |
| Doubles | Full-frame TrackNetV3 baseline | 85.9% | 2/3 | 66.7% | 20 ms | 44.5 |
| Doubles | OCV full-frame | 85.9% | 2/3 | 66.7% | 20 ms | 43.3 |
| Doubles | OCV full-frame + live filter | 82.0% | 2/3 | 66.7% | 20 ms | 44.7 |

### Where correct ball detections were lost

Of the 129 frames the baseline got right, the ROI cascade kept 45 through the live filter. It also found 6 frames the baseline missed, for 51 correct positions in total.

| Outcome on a baseline-correct frame | Singles | Doubles | Total |
|---|---:|---:|---:|
| TrackNet window did not run and fusion missed | 34 | 35 | 69 |
| Window ran, strongest peak was missing or wrong and fusion missed | 0 | 1 | 1 |
| Window ran, strongest peak was correct and fusion missed | 1 | 3 | 4 |
| Fusion was correct and the live filter removed it | 4 | 6 | 10 |
| Retained through the live filter | 26 | 19 | 45 |

Before live filtering, the ROI cascade missed 74 baseline-correct frames. Of those, 62 had an incorrect HSV fill, 9 had no output and 3 used an incorrect TrackNet chain position. These describe the output on the same 74 frames.

The live filter removed 13 correct ROI positions overall, including 3 the baseline missed, and eliminated 32 false positives. Its reasons for the 13 correct removals were no contact (8), no flight (3) and rejected segments (2). Applied to full-frame detections, the filter removed 16 correct positions and 6 false positives, and lost one matched bounce.

The largest loss came from running TrackNet too infrequently to correct the ROI track on this pilot. OCV full-frame matched the baseline ball and bounce scores. The clips have no audio cues or court calibration, and the doubles bounce denominator is three events.

## Trajectory-supported recovery

The opt-in `ocv_hybrid` mode preserves the baseline's full-frame peaks and decodes weaker peaks at threshold 0.30 on frames where the usual 0.50 decoder is empty. It accepts a unique unmasked weak peak within 20 px at 960×540 of a track interpolated between two strong anchors, across gaps of up to eight frames. The track stores a recovered-frame mask and assigns those detections a lower heuristic confidence. The rebound detector checks vertical reversal and rejects strong horizontal turnbacks before the time-based suppression step.

We tried HSV gap fill and shifted TrackNet windows on the original four pilot clips. The HSV probe added two true positions and one false bounce. We selected the same-pass weak-peak decode and rebound check on those pilot clips. We then froze [four additional RacketVision clips](holdout_manifest.json) before looking at any tracker outputs for them. The additional clips cover two singles and two doubles views, including a lower, oblique doubles camera, with 200 labeled ball frames and five visually reviewed bounces. Scores use the same 6 px and ±80 ms criteria. The holdout tests transfer across match IDs within the same dataset.

### Recovery results on Apple M4

Both modes ran on MPS three times per clip, with order rotated and decode and model warm-up excluded from tracking FPS. The archived pilot measurements use the original frozen reference. [Pilot measurements](recovery_pilot_m4.json) · [Holdout measurements](recovery_holdout_m4.json)

| Set | Mode | Ball P / R / F1 | Correct / visible positions | Bounces matched | Bounce F1 | Matched bounce MAE | Tracking FPS |
|---|---|---:|---:|---:|---:|---:|---:|
| Original pilot | TrackNetV3 | 91.5% / 72.1% / 80.6% | 129/179 | 7/10 | 77.8% | 22.86 ms | 60.8 |
| Original pilot | OCV hybrid | 91.1% / 79.9% / 85.1% | 143/179 | 8/10 | 84.2% | 15 ms | 57.3 |
| Untouched holdout | TrackNetV3 | 67.2% / 46.7% / 55.1% | 86/184 | 2/5 | 44.4% | 0 ms | 46.1 |
| Untouched holdout | OCV hybrid | 69.1% / 52.2% / 59.4% | 96/184 | 3/5 | 66.7% | 0 ms | 45.8 |

The pilot gained 14 correct ball positions and added two false positives. The holdout gained ten correct positions and added one false positive. Holdout ball F1 rose from 53.8% to 59.3% in singles and from 56.4% to 59.6% in doubles. On holdout doubles, the number of matched bounces stayed at one and the hybrid removed both spurious calls.

Both modes used 126 TrackNet windows on the pilot and 134 on the holdout. The absolute tracking numbers come from this M4 setup. Bounce labels cover 10 events on the pilot and five on the holdout. The model weights and broadcast dataset are shared across both runs. Club-phone accuracy remains unmeasured.

## Reproduce

Run from the repository root with the existing dev and ball extras installed. The download uses the pinned dataset revision in the manifest.

```sh
python - <<'PY'
import json
import subprocess
from pathlib import Path

root = Path("benchmarks/fixed_camera_ball")
for manifest_path in (root / "manifest.json", root / "holdout_manifest.json"):
    manifest = json.loads(manifest_path.read_text())
    base = f"https://huggingface.co/datasets/{manifest['source']}/resolve/{manifest['revision']}"
    for clip in manifest["clips"]:
        folder = Path("work/fixed-camera") / clip["id"]
        folder.mkdir(parents=True, exist_ok=True)
        for asset, name in (("video", "clip.mp4"), ("ball", "ball.csv")):
            subprocess.run(["curl", "-fL", "--retry", "2", f"{base}/{clip[asset]}", "-o", str(folder / name)], check=True)
PY
ocv-fetch-weights tracknetv3 --dest work/fixed-camera/cache/tracknetv3
python -m benchmarks.eval_fixed_camera_ball \
  --manifest benchmarks/fixed_camera_ball/pilot_frozen_manifest.json --data work/fixed-camera \
  --weights work/fixed-camera/cache/tracknetv3/TrackNet_best.pt \
  --variants ocv ocv_roi_raw tracknet_full ocv_full ocv_full_live \
  --out work/fixed-camera/ablation-m4.json
```

For the two-way recovery benchmark, run the same command with
`--variants tracknet_full ocv_hybrid` for each manifest and give each run a separate output path.

For the current pilot and a paired tracking-speed comparison, select `manifest.json` and
`--variants ocv_hybrid_boundary ocv_hybrid_projected_rebound --repeats 6`. On Apple
Silicon, add `--coreml-cache work/fixed-camera/coreml` with the optional Core ML
dependency installed. Use the same variants with `pilot_frozen_manifest.json` to
compare against the original bounce references. Both manifests use the same downloaded
videos and ball labels.

## Audit tracker coverage

The same scorer accepts a local manifest for reviewed club footage. For each tracker and clip, `per_clip[].coverage` lists every reviewed frame with its reference position, detection, pixel error, and outcome. Outcomes distinguish a correct location, a wrong location, a missing detection, a false detection on a reviewed absent frame, and a correctly absent ball. Unreviewed frames do not affect the ball score. The bounce audit lists one-to-one matches with signed offsets, missed reference frames, and false calls inside the reviewed windows.

`coverage_vs_reference_by_clip` lists exact reviewed ball and bounce frames gained or lost against the reference tracker. TrackNetV3 is the reference when `tracknet_full` is selected. Use `--reference NAME` to choose another tracker.

To compare a tracker from the [OpenCourt repository list](https://github.com/stars/realtydev/lists/opencourt), run it on the exact pinned `clip.mp4` for each clip. Save its results in a directory named for the clip ID under an export root, then pass `--external NAME=EXPORT_ROOT`. The harness reads:

- `track.csv` with columns `frame,x,y`, where frames are zero-based and coordinates are pixels at the manifest's scoring size. Include one row per detected frame. A header-only file represents a completed run with no detections.
- Optional `bounces.json` containing an array of zero-based predicted bounce frames. An empty array records a completed run with no predicted bounces. If the file is absent, bounce coverage is unavailable for that clip.

For [RallyVision](https://github.com/rayzhao27/rallyvision), use `--rallyvision EXPORT_ROOT` to read its native `analysis.npz` and `bounces.json` from each clip directory. The adapter maps the padded tracking coordinates back to the benchmark image and scores `video_frame` as the bounce prediction. It includes bounces without a valid court placement. RallyVision's three project checkpoints are required to produce those exports and are kept in its authors' local model directory. [RallyVision checkpoint configuration](https://github.com/rayzhao27/rallyvision/blob/main/configs/paths.yaml)

```sh
python -m benchmarks.eval_fixed_camera_ball \
  --manifest benchmarks/fixed_camera_ball/manifest.json --data work/fixed-camera \
  --weights work/fixed-camera/cache/tracknetv3/TrackNet_best.pt \
  --variants tracknet_full ocv_hybrid --rallyvision work/rallyvision \
  --out work/fixed-camera/coverage-with-rallyvision.json
```

Supply only export inputs to score archived runs without loading a model. Imported results report no FPS because the harness does not time external inference. The detailed audit and import run outside the timed tracking loop.

### Evaluate short gap recovery

Compare `ocv_hybrid` with opt-in benchmark variants:

- `ocv_hybrid_estimated` fills short gaps from the surrounding motion.
- `ocv_hybrid_image_support` uses the same proposals and keeps positions with compact, transient image contrast.
- `ocv_hybrid_image_crop` adds a TrackNet pass over a centered crop during sustained gaps. The crop preserves more ball pixels before network input resizing. A new bounce requires a contiguous crop track with several observed positions on each side of the rebound.
- `ocv_hybrid_fast_crop` follows local pixel motion during sustained gaps and accepts a new bounce only when the observed path reverses vertically. It adds no TrackNet windows. It uses fused FP16 inference on MPS and validates all of its bounce calls against observed descent, ascent, and lateral motion.
- `ocv_hybrid_budget_crop` adds native 128×128 TrackNet tiles around moving observations on either side of a gap.
- `ocv_hybrid_detail_crop` evaluates a native 384×216 crop biased toward the far court during sustained gaps.
- `ocv_hybrid_weak_crop` adds motion-linked full-frame heatmap candidates to the detail crop. The extra candidates reuse the full-frame forward pass.
- `ocv_hybrid_trajectory_crop` uses the same forward passes and checks additional local maxima against a motion trajectory. For new bounce calls it looks for an observed rebound around a track discontinuity.
- `ocv_hybrid_trajectory_color` also checks disputed ball positions against the clip's learned ball color and local motion.
- `ocv_hybrid_residual` searches near supported flight paths for missing ball observations, centers elongated motion streaks, and checks weak detections against the locally registered background. These position corrections reuse the trajectory variant's model passes and bounce calls.
- `ocv_hybrid_boundary` also checks competing heatmap peaks against nearby flight anchors and suppresses distractors between a supported top-edge exit and re-entry. The existing bounce calls are preserved.
- `ocv_hybrid_projected_rebound` additionally looks for shallow floor rebounds in two measured flight arcs. Ball positions and the number of model passes stay the same as in the boundary variant.

Motion estimates and image-supported gap fills preserve the original bounce calls. The original centered crop can add bounces from its own TrackNet observations. The budget, detail, and weak variants use the fast crop's bounce pipeline independently of their additional ball observations. The trajectory variant retains those accepted bounce calls and can add separately verified rebounds. Its final position estimates do not supply bounce evidence.

On Apple Silicon, install `coremltools` in the benchmark environment and pass `--coreml-cache work/fixed-camera/coreml` to run the detail, weak, and trajectory variants with Core ML configured for CPU and Neural Engine. The harness exports its local TrackNet checkpoint once per input size and excludes model conversion and warm-up from tracking FPS. Keep the generated model packages in the local work directory.

The report includes baseline TrackNet localization in `tracknet_ball` and marks added locations with `position_source` in the reviewed frames. Bounce observations include their coordinates where available, and the fast variant records each rejected bounce and its reason. Use the same reference version when comparing bounce scores across runs.

On the four public RacketVision holdout clips, the earlier weak variant recovered all nine visible positions previously unique to the original centered crop. Compared with the fast variant in two warm repeats per clip on Apple M4, its ball F1 rose from 61.77% to 83.06% (101 to 152 correct positions), and tracking throughput rose from 55.71 to 91.60 FPS. Both matched three of five reviewed bounces at the reference frame with zero false calls in those windows. The fast variant used MPS and the weak variant used Core ML. These clips informed the recovery design and serve as a regression set for this comparison.

### Projected rebound results on Apple M4

Six warm repeats per clip used Core ML for both variants. Each report records the reference manifest and its SHA-256. The frozen pilot report scores the exact same predictions and retains the same timing samples.

| Reference | Ball F1 | Bounces matched, boundary → projected | Reviewed false calls, projected | Tracking FPS, boundary → projected |
|---|---:|---:|---:|---:|
| [Canonical pilot](projected_rebound_m4/pilot.json) | 98.32% | 9/10 → 10/10 | 0 | 216.93 → 219.04 |
| [Frozen pilot](projected_rebound_m4/pilot-frozen.json) | 98.32% | 9/10 → 9/10 | 0 | 216.93 → 219.04 |
| [Holdout](projected_rebound_m4/holdout.json) | 96.76% | 5/5 → 5/5 | 0 | 181.51 → 179.99 |

The [full-frame TrackNetV3 comparison](tracknet_comparison_m4/README.md) includes a paired run on the same Core ML backend, frame-level examples, and an exploratory BallTrack result on the public holdout.
