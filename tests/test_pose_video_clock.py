"""Audio windows address decoded frame timestamps when pose export opts in."""

import ast
import shutil
import subprocess

import numpy as np
import pytest

from opencourtvision.cli.pose import main
from opencourtvision.ffmpeg import ffmpeg_bin, ffprobe_bin
from opencourtvision.pose.estimate import BACKENDS, load_keypoints
from opencourtvision.pose.skeleton import JOINTS

cv2 = pytest.importorskip("cv2")

def test_extract_keeps_empty_slots_before_and_between_video_frames(tmp_path, monkeypatch):
    released = []

    class Capture:
        timestamps = [400.0, 500.0, 700.0]

        def __init__(self, path, *args):
            self.index = -1

        def isOpened(self):
            return True

        def release(self):
            released.append(self)

        def get(self, key):
            if key == cv2.CAP_PROP_POS_MSEC:
                return self.timestamps[self.index]
            return {
                cv2.CAP_PROP_FPS: 10,
                cv2.CAP_PROP_FRAME_COUNT: 3,
                cv2.CAP_PROP_FRAME_WIDTH: 16,
                cv2.CAP_PROP_FRAME_HEIGHT: 16,
            }[key]

        def read(self):
            self.index += 1
            if self.index == len(self.timestamps):
                return False, None
            return True, np.full((16, 16, 3), self.index + 1, np.uint8)

    shapes = []

    def estimate(frame):
        shapes.append(frame.shape)
        return [(np.full((len(JOINTS), 2), float(frame[0, 0, 0])), np.ones(len(JOINTS)))]

    monkeypatch.setattr(cv2, "VideoCapture", Capture)
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(
        args, 0, '{"format":{"start_time":"0"},"streams":[{"start_time":"0"}]}',
    ))
    monkeypatch.setitem(BACKENDS, "apple-vision", lambda: estimate)
    contacts = tmp_path / "hits.json"
    contacts.write_text("[0.5]")
    legacy = tmp_path / "legacy.npz"
    aligned = tmp_path / "aligned.npz"
    args = ["extract", "recording.mkv", "--backend", "apple-vision", "--rallies", str(contacts)]
    main([*args, "--out", str(legacy)])
    main([*args, "--use-pts", "--out", str(aligned)])

    assert load_keypoints(legacy)["kp"][:, 0, 0].tolist() == [1, 2, 3]
    result = load_keypoints(aligned)
    assert result["fps"] == 10.0
    assert result["kp"].shape == (8, len(JOINTS), 2)
    assert np.isnan(result["kp"][[0, 1, 2, 3, 6]]).all()
    assert result["kp"][[4, 5, 7], 0, 0].tolist() == [1, 2, 3]

    cropped = tmp_path / "cropped.npz"
    assert shapes == [(16, 16, 3)] * 6
    shapes.clear()
    main([*args, "--use-pts", "--crop", "4,6,12,15", "--region", "5,7,7,9", "--out", str(cropped)])
    result = load_keypoints(cropped)
    assert len(released) == 3
    assert shapes == [(9, 8, 3)] * 3
    assert result["size"] == (16, 16)
    assert result["fps"] == 10.0
    assert np.isnan(result["kp"][[0, 1, 2, 3, 6]]).all()
    assert result["kp"][[4, 5, 7], 0].tolist() == [[5, 7], [6, 8], [7, 9]]
    with np.load(cropped, allow_pickle=False) as archive:
        assert ast.literal_eval(archive["meta"].item())["crop"] == (4, 6, 12, 15)



def test_delayed_video_track_uses_the_media_clock(tmp_path, monkeypatch):
    binary = ffmpeg_bin()
    if not shutil.which(binary) or not shutil.which(ffprobe_bin()):
        pytest.skip("requires FFmpeg and ffprobe")
    clip = tmp_path / "delayed.mkv"
    subprocess.run([
        binary, "-nostdin", "-v", "error",
        "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono:d=1.2",
        "-itsoffset", "0.4", "-f", "lavfi", "-i", "color=s=32x32:r=10:d=0.8",
        "-map", "1:v", "-map", "0:a", "-c:v", "mpeg4", "-c:a", "pcm_s16le", str(clip),
    ], check=True)

    point = np.full((len(JOINTS), 2), 10.0)
    monkeypatch.setitem(BACKENDS, "apple-vision", lambda: lambda _: [(point, np.ones(len(JOINTS)))])
    output = tmp_path / "delayed.npz"

    main(["extract", str(clip), "--backend", "apple-vision", "--use-pts", "--stride", "2", "--out", str(output)])

    result = load_keypoints(output)
    assert result["fps"] == 5.0
    assert np.isnan(result["kp"][:2]).all()
    assert result["kp"][2, 0, 0] == 10.0



def test_pose_extract_rejects_alias_at_numpy_actual_output_path(tmp_path):
    source = tmp_path / "synthetic.mp4"
    source.write_bytes(b"invented video bytes")
    output = tmp_path / "keypoints"
    output.with_suffix(".npz").hardlink_to(source)
    with pytest.raises(ValueError, match="output must differ"):
        main(["extract", str(source), "--out", str(output)])
    assert source.read_bytes() == b"invented video bytes"


def test_pose_extract_cannot_use_an_unopened_capture(tmp_path, monkeypatch):
    source = tmp_path / "missing.mp4"
    output = tmp_path / "keypoints.npz"
    monkeypatch.setitem(BACKENDS, "apple-vision", lambda: pytest.fail("estimator should not start"))
    with pytest.raises(ValueError, match="could not open the source video"):
        main(["extract", str(source), "--backend", "apple-vision", "--out", str(output)])
    assert not output.exists()
