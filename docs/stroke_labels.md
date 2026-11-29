# Audio-aligned stroke labels

Use `ocv-pose label-hits` to write `hits.json` from a single player's existing
keypoints and audio contact times on the same source video clock. This is an
opt-in command. Keep contact inputs, pose files and evaluation labels local.

```sh
ocv-pose label-hits far.npz --contacts contacts.json --player far --hand left --out hits.json
```

`far.npz` uses the keypoint format from `ocv-pose extract`. The contact file
contains the audio onset times in seconds, once each, in increasing order.
Supply candidates for the tracked player. The pose stage corroborates each
contact with that player's wrist motion. It uses the per-joint scores
from the pose archive. A score below 0.3, above 1, or nonfinite makes that
joint unavailable for stroke evidence.

```json
[
  {"time": 2.0, "phase": "service"},
  {"time": 3.3, "phase": "rally", "airborne": true},
  {"time": 4.6, "phase": "rally"}
]
```

Use independently established point context. `service` covers the service
attempts before the rally is in play, including a second attempt or replay.
`rally` means the point is in play. Omit the phase when the context is
unresolved. An audio pause alone does not establish a service attempt.
Supply `airborne: true` only when independent ball evidence shows that the
ball did not bounce after the opponent's last hit. Omit it when unresolved.

The output array has one row per input contact.

| Field | Meaning |
| --- | --- |
| `time` | Original audio contact time in source seconds |
| `label` | `serve`, `forehand`, `backhand`, `volley`, `overhead`, or `unknown` |
| `confidence` | Pose cue score from 0 to 1, or 0 for an unknown label |
| `player_side` | The tracked `near` or `far` player, or null for an unknown label |

A raised-wrist cue can support a serve in the service phase or an overhead
during live play. A forehand or backhand cue with airborne evidence in live
play is labelled as a volley. Missing phase, missing pose evidence and
unsupported service motions such as underhand serves can remain unknown.
The scores describe the pose cue and are uncalibrated. One track cannot
resolve competing claims from two players.

## Extract pose from a smaller image region

For fixed-camera footage, pass a crop around the player's likely movement area
so the pose backend sees a tighter view. Leave room for the full reach of the
arms and racket. Choose the rectangle from the original image, with exclusive
right and bottom bounds.

```sh
ocv-pose extract match.mkv --backend apple-vision --use-pts --rallies contacts-times.json \
  --crop 370,290,1080,455 --region 370,300,1080,415 --out far.npz
```

The crop is applied before inference. The optional region filters candidates by
their hip position in original-frame pixels after inference. The saved joints
and frame size also use the original image coordinates. Use the same source
clock for the audio contacts and pose extraction. A fixed crop can miss the
player if they leave it or the camera moves.
## Prepare clips for human review

```sh
ocv-pose review-hits match.mkv --contacts contacts.json --out-dir stroke-review
```

This command uses FFmpeg and ffprobe to write short video clips with source
audio, when present, beside a blank `labels.csv`. Each row keeps the original
audio time, the clip filename and the contact's time inside the clip. Adjust
the clip context with `--before` and `--after` in seconds.

Review the clips independently of model predictions. Fill `label` for contacts
you can adjudicate and remove false candidates or unjudgeable rows from the
evaluation CSV. Keep the original `time`. The evaluator accepts the CSV
directly and ignores the clip columns. Generated review files stay local.

## Evaluate serve versus non-serve

Annotate a held-out set of audio contacts you have permission to review.
Use a local CSV with `time,label`. Copy the exact audio times from the
candidate contact file. Use one of the five concrete labels for each judged
contact. Include serves and non-serves, and keep the annotator's stroke
labels independent of the inputs and phase indicators used for inference.

```csv
time,label
2.0,serve
3.3,volley
4.6,overhead
```

```sh
python benchmarks/eval_stroke_labels.py local-labels.csv hits.json
```

Accuracy counts correct serve and non-serve decisions over all annotated
contacts, including missing predictions and abstentions in the denominator.
The report also shows class recall, coverage, and predictions outside the
label set. Measure real-match accuracy on held-out footage with phase
evidence available in the intended workflow. Report results that use
human-provided phase separately from automatically obtained phase.

## Use measured movement for story ranking

For a steady tennis camera, run pose analysis with audio contacts and the
four doubles-court corners on the original image.

```sh
ocv-pose analyze far.npz --player far --rallies contacts-times.json \
  --court 65,690,1210,690,875,315,400,315 --story-movement --out far-pose.json
ocv-swingcut match.mkv --story --story-pose far-pose.json --work work/
```

Use the same source clock for the pose file and the story video. Repeat
`--story-pose` when reports from multiple tracked players are available.
If multiple verified contacts are within 25 ms of an audio hit, the story
withholds the movement cue for that hit.

The optional cue estimates net court-plane displacement over 0.6 seconds,
using the midpoint of the two ankles. It requires confidence of at least
0.3 for both ankles throughout that window and withholds the result at a
tracking jump. Movement of at least 1.4 m contributes 1.0–2.2 to the
editorial score. A contributing shot adds `movement_m` to its existing
`difficult_shots` row. This estimates a running reply and uses a fixed court
calibration, so use footage with a stationary camera and a continuous track.
