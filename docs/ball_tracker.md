# Own ball tracker (phase 1)

Status: research, draft. Code in `opencourtvision/ball/own/` (model, physics, fast paths) and `tools/ball_tracker/`
(Mac pipeline). Labels, footage and trained weights are private and never committed. The code stays MIT.
Weights and checkpoints the project publishes from this tracker are CC BY-NC 4.0
([LICENSE-MODELS-DATA](../LICENSE-MODELS-DATA)). This tracker is not a row in `models/registry.yaml`. That file
lists third-party models only, and those rows are unchanged.

## Licence check (18 Oct 2026, GitHub licence metadata + LICENSE files)

| Project | Code licence | Weights | Ship / derive? |
|---|---|---|---|
| TrackNet v1 (NYCU, nol.cs.nctu.edu.tw GitLab) | none found (host unreachable 18 Oct; no licence in any mirror) | trained on the TrackNet tennis set (broadcast video, no licence) | No. Paper ideas only |
| TrackNetV2 (NYCU GitLab; ChgygLin/TrackNetV2-pytorch) | none stated | badminton set, no licence stated | No. Paper ideas only |
| TrackNetV3 (qaz812345/TrackNetV3) | MIT; the LICENSE (updated Aug 2026) explicitly covers the pretrained checkpoints | MIT, but trained on the Shuttlecock Trajectory Dataset (badminton; dataset rights not stated) | Code: yes (already vendored for engine-v2 re-acquire). Weights: legally MIT, data provenance for counsel; not used for the own tracker |
| WASB-SBDT (nttcom) | MIT | Google Drive checkpoints per sport; tennis ones trained on the TrackNet v1 tennis set (no licence) | Code: yes with notice. Tennis weights: no |
| yastrebksv/TrackNet (the S0 research ball) | none | none | No. Measurement only, as today |
| yastrebksv/TennisProject, TennisCourtDetector | none | none | No |
| ArtLabss/tennis-tracking | Unlicense | uses NYCU TrackNet weights + YOLOv3 | Code ideas only; weights no |
| abdullahtarek/tennis_analysis | none; Ultralytics (AGPL) | YOLO | No |
| Chang-Chia-Chi/TrackNet-Badminton (TF2) | MIT | badminton | Code yes; not needed |
| alenzenx/TracknetV3 (attention variant) | MIT | badminton | Code yes; not needed |
| HaydenFaulkner/Tennis | MIT | event models (not ball) | Not relevant |
| Ultralytics YOLO | AGPL-3.0 | AGPL | Never |

Decision: permissive code exists (TrackNetV3, WASB), but every available tennis weight traces back to data without a
licence. So the tracker is written from the papers' description (TrackNet: heatmap over stacked frames) as our own
code and trained from scratch on our own pseudo-labels only. No third-party code or weights in it.

## Design

* `heatnet.py`: 3 stacked RGB frames + 2 in-model frame differences -> 1 heatmap (middle frame), 4-level U-Net with
  additive skips. base=16: 354,641 parameters (~1.4 MB fp32 / 0.7 MB fp16), ~7.5 GMAC at 768x432.
* `physics.py`: arcs (quadratic/cubic in time), outlier rejection, in-arc filling, events (hit near player boxes or
  depth reversal; bounce = sharp drop of image-y velocity with horizontal direction kept).
* `fastpath.py`: court ROI (homography), motion-tile gating, physics-predicted crop tracking, fp16. Each is A/B tested
  against the plain pass by `eval_heldout.py` and kept only if faster without losing accuracy.
* Training (Mac only, M2 Pro 16 GB, nice 20): physics-filtered pseudo-labels from engine-v2 (own HSV code), crops
  384x224, fp16 autocast, hard-example subset, early stopping, then one self-training round (net + teacher, physics
  re-filter). A/B arm: same minutes on all labelled frames.
* Held-out: 17 Oct points 51-101 (never used for training labels). Metrics are proxies (no hand ball labels); see
  `tools/ball_tracker/eval_heldout.py`.

### Native far-court experiment

Use `opencourtvision.research.unconstrained.court_ball.track_native` for the fixed-camera
HeatNet comparison. Supply consecutive native BGR frames with their video
presentation times, a pinhole camera in source pixels, and a physics config
with the native FPS. Enable `far_pass=True` to run the same tracker on a
calibrated far-court crop of those frames before model resizing. The full
frame still contributes candidates. The physics fitter selects compatible
observations using their source-pixel coordinates. The default HeatNet
and reel entry points retain their existing behavior.

Use `python -m benchmarks.eval_far_court_ball VIDEO LABELS --weights WEIGHTS`
to measure both arms with one local HeatNet checkpoint. Keep the held-out
video, checkpoint, and annotation JSON outside the checkout. The undistorted
source video must have a stable court view and native fixed cadence. The JSON
contains the following.

| Field | Format |
| --- | --- |
| `camera` | Pinhole camera `K`, `R`, `t`, and `image_size` matching source pixels |
| `fps`, `window_s` | Source rate and half-open source-time window |
| `frames` | One object per exposure with `t_s`, `xy_px` (visible source pixel pair or explicit null), `side` (`near`, `far`, or `unknown`), and optional `visibility_reason` |
| `far_bounces_s` | Independently labelled bounce times on the far side of the source view, including an empty array when there are none |

Include every decoded exposure so that inference uses the original clock.
Use `clear` or `hard_to_see` with a marked centre and `occluded`,
`out_of_frame`, or `unreviewed` with null coordinates. Omitted reasons keep
the older visible or not-visible interpretation. An unreviewed frame can
inform tracking and is excluded from the accuracy denominator. Predicted
positions on an occluded frame are counted in `by_visibility`. A prediction
on an out-of-frame label counts as a false positive.

Label near and far relative to the camera. The frame counts use checked
inliers, and misses are consecutive visible labelled frames on the same side.
Unreviewed frames break miss streaks. A wrong localization counts as a false
positive and a miss. Supply complete far-side bounce annotations for the
window independently of the ball visibility labels. The report includes
one-to-one bounce matches and median ms per frame for source decode through
the physics fit.
The native pass is experimental. The synthetic trajectory tests establish
coordinate and arbitration behavior. Real-match accuracy requires paired
validation on independently licensed inputs.

### Prepare an annotation template

Generate one row per native exposure from a local clip and a JSON file with
the pinhole camera fields above.

```sh
python -m benchmarks.prepare_far_court_labels VIDEO CAMERA_JSON \
  --fps 30000/1001 --start 12.0 --end 15.0 > labels.json
```

The command checks calibrated image size and source cadence. It reads
FFmpeg presentation timestamps without sending raw frames to Python or
loading model weights. It defaults to at most 120 samples per window.
Adjust the window or use `--max-samples` for a longer review.

Edit visible positions and reviewed visibility reasons in the generated
rows. Leave other rows marked `unreviewed`. The template starts with
`"far_bounces_s": null`, which the evaluator rejects. Replace it with the
independently reviewed bounce times, using `[]` when the interval has no
far-side bounces.
