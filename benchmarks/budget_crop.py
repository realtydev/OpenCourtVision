"""Native-resolution TrackNet tiles anchored on either side of a detection gap."""

import numpy as np

from benchmarks.crop_recovery import _runs
from opencourtvision.ball.tracknet3 import SEQ_LEN, H, W, heatmap_blobs

_TILE = 128
_POOL_STRIDE = 8


def _tile_jobs(positions, height, width, fps):
    """Choose aligned tiles in the central crop using adjacent moving observations."""
    crop_size = np.minimum([width, height], [W, H])
    if np.min(crop_size) < _TILE:
        return []
    origin = (np.array([width, height]) - crop_size) // 2
    first = -(origin // _POOL_STRIDE)
    last = (np.array([width, height]) - origin - _TILE) // _POOL_STRIDE
    jobs = set()
    for gap in _runs(~np.isfinite(positions).all(axis=1)):
        if len(gap) < max(4, round(fps * 0.15)):
            continue
        anchors = []
        for boundary, direction in ((gap[0] - 1, -1), (gap[-1] + 1, 1)):
            indices = boundary + direction * np.arange(4)
            if indices.min() < 0 or indices.max() >= len(positions):
                continue
            track = positions[indices]
            if not np.isfinite(track).all():
                continue
            displacement = track[-1] - track[0]
            if np.linalg.norm(displacement) < 1.5 or np.linalg.norm(np.diff(track, axis=0), axis=1).max() > 720 / fps:
                continue
            if np.any(track[0] < origin - 40) or np.any(track[0] > origin + crop_size + 40):
                continue
            anchors.append((boundary, track[0], displacement / (3 * direction)))

        offset = SEQ_LEN // 2
        for block in range((gap[0] - offset) // SEQ_LEN, (gap[-1] - offset) // SEQ_LEN + 1):
            start = max(0, block * SEQ_LEN + offset)
            midpoint = start + (SEQ_LEN - 1) / 2
            origins = []
            for boundary, point, velocity in sorted(anchors, key=lambda a: abs(midpoint - a[0])):
                dt = midpoint - boundary
                if abs(dt) > 0.8 * fps:
                    continue
                # The velocity may reverse across a bounce or hit. Keep the anchor in view.
                shift = dt * velocity
                center = point + shift * min(1, 30 / max(1, np.linalg.norm(shift)))
                cell = np.rint((center - _TILE / 2 - origin) / _POOL_STRIDE).astype(int)
                xy = origin + _POOL_STRIDE * np.clip(cell, first, last)
                if any(np.max(np.abs(other - xy)) < 40 for other in origins):
                    continue
                origins.append(xy)
                jobs.add((start, int(xy[0]), int(xy[1])))
    return sorted(jobs)


def _detect_tiles(model, frames, jobs):
    """Use the checkpoint at native pixel scale. The three pooling stages accept multiples of eight."""
    torch = model.torch
    dtype = np.float16 if model.fast_mps else np.float32
    sample = frames[::max(1, len(frames) // 24)]
    backgrounds = {}
    batch_size = 4
    for batch_start in range(0, len(jobs), batch_size):
        batch_jobs = jobs[batch_start:batch_start + batch_size]
        batch = np.empty((len(batch_jobs), 3 * (SEQ_LEN + 1), _TILE, _TILE), dtype=dtype)
        for n, (start, x, y) in enumerate(batch_jobs):
            region = np.s_[y:y + _TILE, x:x + _TILE, ::-1]
            if (x, y) not in backgrounds:
                backgrounds[x, y] = np.median(np.stack([frame[region] for frame in sample]), axis=0)
            batch[n, :3] = backgrounds[x, y].transpose(2, 0, 1)
            for i in range(SEQ_LEN):
                tile = frames[min(len(frames) - 1, start + i)][region]
                batch[n, 3 + 3 * i:6 + 3 * i] = tile.transpose(2, 0, 1)
        batch /= 255
        with torch.inference_mode():
            heatmaps = model.net(torch.from_numpy(batch).to(model.device)).float().cpu().numpy()
        model.windows_run += len(batch_jobs)
        for (start, x, y), sequence in zip(batch_jobs, heatmaps, strict=True):
            for i, heatmap in enumerate(sequence[:len(frames) - start], start):
                peaks = heatmap_blobs(heatmap)
                if peaks:
                    u, v, confidence = peaks[0]
                    if min(u, v, _TILE - 1 - u, _TILE - 1 - v) >= 7:
                        yield i, x + u, y + v, confidence


def recover_from_budget_crop(model, frames, positions, fps):
    """Fill missing positions only when a neural tile sees a sustained, moving track."""
    result = positions.copy()
    recovered = np.zeros(len(result), dtype=bool)
    if not len(frames):
        return result, recovered
    jobs = _tile_jobs(positions, *frames[0].shape[:2], fps)
    if not jobs:
        return result, recovered
    missing = ~np.isfinite(positions).all(axis=1)
    candidates = np.full_like(positions, np.nan)
    confidence = np.zeros(len(result))
    for frame, x, y, strength in _detect_tiles(model, frames, jobs):
        if missing[frame] and strength > confidence[frame]:
            candidates[frame] = x, y
            confidence[frame] = strength

    for run in _runs(np.isfinite(candidates).all(axis=1)):
        if len(run) < 5:
            continue
        points = candidates[run]
        if np.linalg.norm(np.diff(points, axis=0), axis=1).max() > max(4, 360 / fps):
            continue
        if np.linalg.norm(np.ptp(points, axis=0)) >= 3:
            result[run] = points
            recovered[run] = True
    return result, recovered
