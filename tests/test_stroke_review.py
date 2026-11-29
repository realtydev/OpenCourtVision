import csv
import json
import shutil
import subprocess

import pytest

from opencourtvision.cli.pose import main
from opencourtvision.ffmpeg import ffmpeg_bin, ffprobe_bin
from opencourtvision.pose import review


@pytest.mark.parametrize("delay", [0.4, 5.4])
def test_review_clips_keep_audio_anchors_and_video_delay(tmp_path, delay):
    if not shutil.which(ffmpeg_bin()) or not shutil.which(ffprobe_bin()):
        pytest.skip("requires FFmpeg and ffprobe")
    source = tmp_path / "delayed.mkv"
    end = delay + 4.6
    first_contact, last_contact = round(delay + 0.3, 2), round(end - 0.15, 2)
    subprocess.run([
        ffmpeg_bin(), "-nostdin", "-v", "error",
        "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=16000:duration={end}",
        "-itsoffset", str(delay), "-f", "lavfi", "-i", "color=s=48x48:r=10:d=4.6",
        "-map", "1:v", "-map", "0:a", "-c:v", "mpeg4", "-c:a", "pcm_s16le", str(source),
    ], check=True)
    inputs = tmp_path / "contacts.json"
    inputs.write_text(json.dumps([{"time": first_contact, "phase": "service"}, {"time": last_contact, "phase": "rally"}]))
    output = tmp_path / "review"

    main(["review-hits", str(source), "--contacts", str(inputs), "--out-dir", str(output),
          "--before", "0.4", "--after", "0.3"])

    with (output / "labels.csv").open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows == [
        {"time": str(first_contact), "label": "", "clip": "hit-0001.mp4", "contact_in_clip": "0.400000"},
        {"time": str(last_contact), "label": "", "clip": "hit-0002.mp4", "contact_in_clip": "0.400000"},
    ]
    metadata = json.loads(subprocess.check_output([
        ffprobe_bin(), "-v", "error", "-show_entries", "stream=codec_type,start_time:format=duration",
        "-of", "json", str(output / rows[0]["clip"]),
    ], text=True))
    start_by_type = {s["codec_type"]: float(s["start_time"]) for s in metadata["streams"]}
    assert start_by_type == pytest.approx({"audio": 0.0, "video": 0.1}, abs=0.04)
    assert float(metadata["format"]["duration"]) == pytest.approx(0.7, abs=0.1)


    last_length = review._source_clock(str(output / rows[-1]["clip"]))[1]
    assert last_length == pytest.approx(0.55, abs=0.1)


def test_review_failure_cleans_new_output_and_preserves_existing_directory(tmp_path, monkeypatch):
    source = tmp_path / "match.mp4"
    source.touch()
    monkeypatch.setattr(review, "_source_clock", lambda _: (0.0, 10.0))
    output = tmp_path / "review"
    output.mkdir()
    saved = output / "labels.csv"
    saved.write_text("human labels")
    contacts = [{"time": 1.0}, {"time": 2.0}]
    with pytest.raises(FileExistsError):
        review.export_review(source, contacts, output, before=0.5, after=0.5)
    assert saved.read_text() == "human labels"

    other = tmp_path / "failed"
    calls = []

    def encode(command, **_):
        calls.append(command[-1])
        assert command[command.index("-fps_mode") + 1] == "vfr"  # CFR shifts delayed video to 0 on FFmpeg 7.0
        (other / "hit-0001.mp4").touch()
        if len(calls) == 2:
            raise subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(review.subprocess, "run", encode)
    with pytest.raises(subprocess.CalledProcessError):
        review.export_review(source, contacts, other, before=0.5, after=0.5)
    assert len(calls) == 2 and not other.exists()
