import csv
import json

import pytest

from opencourtvision.cli.swingcut import main
from opencourtvision.detection.point_end import TrackFrame, apply_point_ends, detect_point_end, read_point_end_tracks
from opencourtvision.render import cuts


def frame(t, a=(4.0, 4.0), b=(6.0, 20.0), pickup=False):
    return TrackFrame(t, (a, b), pickup)


def test_ball_dead_when_players_settle_and_then_walk():
    frames = []
    for k in range(31):
        t = k / 10
        x = 4 - 2 * max(1.0 - t, 0) + max(t - 1.8, 0)
        frames.append(frame(t, a=(x, 4)))
    result = detect_point_end(frames)
    assert result["method"] == "players_stopped_then_walked"
    assert result["t_s"] == pytest.approx(1.0, abs=0.15)


def test_pickup_is_direct_evidence_without_visible_players():
    assert detect_point_end([frame(4.5, a=None, b=None, pickup=True)]) == {
        "t_s": 4.5, "method": "ball_pickup",
    }


@pytest.mark.parametrize("frames", [
    [frame(k / 10, a=(4 + k / 10, 4)) for k in range(31)],
    [frame(k / 10) for k in range(9)] + [frame(1.8 + k / 10, a=(4 + k / 10, 4)) for k in range(12)],
    [frame(k / 10) for k in range(31)],
    [frame(k / 10, a=(4 + 4 * max(k / 10 - 1, 0), 4)) for k in range(31)],
])
def test_no_cut_from_walking_without_settle_or_from_interrupted_evidence(frames):
    assert detect_point_end(frames) is None


def test_clip_updates_only_from_evidence_after_contact_and_before_next_clip():
    segments = [
        {"A": 1, "B": 11, "gap_after": 4, "parts": [(0, 0.5), (1, 11)], "rallies": [{"t1": 8}]},
        {"A": 15, "B": 22, "gap_after": 8, "rallies": [{"t1": 20}]},
        {"A": 30, "B": 34, "gap_after": 0, "rallies": [{"t1": 33}]},
    ]
    updated, evidence = apply_point_ends(segments, [
        frame(7, pickup=True), frame(9, pickup=True), frame(24, pickup=True), frame(35, pickup=True),
    ], duration=34)
    assert [clip["B"] for clip in updated] == [9, 24, 34]
    assert updated[0]["gap_after"] == 6
    assert updated[0]["parts"] == [(0, 0.5), (1, 9)]
    assert [entry["point"] for entry in evidence] == [1, 2]
    assert segments[0]["B"] == 11
    assert apply_point_ends(segments, [frame(15, pickup=True)], duration=34)[0] == segments


def test_invalid_duplicate_frame_times_are_rejected(tmp_path):
    path = tmp_path / "tracks.json"
    path.write_text(json.dumps([{"t_s": 1}, {"t_s": 1}]))
    with pytest.raises(ValueError, match="strictly increasing"):
        read_point_end_tracks(path)


def test_swingcut_uses_observed_end_and_preserves_score_timeline(clips, tmp_path):
    video = clips["match_sim"]["mp4"]
    work = tmp_path / "work"
    main([video, "--work", str(work)])
    with (work / "segments.csv").open() as fp:
        before = list(csv.DictReader(fp))
    scores = (work / "score_timeline.csv").read_bytes()
    pickup = float(before[0]["last_hit_s"]) + 0.8
    source = tmp_path / "tracks.json"
    source.write_text(json.dumps({"frames": [{"t_s": pickup, "ball_pickup": True}]}))
    main([video, "--work", str(work), "--point-end-tracks", str(source)])

    with (work / "segments.csv").open() as fp:
        after = list(csv.DictReader(fp))
    report = json.loads((work / "swingcut_report.json").read_text())
    assert float(after[0]["end_s"]) == pytest.approx(pickup, abs=0.001)
    assert float(after[0]["end_s"]) < float(before[0]["end_s"])
    assert report["point_ends"][0]["method"] == "ball_pickup"
    assert (work / "score_timeline.csv").read_bytes() == scores


def test_opt_in_render_cache_tracks_end_boundary(tmp_path, monkeypatch):
    encoded_ends = []

    def cut_segment(video, segment, path, tag):
        encoded_ends.append(segment["B"])
        with open(path, "w") as fp:
            fp.write("clip")
        return path

    monkeypatch.setattr(cuts, "cut_segment", cut_segment)
    monkeypatch.setattr(cuts, "concat", lambda *args: None)
    monkeypatch.setattr(cuts, "_tag", lambda video: ())
    for end in (4.0, 2.0, 2.0):
        cuts.render(tmp_path / "video.mp4", [{"A": 1.0, "B": end}], [0], tmp_path, tmp_path,
                    threads=1, cache_ranges=True)
    assert encoded_ends == [4.0, 2.0]
