# Shared amateur tennis holdout

**Status** draft specification

Use one versioned set of human-reviewed amateur match windows to measure ball
localization, court bounces, and racket contacts on the same footage. Use
[#215’s visibility labels](https://github.com/voantony/OpenCourtVision/pull/215)
and [#210’s paired bounce evaluation](https://github.com/voantony/OpenCourtVision/pull/210)
as the starting points. The first release establishes a reproducible baseline
and denominators. Model performance targets can follow that baseline.

## Footage and match-level splits

- Start with original amateur match uploads or footage contributed for this
  use. Recheck each source using the [public footage workflow](../labels/README.md#public-tennis-scoring-labels).
  Record the uploader, source URL and ID, attribution, footage licence and check
  date, label licence, and the checksum and decode metadata of the local asset.
  Keep media and weights outside git. Use generated fixtures in CI. Publish
  aggregate results without player identifiers or local paths. Follow the
  repository's [dataset publication terms](../LICENSE-MODELS-DATA) for any
  annotations the maintainer releases.
- The split unit is the **physical match**. Give alternate cameras, uploads,
  excerpts, and encodes of that match the same `match_id` and split. Group a
  recording session with near-duplicate footage together, even if it spans
  matches. Freeze IDs and assignments before selecting clips or seeing model
  results. Document source screening and why each dropped match was excluded.
- For the first scored release, target **12 matches across at least 3 venues**,
  with 6 development, 2 validation, and 4 test matches. Use development for
  iteration and validation for threshold and model selection. Keep test labels
  out of tuning and lock the model, configuration, and scoring recipe before
  running test. Screen test matches against known training sources and log any
  unknown checkpoint provenance. Include one test venue absent from development and validation.
  Report familiar and unseen venues separately when both are present.
- Pick contiguous windows from a fixed, documented sampling rule, with a core
  scoring interval and context on both sides. Sample ordinary rallies plus
  naturally occurring hard frames and reviewed negative intervals. Include
  near and far play, multiple camera heights, and indoor/outdoor or lighting
  variation where available. Sample hard windows using human review or source
  characteristics. Keep any enriched challenge subset labelled and report it
  separately from the ordinary sample. Choose one primary view per match for
  headline counts. Score other views separately to avoid counting one event
  twice. Treat a smaller first collection as a pilot and publish its coverage.

## Annotation contract

| Record | Required fields and meaning |
| --- | --- |
| Match and view | Stable `match_id`, `venue_id`, split, source/view ID, primary-view indicator, singles/doubles, source provenance, width and height, orientation, and optional calibration reference. Camera side is local to the view. |
| Window | Stable ID, match and view IDs, half-open source-time bounds for context and scoring, with non-overlapping scoring intervals for a view, and the reviewed intervals for each event type. Record any decode gap or interval where event exhaustiveness cannot be established. |
| Exposure | Source frame ordinal, integer presentation timestamp (PTS), and stream time base. Record the mapping to source media seconds, including stream-start offset. Verify frame count and PTS against the decoded asset. For a rotated or undistorted derivative, record the transform and frame mapping. |
| Ball | Retain #215’s `clip,frame,t,x,y,visibility,status,visibility_reason` fields as an export. Key canonical labels to the exact exposure. Mark a ball centre in native source pixels for `clear` and `hard_to_see`. Leave coordinates empty for `occluded` and `out_of_frame`. Use `skip` for an indeterminate exposure and retain blank legacy reasons as unspecified. Add `near`, `far`, or `unknown` side from reviewed play context. Use `unknown` when the side is ambiguous. |
| Bounce | Stable event ID, window/view, source time, possible time interval, camera side, and review status. Label ball–court impacts during a live attempt, including the first terminal court impact if visible or otherwise verifiable. Record optional impact pixels and optional independently calibrated court XY in metres, with the calibration ID. Tag net and fence impacts separately if reviewed. |
| Racket contact | Same timing, side, and review fields. Add anonymous player slot when known, optional point ID, and `service`, `rally`, or `unknown` phase. Include serve contacts on faults and lets within the reviewed scoring interval. A racket contact requires racket–ball evidence from manual review. Record video, audio, or both as evidence. |

For an event, annotate the earliest and latest plausible source times and a
best estimate inside that interval. Use one source clock for video and audio. If only the existence of an event
is known, leave its best time null and retain the affected interval.
For the 40 ms and 80 ms scores, admit only reviewed events with an interval
width at most the corresponding tolerance. Treat wider uncertain intervals as
unscored for that metric. Mask the affected interval for that event type
when counting false positives, and publish the omitted counts and duration. An empty event list
inside an exhaustively reviewed interval is a valid negative. Unreviewed and
ambiguous intervals are excluded from the false-positive denominator. Use
context to resolve events near cuts and use half-open scoring bounds to count
each event once.

Review every eligible exposure in a ball window selected for a paired bounce
arm or miss-streak analysis. Double-review all test events and a stratified
sample of at least 10% of test ball frames. Adjudicate event type disagreements,
time differences above 40 ms, visibility disagreements, and ball centres that
differ by more than the localization tolerance. Keep unresolved rows explicitly
unscored. Test reviewers work from original evidence before seeing candidate
predictions. Record review coverage, disagreement, and adjudication counts.

## Scoring and existing evaluators

| Task | Report |
| --- | --- |
| Ball | Localization recall for checked clear and hard-to-see frames, with a radius equivalent to 8 px at 1280 px image width. Report near/far/unknown and prediction counts on occluded frames. Report false detections per 100 checked out-of-frame exposures. A prediction on a visible frame outside the radius is a miss and a wrong localization. Report median and longest consecutive visible miss streak per clip on the native clock. Missing or out-of-scope labels break a streak. Distinguish raw observations, checked tracker inliers, and model-filled positions. |
| Bounce | Use the same fitter and configuration on reviewed and predicted tracks for compatible clips. Use one-to-one matches at ±40 ms and ±80 ms, separately for each tolerance. Report precision, recall, F1, median absolute timing error, near/far recall, and court-plane position error where independently calibrated. Attribute unmatched bounce predictions to nearby racket contacts separately. Keep shot-window coverage distinct for legacy reports. |
| Contact | Use the same one-to-one timing tolerances for racket events, with precision, recall, F1, median absolute timing error, counts by near/far and serve/rally, and false contacts around reviewed bounces. For a named instrumented pipeline, count supported first-loss stages and unresolved losses. Preserve proposal identity through verification. |

Use the [one-to-one matcher](../benchmarks/run_eval.py) consistently. Score
predictions only inside the same reviewed intervals as references. Near/far
timing recall uses the reference side, and unknown stays visible in the
denominators. Match the correct event type before attributing confusion to a
different type. Report per-match and pooled results and equal-weight
match-level recall where defined. For a comparison, use the same clips and
weights across arms unless weights are the experimental variable. Report
paired deltas and intervals resampled by match, denominators and exclusions,
and the device and scope for any runtime. Display undefined metrics as null.

The [ball CSV workflow](../opencourtvision/cli/label_ball.py) rounds its legacy
seconds key. A holdout adapter must join on exact exposures before exporting
that compatibility view, and detect duplicate keys. The
[far-court benchmark](../benchmarks/eval_far_court_ball.py) and
[paired bounce evaluator](../benchmarks/eval_bounce_tracks.py) require a
compatible fixed cadence and calibrated view. Run those comparisons on that
declared subset. Keep variable-rate views and bounces without XY in the shared
records. Score their eligible events by source time and show why they were
excluded from the fitted or spatial comparison. Use the
[contact event format](../labels/README.md) for the corresponding event export.

## Acceptance checks

- [ ] The versioned manifest lists every physical match and view exactly once,
  with disjoint match and recording-session groups, provenance and frozen split
  assignments. A generated fixture with an excerpt or alternate view in another
  split fails validation. A second run on the same inputs produces the same
  split, clip IDs and scoring denominators.
- [ ] The checker rejects duplicate exposure keys, missing or mismatched source
  exposures, incompatible coordinates and visibility, and event times outside
  their owning windows. Generated fixtures cover irregular PTS, a nonzero
  source origin, adjacent scoring windows, uncertain events and reviewed empty
  intervals. CI validates generated inputs without downloading any footage.
- [ ] A generated fixture yields exact expected ball counts for all four #215
  reasons, excludes unchecked rows, and demonstrates that model-filled positions
  cannot improve raw recall. Report the visible denominators, per-100
  out-of-frame rate, and a miss streak that breaks at a gap or scope boundary.
- [ ] A generated event fixture proves one prediction cannot match two nearby
  references, tests the 40 ms and 80 ms boundaries, and distinguishes a true
  bounce from a racket hard negative, and the corresponding false contact.
  Timed bounce and contact results use independent labels and retain null
  timing when references are untimed or unscorable.
- [ ] The first scored holdout has at least 32 test windows across its four
  matches. Target at least 40 reviewed bounces and 40 reviewed racket contacts
  on each side across test, plus 100 checked out-of-frame exposures. Publish
  actual counts for all cohorts, label undersampled cohorts, and retain paired
  denominators for the compatible calibrated subset. Record the frozen dataset
  revision, model revision, configuration, and reproduction commands.

## Validate the v1 manifest locally

Run the generated example from the repository root.

```sh
python -m opencourtvision.labels.amateur_holdout \
  examples/amateur_tennis_holdout/manifest.synthetic.json \
  --decoded-index examples/amateur_tennis_holdout/decoded.synthetic.json
```

The manifest uses `ocv.amateur_tennis_holdout.v1`. Match rows own all of
their views and one split. Each view supplies a recording group, one primary
flag, source provenance, native image size and rotation, a rational
`time_base` as `[numerator, denominator]`, `media_zero_pts`, and the full
`frame_count`. Source seconds equal
`(pts - media_zero_pts) * numerator / denominator`. Windows supply
half-open `context_pts` and `scoring_pts` bounds in the view's integer
ticks. Each context lists consecutive `[source_frame_ordinal, pts]` pairs.
Frame ordinals start at zero on the full local asset. Context may overlap.
Scoring intervals in the same view are disjoint.

Each window has `reviewed.bounce` and `reviewed.contact` arrays of half-open
intervals. An event's `possible_pts` pair has inclusive bounds. Its best
`pts` is an optional integer tick and can fall between exposures. Its
`status` is `ok` for reviewed or `skip` for unresolved. An empty event
array with a reviewed interval is a valid negative. The fixture shows an
untimed event, an empty reviewed interval's event list for one event type,
and a timed racket contact between irregular exposures.

Generate an index from the exact local assets used for annotation. Repeat
`--view VIEW_ID VIDEO` for every manifest view.

```sh
python -m opencourtvision.labels.index_amateur_holdout \
  --view baseline match-baseline.mp4 --view side match-side.mkv > decoded.json
python -m opencourtvision.labels.amateur_holdout manifest.json --decoded-index decoded.json
```

The indexer accepts local MP4/MOV, Matroska/WebM, AVI, and MPEG-TS
containers. It records the first video stream excluding attached pictures,
uses coded dimensions, and keeps raw integer PTS in presentation order. It
converts the container start time to the nearest video tick, rounding ties
away from zero. This keeps a video stream delayed relative to audio on the
media clock. Missing or non-increasing PTS, changed dimensions, and decode
errors cause the command to fail. The output contains metadata and the
asset's SHA-256. Keep the index and source footage local.

The optional local index uses `ocv.amateur_tennis_decoded_frames.v1`. Supply
one row per view with `view_id`, asset `sha256`, `image_size`, `time_base`,
`media_zero_pts` and a full `pts` list in presentation order. Obtain these
values from the decoded local asset. The validator checks metadata and
exact context exposures against that index. With just the manifest, it can
check internal consistency and overlapping context. The command reports
whether the local index was checked. It reads metadata files offline.

The split check detects aliases that share a declared recording group, source
ID, source URL, or asset digest. Corpus review still has to identify alternate
encodes and renamed uploads and assign their group. The validator and exporter share the manifest checks.


## Export reviewed annotations

Start with a reviewed ball CSV on the native decoded exposure grid. Retain
the #215 visibility and review fields. Use the holdout window ID in `clip`,
the zero-based source ordinal in `frame`, and the integer source tick in
`pts`. Coordinates use the manifest view's image size and orientation. The
optional `side` is camera-local and defaults to `unknown`. A populated `t`
is cross-checked at the legacy four-decimal precision. The join always uses
the integer frame and PTS. The legacy labeler's resampled frames require a
verified mapping to native exposures before they can be used as input.

```sh
python -m opencourtvision.labels.export_amateur_holdout \
  examples/amateur_tennis_holdout/manifest.synthetic.json \
  --decoded-index examples/amateur_tennis_holdout/decoded.synthetic.json \
  --ball-csv examples/amateur_tennis_holdout/ball.synthetic.csv
```

JSON output uses `ocv.amateur_tennis_holdout_annotations.v1`. Each window
retains the time base, source origin, scoring bounds, and reviewed intervals.
Only checked ball rows enter `ball`. Confirmed events with a time enter
`events` with `type`, `t` in source seconds and exact ticks. Untimed or
unresolved events retain their possible interval in `unscored_events`.
Event times can fall between exposures. A bounce can carry
`court_xy_m` with `calibration_id`. Contacts can carry `phase`, a
`point_id`, and an anonymous `player_slot` (A/B or A1/A2/B1/B2). Both
event types can carry `evidence` of `video`, `audio`, or `both`.
Scorers still need to apply the reviewed intervals and timing-uncertainty
rules for the selected metric.

Add `--format ball-csv` for the #215 column layout. The export writes
window-relative frame ordinals and source seconds. It rejects exposures
that collide under the legacy reader's four-decimal key. Use the JSON
for exact joins and irregular-cadence evaluation. The CSV projection alone
does not make a native window compatible with a constant-cadence scorer.

## Score a holdout export

Run the scorer with the JSON annotation export and a prediction JSON document.
The generated example has predictions for the development split.

```sh
python -m opencourtvision.labels.export_amateur_holdout \
  examples/amateur_tennis_holdout/manifest.synthetic.json \
  --decoded-index examples/amateur_tennis_holdout/decoded.synthetic.json \
  --ball-csv examples/amateur_tennis_holdout/ball.synthetic.csv > /tmp/ocv-annotations.json

python -m benchmarks.eval_amateur_holdout /tmp/ocv-annotations.json \
  examples/amateur_tennis_holdout/predictions.synthetic.json --split development
```

Predictions use `ocv.amateur_tennis_holdout_predictions.v1`, the matching
`dataset_revision`, and one row per selected `window_id` with the same
`time_base` and `media_zero_pts`. Use empty arrays when a window produced
no predictions. Each `ball` row provides integer `pts`, finite native
`xy_px`, and `source` of `raw`, `inlier`, or `filled`. Supply at most
one ball location per source and tick. Each `events` row gives integer
`pts` and `type` of `bounce` or `contact`. Multiple event predictions can
share a tick. The default scores the primary views of the test split.
Use `--include-secondary` for a separate report that also includes other
views. The report contains pooled, per-match, and per-window counts.

Ball scoring joins on the integer tick and uses only checked exposures.
The three prediction sources get independent metrics. In particular,
filled positions do not improve raw recall. Report localization recall,
predictions on occluded or out-of-frame exposures, and visible miss
streaks that stop at unlabelled frames and window boundaries.

Events match one-to-one within continuous, type-specific reviewed intervals.
The scorer runs separate ±40 ms and ±80 ms assignments. It converts each
limit to an exact integer tick distance before matching. An event with a
possible interval wider than the current tolerance, or an untimed or
unresolved event, does not supply a timed reference. An unmatched
prediction in that event's possible interval is masked for that type.
A valid match to another confirmed event still counts. The report includes
the excluded reference and prediction counts and the reviewed and masked
durations. A prediction in a reviewed, event-free interval counts as a
false positive. An unmatched, unmasked prediction near a confirmed event
of the other type is also counted as a possible confusion.

## Compare two frozen prediction sets

Choose the split and view scope before scoring and produce both prediction
exports using the same reviewed windows. Use the same model and settings
except for the change under test. Record both configurations with the report.

```sh
python -m benchmarks.compare_amateur_holdout annotations.json baseline.json candidate.json \
  --split test --seed 0 --resamples 10000 > comparison.json
```

The report records the three input SHA-256 digests and the selected match and
window counts. Ball recall is split by prediction source, visibility, and
side as in the single-arm scorer. It also reports the out-of-frame prediction
rate. Bounce and contact report precision, recall, and F1 at both timing
tolerances, with side-specific recall. All rates use fractions from 0 to 1.
For the equivalent out-of-frame rate per 100 checked exposures, multiply by
100. For each metric the report gives both arms' numerators and denominators
and the candidate-minus-baseline difference. Recall also gives the difference
when each match with a defined rate in both arms carries equal weight. The
per-match summaries retain each arm's underlying counts.

The 95% percentile intervals resample whole matches, with replacement, using
the same draw for both arms. All windows in a drawn match contribute together.
Each pooled draw recomputes both rates from the sampled counts. The report
shows the number of matches with a denominator in both arms and the number
of valid draws. A draw without a denominator is excluded. Intervals are null
with fewer than two such matches or two valid draws. Treat intervals from a
small pilot as descriptive. [Paired bootstrap documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.bootstrap.html)

## Export native tracker predictions

Convert a completed tracker run to the scorer's prediction JSON.

```sh
python -m benchmarks.export_amateur_holdout_predictions \
  examples/amateur_tennis_holdout/manifest.synthetic.json \
  examples/amateur_tennis_holdout/tracks.synthetic.json \
  --decoded-index examples/amateur_tennis_holdout/decoded.synthetic.json \
  --split development > /tmp/ocv-predictions.json
```

In the scoring command, use that output in place of the example prediction
JSON. The exporter takes precomputed results. For the native HeatNet path,
call `track_native(..., include_raw=True)` to get `raw_pos` alongside the
fitted `pos`, `conf`, and `events`. The strongest raw candidate is selected
before trajectory fitting. Fitted coordinates with confidence 1 are
inlier-backed. Coordinates with confidence 0.6 are model-filled. Missing
positions yield no observation. Serialize missing pixel pairs as JSON
`null`. The Python API also accepts the tracker's NaN pairs.

The tracker input uses `ocv.amateur_tennis_holdout_tracks.v1`, the manifest
`dataset_revision`, and one row per selected window. Supply the actual
decoded context `pts`, `time_base`, `media_zero_pts`, and asset `sha256`.
Optional tracker `times_s` are checked against the same source clock.
Each position and confidence array follows the full context order.
The exporter compares the context ticks with the validated decoded index
and writes ball observations only inside the half-open scoring interval.

A predicted bounce or contact can use an integer `pts`, a native row
index `k` relative to the context, or source media seconds `t`. Use one
time field per event. Fractional frame indices are interpolated between
the actual neighbouring presentation ticks. Seconds and fractional
indices are rounded to the nearest tick, with ties to even. Predictions
outside the scoring interval are omitted. Unbracketed frame indices and
tracker break events supply no prediction. Native tracker hits export as
contacts. This conversion uses scoring bounds and leaves review and
uncertainty masking to the scorer.

## Run the holdout on local footage

The runner reads the #220 annotation JSON and validated decoded index. It
decodes the full context of each selected window, runs the native HeatNet
tracker with raw observations enabled, and sends #264's output to #222.
The command writes the scorer's JSON report to stdout.

```sh
python -m benchmarks.run_amateur_holdout manifest.json annotations.json \
  --decoded-index decoded.json --assets local-assets.json \
  --weights /path/to/heatnet.pt > scores.json
```

In `local-assets.json`, use each manifest `view_id` as an object key. Its
value contains `video` (local file path), `fps` (native frame rate), and
`camera` (the calibrated pinhole camera's `K`, `R`, `t`, and
`image_size`). Pixel coordinates and calibration must describe the
decoded image before display rotation. The native fitter supports fixed
cameras and checks the supplied cadence against the decoded timestamps.
Use FFmpeg, ffprobe, the repository's optional tracker dependencies, and local weights.

The runner defaults to primary test views. Use `--split development` for
development, `--include-secondary` to include alternate views, or
`--far-pass` for a separately scored crop run. The runner checks each
asset's digest, probes the source clock once per view, and verifies the BGR
decoder's exact integer PTS and time base against the manifest. A mismatched asset, calibration size, clock,
or cadence fails the run. `--max-samples` bounds the decoded frames per
window and defaults to 240. The exporter trims context predictions to
scoring windows, and the scorer applies review and uncertainty masking.
