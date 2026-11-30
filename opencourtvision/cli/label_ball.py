"""ocv-label-ball: make ball ground truth (labels/ball/*.csv) for ocv-bench-ball.

CSV columns: clip, frame, t, x, y, visibility, status, [visibility_reason]
  t           seconds on the video's clock (frame = round((t - start) * fps) within the clip),
  x, y        ball centre in px of the labelling frame size (--size), empty when not visible,
  visibility  1 visible, 0 not visible / occluded, (empty = not labelled yet),
  visibility_reason  clear / hard_to_see with coordinates, occluded / out_of_frame without them.
              Leave blank when the reason is unknown. Existing CSVs are accepted.
  status      'pred' (pre-filled from a tracker, unchecked), 'ok' (checked by a person), 'skip'.
Only rows with status 'ok' count as ground truth in ocv-bench-ball.

Sub-commands:
  template  write the CSV for a segment, every --every frames, pre-filled from a tracker CSV (t,x,y; e.g. an
            ocv-bench-ball output) when --prefill is given, plus numbered contact sheets (JPEG, 4 x 3 frames with a
            50 px grid and the prefilled point) so labels can be read off and typed in without a GUI.
  click     OpenCV window: left-click = clear ball, h = hard to see at the marked position,
            o = occluded, x = out of frame, 0 = not visible with unknown reason.
            Space/n = next, b = back, s = save, q = save and quit. Needs a display.
  check     validate a labels CSV and print counts.
  import-tracknet  convert a local tennis TrackNet Label.csv for benchmarking.

Example:
  ocv-label-ball template --video match.mp4 --start 139.2 --end 149.0 --clip 16 --every 3 \\
      --prefill work/bench/engine_clip16.csv --out labels/ball/2026-10-17_clip16.csv
  ocv-label-ball click --video match.mp4 --labels labels/ball/2026-10-17_clip16.csv
"""
import argparse
import csv
import math
import os
from dataclasses import dataclass
from pathlib import Path

REQUIRED_COLS = ["clip", "frame", "t", "x", "y", "visibility", "status"]
COLS = [*REQUIRED_COLS, "visibility_reason"]
VISIBLE_REASONS = ("clear", "hard_to_see")
HIDDEN_REASONS = ("occluded", "out_of_frame")


@dataclass(frozen=True)
class BallLabel:
    xy: tuple[float, float] | None
    reason: str


def read(path):
    with open(path) as f:
        return [dict(r) for r in csv.DictReader(f)]


def write(path, rows):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, COLS); w.writeheader()
        for r in rows: w.writerow({k: r.get(k, "") for k in COLS})


def checked_label(row):
    """Parse a human-checked row using the ball label visibility rules."""
    visible = row.get("visibility")
    reason = row.get("visibility_reason") or ""
    if visible not in ("0", "1"):
        raise ValueError("checked visibility must be 0 or 1")
    allowed = VISIBLE_REASONS if visible == "1" else HIDDEN_REASONS
    if reason and reason not in allowed:
        raise ValueError(f"visibility reason {reason!r} conflicts with visibility {visible}")
    if visible == "0":
        return BallLabel(None, reason or "not_visible_unspecified")
    try:
        x, y = float(row["x"]), float(row["y"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("visible ball needs finite coordinates") from exc
    if not math.isfinite(x) or not math.isfinite(y):
        raise ValueError("visible ball needs finite coordinates")
    return BallLabel((x, y), reason or "visible_unspecified")


def reviewed_labels(rows, *, strict=False):
    """Map checked (clip, t) pairs to position and visibility reason."""
    out = {}
    for line, row in enumerate(rows, 2):
        if row.get("status") != "ok":
            continue
        try:
            key = (row.get("clip", ""), round(float(row["t"]), 4))
            if strict and not math.isfinite(key[1]):
                raise ValueError("reviewed timestamp must be finite")
            if strict and key in out:
                raise ValueError(f"duplicate reviewed label for clip {key[0]} at {key[1]:g}s")
            out[key] = checked_label(row)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"line {line}: {exc}") from exc
    return out


def ground_truth(rows, *, strict=False):
    """{(clip, t): (x, y) or None} from rows with status 'ok'."""
    return {key: label.xy for key, label in reviewed_labels(rows, strict=strict).items()}


def _frames(video, start, end, size, fps):
    from ..reel.ball import decode
    w, h = size
    return list(decode(video, start, end, w, h, fps))


def _prefill(path):
    import numpy as np
    d = {}
    for r in read(path):
        if r.get("x") not in (None, "", "nan"):
            try:
                x, y = float(r["x"]), float(r["y"])
            except ValueError:
                continue
            if np.isfinite([x, y]).all(): d[round(float(r["t"]), 2)] = (x, y)
    return d


def template(A):
    import cv2
    import numpy as np
    size = tuple(int(v) for v in A.size.lower().split("x"))
    fr = _frames(A.video, A.start, A.end, size, A.fps)
    pre = _prefill(A.prefill) if A.prefill else {}
    rows, picks = [], list(range(0, len(fr), A.every))
    for i in picks:
        t = A.start + i / A.fps
        p = pre.get(round(t, 2))
        rows.append(dict(clip=A.clip, frame=i, t=f"{t:.4f}", x=f"{p[0]:.1f}" if p else "", y=f"{p[1]:.1f}" if p else "",
                         visibility="1" if p else "", status="pred" if p else ""))
    write(A.out, rows)
    sheets = os.path.splitext(A.out)[0] + "_sheets"; os.makedirs(sheets, exist_ok=True)
    tw, th = size[0] // 2, size[1] // 2
    for s in range(0, len(picks), 12):
        canvas = np.zeros((3 * th, 4 * tw, 3), np.uint8)
        for j, i in enumerate(picks[s:s + 12]):
            f = fr[i].copy()
            for gx in range(0, size[0], 50): cv2.line(f, (gx, 0), (gx, size[1]), (80, 80, 80), 1)
            for gy in range(0, size[1], 50): cv2.line(f, (0, gy), (size[0], gy), (80, 80, 80), 1)
            r = rows[s + j]
            if r["x"]: cv2.circle(f, (int(float(r["x"])), int(float(r["y"]))), 9, (255, 0, 255), 1)
            cv2.putText(f, f"frame {i}  t {r['t']}", (8, size[1] - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
            canvas[(j // 4) * th:(j // 4 + 1) * th, (j % 4) * tw:(j % 4 + 1) * tw] = cv2.resize(f, (tw, th))
        cv2.imwrite(os.path.join(sheets, f"sheet_{s // 12:03d}.jpg"), canvas, [cv2.IMWRITE_JPEG_QUALITY, 88])
    print(f"wrote {A.out} ({len(rows)} rows, {sum(bool(r['x']) for r in rows)} prefilled) and contact sheets in {sheets}")


def click(A):
    import cv2
    rows = read(A.labels)
    if not rows: raise SystemExit("empty labels file; make one with `ocv-label-ball template`")
    size = tuple(int(v) for v in A.size.lower().split("x"))
    t0 = float(rows[0]["t"]) - int(rows[0]["frame"]) / A.fps
    fr = _frames(A.video, t0, float(rows[-1]["t"]) + 1.0 / A.fps, size, A.fps)
    k, cur = 0, {}

    def on_mouse(ev, x, y, *_):
        if ev == cv2.EVENT_LBUTTONDOWN: cur["xy"] = (x, y)
    try:
        cv2.namedWindow("ocv-label-ball"); cv2.setMouseCallback("ocv-label-ball", on_mouse)
    except cv2.error as e:   # pragma: no cover - headless
        raise SystemExit(f"no display for the click UI ({e}); use `ocv-label-ball template` and its contact sheets") from e
    while 0 <= k < len(rows):
        r = rows[k]; f = fr[min(int(r["frame"]), len(fr) - 1)].copy()
        if "xy" in cur:
            r.update(x=str(cur["xy"][0]), y=str(cur["xy"][1]), visibility="1", status="ok"); cur.clear()
        if r.get("x"): cv2.circle(f, (int(float(r["x"])), int(float(r["y"]))), 8, (0, 255, 0) if r.get("status") == "ok" else (255, 0, 255), 1)
        cv2.putText(f, f"{k + 1}/{len(rows)} t {r['t']} {r.get('status', '')}", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.imshow("ocv-label-ball", f)
        key = cv2.waitKey(30) & 0xFF
        if key in (ord(" "), ord("n")):
            if r.get("status") == "pred": r["status"] = "ok"         # accepting a prediction = checked
            k += 1
        elif key == ord("b"): k = max(0, k - 1)
        elif key == ord("h") and r.get("x") and r.get("y"):
            r.update(visibility="1", visibility_reason="hard_to_see", status="ok")
        elif key in (ord("0"), ord("o"), ord("x")):
            reason = {ord("0"): "", ord("o"): "occluded", ord("x"): "out_of_frame"}[key]
            r.update(x="", y="", visibility="0", visibility_reason=reason, status="ok")
            k += 1
        elif key == ord("s"): write(A.labels, rows)
        elif key == ord("q"): break
    write(A.labels, rows); cv2.destroyAllWindows()
    print(f"saved {A.labels}")


def check(A):
    rows = read(A.labels)
    bad = 0
    for i, r in enumerate(rows, start=2):
        try:
            if any(r.get(col) is None for col in REQUIRED_COLS):
                raise ValueError("missing required CSV columns")
            if r.get("status") == "ok":
                checked_label(r)
        except ValueError as exc:
            print(f"row {i}: {exc}")
            bad += 1
    ok = [r for r in rows if r.get("status") == "ok"]
    vis = [r for r in ok if r.get("visibility") == "1"]
    print(f"{A.labels}: {len(rows)} rows, {len(ok)} checked ({len(vis)} visible, {len(ok) - len(vis)} not visible), "
          f"{sum(r.get('status') == 'pred' for r in rows)} unchecked predictions, {bad} malformed")
    return 1 if bad else 0


def import_tracknet(args):
    """Convert the source annotations without renumbering frames or filling gaps."""
    from ..events import Event, save

    try:
        width, height = (int(value) for value in args.size.lower().split("x"))
        if min(width, height, args.fps) <= 0 or not math.isfinite(args.fps) or not math.isfinite(args.start) or args.start < 0:
            raise ValueError("size and FPS must be positive and start must be non-negative")
        paths = [args.input, args.out] + ([args.events_out] if args.events_out else [])
        if len({Path(path).resolve() for path in paths}) != len(paths):
            raise ValueError("source annotations and outputs need distinct files")
        with open(args.input, encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            headers = {h.strip().lower().replace("-", " ").replace("_", " "): h for h in reader.fieldnames or ()}
            columns = (
                ("file name", "frame name"), ("visibility", "visibility class"),
                ("x coordinate", "x"), ("y coordinate", "y"), ("status", "trajectory pattern"),
            )
            keys = [next((headers[key] for key in choices if key in headers), None) for choices in columns]
            if None in keys:
                raise ValueError("expected TrackNet frame name, visibility, x/y and trajectory columns")
            rows, events = {}, []
            for line, record in enumerate(reader, 2):
                try:
                    name, visibility, x, y, pattern = (record[key] for key in keys)
                    frame = int(Path(name.strip()).stem)
                    visibility = int(visibility)
                    if frame < 0 or frame in rows or visibility not in (0, 1, 2, 3):
                        raise ValueError
                    t = args.start + frame / args.fps
                    visible = visibility in (1, 2) or (visibility == 3 and args.include_occluded)
                    if visible:
                        x, y = float(x), float(y)
                        if not (0 <= x < 1280 and 0 <= y < 720):
                            raise ValueError
                        x, y = x * width / 1280, y * height / 720
                    skipped = visibility == 3 and not visible
                    rows[frame] = dict(clip=args.clip, frame=frame, t=f"{t:.4f}", x=x if visible else "", y=y if visible else "",
                                       visibility="" if skipped else int(visible), status="skip" if skipped else "ok")
                    if args.events_out and pattern.strip() in ("1", "2"):
                        kind = "contact" if pattern.strip() == "1" else "bounce"
                        events.append(Event(kind, t, source="tracknet", attrs={"frame": frame, "visibility_class": visibility}))
                except (AttributeError, TypeError, ValueError) as exc:
                    raise ValueError(f"line {line}: invalid TrackNet frame, visibility or coordinates") from exc
        if not rows:
            raise ValueError("no annotations found")
        write(args.out, [rows[frame] for frame in sorted(rows)])
        if args.events_out:
            Path(args.events_out).parent.mkdir(parents=True, exist_ok=True)
            save(args.events_out, sorted(events, key=lambda event: event.t), dataset="tracknet-tennis", clip=args.clip, fps=args.fps)
    except (OSError, ValueError) as exc:
        raise SystemExit(f"{args.input}: {exc}") from exc
    return check(argparse.Namespace(labels=args.out))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ocv-label-ball", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("template"); t.add_argument("--video", required=True); t.add_argument("--start", type=float, required=True)
    t.add_argument("--end", type=float, required=True); t.add_argument("--clip", default="0"); t.add_argument("--every", type=int, default=3)
    t.add_argument("--prefill"); t.add_argument("--out", required=True)
    c = sub.add_parser("click"); c.add_argument("--video", required=True); c.add_argument("--labels", required=True)
    k = sub.add_parser("check"); k.add_argument("--labels", required=True)
    i = sub.add_parser("import-tracknet")
    i.add_argument("--input", required=True, help="local Label.csv from a TrackNet tennis clip")
    i.add_argument("--out", required=True)
    i.add_argument("--clip", default="0")
    i.add_argument("--start", type=float, default=0.0, help="time of frame 0000 on the benchmark video clock")
    i.add_argument("--size", default="1280x720", help="output coordinate size")
    i.add_argument("--fps", type=float, default=30.0, help="source frame rate")
    i.add_argument("--include-occluded", action="store_true", help="score visibility class 3 at the annotated estimated position")
    i.add_argument("--events-out", help="optional ocv eval reference JSON for trajectory hit/bounce markers")
    for p in (t, c):
        p.add_argument("--size", default="960x540"); p.add_argument("--fps", type=float, default=30.0)
    A = ap.parse_args(argv)
    return {"template": template, "click": click, "check": check, "import-tracknet": import_tracknet}[A.cmd](A) or 0


if __name__ == "__main__":
    raise SystemExit(main())
