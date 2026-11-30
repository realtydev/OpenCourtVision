# Full-frame TrackNetV3 comparison on Apple M4

Both modes use the same TrackNetV3 checkpoint, 960×540 benchmark frames, 512×288 full-frame inputs and Core ML configured for CPU and Neural Engine. OpenCourtVision adds a native-resolution detail crop and uses the opt-in projected-rebound pipeline. The top-peak baseline uses the highest-scoring TrackNetV3 blob per frame. For bounce scoring, it uses OpenCourtVision's raw rebound heuristic on those positions.

Each clip ran four warm repeats with alternating variant order. Tracking FPS includes bounce postprocessing and excludes video decode, shared background preparation, model loading, warm-up and scoring. Ball scoring uses a 6 px tolerance. Bounce scoring uses ±80 ms within reviewed windows. These public clips informed development.

| Public set and tracker | Ball F1 | Bounces matched | Reviewed false calls | Tracking FPS |
|---|---:|---:|---:|---:|
| Pilot · TrackNetV3 top peak | 80.62% | 6/10 | 2 | 346.17 |
| Pilot · OpenCourtVision | 98.32% | 10/10 | 0 | 238.97 |
| Holdout · TrackNetV3 top peak | 55.13% | 2/5 | 2 | 352.54 |
| Holdout · OpenCourtVision | 96.76% | 5/5 | 0 | 218.11 |

The [pilot report](pilot.json) and [holdout report](holdout.json) contain frame-level coverage, bounce matches and paired timing samples. The chart uses these scores and the measured TrackNet ball centers around the two reviewed contacts in match100.

![Ball F1 head-to-head and measured match100 ball trajectory](tracker-evidence.png)

A separate position-only probe scored RacketVision BallTrack at **91.11% ball F1** on the same four holdout clips, using its published checkpoint at 512×288 and a 0.25 peak threshold. OpenCourtVision scored **96.76%** on those labels. The probe used cached detector output without paired speed or bounce measurements. [Probe report](racketvision-holdout.json)

## Frame-level examples

- **match100, frames 152–165.** Ball motion flattens around the shallow floor rebound at frame 153. The sharp reversal around 164–165 coincides with racket contact. The canonical pilot scores frame 153 and keeps the racket contact in a reviewed window. [Publisher's clip](https://huggingface.co/datasets/linfeng302/RacketVision/blob/85157ca21faa2abca96d837dd2b963738029bcc8/tennis/videos/match100_000.mp4)
- **match101, frames 51 and 84.** The hybrid recovers both reviewed rebounds after a stationary distractor competes with the moving ball. Both matches have zero frame offset. [Publisher's clip](https://huggingface.co/datasets/linfeng302/RacketVision/blob/85157ca21faa2abca96d837dd2b963738029bcc8/tennis/videos/match101_000.mp4)
- **match109, frames 81 and 153.** Nearby flight observations support the ball when the strongest heatmap peak loses it or lands off center. The final mode scores both frames within 6 px. [Publisher's clip](https://huggingface.co/datasets/linfeng302/RacketVision/blob/85157ca21faa2abca96d837dd2b963738029bcc8/tennis/videos/match109_000.mp4)

## Reproduce

Download the data and checkpoint as described in the [benchmark README](../README.md#reproduce). Run the following from the repository root with the ball extras and Core ML tools installed.

```python
import json
from pathlib import Path

from benchmarks import eval_fixed_camera_ball as benchmark

root = Path("benchmarks/fixed_camera_ball")
data = Path("work/fixed-camera")
weights = data / "cache/tracknetv3/TrackNet_best.pt"
cache = data / "coreml"


def full_frame_coreml(weights, device):
    return benchmark.CoreMLTrackNet(weights, cache, (512, 288))


benchmark.TrackNetV3 = full_frame_coreml
for name in ("manifest.json", "holdout_manifest.json"):
    manifest = json.loads((root / name).read_text())
    report = benchmark.run(
        manifest,
        data,
        weights,
        None,
        4,
        ("tracknet_full", benchmark.PROJECTED_REBOUND_VARIANT),
        reference="tracknet_full",
        coreml_cache=cache,
    )
    report["protocol"]["coreml_neural_engine_variants"].insert(0, "tracknet_full")
    (data / f"head-to-head-{name}").write_text(json.dumps(report, indent=2) + "\n")
```

## Authors’ complete TrackNetV3 predictor

We also ran the authors’ unmodified `predict.py` with both published checkpoints and the default weighted temporal ensemble. This compares complete configurations on the same public source clips and reviewed labels. The [frame-level report](tracknetv3-author.json) contains all eight source and label hashes, coverage on 400 positions, and every reviewed bounce offset.

| Set and tracker | Ball F1 | Correct ball centers | Bounces matched | Reviewed false bounce calls | Matched bounce MAE |
|---|---:|---:|---:|---:|---:|
| Pilot · TrackNetV3 top peak | 80.62% | 129 | 6/10 | 2 | 20 ms |
| Pilot · Authors’ TrackNetV3 + InpaintNet | 88.64% | 160 | 5/10 | 2 | 16 ms |
| Pilot · OpenCourtVision | **98.32%** | **176** | **10/10** | **0** | 16 ms |
| Holdout · TrackNetV3 top peak | 55.13% | 86 | 2/5 | 2 | 0 ms |
| Holdout · Authors’ TrackNetV3 + InpaintNet | 54.07% | 103 | 2/5 | 1 | 0 ms |
| Holdout · OpenCourtVision | **96.76%** | **179** | **5/5** | **0** | 0 ms |

The authors’ pipeline missed both match101 floor bounces at frames 51 and 84. OpenCourtVision matched both exactly. Author-run predictions match 6/10 bounces on the frozen pilot and average 20 ms absolute timing error among those matches.

The complete predictor uses its native video decoder, full-clip background median, 512 × 288 PIL inputs, and stride-one windows of eight images and sixteen coordinates. It decodes the largest contour at a heatmap threshold above 0.5 before applying the authors’ mask and learned rectification. The M4 run used PyTorch MPS FP32 and batch size two. The top-peak control and OpenCourtVision used the Core ML protocol above. The timing of predicted contacts uses the same raw OCV bounce heuristic for both TrackNetV3 arms. The published tracking FPS table above covers the paired Core ML run. [Pinned authors’ source](https://github.com/qaz812345/TrackNetV3/blob/6eda442ada1740573f200f836d93edc9a541ee86/predict.py)

From that upstream checkout, with both checksummed weights and an original source clip, run:

```sh
python predict.py --video_file /path/to/clip.mp4 \
  --tracknet_file /path/to/TrackNet_best.pt \
  --inpaintnet_file /path/to/InpaintNet_best.pt \
  --eval_mode weight --batch_size 2 --save_dir /path/to/predictions
```

For constrained Apple Silicon memory, the local run used zero data-loader workers and four Torch CPU threads. Confirm that the prediction CSV contains one record per source exposure. Map the positive-visibility rows to the 960 × 540 evaluation grid at half source X and Y. Score with the evaluator’s six-pixel ball tolerance and run `raw_bounces` before matching events within the manifest’s 80 ms tolerance.
