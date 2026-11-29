"""Top-down review panel for one calibrated tennis source window."""

from bisect import bisect_left
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import isfinite

import numpy as np

from ...players.geometry import CL, CW, MID_X, NET_Y, ZX, ZY, feet, in_zone, to_court
from .court_calibration import MAX_FIT_AGE_S, MAX_REPROJECTION_PX, SERVICE_LINE_M, SINGLES_WIDTH_M
from .court_observations import _fresh_pose
from .court_sequence import CourtView, ViewCalibration


@dataclass(frozen=True)
class MinimapBall:
    xy_m: tuple[float, float]
    measured: bool


@dataclass(frozen=True)
class MinimapSample:
    source_t_s: float
    players_m: tuple[tuple[float, float], ...] = ()
    ball: MinimapBall | None = None


def minimap_samples(
    view: CourtView, calibration: ViewCalibration, *,
    ball_at: Mapping[float, MinimapBall] | None = None,
) -> tuple[MinimapSample, ...]:
    """Project player feet for each source exposure with a usable court pose.

    Optional ball_at maps exact source timestamps to calibrated ball XY,
    supplied by a 3D track or ground-contact observation. Callers supply its
    measured/interpolated flag. Unobserved exposures remain in the timeline.
    """
    if len(view.samples) != len(calibration.poses):
        raise ValueError("supply one calibration row per source exposure")
    times = tuple(sample.t_s for sample in view.samples)
    if any(not isfinite(t) for t in times) or any(a >= b for a, b in zip(times, times[1:])):
        raise ValueError("source presentation times must be finite and strictly increasing")
    ball_at = {} if ball_at is None else ball_at
    if ball_at.keys() - set(times):
        raise ValueError("ball positions must be keyed by source exposure time")
    rows = []
    for sample, pose in zip(view.samples, calibration.poses):
        if not _fresh_pose(sample.t_s, pose, MAX_FIT_AGE_S, MAX_REPROJECTION_PX):
            rows.append(MinimapSample(sample.t_s))
            continue
        players = ()
        if sample.player_boxes_px is not None and len(sample.player_boxes_px):
            camera = pose.camera
            uv = feet(sample.player_boxes_px[:, :4])
            ground_to_image = camera.P[:, (0, 1, 3)]
            try:
                image_to_ground = np.linalg.inv(ground_to_image)
            except np.linalg.LinAlgError:
                rows.append(MinimapSample(sample.t_s))
                continue
            with np.errstate(divide="ignore", invalid="ignore"):
                xy = to_court(image_to_ground, uv)
            inside = xy[camera.in_image(uv) & in_zone(xy)]
            forward = camera.depth(np.c_[inside, np.zeros(len(inside))]) > 0
            players = tuple(tuple(map(float, point)) for point in inside[forward])
        ball = ball_at.get(sample.t_s)
        if ball is not None and (
            np.shape(ball.xy_m) != (2,) or not in_zone([ball.xy_m])[0] or type(ball.measured) is not bool
        ):
            raise ValueError("ball rows need finite court XY within the play zone and a measured flag")
        rows.append(MinimapSample(sample.t_s, players, ball))
    return tuple(rows)


def render_court_minimap(
    samples: Sequence[MinimapSample], source_t_s: float, *, trail_s=0.6, max_gap_s=0.12,
) -> np.ndarray:
    """Render a 280x360 BGR panel for the exact source exposure.

    Solid ball markers and trail segments show measured positions. Hollow
    markers and dashed links show supplied interpolation. A trail ends at a
    missing sample, a timestamp gap greater than max_gap_s, or trail_s.
    """
    import cv2

    if not isfinite(trail_s) or trail_s < 0 or not isfinite(max_gap_s) or max_gap_s <= 0:
        raise ValueError("trail duration must be nonnegative and gap limit positive")
    index = bisect_left(samples, source_t_s, key=lambda row: row.source_t_s)
    if index == len(samples) or samples[index].source_t_s != source_t_s:
        raise ValueError("minimap needs an exact source exposure time")

    panel = np.full((360, 280, 3), (20, 26, 24), dtype=np.uint8)
    scale = 7.5
    paint, player_color, ball_color = (168, 195, 180), (247, 188, 93), (113, 237, 233)

    def pixel(xy):
        x, y = xy
        return round(140 + scale * (x - MID_X)), round(310 - scale * (y - ZY[0]))

    def line(a, b, color=paint, thickness=1):
        cv2.line(panel, pixel(a), pixel(b), color, thickness, cv2.LINE_AA)

    cv2.rectangle(panel, pixel((ZX[0], ZY[1])), pixel((ZX[1], ZY[0])), (49, 77, 58), -1)
    cv2.rectangle(panel, pixel((0, CL)), pixel((CW, 0)), (66, 110, 79), -1)
    cv2.rectangle(panel, pixel((0, CL)), pixel((CW, 0)), paint, 1, cv2.LINE_AA)
    singles_inset = (CW - SINGLES_WIDTH_M) / 2
    for x in (singles_inset, CW - singles_inset):
        line((x, 0), (x, CL))
    for y in (NET_Y - SERVICE_LINE_M, NET_Y + SERVICE_LINE_M):
        line((singles_inset, y), (CW - singles_inset, y))
    line((MID_X, NET_Y - SERVICE_LINE_M), (MID_X, NET_Y + SERVICE_LINE_M))
    line((0, NET_Y), (CW, NET_Y), thickness=2)

    sample = samples[index]
    for xy in sample.players_m:
        cv2.circle(panel, pixel(xy), 5, player_color, -1, cv2.LINE_AA)
    if sample.ball is not None:
        recent = sample
        for i in range(index - 1, -1, -1):
            previous = samples[i]
            if (previous.ball is None or recent.source_t_s - previous.source_t_s > max_gap_s
                    or source_t_s - previous.source_t_s > trail_s):
                break
            a, b = np.asarray(previous.ball.xy_m), np.asarray(recent.ball.xy_m)
            if previous.ball.measured and recent.ball.measured:
                line(a, b, ball_color, 2)
            else:
                for start in (0, 0.4, 0.8):
                    line(a + start * (b - a), a + (start + 0.2) * (b - a), ball_color)
            recent = previous
        cv2.circle(panel, pixel(sample.ball.xy_m), 5, ball_color,
                   -1 if sample.ball.measured else 1, cv2.LINE_AA)

    font = cv2.FONT_HERSHEY_SIMPLEX
    cv2.putText(panel, f"Source  {source_t_s:.3f} s", (17, 22), font, 0.6, (238, 244, 240), 1, cv2.LINE_AA)
    for x, label, color, fill in (
        (21, "Player", player_color, -1), (94, "Measured", ball_color, -1), (183, "Interpolated", ball_color, 1),
    ):
        cv2.circle(panel, (x, 336), 4, color, fill, cv2.LINE_AA)
        cv2.putText(panel, label, (x + 10, 341), font, 0.43, (238, 244, 240), 1, cv2.LINE_AA)
    return panel
