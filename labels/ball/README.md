# labels/ball/: ball position ground truth for `ocv-bench-ball --labels`

Made with `ocv-label-ball` (template + contact sheets, or the click UI on a machine with a display). One CSV per clip:

```
clip,frame,t,x,y,visibility,status
16,0,139.1670,512.0,233.5,1,ok
16,3,139.2670,,,0,ok
```

- `t` is on the video's clock, `x, y` in pixels of the labelling frame size (default 960×540; pass the same `--size`
  to `ocv-bench-ball`), `visibility` 1/0, `status` `ok` (checked), `pred` (unchecked pre-fill) or `skip`.
- Only `status=ok` rows are ground truth.
- Real match labels are private: `labels/ball/*.csv` is git-ignored. Keep them here locally or in your work dir.
- Ball-position labels the maintainer publishes are CC BY-NC 4.0 ([LICENSE-MODELS-DATA](../../LICENSE-MODELS-DATA)). Files you keep for your own footage are not covered.

## Compare trackers on the same clips

Use `ocv-bench-ball --strict-labels` with an explicit clip list and reviewed labels. Every
selected clip needs labels and a `clip_<id>.csv` from each `--baseline NAME=DIR`. A file
containing only `t,x,y` as the header records a completed run with zero detections. Use the
same frame size, clip timestamps and frame rate for all predictions and labels. Use
`--overlays none` for footage without baked-in overlays. The JSON and Markdown reports
include pooled TP, FP and FN over the same reviewed frames. Timing excludes decode for the
built-in trackers. For external baselines, supply tracking seconds per clip in `timing.json`
only if measured on the same basis. Incomplete timing leaves throughput blank.

Keep clips from a single source match in one split. Keep a frozen set of reviewed club
recordings for release decisions, with doubles, far-side play, occlusions and negative frames
represented. For the test set, label blind to tracker output where practical. Report
broadcast results separately. [Starred-repository review](../../plans/opencourt-starred-repos.md)

## Import a local TrackNet tennis clip

The [TrackNet tennis mirror](https://github.com/yastrebksv/TrackNet#dataset) links clips at
1280×720 and 30 fps with a `Label.csv` per clip. For extracted frames numbered from `0000.jpg`,
assemble a local video at the original frame rate. Supply the same `--size` to the importer
and benchmark if you resize for a comparison. The converter preserves frame indices, treats
class 0 as absent and classes 1/2 as visible, and skips class 3 (estimated occluded position)
by default. Pass `--include-occluded` to score those estimated positions, as in the original
TrackNet protocol. The optional event JSON carries the dataset's trajectory markers into
`ocv eval` as contact or bounce references on the same clock. [TrackNet annotation definitions](https://arxiv.org/html/1907.03698#S3)

```sh
mkdir -p work/tracknet
ffmpeg -framerate 30 -start_number 0 -i 'game5/Clip1/%04d.jpg' -c:v ffv1 work/tracknet/clip.mkv
clip_duration_s=$(ffprobe -v error -show_entries format=duration -of csv=p=0 work/tracknet/clip.mkv)
ocv-label-ball import-tracknet --input game5/Clip1/Label.csv --clip 0 \
  --out work/tracknet/ball.csv --events-out work/tracknet/events.json
ocv-bench-ball --video work/tracknet/clip.mkv --segments 0 "$clip_duration_s" \
  --size 1280x720 --fps 30 --overlays none --no-audio --variants engine_hsv,reel_hsv \
  --labels work/tracknet/ball.csv --strict-labels --tol-px 20 --out work/tracknet/bench
```

For an excerpt in a longer video, `--start` on import is the video timestamp of frame `0000`. For a RallyVision-style
ball comparison, use games 5, 8 and 9 as its published validation set, 1280×720 input and
20 px tolerance. That protocol uses a tennis-trained detector, while the example above
runs OpenCourtVision's HSV baselines. The importer reads local files and does not fetch or
bundle dataset assets. Confirm the source terms before training or redistribution. [RallyVision ball protocol](https://github.com/rayzhao27/rallyvision/blob/79ba8893f5824787fc7e8ac83b4f1d38cfb74db3/src/rallyvision/ball_tracking/README.md)
