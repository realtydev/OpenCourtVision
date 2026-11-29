"""Exercise reviewed windows with synthetic labels and local audio."""
import json
import shutil
import subprocess

import numpy as np
import pytest
from scipy.io.wavfile import write

from benchmarks import eval_padel_audio as reviewed
from benchmarks.run_eval import match_hits, pair_hits
from opencourtvision.ffmpeg import ffmpeg_bin, ffprobe_bin
from opencourtvision.synthetic import render_audio


def window(start, end, *events):
    return {"start_s": start, "end_s": end, "events": [{"t_s": time, "kind": kind} for time, kind in events]}


def write_labels(path, windows):
    path.write_text(json.dumps({"schema": reviewed.SCHEMA, "windows": windows}), encoding="utf-8")
    return path


@pytest.mark.skipif(not shutil.which(ffmpeg_bin()) or not shutil.which(ffprobe_bin()), reason="requires ffmpeg and ffprobe")
def test_reviewed_contacts_can_precede_the_first_video_frame(tmp_path):
    wav = tmp_path / "source.wav"
    media = tmp_path / "delayed-video.mkv"
    samples = render_audio([1.7, 3.5, 4.2, 6.0], 8, seed=10, noise_db=-60)
    write(wav, 16000, np.rint(samples * 32767).astype(np.int16))
    subprocess.run([
        ffmpeg_bin(), "-nostdin", "-v", "error", "-itsoffset", "5.4",
        "-f", "lavfi", "-i", "color=s=48x48:r=10:d=2.6", "-i", str(wav),
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "mpeg4", "-c:a", "pcm_s16le", str(media),
    ], check=True)
    windows = [window(3.1, 4.6, (3.5, "racket"), (4.2, "racket"))]

    result = reviewed.analyze_media(media, windows, 30)
    assert (result["tp"], result["fp"], result["fn"]) == (2, 0, 0)
    assert result["decoded_audio_s"] == pytest.approx(6.1, abs=0.02)

def test_reviewed_windows_exclude_context_uncertainty_and_keep_confirmed_events():
    windows = [
        window(1, 6, (1.5, "racket"), (1.5, "uncertain"), (2, "glass"), (2, "uncertain"),
               (3, "wall"), (4, "uncertain"), (5, "racket"), (5.6, "other")),
        window(7, 8),
    ]
    detections = [0.5, 1.49, 1.51, 2.01, 3.01, 4.01, 5.6, 6, 7.1, 8.0]
    result = reviewed.evaluate(detections, windows, 12)

    assert (result["tp"], result["fp"], result["fn"]) == (1, 5, 1)
    assert result["false_positives"] == {"racket": 1, "glass": 1, "wall": 1, "other": 1, "unattributed": 1}
    assert result["uncertain_candidates"] == 1
    assert result["context_candidates_excluded"] == 3
    assert result["reviewed_s"] == 6 and result["reviewed_fraction"] == 0.5
    assert result["precision"] == pytest.approx(1 / 6) and result["recall"] == 0.5


@pytest.mark.parametrize("bad", [
    [window(3, 5), window(4, 6)],
    [window(3, 5, (5, "racket"))],
    [window(3, 5, (4, "ignored"))],
    [window(3, 5, (4, "racket"), (4, "racket"))],
    [window(3, 5, (float("nan"), "racket"))],
])
def test_rejects_ambiguous_or_out_of_window_labels(bad, tmp_path):
    with pytest.raises(ValueError):
        reviewed.load_reviewed_windows(write_labels(tmp_path / "labels.json", bad))


def test_match_indices_preserve_input_order_and_existing_scores():
    pred, truth = [4.0, 1.02, 3.0], [3.02, 1.0]
    assert pair_hits(pred, truth, 0.05) == [(1, 1), (2, 0)]
    assert match_hits(iter(pred), iter(truth), 0.05) == (2, 1, 0, [abs(1.02 - 1), abs(3.0 - 3.02)])


@pytest.mark.skipif(not shutil.which(ffmpeg_bin()) or not shutil.which(ffprobe_bin()), reason="requires ffmpeg and ffprobe")
def test_local_media_reads_only_reviewed_spans_and_reports_absolute_times(tmp_path, capsys):
    media = tmp_path / "invented.wav"
    samples = render_audio([8.2, 10, 10.5, 15, 31.1, 40], 45, seed=4, noise_db=-60)
    write(media, 16000, np.rint(samples * 32767).astype(np.int16))
    windows = [window(9.8, 10.8, (10, "racket"), (10.5, "racket")), window(31, 31.5, (31.1, "racket"))]
    labels = write_labels(tmp_path / "labels.json", windows)

    reviewed.main([str(media), str(labels)])
    result = json.loads(capsys.readouterr().out)
    assert (result["tp"], result["fp"], result["fn"]) == (3, 0, 0)
    assert result["context_candidates_excluded"] == 1
    assert result["decoded_audio_s"] == pytest.approx(10.70, abs=0.02)
    assert result["reviewed_s"] == 1.5 and result["media_s"] == 45


@pytest.mark.skipif(not shutil.which(ffmpeg_bin()) or not shutil.which(ffprobe_bin()), reason="requires ffmpeg and ffprobe")
def test_video_contact_times_include_the_audio_stream_delay(tmp_path):
    wav = tmp_path / "source.wav"
    media = tmp_path / "delayed.mp4"
    samples = render_audio([1.0, 1.7, 4.5, 5.2], 7, seed=10, noise_db=-60)
    write(wav, 16000, np.rint(samples * 32767).astype(np.int16))
    subprocess.run(
        [ffmpeg_bin(), "-nostdin", "-v", "error", "-f", "lavfi", "-i", "color=s=160x96:r=25:d=8",
         "-itsoffset", "0.65", "-i", str(wav), "-map", "0:v:0", "-map", "1:a:0",
         "-c:v", "libx264", "-c:a", "aac", str(media)],
        check=True,
    )
    windows = [window(4.9, 6.2, (5.15, "racket"), (5.85, "racket"))]

    result = reviewed.analyze_media(media, windows, 30)
    assert (result["tp"], result["fp"], result["fn"]) == (2, 0, 0)


def test_close_hits_maximize_matches_before_minimizing_error():
    predictions = [1.01, 0.96]
    truth = [1.05, 1.00]
    assert pair_hits(predictions, truth, 0.05) == [(1, 1), (0, 0)]
    result = reviewed.evaluate(predictions, [window(0, 2, (1, "racket"), (1.05, "racket"))], 2)
    assert (result["tp"], result["fp"], result["fn"]) == (2, 0, 0)


def test_close_hits_minimize_total_error_when_full_matching_is_possible():
    predictions = [0.975, 1.015, 1.085]
    truth = [1.00, 1.04]
    assert pair_hits(predictions, truth, 0.05) == [(0, 0), (1, 1)]


@pytest.mark.skipif(not shutil.which(ffmpeg_bin()) or not shutil.which(ffprobe_bin()), reason="requires ffmpeg and ffprobe")
def test_reviewed_audio_cli_can_compare_the_same_windows_with_rebound_filter(tmp_path, capsys):
    from benchmarks.eval_padel_rebounds import fixture

    media = tmp_path / "invented.wav"
    hits, rebounds, samples = fixture(0)
    write(media, 16000, np.rint(samples * 32767).astype(np.int16))
    events = [(t, "racket") for t in hits] + rebounds
    labels = write_labels(tmp_path / "labels.json", [window(1, hits[-1] + 1, *events)])

    reviewed.main([str(media), str(labels)])
    baseline = json.loads(capsys.readouterr().out)
    reviewed.main([str(media), str(labels), "--rebound-filter"])
    filtered = json.loads(capsys.readouterr().out)

    assert baseline["rebound_filter"] is False and filtered["rebound_filter"] is True
    assert baseline["false_positives"]["glass"] > 0
    assert filtered["false_positives"]["glass"] == 0
    assert filtered["tp"] >= baseline["tp"]
    assert filtered["reviewed_s"] == baseline["reviewed_s"]
    assert filtered["decoded_audio_s"] == baseline["decoded_audio_s"]
