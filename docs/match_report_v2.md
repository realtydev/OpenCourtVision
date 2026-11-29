# MatchReport v2

One tennis or padel video in. No taps, no tags. This document is the report that comes out.

`vamos.match_report.v2` (schema version `2.0.0`) is a **sibling** of `vamos.match_result.v1.1`. `analyze()` and `reinfer()` still return `MatchResult`. A client that only reads the engine API is unchanged. The one-shot pipeline will write this document beside that result; it does not rewrite it.

| File | Role |
|---|---|
| `opencourtvision/api/schemas/match_report_v2.schema.json` | JSON Schema, draft 2020-12. `$id` is `urn:vamos:schema:match_report_v2`. |
| `examples/match_report_v2/*.json` | Invented fixtures. No footage, no real names, no faces. |
| `examples/match_report_v2/build_fixtures.py` | Regenerates the match fixtures from the rules engine. |
| `examples/match_report_v2/schema_surface.json` | Structural snapshot. Tests fail if the schema's fields, enums, or consts drift from it. |
| `opencourtvision/api/match_report.py` | Schema loading, court-fit construction with NumPy homography validation, and the user-score lock. |
| `tests/test_match_report_v2.py` | Validates the fixtures and the lock. |

```bash
python -m pytest tests/test_match_report_v2.py -q
python examples/match_report_v2/build_fixtures.py
```

The schema test dependency is `jsonschema` (MIT), dev-only. The pipeline does not import it. Nothing in this contract is AGPL, GPL, or CC-NC.

## Document header

| Field | Meaning |
|---|---|
| `schema` | Always `vamos.match_report.v2`. |
| `schema_version` | Always `2.0.0`. |
| `report_id` | Stable id for this analysis. Fixtures use the `syn-` prefix. |
| `created_at` | UTC `YYYY-MM-DDThh:mm:ssZ`. |
| `sport` | `tennis` or `padel`. |
| `discipline` | `singles` or `doubles`. Padel reports are doubles. |
| `compat.match_result_schema` | `vamos.match_result.v1.1`. |
| `compat.relationship` | `sibling`. |
| `models[]` | `{name, version, role}`. Registry **name and version only**. No path, URL, or weight hash. `role` is `court`, `ball`, `player`, `shot`, `segment`, or `highlight`. |
| `region.code` | ISO 3166-1 alpha-2 country the feature flags were resolved for. Not a GPS coordinate. |
| `region.features` | One flag per section. See below. |
| `video` | `synthetic`, `label`, `width_px`, `height_px`, `fps`, `duration_s`. No file path. |

Fixture model names (`court-keypoint-net`, `ball-heatmap-net`, `player-slot-net`, `shot-classifier`, `segment-audio`, `highlight-ranker`, all `0.0.0-synthetic`) are placeholders. `models/registry.yaml` is owned by the data/model lane and is not part of this contract. When that registry exists, `name` and `version` must match an entry. The report still does not carry the file.

## Honesty

Every published number is one of three states. `confidence` is always present, from 0 to 1. It is the confidence in **that state**, including the confidence that the right action was to withhold.

| `state` | What happened | `value` |
|---|---|---|
| `measured` | The stage is willing to publish the number. | Present, and not null. |
| `unsure` | Something was seen, and it sits in the ambiguous band or under the honesty threshold. | `null`. The UI shows "unsure", not a guess. |
| `abstain` | Nothing usable was observed, or physics rejected the number. | `null`. The UI shows that the stage did not call it. |

Observations use `{state, confidence, source, value}`. `source` on a measurement is `model` or `physics`. Score cells add `locked` and use `source` `model` or `user`.

A stat is never clamped into looking plausible. A speed over the cap is `abstain` with a null value and `withheld_reason: above_cap`. The rejected number is not stored.

## Coordinates

Two frames only.

- **Image plane.** `{x_px, y_px}` from the top-left of the frame. No third component.
- **Court plane.** `{x_m, y_m}` in metres. Origin is the near-left corner of the court (the camera is behind the near baseline). `+x` runs toward the near-right sideline. `+y` runs toward the far baseline.

`court.fits[].homography` is a row-major 3×3 matrix from image pixels to court-plane metres. It is a 2D-to-2D map. It is not a camera matrix, and the report has no intrinsics, extrinsics, or lens model.

Court size is fixed: tennis `23.77 × 10.97` m, padel `20 × 10` m.

When the ball is in the air, `court` is null. A court point is published only for a contact on that plane (a floor bounce, a net-cord bounce, a hitter's foot). A glass or wall contact keeps the image point and sets `court` to null, because the contact is not on the floor. Heatmaps are bins on the court plane (`plane` is `court`), not an image-space trail and not a height map.

## Players

Players are anonymous slot ids. There is no name, face, embedding, portrait, or biometric field.

| Discipline | Ids |
|---|---|
| Singles | `A`, `B` |
| Doubles | `A_deuce`, `A_ad`, `B_deuce`, `B_ad` |

`team` is `A` or `B`. `slot` is `singles`, `deuce`, or `ad`. The id stays on the team slot. Each measured point has `roles[]` of `{player_id, end, court_side}` where `end` is `near` or `far` (near is the end closest to the camera) and `court_side` is `deuce` or `ad`. Unsure and abstain points have an empty `roles` list and null times: the cut is not published.

## Sections that always run

Line calls, ball speed, and automatic scoring are required on every report. `status` is `enabled`. `region.code` records an ISO country and does not turn a section off. Omitting `line_calls`, `ball_speed`, or `scoring.automatic`, or marking one `disabled`, fails the schema.

An empty or abstaining stage still ran: it publishes unsure or abstain items, not invented numbers. The US fixture (`tennis_singles_us.json`) includes the same three sections as the others. A person can still lock a score the model would have written differently.

## Sections, in pipeline order

### Court and geometry (1a)

`court.surface` is `hard`, `clay`, or `grass` for tennis, and `padel_turf` for padel. `keypoints[]` are named court points (`near_left`, …) with image and court coordinates when measured. `fits[]` is one homography per point the stage attempted: `reason` is `initial`, `per_point`, or `drift`. A measured fit carries `reprojection_error_frac` of the frame diagonal. An unsure or abstain fit has a null homography.

`drift_events[]` use the framing-check kinds: `camera_moved`, `court_cut_off`, `corner_out`, `far_team_missing`. `drift_frac` is the shift as a fraction of the frame diagonal. `refit_id` points at the fit that replaced the locked one. A drift the stage will not stand behind is unsure or abstain, with null times and a null fraction.

### Points and rallies (1b)

`points.items[]` and `rallies.items[]`. A measured point has `t_start_s`, `t_end_s`, and `rally_id`. A measured rally lists `hit_ids` and `n_shots`. Unsure and abstain rows have null times. `n_shots` is an observation, so a rally the segmenter will not count is null rather than zero.

### Ball, hits, bounces (1c)

`ball.samples[]` is a track, not required to be dense. `on_plane: false` means the sample is in the air and `court` is null. `hits[]` name a `player_id` when measured. `bounces[]` have `surface` `court`, `net`, `wall`, or `glass`. Floor and net bounces include a court point. Wall and glass bounces do not.

### In/out (1d)

`line_calls.calls[]`. This is not the observation wrapper. The call itself is the result.

| `call` | `state` | `band` | `distance_to_line_m` |
|---|---|---|---|
| `in` | `measured` | `clear` or `close` | Positive metres inside the line. Image and court required. |
| `out` | `measured` | `clear` or `close` | Negative metres outside the line. Image and court required. |
| `unsure` | `unsure` | `unsure_band` | Null, or a distance in the unsure band. No in/out. |
| `abstain` | `abstain` | `unobserved` | Null. Image, court, and `bounce_id` null. |

`line` is `baseline`, `sideline`, `service`, `center_service`, `net`, or `wall`.

The 1d bands are a **producer rule**, checked on the fixtures, not a schema rejection: `clear` means more than 10 cm from the line, `close` means from 3 cm to 10 cm, and an `unsure` distance is at most 3 cm. A producer may abstain or say unsure on a wider ball. It may not publish `in` or `out` for a ball it has placed in the unsure band.

### Shot types (1e)

`shots.items[]`. `stroke`, `side`, and `direction` are separate observations, so a stroke can be measured while its direction abstains.

Tennis strokes: `forehand`, `backhand`, `serve`, `second_serve`, `return`, `volley`, `overhead`, `lob`, `smash`, `swing`.

Padel adds `bandeja`, `vibora`, and `wall_exit`. A tennis report that uses those three fails the schema.

`side` is `forehand` or `backhand`. `direction` is `T`, `body`, `wide`, `cross_court`, `down_the_line`, `inside_in`, or `inside_out`.

### Ball speed (1f)

`ball_speed.caps` is fixed: serve `260` km/h, rally `200` km/h. `samples[].class` is `serve` (first or second) or `rally`. `kmh` is the observation, in km/h. `speeds.py` still captions in mph; this report does not. A measured rally sample over 200, or a serve over 260, fails the schema. `withheld_reason` is null when measured, `unsure_band` when unsure, and `above_cap` or `unobserved` when abstaining.

### Scoring (1g)

`scoring` is always present. `automatic` is the model trace and is required. A person can still lock a cell the model would have written differently.

`format.preset` is `advantage`, `no_ad`, `golden_point`, or `fip_star_point`. `deuce_rule` is `advantage`, `golden_point`, or `star_point`. `games_per_set` and `tiebreak_at` are 6. `tiebreak_to` is 7 or 10. `sets_to_win` is the match length (fixtures use 2).

`published` is the score the UI shows. `automatic` is the model trace, and only exists when the flag is on. Every score cell is `{state, confidence, source, value, locked}`.

| `source` | `locked` | Who may change it later |
|---|---|---|
| `user` | `true` (required) | Nobody in the model. A rescore copies the cell through. |
| `model` | `false` (required) | The next model pass, unless a user lock replaces it. |

`user_overrides[]` records the lock itself: `source` is `user`, `locked` is `true`, `scope` is `point_winner`, `server`, `final_sets`, or `final_games`, and `model_value_at_lock` is what the model had said. Point scopes name a `point_id`. Final scopes set `point_id` to null. A producer copies this array byte for byte across a rescore.

`opencourtvision.api.match_report.apply_model_rescore(scoring, updates)` is that copy. A user cell is returned unchanged. A model payload with `source: user` or `locked: true` raises `LockedScoreError`. The input scoring object is not mutated.

Each scored point has `winner`, `server_team`, `server_player_id`, `before`, and `after`. Team values are `A` or `B`. Server player ids use the slot ids above. `before` and `after` are snapshots:

`sets`, `games`, `points` are `[team A, team B]`. `call` is the rules-engine call (`15-0`, `deuce`, `deuce 2`, `ad in`, `ad out`, `6-5`, …). `server_team`, `serve_side` (`deuce`, `ad`, or null), `tiebreak`, `deuce_index`, `advantage_team`, `game_point`, `break_point`, `set_point`, `match_point`, `done`.

`deciding_point` is `golden_point`, `star_point`, or null. Tennis no-ad uses `golden_point` because that is the rules engine's deuce rule; the on-court caption can still say "deciding point". On a golden point or a Star Point, `serve_side` is null: the score does not choose the side, and `roles` carry the side that was actually used. `deuce_index` is 0 outside a deuce sequence, including tiebreaks. An unsure winner keeps the last `before` snapshot and sets `after` to abstain, so the score does not advance. An abstain point abstains both snapshots.

A caller with a decoder result can use `apply_decoder_winners(scoring, decoded, point_ids=ids, fmt=fmt, min_winner_confidence=0.8)`.
The threshold is supplied by the caller. The benchmark in #118 uses 0.8 as an offline comparison point.
Point IDs must match the published rows in chronological order, and the decoder format must match the report.
An A/B posterior below the threshold publishes an unsure winner and leaves the replay at the last accepted score.
Later retained winners advance that replay through the rules engine. A decoder non-point abstains on both snapshots.
The `automatic` trace, observed server fields and user locks are preserved. Conflicting snapshot locks raise `LockedScoreError`.
Model final summaries are published only when the retained replay completes without unresolved calls. Snapshot confidence
is the lowest confidence of retained choices in that replay. It describes the inputs to the snapshot.

The US fixture is a user-entered 7-point tiebreak at 6-5, one set to love, and the winning point finishes the match 2-0. The model trace is present beside that lock. Cells the user did not fill are abstain.

### Stats, heatmaps, highlights (1h)

`stats.rally` has `count`, `mean_shots`, and `longest_shots`, each an observation. `stats.players[]` has `winners`, `errors`, `shots`, `distance_m` (court-plane path length, not a height), and `first_serve_in_rate` (0 to 1). Each of those has its own state, so one player can have a measured winner count and an abstained distance.

`heatmaps.cells[]` are `{kind, player_id, ix, iy, count, state, confidence, source}` with `kind` `bounce`, `no_bounce`, `shot_origin`, or `player_path`. `bin_m` is the bin size in court metres. `count` is null when the cell is unsure or abstain.

`bin_bounce_heatmap` uses the near-left origin by default. To include a margin, supply `margin_m` and the report's `court.dimensions_m.width_m` and `length_m` as `court_width_m` and `court_length_m`. Publish the same `margin_m` in `heatmaps` so readers can place the shared grid origin at `(-margin_m, -margin_m)`. Any other cell kinds in that section must use the same shifted grid. The margin extends the court rectangle on every side and includes its outer edges. Points on the actual court lines count as in.

Margin-mode rows include `in_court`. When a bin straddles a court line, rows with the same indices can count its in-court and out-of-court points separately. Supply `no_bounce_points` with court-plane endpoints for shots with no bounce, such as a net contact localized on the court plane. Their counts use `kind: "no_bounce"` and stay separate from bounce counts at the same indices. Output includes only occupied rows.

`highlights.items[]` carry `rank`, `aspect` (`9:16` or `16:9`), `reason` (`long_rally`, `break_point`, `deciding_point`, `user_star`), and `score`. An unsure or abstain highlight has null times, rank, aspect, and reason, and a null score value.

## Fixtures

All four are invented. Times, pixels, and speeds are made up. The EU score lines are replayed through `opencourtvision.scoring`, so a published winner sequence is a legal score. They are short extracts, not 90-minute matches, and several shot types are packed onto early points so a UI can render every label. That packing is not a claim about a real rally.

| File | What it is for |
|---|---|
| `tennis_singles.json` | Hard court, advantage, 30 fps. Ad in, ad out, a user lock that stops the model finishing the game, finals locked, every tennis stroke. |
| `tennis_doubles.json` | Clay, no-ad, 60 fps. A golden point, and a server lock (`A_deuce` held, model had said `B_deuce`). |
| `padel_doubles.json` | Star Point, bandeja, víbora, wall exit, glass and wall bounces. |
| `tennis_singles_us.json` | Grass. Line calls, ball speed, and automatic scoring are on, the same as the other fixtures. The user entered the match-winning tiebreak point. |

`video.synthetic` is true on every fixture. `report_id` starts with `syn-`.

## Open points

These are recorded so the UI and model lanes can disagree in the open, not so the schema is unfinished.

1. **Ids across an end change.** The id stays on the team slot (`A`, `A_deuce`). `roles.end` says who is near or far on that point. The alternative is an id that follows the body. End changes inside a long match are not in the short fixtures.
2. **3 cm / 10 cm.** Those bands are producer rules on the fixtures. The schema stores `band` and does not reject a more conservative unsure call. Making the centimetres a schema check is a later decision.
3. **Wall line calls.** A glass or wall *bounce* has no court point. A *line call* whose `line` is `wall` still carries the floor-seam court point, because a measured in/out call requires one. That seam is not a height.
4. **Sections are present.** `line_calls`, `ball_speed`, and `scoring.automatic` are required and `enabled` on every report, including a US `region.code`.
5. **km/h here, mph in captions.** The report uses the plan's km/h caps. `speeds.py` still speaks mph. Conversion belongs in the UI.
6. **No country switch.** Line calls, inferred scoring, and ball speed are not turned off for the US or for an unknown region. `region.code` does not select a feature set.
7. **No feature on/off flag.** A person locking a score is the override above. There is no separate per-feature switch in v2.
8. **This document is not emitted by `analyze()` yet.** The pipeline still returns `MatchResult`. Wiring a command to write v2 is later work and must not change the v1.1 reader.
