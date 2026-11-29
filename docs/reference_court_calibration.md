# Reference-match court calibration

Run this comparison for each camera view of the reference match with the
repository's development dependencies installed.

```sh
python benchmarks/eval_court_calibration.py /path/to/local/reference-view.json
```

Keep the frame files and manifest outside the repository. The command reads
them locally and writes aggregate JSON to stdout. To save it, redirect stdout
to a local file. The report omits paths, frames, timestamps and annotations.

## View manifest

Use one chronologically sampled, undistorted sequence at a fixed image size and
with known pinhole intrinsics. Supply frames at a regular cadence, including
frames between the annotated samples, so the motion analyzer can follow camera
movement. The smoother sizes its window from the median sample interval, so
keep each interval within 25% of that median. Supply at least two seconds of
samples at the chosen cadence. A camera change that also changes intrinsics
needs its own manifest.

The example uses invented coordinates and filenames. Replace these with the
view's own intrinsics, frames and annotations.

```json
{
  "image_size": [320, 180],
  "motion_image_size": [80, 45],
  "intrinsics": [[225, 0, 160], [0, 225, 90], [0, 0, 1]],
  "samples": [
    {
      "t_s": 0,
      "gray": "frame000.png",
      "fit": {
        "near_left_doubles_corner": [103.47, 129.01],
        "near_right_doubles_corner": [252.51, 121.79],
        "far_left_doubles_corner": [119.37, 76.04],
        "far_right_doubles_corner": [182.02, 74.80],
        "net_left_doubles_support": [106.59, 82.70],
        "net_right_doubles_support": [210.39, 80.29]
      }
    },
    {
      "t_s": 1,
      "gray": "frame001.png",
      "held_out": {"far_centre_service": [154.57, 80.91]},
      "cohort": "steady"
    }
  ]
}
```

- `t_s` is the frame time in seconds. `gray` is an image path relative to the
  manifest or absolute. Images are read in grayscale without applying rotation
  metadata. Each frame and annotation uses `image_size` in width, height order.
  The CLI downsamples the same full image to `motion_image_size`.
- Optional `fit` maps names from `COURT_LANDMARKS` to visible `[x, y]` pixels.
  Supply an initial fit with elevated support at a reliable sample. Declare any
  later manual fits where both modes would have access to them. The benchmark
  rejects a view if these rows never establish a support-backed pose.
- Optional `held_out` contains independently annotated visible pixels in
  the same landmark vocabulary. Use marks that did not supply that frame's
  manual fit. A landmark used to calibrate one frame can be scored at a later
  independently annotated frame. Include samples between manual fits and
  support-height marks where visible to check projection above the court.
  Paint landmarks may also be visible to the paint fitter, while elevated
  landmarks can test geometry beyond the court plane.
- Optional `cohort` is an independent `"steady"` or `"moved"` annotation.
  Mark moved samples at the changed camera pose, including after motion settles.
  Omitted cohorts contribute to the overall result. A frame may also set
  `"unobservable": true` if the expected outcome is to withhold a pose, such as
  after an unresolved move with an obstructed court. Leave fit and held-out
  labels absent on these frames. Missing annotations alone do not make a frame
  unobservable.

## Compare automatic calibration

To include the current automatic initializer and motion-aware recovery, tell the
evaluator which physical net supports are visible.

```sh
python benchmarks/eval_court_calibration.py /path/to/local/reference-view.json --support-layout doubles
```

The automatic timeline uses the grayscale pixels, intrinsics and motion estimates.
The two manual comparison timelines use the supplied fit annotations. The support
layout refers to the visible posts or sticks. Singles can be played on doubles posts.

The automatic court frame has two valid end assignments. The report gives
`automatic_local` for the solver's assignment and `automatic_half_turn` for the
same timeline rotated 180 degrees about the court centre. Each assignment is fixed
across the entire view and all cohorts. Use the independently known camera end
to interpret the errors. Both assignments use the same fit decisions. Held-out
points are reserved for scoring.

## Reading the report

The two manual modes run the production timeline with the same motion estimates
and manual fit rows. An eligible sample has at least one held-out landmark.
Coverage is the share of eligible samples with a pose that can project all
their held-out landmarks in front of the camera. Poses that fail this test are
counted as unusable. Each p50 and p95 pools Euclidean errors over covered
landmarks in input-resolution pixels. Empty comparisons use `null`.

Use the `common` counts and percentiles for comparisons over the exact same
samples and landmarks when coverage differs. This intersection covers every
mode in the report, including both end assignments when automatic calibration
is requested. The per-mode denominators show what each mode covered on its
own. Compare `poses_on_unobservable`
with `unobservable_samples` to identify output where a pose should be withheld.
The report does not choose a passing threshold. Agree on the required coverage
and error for the reference match before using the results as a gate.

Each cohort also reports `ground_plane` for all ground landmarks and for each
court half. These errors measure the distance in centimetres from an annotated
pixel's intersection with the fitted ground plane to the landmark's known
position. Near and far refer to the chosen court end assignment. Elevated
supports still contribute to pixel reprojection. Ground-plane coverage counts
individual landmarks with a valid forward intersection. The ground-plane
`common` comparison uses the exact same annotated landmarks across modes.
