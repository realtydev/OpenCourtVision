import json
import os

import numpy as np

from opencourtvision.reel import projected_cache


def test_cache_rejects_changed_source_and_corrupted_entries(tmp_path, monkeypatch):
    src, weights, ffmpeg = [tmp_path / name for name in ("source", "weights", "ffmpeg")]
    for path in (src, weights, ffmpeg):
        path.write_bytes(b"original")
    monkeypatch.setattr(projected_cache, "ffmpeg_bin", lambda: str(ffmpeg))

    def open_cache():
        return projected_cache.ProjectedTrackCache(tmp_path, src, weights, "cpu", None, "")

    cache = open_cache()
    path = cache.moment_path(0., 1., 25.)
    assert cache.moment_path(0., 1., 60.) != path
    assert cache.read(path) is None
    positions = np.array([[1.5, 3.25], [np.nan, np.nan]])
    cache.write(path, positions)
    np.testing.assert_array_equal(open_cache().read(path), positions)

    paired = cache.moment_path(0., 1., 25., paired=True)
    assert paired != path
    corrected = positions[::-1].copy()
    cache.write(paired, np.stack((positions, corrected)), paired=True)
    np.testing.assert_array_equal(open_cache().read(paired, paired=True), [positions, corrected])
    assert cache.read(path, paired=True) is None
    assert cache.read(paired) is None
    paired.write_text(json.dumps(dict(schema="ocv.projected_switch_tracks.v1", steering=[[1, 2]], offline=[])))
    assert cache.read(paired, paired=True) is None

    path.write_text("[[42,NaN]]")
    assert cache.read(path) is None
    path.write_text("[[42,")
    assert cache.read(path) is None
    cache.write(path, positions)
    original = src.stat()
    src.write_bytes(b"modified")
    os.utime(src, ns=(original.st_atime_ns, original.st_mtime_ns))
    assert cache.read(path) is None
    assert open_cache().moment_path(0., 1., 25.) != path
    cache.write(path, np.ones_like(positions))
    assert json.loads(path.read_text()) == [[1.5, 3.25], None]
