# Starter issues

These issues are open on GitHub as #60-#74. Labels: `good-first-issue`, `help-wanted`.

Each one is self-contained. Use synthetic data only. Do not commit footage or labels from a real match. Do not add an AGPL or non-commercial dependency. Line calls, scoring rules, and ball speed run in every region. Do not add a switch that turns them off. Do not change the whole-match decoder's country switch in `opencourtvision/scoring/region_config.py`.

The slices 1a–1h are the MatchReport v2 sections in `docs/match_report_v2.md`.

---

## 1. Round-trip a court homography on four synthetic corners

**Labels:** good-first-issue, help-wanted
**Slice:** 1a Court and geometry

**Context.** A phone at the fence sees a court as a trapezoid. The engine needs a homography from image pixels to court metres, and the reverse, so a later stage can say where a bounce landed. `opencourtvision/pose/court.py` already has `homography` and `apply`. There is no small test that a rectangle on the image maps back to the court rectangle within a tight error.

**Files.** `opencourtvision/pose/court.py`, a new test in `tests/test_court_homography.py`.

**Verify.** Build four image corners and the tennis court corners (0,0), (10.97,0), (10.97,23.77), (0,23.77). Apply the homography and the inverse. Every corner lands within 1e-6 of where it started. `python -m pytest tests/test_court_homography.py -q`.

---

## 2. Abstain on a court fit that has no homography

**Labels:** good-first-issue, help-wanted
**Slice:** 1a Court and geometry

**Context.** MatchReport v2 says an unsure or abstain court fit has a null homography, and a measured fit carries `reprojection_error_frac` of the frame diagonal. The schema already requires that shape. A producer helper that fills one fit row does not exist yet, so callers invent the dict by hand.

**Files.** `opencourtvision/api/match_report.py` (add a pure helper), `tests/test_match_report_v2.py`.

**Verify.** The helper returns `state: abstain` and a null homography when the error is missing, and `state: measured` with a fraction in `[0, 1]` when an error and a diagonal are passed. Schema validation of `examples/match_report_v2/tennis_singles.json` still passes. `python -m pytest tests/test_match_report_v2.py -q`.

---

## 3. Raise recall on the noisy synthetic hit clip

**Labels:** good-first-issue, help-wanted
**Slice:** 1b Points and rallies

**Context.** `benchmarks/run_eval.py` builds synthetic pops. On `hits_clean` recall is 1.0. On `hits_noisy` recall is about 0.42. The README names this as the first weakness. The clip is generated. There is no match file.

**Files.** `opencourtvision/detection/audio.py`, `benchmarks/run_eval.py`.

**Verify.** `python benchmarks/run_eval.py`. `hits_clean` and `match_sim` stay at recall 1.0. `hits_noisy` recall goes up without dropping precision below 1.0. Paste the table in the pull request.

---

## 4. Keep two synthetic rallies from merging across a gap

**Labels:** good-first-issue, help-wanted
**Slice:** 1b Points and rallies

**Context.** A point ends, people rest, the next point starts. If the gap logic is too greedy, two rallies become one and the cut includes the dead time. The audio detector groups onsets in `opencourtvision/detection/audio.py`.

**Files.** `opencourtvision/detection/audio.py`, a new test next to the existing audio tests.

**Verify.** Feed two clusters of onset times separated by 20 seconds. Assert two rallies, and that the gap is not inside either rally's span. `python -m pytest` on that test.

---

## 5. Reject a blob that is not tennis-ball sized

**Labels:** good-first-issue, help-wanted
**Slice:** 1c Ball, hits, bounces

**Context.** The ball is a known size. A floodlight and a hat fail that test. The live-ball filter already records reasons. A unit test with a synthetic tracklet (numbers, no image) should show a too-big blob refused and a ball-sized moving blob kept when the other gates pass.

**Files.** `opencourtvision/ball/live.py` or `opencourtvision/ball/geometry.py`, plus a test under `tests/`.

**Verify.** Construct positions and a size. Assert the reason list contains the size failure for the bad blob and does not contain it for the good one. No video file is read. `python -m pytest` on that test.

---

## 6. Keep the earliest bounce when two are under 400 ms apart

**Labels:** good-first-issue, help-wanted
**Slice:** 1c Ball, hits, bounces

**Context.** `clean_bounces` in `opencourtvision/ball/bounce.py` drops a bounce that follows another by less than 400 ms, and drops bounces far outside the court. The rule is ported from tennis-vision (MIT). A table-driven test makes the rule obvious.

**Files.** `opencourtvision/ball/bounce.py`, `tests/test_ball.py` or a new test file.

**Verify.** Two bounces 200 ms apart: only the earlier one remains. Two bounces 500 ms apart: both remain. A bounce 3 m outside the court is dropped when a gate is supplied. `python -m pytest` on that test.

---

## 7. Distance bands for a line call

**Labels:** good-first-issue, help-wanted
**Slice:** 1d In/out

**Context.** A ball more than 10 cm inside or outside the line is `clear`, 3 cm to 10 cm is `close`, and 3 cm or nearer is `unsure` with no in/out. That rule is in `docs/match_report_v2.md`. It is a producer rule, not a schema rejection. Line calls run in every region.

**Files.** A new pure function, plus a test under `tests/`.

**Verify.** `band(0.11)` is clear, `band(0.05)` is close, `band(0.02)` is unsure. The function does not take a country. `python -m pytest` on that test.

---

## 8. Reject a padel-only stroke on a tennis label

**Labels:** good-first-issue, help-wanted
**Slice:** 1e Shot types

**Context.** Tennis strokes and padel strokes are different. `bandeja`, `vibora`, and `wall_exit` are padel. A tennis label that uses them should fail `labels/schema.py` validation. The MatchReport schema already rejects them on a tennis report. The label schema should agree.

**Files.** `opencourtvision/labels/schema.py`, `tests/test_labels_eval.py` or the schema test that already exists.

**Verify.** `validate` accepts a tennis forehand and rejects `bandeja` when the sport is tennis. A padel sport, if the schema has one, may accept `bandeja`. `python -m pytest` on that test.

---

## 9. Let shot direction abstain while the stroke is measured

**Labels:** good-first-issue, help-wanted
**Slice:** 1e Shot types

**Context.** MatchReport stores `stroke`, `side`, and `direction` as separate observations. A model can know it was a forehand and not know cross-court from down-the-line. The fixtures already do this. A tiny helper that builds one shot item would stop producers from copying the JSON shape by hand.

**Files.** `opencourtvision/api/match_report.py` (helper only), `tests/test_match_report_v2.py`.

**Verify.** Measured stroke plus abstain direction validates against `opencourtvision/api/schemas/match_report_v2.schema.json` for a tennis report. A tennis report that uses `bandeja` fails. `python -m pytest tests/test_match_report_v2.py -q`.

---

## 10. Abstain when a speed sample is over the cap

**Labels:** good-first-issue, help-wanted
**Slice:** 1f Ball speed

**Context.** The report caps are 260 km/h for a serve and 200 km/h for a rally. A faster sample abstains with `withheld_reason: above_cap`. It is not clamped and republished as the cap. Ball speed runs in every region.

**Files.** A pure function used by the speed stage, `tests/test_overlays_speeds.py` if you touch display.

**Verify.** 270 km/h serve abstains. 180 km/h rally is measured. The function does not take a country. `python -m pytest tests/test_overlays_speeds.py -q`.

---

## 11. Parse one more English and one more Spanish score call

**Labels:** good-first-issue, help-wanted
**Slice:** 1g Scoring

**Context.** Spoken scores are one input to the timeline. `parse_callout` in `opencourtvision/scoring/callouts.py` already handles a set of English and Spanish phrases. Mixed-language calls are a known gap. Add one phrase each language already almost handles, with a test, rather than a new model.

**Files.** `opencourtvision/scoring/callouts.py`, the existing callout tests.

**Verify.** The new phrases parse to the same structure as their neighbours. A garbage string still returns no score. No audio file is required. `python -m pytest` on the callout tests.

---

## 12. A user-locked final set score survives a model rescore

**Labels:** good-first-issue, help-wanted
**Slice:** 1g Scoring

**Context.** `apply_model_rescore` copies a user cell through unchanged and raises `LockedScoreError` if the model tries to write `source: user` or `locked: true`. The tests cover a point winner. A final-sets lock (scope `final_sets`, `point_id` null) should be just as sticky. This is the difference between a person correcting the match and the model overwriting them.

**Files.** `tests/test_match_report_v2.py`. Change `opencourtvision/api/match_report.py` only if the final-sets case fails.

**Verify.** Build a scoring object whose final sets are `source: user`, `locked: true`. Rescore with a different model value. The user cell is byte-for-byte the same and the input object is not mutated. A model payload with `locked: true` raises. `python -m pytest tests/test_match_report_v2.py -q`.

---

## 13. Mark the longest rally on a synthetic story

**Labels:** good-first-issue, help-wanted
**Slice:** 1h Stats, heatmaps, highlights

**Context.** Highlights need a reason. `longest rally` is one of them. `tests/test_pipeline.py` already expects that beat from the synthetic match clip when story mode is on. A smaller unit test on `opencourtvision/story/ranking.py` would let someone change the ranker without rendering video.

**Files.** `opencourtvision/story/ranking.py`, a new test that builds three fake points (durations only).

**Verify.** The longest of the three is the one tagged as the longest rally. An empty point list returns the empty story (`build([], [], 0.0) == {}` already). `python -m pytest` on that test. No mp4 is committed.

---

## 14. Bin synthetic bounces into a heatmap without an image

**Labels:** good-first-issue, help-wanted
**Slice:** 1h Stats, heatmaps, highlights

**Context.** Heatmap cells are `{kind, ix, iy, count}` on a court grid of `bin_m` metres. The report can show where bounces clustered. The input can be a list of court-metre points. No frame is required.

**Files.** A new function in `opencourtvision/story/` or `opencourtvision/api/match_report.py`, and a test.

**Verify.** Four points that fall in one bin produce `count: 4` for that cell and no other measured cell. An empty list produces no measured cells. `python -m pytest` on that test.

---

## 15. Add a bring-your-own model row only when the licence is permissive

**Labels:** good-first-issue, help-wanted
**Slice:** registry (supports every slice that needs a model)

**Context.** `models/registry.yaml` is how the public engine learns which weights it may load. `prepare` refuses AGPL, GPL, no-licence, and research-only weights, and it never downloads. A new detector should be a row plus a test, not a new downloader.

**Files.** `models/registry.yaml`, `NOTICE` (the id must appear there), `tests/test_model_registry.py`.

**Verify.** Add a fake id with `code_license: Apache-2.0`, `weights_license: Apache-2.0`, `public_engine: true`, `public_bundle: false`. `prepare` returns `weights: None` until a local file is passed, then returns that path. A second id with `code_license: GPL-3.0` and `public_engine: false` raises `RegistryError`. `python -m pytest tests/test_model_registry.py -q`.

---

## Multi-angle and drop-in clips

These are a second set, specified in `docs/multi_angle.md`. Labels: `multi-angle`, `good-first-issue`, `help-wanted`. The stretch issue, [#88](https://github.com/voantony/OpenCourtVision/issues/88), is labelled `challenge` instead of `good-first-issue`.

| Issue | Title |
|---|---|
| [#83](https://github.com/voantony/OpenCourtVision/issues/83) | Describe a fence, court-level, and drop-in match in a synthetic fixture |
| [#84](https://github.com/voantony/OpenCourtVision/issues/84) | Compute a sync offset from capture time and a stored chirp template |
| [#85](https://github.com/voantony/OpenCourtVision/issues/85) | A merged-timeline data model for primary, paired, and drop-in sources |
| [#86](https://github.com/voantony/OpenCourtVision/issues/86) | Import a drop-in clip's metadata without pairing |
| [#87](https://github.com/voantony/OpenCourtVision/issues/87) | Choose an angle for each point by point rules, not tracks |
| [#88](https://github.com/voantony/OpenCourtVision/issues/88) | Map an unpaired sideline clip onto the match timeline (challenge) |

The same rules as above apply: synthetic data only, no real-match footage or labels, no AGPL or non-commercial dependency, and do not change the whole-match decoder's country switch.
