"""Benchmark-only TrackNet decoder for moving ball tracks below the usual peak threshold."""

from math import hypot

import cv2
import numpy as np

from benchmarks.trajectory_candidates import trajectory_peaks
from opencourtvision.ball.tracknet3 import SEQ_LEN, heatmap_blobs


def _peaks(heatmap, scale):
    """Retain the original strong centers and add distinct weaker components."""
    mask = (heatmap > 0.15).astype(np.uint8)
    x, y, w, h = cv2.boundingRect(mask)
    if not w:
        return [], [], []
    tile = heatmap[y:y + h, x:x + w]
    peak = cv2.minMaxLoc(tile)[1]

    def components(threshold, count):
        if peak <= threshold:
            return []
        return [((cx + x) * scale[0], (cy + y) * scale[1], score)
                for cx, cy, score in heatmap_blobs(tile, th=threshold, max_blobs=count)]

    strong = components(0.5, 4)
    weak = [p for p in components(0.3, 4) if p[2] <= 0.5]
    faint = [p for p in components(0.15, 8) if p[2] <= 0.3]
    return strong, weak, faint


def _moving_tracks(rows, unit):
    """Vote for observed peaks on smoothly moving runs of at least four frames."""
    votes = [{} for _ in rows]
    for i, (before, after) in enumerate(zip(rows, rows[1:])):
        for first in before:
            for second in after:
                speed = hypot(second[0] - first[0], second[1] - first[1])
                if not 2 * unit <= speed <= 50 * unit:
                    continue
                path = [first, second]
                for candidates in rows[i + 2:]:
                    if not candidates:
                        break
                    a, b = path[-2:]
                    x, y = 2 * b[0] - a[0], 2 * b[1] - a[1]
                    error, nearest = min((hypot(p[0] - x, p[1] - y), p) for p in candidates)
                    if error > max(3.75 * unit, min(12 * unit, 0.55 * speed)):
                        break
                    path.append(nearest)
                    speed = hypot(nearest[0] - b[0], nearest[1] - b[1])
                if len(path) < 4:
                    continue
                distance = hypot(path[-1][0] - first[0], path[-1][1] - first[1])
                if distance < 2 * unit * (len(path) - 1):
                    continue
                weight = len(path) + sum(p[2] for p in path) / len(path)
                for j, p in enumerate(path, i):
                    votes[j][p] = max(votes[j].get(p, 0), weight)
    return votes


class WeakCandidateTrackNet:
    """Wrap one detector for one clip/run. Reuse previous peaks across model windows."""

    def __init__(self, model, *, collect_peaks=False):
        self.model = model
        self.history = []
        self.original_peaks = []
        self.collect_peaks = collect_peaks
        self.peak_rows = []
        self.component_rows = []

    @property
    def bg(self):
        return self.model.bg

    @property
    def windows_run(self):
        return self.model.windows_run

    def set_background(self, frames):
        self.history.clear()
        self.original_peaks.clear()
        self.peak_rows.clear()
        self.component_rows.clear()
        self.model.set_background(frames)

    def detect_with_weak_peaks(self, frames):
        heatmaps = self.model.heatmaps(frames)
        if not len(heatmaps):
            return []
        height, width = frames[0].shape[:2]
        scale = width / heatmaps.shape[2], height / heatmaps.shape[1]
        unit = width / 960
        decoded = [_peaks(hm, scale) for hm in heatmaps]
        self.original_peaks.extend((strong, [] if strong else weak) for strong, weak, _ in decoded)
        components = [strong + weak + faint for strong, weak, faint in decoded]
        if self.collect_peaks:
            self.peak_rows.extend(trajectory_peaks(hm, scale) for hm in heatmaps)
            self.component_rows.extend(components)
        peaks = self.history + components
        votes = _moving_tracks(peaks, unit)[len(self.history):]
        self.history = peaks[-(SEQ_LEN - 1):]
        result = []
        for (strong, weak, _), supported in zip(decoded, votes):
            if supported:
                best = max(supported, key=supported.get)
                if not strong or (strong[0] not in supported and
                                  hypot(best[0] - strong[0][0], best[1] - strong[0][1]) > 12 * unit):
                    result.append(([best], []))
                    continue
            result.append((strong + weak, []) if strong else ([], weak))
        return result
