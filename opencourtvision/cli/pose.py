"""ocv-pose: player pose -> strokes, stroke mechanics, footwork, movement syllables, and group comparisons.

Subcommands:
  extract  VIDEO --out kp.npz      run a pose backend (mediapipe | apple-vision) over the video, optionally only near hits
  analyze  KP.npz --out pose.json  strokes (serve/forehand/backhand) + mechanics + footwork + syllables + verified events
  label-hits KP.npz --contacts contacts.json --out hits.json  label contacts from supplied point context
  review-hits VIDEO --contacts contacts.json --out-dir DIR  export local clips and a blank labels CSV
  compare  POSE.json ...           era/group comparison of stroke mechanics (Welch t-test, Holm, effect-size gate)
  demo     --out-dir DIR           synthetic player (no footage) through analyze, to try it without a video

Examples:
  ocv-pose extract match.mp4 --rallies work/rallies.json --out work/kp_near.npz
  ocv-pose analyze work/kp_near.npz --rallies work/rallies.json --court 412,1820,3420,1830,2610,640,1240,636 --out work/pose.json
  ocv-pose analyze work/kp_far.npz --player far --match-hands match_hands.json --hand auto --rallies work/rallies.json --out pose_far.json
  ocv-pose compare spring/*.json:spring autumn/*.json:autumn --metrics contact_cm finish_cm --kind forehand
"""
import argparse
import glob
import json
import os
import subprocess
from bisect import bisect_right
from itertools import repeat
from math import isfinite

import numpy as np

from ..stages import StageCache


def _court(s):
    from ..pose.court import Court
    return Court.parse(s) if s else None


def _hits(path):
    from ..windows import hit_times
    return hit_times(json.load(open(path))) if path else None


def _video_offset(path):
    """Convert the OpenCV FFmpeg stream clock to the source media clock."""
    from ..ffmpeg import ffprobe_bin

    probe = subprocess.run([
        ffprobe_bin(), "-v", "error", "-select_streams", "v:0",
        "-show_entries", "format=start_time:stream=start_time", "-of", "json", path,
    ], check=True, capture_output=True, text=True)
    metadata = json.loads(probe.stdout)
    try:
        video_start = float(metadata["streams"][0]["start_time"])
        media_start = float(metadata["format"]["start_time"])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValueError("--use-pts needs video and media start times from ffprobe") from exc
    offset = video_start - media_start
    if not isfinite(offset):
        raise ValueError("--use-pts needs finite video and media start times")
    return offset


def _pose_crop(value):
    try:
        x0, y0, x1, y1 = (int(part) for part in value.split(","))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("pose crop needs four comma-separated integer pixel bounds") from exc
    return x0, y0, x1, y1


def cmd_extract(A):
    import cv2

    from ..ffmpeg import require_distinct_media_paths
    from ..pose.estimate import BACKENDS, extract, save_keypoints
    from ..windows import windows

    output_path = A.out if A.out.endswith(".npz") else A.out + ".npz"
    require_distinct_media_paths(A.video, output_path)
    offset = _video_offset(A.video) if A.use_pts else 0.0
    cap = cv2.VideoCapture(A.video, cv2.CAP_FFMPEG) if A.use_pts else cv2.VideoCapture(A.video)
    try:
        if not cap.isOpened():
            raise ValueError("pose extraction could not open the source video")
        fps = cap.get(cv2.CAP_PROP_FPS)
        if A.use_pts and (not isfinite(fps) or fps <= 0):
            raise ValueError("--use-pts needs a positive nominal video FPS")
        fps = fps or 30.0
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        wins = windows(_hits(A.rallies)) if A.rallies else None
        starts = [int(a * fps) for a, _ in wins] if wins is not None else []
        ends = [int(b * fps) for _, b in wins] if wins is not None else []
        est = BACKENDS[A.backend]() if A.backend != "mediapipe" else BACKENDS["mediapipe"](A.variant)
        region = tuple(float(v) for v in A.region.split(",")) if A.region else None

        def frames():
            index = -1
            last_timestamp = -float("inf")
            while True:
                ok, frame = cap.read()
                if not ok:
                    break
                target = index + 1
                if A.use_pts:
                    timestamp = cap.get(cv2.CAP_PROP_POS_MSEC)
                    if not isfinite(timestamp) or timestamp <= last_timestamp:
                        raise ValueError("--use-pts needs increasing decoded presentation timestamps")
                    last_timestamp = timestamp
                    time = timestamp / 1000 + offset
                    if time < 0:
                        continue
                    target = round(time * fps)
                    if target == index:
                        continue
                    yield from repeat(None, target - index - 1)
                index = target
                window = bisect_right(starts, index) - 1
                inside = window >= 0 and index <= ends[window] and (A.use_pts or index < n)
                yield frame if wins is None or inside else None

        kp, conf, fps_out = extract(frames(), est, fps, A.stride, region, crop=A.crop)
    finally:
        cap.release()
    meta = dict(backend=A.backend, stride=A.stride)
    if A.crop is not None:
        meta["crop"] = A.crop
    if A.use_pts:
        meta["clock"] = "presentation_timestamps"
    save_keypoints(A.out, kp, conf, fps_out, size, meta)
    print(json.dumps(dict(out=A.out, frames=len(kp), fps=fps_out, detected=float(np.isfinite(kp[:, 7, 0]).mean()))))


def cmd_analyze(A):
    from ..pose.analyze import analyze
    from ..pose.estimate import load_keypoints
    d = load_keypoints(A.keypoints)
    params = dict(rallies=A.rallies, court=A.court, hand=A.hand, k=A.k, syllables=not A.no_syllables)
    inputs = [A.keypoints] + ([A.rallies] if A.rallies else [])
    match_hands = None
    if A.match_hands:
        with open(A.match_hands, encoding="utf-8") as source:
            match_hands = json.load(source)
        if not isinstance(match_hands, dict):
            raise ValueError("match-hands JSON must map player IDs to left or right")
        inputs.append(A.match_hands)
        params["match_hands"] = match_hands
    story_movement = getattr(A, "story_movement", False)
    if story_movement:
        if not A.court or not A.rallies:
            raise ValueError("--story-movement requires --court and --rallies")
        params["story_movement"] = True
    if A.player != "near" or A.hand_diagnostics:
        params.update(player=A.player, hand_diagnostics=A.hand_diagnostics)

    def fn():
        return analyze(d["kp"], d["fps"], _hits(A.rallies), _court(A.court), A.hand, A.k, player=A.player,
                       do_syllables=not A.no_syllables, match_hands=match_hands, hand_diagnostics=A.hand_diagnostics,
                       movement_confidence=d["conf"] if story_movement else None)
    res, key, hit = StageCache(A.work).run("pose", fn, inputs, params) if A.work else (fn(), None, False)
    if A.out: json.dump(res, open(A.out, "w"), indent=1, default=float)
    ev = res["events"]
    summary = dict(strokes=len(res["strokes"]), verified_events=sum(e["verified"] for e in ev), events=len(ev),
                   footwork=res["footwork"], syllable_instances=len(res.get("syllables", {}).get("instances", [])),
                   cache=dict(key=key, hit=hit) if key else None, out=A.out)
    if "handedness" in res:
        summary["handedness"] = res["handedness"]
    print(json.dumps(summary, indent=1))


def cmd_label_hits(args):
    from ..detection.strokes import label_hits
    from ..pose.estimate import load_keypoints

    pose = load_keypoints(args.keypoints)
    with open(args.contacts, encoding="utf-8") as source:
        contacts = json.load(source)
    if not isinstance(contacts, list):
        raise ValueError("contacts JSON must be an array of contact records")
    labels = label_hits(
        pose["kp"], pose["fps"], contacts, player_side=args.player, hand=args.hand, joint_confidence=pose["conf"],
    )
    with open(args.out, "w", encoding="utf-8") as output:
        json.dump(labels, output, indent=2, allow_nan=False)
        output.write("\n")


def cmd_review_hits(args):
    from pathlib import Path

    from ..pose.review import export_review

    contacts = json.loads(Path(args.contacts).read_text(encoding="utf-8"))
    count = export_review(args.video, contacts, Path(args.out_dir), before=args.before, after=args.after)
    print(json.dumps(dict(out=args.out_dir, clips=count)))


def cmd_compare(A):
    from ..pose.compare import compare
    from ..pose.metrics import STROKE_METRICS
    rows = []
    for spec in A.inputs:
        pat, _, group = spec.rpartition(":") if ":" in spec else (spec, "", None)
        for p in sorted(glob.glob(pat)):
            r = json.load(open(p)); g = group or os.path.basename(os.path.dirname(p)) or "all"
            rows += [dict(s, session=p, group=g) for s in r["strokes"] if not A.kind or s["kind"] == A.kind]
    res = compare(rows, A.metrics or STROKE_METRICS, a=A.a, b=A.b, min_effect=A.min_effect)
    for r in res:
        f = lambda v: f"{v:8.2f}" if v is not None else "       -"
        print(f"{r['metric']:<12} {r['a']}: {f(r['mean_a'])} (n={r['n_sessions_a']})  {r['b']}: {f(r['mean_b'])} (n={r['n_sessions_b']})  "
              f"p_holm={r['p_holm']:.4f} {r['stars']:<3} {'CHANGED' if r['changed'] else ''}")
    if A.out: json.dump(res, open(A.out, "w"), indent=1, default=float)


def cmd_demo(A):
    from ..pose import synthetic as syn
    from ..pose.analyze import analyze
    from ..pose.court import Court
    os.makedirs(A.out_dir, exist_ok=True)
    r = syn.rally([dict(t=1.5, kind="serve", lean=25), dict(t=4.0, kind="forehand", stance=50), dict(t=6.5, kind="backhand", stance=20),
                   dict(t=9.0, kind="forehand", stance=50)])
    res = analyze(r["kp"], r["fps"], r["hits"], Court(r["court"]))
    p = os.path.join(A.out_dir, "pose_demo.json"); json.dump(res, open(p, "w"), indent=1, default=float)
    for s in res["strokes"]:
        print(f"{s['t']:5.2f}s {s['kind']:<9} conf {s['confidence']:.2f} stance {s['stance_deg']}° contact {s['contact_cm']} cm "
              f"finish {s['finish_cm']} cm lean {s['lean_cm']}")
    print("wrote", p)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ocv-pose", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract", help="video -> keypoints .npz")
    e.add_argument("video"); e.add_argument("--out", required=True)
    e.add_argument("--backend", choices=("mediapipe", "apple-vision"), default="mediapipe")
    e.add_argument("--variant", choices=("lite", "full", "heavy"), default="full", help="MediaPipe model size (downloaded at runtime)")
    e.add_argument("--rallies", help="rallies.json / hits JSON: run pose only in windows around hits")
    e.add_argument("--use-pts", action="store_true", help="align to decoded video timestamps, leaving gaps empty")
    e.add_argument("--stride", type=int, default=1, help="run every Nth frame")
    e.add_argument("--region", help="x0,y0,x1,y1 px: only track a player whose hips are inside (e.g. the near half)")
    e.add_argument("--crop", type=_pose_crop, help="x0,y0,x1,y1 px: crop the input before pose inference")
    e.set_defaults(fn=cmd_extract)
    a = sub.add_parser("analyze", help="keypoints -> strokes, mechanics, footwork, syllables, events")
    a.add_argument("keypoints"); a.add_argument("--out")
    a.add_argument("--rallies", help="rallies.json / hits JSON from ocv-swingcut (contact times; enables verification)")
    a.add_argument("--court", help="court corners px: near-left,near-right,far-right,far-left as x1,y1,...,x4,y4")
    a.add_argument("--hand", choices=("right", "left", "auto"), default="right",
                   help="tracked player's hand, or infer it from audio-anchored pose (default right)")
    a.add_argument("--story-movement", action="store_true", help="measure pre-contact movement for story ranking")
    a.add_argument("--hand-diagnostics", action="store_true", help="flag suspected hand switches and check backhand grip")
    a.add_argument("--player", choices=("near", "far"), default="near", help="player represented in the keypoints file")
    a.add_argument("--match-hands", help='match JSON mapping player to hand, e.g. {"near":"right","far":"left"}; takes precedence')
    a.add_argument("--k", type=int, default=12, help="number of movement syllables")
    a.add_argument("--no-syllables", action="store_true")
    a.add_argument("--work", help="work dir for the content-hash stage cache")
    a.set_defaults(fn=cmd_analyze)
    label = sub.add_parser("label-hits", help="keypoints and point context -> audio-aligned stroke labels")
    label.add_argument("keypoints")
    label.add_argument("--contacts", required=True, help="JSON array of audio contacts with service/rally context")
    label.add_argument("--player", choices=("near", "far"), default="near")
    label.add_argument("--hand", choices=("right", "left"), default="right")
    label.add_argument("--out", required=True)
    label.set_defaults(fn=cmd_label_hits)
    review = sub.add_parser("review-hits", help="export local review clips and a blank stroke-label CSV")
    review.add_argument("video")
    review.add_argument("--contacts", required=True, help="JSON array of audio contact records")
    review.add_argument("--out-dir", required=True, help="new local directory for clips and labels.csv")
    review.add_argument("--before", type=float, default=0.75, help="context seconds before each contact")
    review.add_argument("--after", type=float, default=0.75, help="context seconds after each contact")
    review.set_defaults(fn=cmd_review_hits)
    c = sub.add_parser("compare", help="compare stroke mechanics between two groups of sessions")
    c.add_argument("inputs", nargs="+", help="pose JSON globs, each optionally suffixed :GROUP")
    c.add_argument("--metrics", nargs="*"); c.add_argument("--kind", choices=("forehand", "backhand", "serve"))
    c.add_argument("--a"); c.add_argument("--b"); c.add_argument("--min-effect", type=float, default=0.4); c.add_argument("--out")
    c.set_defaults(fn=cmd_compare)
    d = sub.add_parser("demo", help="run analyze on a synthetic player")
    d.add_argument("--out-dir", default="work/pose_demo"); d.set_defaults(fn=cmd_demo)
    A = ap.parse_args(argv)
    A.fn(A)


if __name__ == "__main__":
    main()
