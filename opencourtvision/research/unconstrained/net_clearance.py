"""Estimate geometric clearance from checked stereo points and measured centre tape."""

from bisect import bisect_left
from dataclasses import dataclass
from itertools import pairwise
from math import isfinite

from ...ball.physics3d import COURT_W, NET_Y, TENNIS
from .court_sequence import CourtReconstruction
from .net_tape import NetTapeEstimate


@dataclass(frozen=True)
class CentreNetClearance:
    """One crossing estimate on the match clock, with the observations it used."""

    t_s: float
    x_m: float
    ball_centre_height_m: float
    ball_radius_m: float
    sample_window_s: tuple[float, float]
    first_tape: NetTapeEstimate | None
    second_tape: NetTapeEstimate | None

    @property
    def tape_height_m(self):
        heights = [tape.height_m for tape in (self.first_tape, self.second_tape) if tape is not None]
        return sum(heights) / len(heights)

    @property
    def clearance_m(self):
        """Estimated ball-bottom height above the measured centre tape."""
        return self.ball_centre_height_m - self.ball_radius_m - self.tape_height_m


def _crossings(points, max_sample_gap_s):
    for i, (first, second) in enumerate(pairwise(points)):
        if second.t_s > first.t_s + max_sample_gap_s:
            continue
        ax, ay, az = first.xyz_m
        bx, by, bz = second.xyz_m
        if ay == NET_Y and i > 0:
            previous = points[i - 1]
            prev_y = previous.xyz_m[1]
            # A measured on-plane point counts once, with an observation on
            # either side. Reversals and runs on the plane stay ambiguous.
            if first.t_s <= previous.t_s + max_sample_gap_s and (
                prev_y < NET_Y < by or by < NET_Y < prev_y
            ):
                yield first.t_s, ax, az, (previous.t_s, second.t_s)
        elif ay < NET_Y < by or by < NET_Y < ay:
            fraction = (NET_Y - ay) / (by - ay)
            time = first.t_s + fraction * (second.t_s - first.t_s)
            yield time, ax + fraction * (bx - ax), az + fraction * (bz - az), (first.t_s, second.t_s)


def _nearby_tape(tape, time, max_age_s):
    i = bisect_left(tape, time, key=lambda row: row.t_s)
    return tuple(row for row in tape[max(0, i - 1):i + 1] if time - max_age_s <= row.t_s <= time + max_age_s)


def centre_net_clearances(
    reconstruction: CourtReconstruction, *, max_sample_gap_s=0.05, max_tape_age_s=0.5,
    max_height_disagreement_m=0.03, centre_half_width_m=0.15, ball_radius_m=TENNIS.radius,
) -> tuple[CentreNetClearance, ...]:
    """Estimate ball-bottom clearance relative to visible centre tape.

    Use closely spaced checked stereo points in match time. At the net plane,
    interpolate between neighbouring observations or use a directly observed
    crossing. Require the crossing to be near the centre strap. The nearest
    fresh tape reading from each available camera contributes equally, and
    fresh bracketing readings must agree within max_height_disagreement_m.
    Missing or conflicting evidence leaves the crossing out of the result.

    The default radius is the midpoint for a standard ITF tennis ball. The
    signed estimate is geometric evidence. Ball position, interpolation, and
    tape errors or local sag can affect it.
    """
    scales = (max_sample_gap_s, max_tape_age_s, centre_half_width_m, ball_radius_m)
    if not all(isfinite(value) and value > 0 for value in scales):
        raise ValueError("gap, tape age, centre width and ball radius must be finite and positive")
    if not isfinite(max_height_disagreement_m) or max_height_disagreement_m < 0:
        raise ValueError("height disagreement must be finite and nonnegative")
    if centre_half_width_m > COURT_W / 2:
        raise ValueError("centre half-width must fit within the court")

    points = reconstruction.points
    tapes = (reconstruction.first.net_heights, reconstruction.second.net_heights)
    for rows in (points, *tapes):
        if any(not isfinite(row.t_s) for row in rows) or any(a.t_s >= b.t_s for a, b in pairwise(rows)):
            raise ValueError("ball and tape timestamps must be finite and strictly increasing")
    if any(not all(map(isfinite, point.xyz_m)) for point in points):
        raise ValueError("ball coordinates must be finite")
    if any(not isfinite(tape.height_m) or tape.height_m <= 0 for rows in tapes for tape in rows):
        raise ValueError("tape heights must be finite and positive")

    clearances = []
    for time, x, z, window in _crossings(points, max_sample_gap_s):
        if abs(x - COURT_W / 2) > centre_half_width_m or z < ball_radius_m:
            continue
        first, second = (_nearby_tape(tape, time, max_tape_age_s) for tape in tapes)
        heights = [reading.height_m for reading in (*first, *second)]
        if not heights or max(heights) > min(heights) + max_height_disagreement_m:
            continue
        lead, guest = (min(rows, key=lambda row: abs(row.t_s - time), default=None) for rows in (first, second))
        clearances.append(CentreNetClearance(time, x, z, ball_radius_m, window, lead, guest))
    return tuple(clearances)
