# Multi-angle recording and drop-in clips

Status: timeline helpers, drop-in import and alignment, and point-rule angle selection are implemented. Multi-file rendering is design. The single-phone pipeline stays the default.

This is the shipping path. Design constraints are listed below; the per-region switches and background live in [`docs/engineering_notes.md`](engineering_notes.md) §2.5.5. This page does not add legal analysis.

## Goal

A match filmed from more than one phone should come back as one edit: the points, on a single timeline, with a hard cut at each point boundary to the angle the rules pick.

The usual primary is a high fence angle, behind the baseline, with the whole court in view. That height gives a clearer view of the ball, the court lines, and both players, which helps tracking and the rest of the data. A court-level phone (tripod, bench, or net-post height) also works as a primary if that is all you have, and it is a useful extra angle when a fence camera is already running. A bystander who recorded a single point should be able to drop that clip in later and have it land on the right place in the match.

Recording height and mounts are also noted in the README and in [`docs/framing_check.md`](framing_check.md).

## User stories

### A bystander drops in a clip (headline)

Someone on the sideline, or a second player, records a quick point on their own phone. They never paired with the fence camera. They did not press record together. After the match, they add the clip.

The engine places the clip on the match timeline, maps it to the point or points it covers, and the edit can cut to that angle at a point boundary. If the placement is unsure, a person can confirm or nudge it ("this is point 12").

This is the story to optimise for. A planned two-phone setup should fall out of the same model.

### A planned pair at opposite ends

Two phones sit at opposite ends of the court, usually high on the fence. Each one starts recording on its own. After the match, the two files are joined into one timeline. The edit hard-cuts at point boundaries and picks an angle by point rules, for example the serving end.

### A court-level extra angle

A phone at court level — on a tripod, a bench, or at net-post height — records the same match, often as a tighter view of the net or the near court. It does not have to be on the fence. After sync it is just another source on the timeline. Analysis still runs on the fence primary when one exists; the court-level file is an angle the edit can cut to.

## Architecture

```mermaid
flowchart LR
    P[primary, usually high fence] --> T[single match timeline]
    Q[optional paired fence or court-level phone] --> S[sync: clock or stored template]
    D[drop-in clip, no pairing] --> S
    S --> T
    T --> C[existing point segments]
    C --> R[angle rules pick one source per point]
    R --> E[edit: hard cuts at point boundaries]
```

1. **Pair (optional).** Phones that will record the whole match can pair over LAN or a QR code so they can exchange clocks later. Pairing is not required for a drop-in clip. Do not key pairing on a match ID plus a device ID, and do not have a master phone send a record or stop command.
2. **Record independently.** Each phone starts and stops locally. Prefer a high fence mount for the primary. A court-level phone and a drop-in clip are extra angles, and a court-level phone is also a valid primary if no fence mount is available. A drop-in clip is just another local recording, often only one point long.
3. **Sync.** Every source is placed on one match clock. Coarse placement uses capture timestamps. Fine placement uses a clock exchange and, when a known sound was recorded, a match of that file against a **stored template** chirp. See [Alignment](#alignment).
4. **Single timeline.** Offsets, coverage intervals, and (for drop-ins) the point ids they overlap are stored in one document. Downstream stages keep using the existing point list.
5. **Point segments stay as they are.** Points still come from the primary recording, through the current pipeline (`detection` → `render.cuts.build_segments` → `style.plan.whole_bounds`). A drop-in does not redefine when a point starts or ends.
6. **Hard cuts at point boundaries.** The edit may change angle only at a point boundary (the start of a whole-point clip, including the usual pre-roll). No mid-rally cuts.
7. **Angle from point rules.** Which source is shown for a point is decided by rules over that point (covers the whole point, serving end, explicit user pick). Not by tracked ball or player position, and not by a visibility score.

## Alignment

All times below are on the **match clock**, which is the primary recording's media time, plus the primary file's capture timestamp when a wall clock is needed.

### Coarse: capture timestamps

Each source carries `captured_at` (the media container `creation_time`, or a sidecar the importer wrote). A clip's media time `t` maps to the match clock as:

```
match_t = t + (captured_at_source - captured_at_primary) + clock_skew
```

`clock_skew` is 0 until a clock exchange or a template residual fills it in. Phone clocks are often only good to about a second. That is enough to get a short clip near the right game, not enough to cut with.

### Fine: clock exchange or a stored template

In order, and only these:

1. **Clock exchange.** If the devices later share a clock reading (the planned-pair case: NTP-style on capture presentation timestamps), apply that skew.
2. **Stored-template chirp.** If a known chirp or tone was recorded, match **that file against the stored template**, independently of any other recording. Subtract the two template hits to get a residual. The template is a file we ship or generate. It is not the other phone's audio.
3. **Structural snap (drop-ins).** After coarse placement, detect hits and a rally span **inside the drop-in file alone** (the existing audio onset code). If that rally uniquely matches a nearby point on the primary timeline by active duration and hit count, snap the offset to align the first hits. This uses the point list plus per-file onsets. It does not cross-correlate the two recordings' audio. If no unique match, leave the coarse offset and mark the mapping unsure.
4. **A person confirms or nudges.** A hint such as `point_id: "p-37"` or a dragged offset always wins.

Do not fine-sync by cross-correlating one recording's audio against the other. That is a design constraint of the shipping path; see below.

### Mapping a clip to points

Intersect the clip's match-time interval with existing whole-point bounds (`style.plan.whole_bounds`: a few seconds before the first hit through the post-roll after the last). A clip may cover one point, several points, or only part of a point.

A source may be **chosen for the edit of a point** only when it covers that whole point segment. Partial coverage is still recorded, so a person can inspect it, but it does not win a hard cut. Whether a later revision may pad a short clip with the primary angle (still without a mid-point cut inside the rally) is an open question.

For an imported drop-in, pass the primary analysis result to the alignment helper:

```python
from opencourtvision.multi_angle.align import align_drop_in

alignment = align_drop_in(timeline, source_id, result.points, result.clips)
timeline = alignment["timeline"]
angle_choices = alignment["angle_choices"]
```

The helper reads the drop-in's local audio. A single rally with a matching hit
count and active duration can snap to a nearby primary point. An ambiguous or
missing signature leaves the capture-time placement in the timeline for review.
A user hint can confirm the point identity. Changing the offset still requires
a compatible rally. Use the returned angle choices for edits so that coarse-only
placements are excluded and partial clips stay ineligible.

## Data formats

A new document, `vamos.multi_angle.v0`, sits beside the existing match result. It does not replace `MatchResult` or MatchReport v2. Suggested shape:

```json
{
  "schema": "vamos.multi_angle.v0",
  "match_clock": {
    "primary_source_id": "fence-a",
    "epoch": "2026-11-28T14:02:11Z"
  },
  "sources": [
    {
      "id": "fence-a",
      "role": "primary",
      "path": "match.mp4",
      "end": "near",
      "captured_at": "2026-11-28T14:02:11Z",
      "offset_s": 0.0,
      "sync": {"method": "reference", "residual_ms": 0, "confidence": 1.0}
    },
    {
      "id": "fence-b",
      "role": "paired",
      "path": "far.mp4",
      "end": "far",
      "captured_at": "2026-11-28T14:02:13Z",
      "offset_s": 2.041,
      "sync": {"method": "clock+template", "residual_ms": 8, "confidence": 0.99}
    },
    {
      "id": "net-tripod",
      "role": "paired",
      "path": "court_level.mp4",
      "end": "court",
      "captured_at": "2026-11-28T14:02:12Z",
      "offset_s": 1.120,
      "sync": {"method": "clock+template", "residual_ms": 12, "confidence": 0.97}
    },
    {
      "id": "sideline-1",
      "role": "drop_in",
      "path": "point_clip.mov",
      "end": "sideline",
      "captured_at": "2026-11-28T15:11:04Z",
      "offset_s": 4152.2,
      "sync": {"method": "capture_time+structural_snap", "residual_ms": 40, "confidence": 0.86},
      "user_hint": {"point_id": "p-37"}
    }
  ],
  "coverage": [
    {"source_id": "fence-a", "t0": 0.0, "t1": 6120.0, "point_ids": null},
    {"source_id": "fence-b", "t0": 2.0, "t1": 6100.0, "point_ids": null},
    {"source_id": "net-tripod", "t0": 1.1, "t1": 6110.0, "point_ids": null},
    {"source_id": "sideline-1", "t0": 4152.2, "t1": 4166.8, "point_ids": ["p-37"]}
  ]
}
```

`role` is `primary`, `paired`, or `drop_in`. `end` is a label the angle rules can read (`near` and `far` for fence ends, `court` for a court-level camera, `sideline` for a drop-in or sideline view, or unset). `offset_s` is added to that file's media time to reach the match clock. `point_ids` on a coverage row is the overlap with the point list; `null` means "covers the span, points not enumerated" and is the usual case for a whole-match file.

Times are seconds. No faces, names, or biometrics. Paths are relative or `$OCV_DATA`; do not commit a personal home path.

See the [four-source synthetic fixture](../examples/multi_angle/match.v0.json). Load it with `opencourtvision.multi_angle.timeline.load_timeline`. To build coverage from known media durations, pass the sources, a duration by source ID, and the existing whole-point clips (`point`, `a`, `b`) to `build_coverage`. It lists points with positive overlap for drop-ins and uses null `point_ids` for whole recordings.

### How this plugs into the edit pipeline

The current single-phone path does not change when only `primary` is present.

| Stage | Today | Multi-angle addition |
|---|---|---|
| Hits, rallies, points | `detection.audio`, `render.cuts.build_segments` on the primary file | Still run on the primary. A drop-in is not a second point segmenter. |
| Whole-point bounds | `style.plan.whole_bounds` / `MatchResult.clips[]` | Unchanged. Each clip gains an optional `source_id`. |
| Highlight and story pick | `pipeline.py`, `style.plan.plan_reel` | Still pick **points**. The angle is a property of the point, not a new kind of beat. |
| Lossless cuts | `render.cuts` stream-copies from one file | Later: each point segment is copied from `source_id`'s file, using `t - offset_s` in that file, still keyframe-snapped. v0 can emit the plan only. |
| `api.analyze` / `api.render` | One video path | `analyze` stays one primary video. An importer adds sources afterwards. `render(..., dry_run=True)` can return the plan with `source_id` set before multi-file render exists. |
| 9:16 reel camera | `opencourtvision/reel/camera.py`, fixed crop or ball-follow on one file | Each source keeps its own full frame or a **fixed calibrated crop**. Do not auto-reframe a virtual camera across two phones. |

A court-level `paired` source (`end: court`) is an extra angle, not a replacement for the fence primary. The default rules do not auto-prefer it over the primary; a user can pick it for a point. A later point rule can be added without reading tracks.

Angle rules, applied per point, first match wins:

1. A user pick for that point.
2. A `drop_in` that covers the whole point. If several do, the one with the higher sync confidence, then the earlier import.
3. A `paired` source whose `end` matches the serving end (or an audio-decided end, once that exists).
4. The `primary`.

The chooser takes the point list and the multi-angle document. It returns a `source_id` per point. It does not read tracks, boxes, or visibility scores.

## Design constraints

These are engineering rules for the shipping path. Read [`docs/engineering_notes.md`](engineering_notes.md) §2.5.5 for the per-region switches and the rest of the context. Do not treat this list as legal advice, and do not add new analysis here.

- **Sync** with a clock exchange (NTP-style on capture timestamps) or by matching each file against a stored template chirp. Do not cross-correlate or window-match the two recordings' audio against each other.
- **Angle choice** by point rules only (serving end, audio-decided end, drop-in coverage, user pick). No tracked-position or visibility-driven cuts, no class dwell timers, no forced wide cutaways.
- **Reframing** is the full frame or a fixed calibrated crop per phone. No auto-reframing virtual camera across two phones. The single-phone reel camera in §2.4 stays single-phone.
- **Device roles.** Each phone starts locally. No master phone sending a record or stop command keyed by match or device ID, and no command-pulled pre-roll buffer.
- **Playback filters.** No play-by-type built from tracking.
- **Analysis.** Per-view 2D, with optional rules or GBDT fusion of those 2D features, is the shipping default. No two-view 3D on this path. Line calls stay out of the two-view work.
- **Tests and starter issues** implement this conservative default. Do not add a helper that cross-correlates two recordings' audio, even behind a flag, in the public engine.

The unconstrained research track in §2.5.4 is a separate module and is not this work.

## Milestones

Easier first. Each row is a unit someone can finish with synthetic data only.

| | Milestone | What "done" looks like |
|---|---|---|
| M0 | Fixture and schema | A JSON example of a primary, a paired file, and a drop-in clip, with known offsets and point coverage. A schema or a typed loader rejects a bad document. No video required, or only tiny generated clips. |
| M1 | Sync-offset tool | Given capture times and optional template hits, return `offset_s`. A file can be matched against a stored chirp template. Two recordings are never correlated against each other. Tests use generated tones. |
| M2 | Merged timeline | Load sources, apply offsets, write coverage against a provided point list. One source still produces a valid document with `offset_s: 0`. |
| M3 | Drop-in import | Read a clip's capture timestamp, duration, and optional user hint. Append a `drop_in` source. Do not require pairing. Placement may be coarse at this step. |
| M4 | Point-rule chooser | For each existing point segment, pick a `source_id` by the rules above. A drop-in that only covers half a point does not win it. No track input on the function. |
| M5 | Unpaired drop-in alignment (challenge) | A short clip with no pairing is placed on the match clock (capture time, then template and/or structural snap) and mapped to the right point or points. The chooser can then cut to it. See the challenge issue. |
| M6 | Multi-file render | Lossless point cuts and a highlights concat that read the chosen file per point. `api.render` grows a sources argument. Single-file matches keep the current path. |

Later, once real paired captures exist (not in this repo): measure the far-side point-winner gain sketched in §2.5.5. That is measurement, not a starter issue.

## Open questions

- How accurate is `creation_time` across iPhone, Android, and common containers? Do we need a sidecar for clips that lack it?
- Is structural snap (hit count and rally duration) unique often enough to auto-accept, or should every drop-in stay unsure until a person taps confirm?
- A drop-in that misses the serve pre-roll but covers the rally: leave it unused, or hold the primary for the pre-roll and still switch only at a point boundary? The v0 rule is "whole point or do not choose it."
- Two drop-ins of the same point, or a drop-in and a paired far phone: is the confidence-then-import-order tie-break good enough?
- Audio in the edit: follow the picture, or always take the primary mic?
- Portrait sideline clips against a landscape primary: letterbox, or a fixed crop? (No auto-reframe across phones.)
- When should a court-level extra angle win a point over the fence primary, besides a user pick? A rule has to stay point-level (not visibility or tracks).

- Padel and pickleball: the same rules should work, but serving-end and "sideline" may need a sport-specific label. Confirm once a fixture exists for each sport.

## Starter issues

Filed on the repo with the `multi-angle` label. The first five are also `good first issue`. [#88](https://github.com/voantony/OpenCourtVision/issues/88) is labelled `challenge`.

| | Issue | Difficulty |
|---|---|---|
| M0 | [#83](https://github.com/voantony/OpenCourtVision/issues/83) Describe a fence, court-level, and drop-in match in a synthetic fixture | good first issue |
| M1 | [#84](https://github.com/voantony/OpenCourtVision/issues/84) Compute a sync offset from capture time and a stored chirp template | good first issue |
| M2 | [#85](https://github.com/voantony/OpenCourtVision/issues/85) A merged-timeline data model for primary, paired, and drop-in sources | good first issue |
| M3 | [#86](https://github.com/voantony/OpenCourtVision/issues/86) Import a drop-in clip's metadata without pairing | good first issue |
| M4 | [#87](https://github.com/voantony/OpenCourtVision/issues/87) Choose an angle for each point by point rules, not tracks | good first issue |
| M5 | [#88](https://github.com/voantony/OpenCourtVision/issues/88) Map an unpaired sideline clip onto the match timeline | challenge |
