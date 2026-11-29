"""The Mac app's EngineBridge parses stdout of `python -m opencourtvision.app` as one JSON doc."""
import csv
import json

import numpy as np
import pytest

from opencourtvision.app import __main__ as cli
from opencourtvision.app import analyze as an


def test_points_from_rally_list(tmp_path):
    (tmp_path / "rally_list.json").write_text(json.dumps(dict(rallies=[
        dict(idx=1, start_s=0.0, end_s=13.55, hits=6, rally_s=5.75, reaction_db=0.3),
        dict(idx=2, start_s=16.4, end_s=26.55, hits=4),
    ])))
    pts = an.points_from_segments(str(tmp_path), {})
    assert [p["id"] for p in pts] == [1, 2]
    assert pts[0]["A"] == 0.0 and pts[0]["B"] == 13.55 and pts[0]["hits"] == 6
    assert pts[1]["first_hit"] == 16.4  # no rally_s -> whole window
    assert all(p["winner"] is None and p["winner_confidence"] == 0.5 for p in pts)



@pytest.mark.parametrize("has_stale_match", [False, True])
def test_rallies_session_keeps_detected_contacts_after_clip_padding(tmp_path, monkeypatch, has_stale_match):
    from opencourtvision.editloop.modes import rally_list
    from opencourtvision.editloop.smart import finish

    clips = finish([
        dict(A=9.0, B=16.5, t0=10.123, t1=14.736, hits=4),
        dict(A=27.0, B=32.0, t0=29.426, t1=29.426, hits=1),
    ], KF=[0., 8., 12., 18., 26., 34.], dur=34.)
    report = rally_list(clips)

    def run(args):
        assert args.mode == "rallies"
        (tmp_path / "rally_list.json").write_text(json.dumps(report))
        return report

    if has_stale_match:
        (tmp_path / "segments.csv").write_text(
            "idx,start_s,end_s,first_hit_s,hits,winner\n"
            "99,2,6,3,6,A\n"
        )
        match_points = an.points_from_segments(str(tmp_path), {"mode": "match"})
        assert match_points[0]["winner"] == "A"

    monkeypatch.setattr(an, "pipeline_run", run)
    monkeypatch.setattr(an.quality, "analyse", lambda _: {})
    session = an.analyze(str(tmp_path / "test.mp4"), str(tmp_path), mode="rallies")
    assert [(p["A"], p["B"]) for p in session["points"]] == [(8., 18.), (26., 34.)]
    assert [(p["first_hit"], p["last_hit"]) for p in session["points"]] == [
        (10.123, 14.736), (29.426, 29.426),
    ]
    assert all(p["winner"] is None for p in session["points"])


def test_points_from_segments_copies_winner_and_serve(tmp_path):
    (tmp_path / "segments.csv").write_text(
        "idx,start_s,end_s,dur_s,start_hms,end_hms,first_hit_s,lead_in_s,hits,rallies,"
        "fault_like,serve_only,gap_after_s,changeover_after,react_db,winner,winner_confidence,"
        "serve_outcome,serve_outcome_confidence,highlight\n"
        "1,1.0,9.0,8.0,0:00:01,0:00:09,3.0,2.0,5,1,0,0,5.0,0,0.0,A,0.90,ace,0.90,\n"
        "2,16.0,26.0,10.0,0:00:16,0:00:26,18.0,2.0,1,1,0,1,5.0,0,0.0,,0.00,fault,0.70,\n"
    )
    pts = an.points_from_segments(str(tmp_path), {})
    assert pts[0]["winner"] == "A" and pts[0]["winner_confidence"] == pytest.approx(0.9)
    assert pts[0]["serve_outcome"] == "ace" and pts[0]["serve_outcome_confidence"] == pytest.approx(0.9)
    assert pts[1]["winner"] is None and pts[1]["winner_confidence"] == 0.0
    assert pts[1]["serve_outcome"] == "fault"
    assert pts[1]["last_hit"] == 24.0  # Legacy CSV without last_hit_s.


def test_analyze_stdout_is_pure_json(tmp_path, monkeypatch, capsys):
    def fake_pipeline(args):
        print("[1 audio] 0.04 s")
        print(json.dumps(dict(schema="ocv.rally_list.v1")))
        (tmp_path / "w" / "rally_list.json").write_text(json.dumps(dict(rallies=[dict(idx=1, start_s=1, end_s=9, hits=5)])))
        return dict(mode="rallies")

    monkeypatch.setattr(an, "pipeline_run", fake_pipeline)
    monkeypatch.setattr(an.quality, "analyse", lambda v: dict(ok=True, hints=[], struggle_tags=[], metrics={}))
    video = tmp_path / "v.mp4"; video.write_bytes(b"")
    assert cli.main(["analyze", str(video), "--work", str(tmp_path / "w")]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["n_points"] == 1 and out["mode"] == "match" and out["sign_in_required"] is False


def test_analyze_takes_framing_quality_and_never_refuses(tmp_path, monkeypatch, capsys):
    def fake_pipeline(args):
        (tmp_path / "w" / "rally_list.json").write_text(json.dumps(dict(rallies=[dict(idx=1, start_s=1, end_s=9, hits=5),
                                                                                  dict(idx=2, start_s=40, end_s=52, hits=7)])))
        return dict(mode="rallies")

    monkeypatch.setattr(an, "pipeline_run", fake_pipeline)
    monkeypatch.setattr(an.quality, "analyse", lambda v: dict(ok=True, hints=[], struggle_tags=[], metrics={}))
    s = lambda t, cv, vf: dict(t=t, court_visible=cv, vis_near=1.0, vis_far=vf, moved=False, blurred=False)
    fq = tmp_path / "framing.json"
    fq.write_text(json.dumps(dict(schema="vamos.framing_quality.v1", samples=[s(2, 0.9, 1.0), s(41, 0.3, 0.2), s(50, 0.3, 0.2)])))
    video = tmp_path / "v.mp4"; video.write_bytes(b"")
    assert cli.main(["analyze", str(video), "--work", str(tmp_path / "w"), "--framing", str(fq)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["n_points"] == 2                                   # a badly framed point is still analysed
    doc = json.load(open(tmp_path / "w" / "session.json"))
    p1, p2 = doc["points"]
    assert p1["framing"]["vision_mode"] == "full" and p2["framing"]["vision_mode"] == "audio"
    assert p2["framing"]["uncertainty_scale"] > p1["framing"]["uncertainty_scale"]
    assert doc["framing_quality"]["schema"] == "vamos.framing_quality.v1"


@pytest.fixture
def match_with_cached_calls(tmp_path, monkeypatch):
    from opencourtvision import pipeline, story
    from opencourtvision.editloop import segment

    monkeypatch.setattr(an.quality, "analyse", lambda _: dict(ok=True, hints=[], struggle_tags=[], metrics={}))
    monkeypatch.setattr(pipeline, "extract_wav", lambda *_: None)
    monkeypatch.setattr(pipeline, "read_wav", lambda _: (16000, np.empty(0)))
    monkeypatch.setattr(pipeline, "loudness", lambda *_: (np.empty(0), np.empty(0), np.full(3000, -40.0)))
    monkeypatch.setattr(pipeline, "detect_hits", lambda *_: (np.empty(0), np.empty(0)))
    monkeypatch.setattr(pipeline, "duration", lambda _: 30.0)
    monkeypatch.setattr(pipeline, "keyframes", lambda *_: [0.0, 30.0])
    monkeypatch.setattr(pipeline, "warmup_cutoff", lambda *_: (0.0, {}))

    def points(*args, **kwargs):
        return [dict(A=t - 1, B=t + 4, rallies=[dict(t0=t, t1=t + 2, hits=3)], hits=3, fault_like=False,
                     serve_only=False, gap_after=5.0) for t in (10.0, 20.0)]

    monkeypatch.setattr(segment, "segment_match", points)
    monkeypatch.setattr(story, "build", lambda *_: dict(top_points=[], difficult_shots=[], beats=[]))
    return tmp_path / "match.mp4", tmp_path / "work"


def _cache_score_calls(work, second_call, *, first_call="punto de oro"):
    work.mkdir()
    cache = {"7.00": dict(a=7.0, b=9.5, first_hit=10.0, text=first_call),
             "17.00": dict(a=17.0, b=19.5, first_hit=20.0, text=second_call)}
    path = work / "stt_cache.json"
    path.write_text(json.dumps(cache))
    return path


@pytest.mark.parametrize(("preset", "first_call", "second_call", "rule", "discrepancy", "scoreboard_ok"), [
    (None, "40-40", "0-0", None, False, False),
    ("golden_point", "40-40", "0-0", "golden_point", False, True),
    ("golden_point", "punto de oro", "15-0", "golden_point", True, False),
    ("advantage", "40-40", "0-0", "advantage", True, False),
    ("fip_star_point", "40-40", "0-0", None, False, False),
])
def test_padel_analyze_uses_explicit_format_with_cached_score_calls(
    match_with_cached_calls, preset, first_call, second_call, rule, discrepancy, scoreboard_ok, capsys,
):
    video, work = match_with_cached_calls
    _cache_score_calls(work, second_call, first_call=first_call)
    args = ["analyze", str(video), "--work", str(work), "--final", "6-4 6-3", "--sport", "padel"]
    if preset is not None:
        args += ["--format-preset", preset]
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out)["n_points"] == 2

    doc = json.loads((work / "session.json").read_text())
    assert doc.get("format_preset") == preset
    checks = doc["report"]["checks"]
    assert checks["callout_validation_rule"] == rule
    assert checks["scoreboard_ok"] is scoreboard_ok
    with (work / "score_timeline.csv").open(newline="") as handle:
        first, second = csv.DictReader(handle)
    assert first["score_before"] == ("deuce" if first_call == "40-40" else "golden point")
    assert first["callout_heard"] == first_call
    assert second["callout_heard"] == second_call
    assert second["flag"].startswith("discrepancy") is discrepancy


def test_real_api_and_pipeline_replay_the_deciding_match_tiebreak(match_with_cached_calls, monkeypatch):
    from opencourtvision import api
    from opencourtvision.editloop import segment

    video, work = match_with_cached_calls
    sequence = ["A"] * 24 + ["B"] * 24 + ["A"] * 10

    def scored_points(*args, **kwargs):
        return [
            dict(A=t - 1, B=t + 4, rallies=[dict(t0=t, t1=t + 2, hits=3)], hits=3,
                 fault_like=False, serve_only=False, gap_after=5., p_a=1. if winner == "A" else 0.)
            for t, winner in enumerate(sequence, 10)
        ]

    monkeypatch.setattr(segment, "segment_match", scored_points)
    options = {"tiebreak": "super_tiebreak"}
    match = api.analyze(str(video), dict(engine="real", work=str(work), format=options))

    first_decider = match.score_timeline[48]["before"]
    assert first_decider["sets"] == [1, 1] and first_decider["games"] == [0, 0]
    assert first_decider["tiebreak"] == 10
    assert match.score_timeline[-2]["after"]["pts"] == [9, 0]
    assert not match.score_timeline[-2]["after"]["done"]
    assert match.score_timeline[-1]["after"]["done"]
    report = json.loads((work / "swingcut_report.json").read_text())
    assert report["score_timeline_winners"][48]["score_before"] == first_decider
    assert report["final_score_measured"]["done"]
    assert match.meta["format"] == options
    assert json.loads((work / "session.json").read_text())["format"] == options


def test_real_api_passes_padel_format_to_cached_callout_timeline(match_with_cached_calls):
    from opencourtvision import api

    video, work = match_with_cached_calls
    cache = _cache_score_calls(work, "15-0")
    cached_text = cache.read_text()
    match = api.analyze(str(video), dict(engine="real", work=str(work), final="6-4 6-3",
                                         sport="padel", format_preset="golden_point"))

    assert match.meta["format_preset"] == "golden_point"
    assert cache.read_text() == cached_text
    with (work / "score_timeline.csv").open(newline="") as handle:
        _, second = csv.DictReader(handle)
    assert second["flag"].startswith("discrepancy")


@pytest.mark.parametrize("first_server", ["A", "B"])
def test_real_api_uses_declared_server_for_serve_winners_and_replay(
    match_with_cached_calls, monkeypatch, first_server,
):
    from opencourtvision import api
    from opencourtvision.editloop import segment

    video, work = match_with_cached_calls

    def serve_points(*args, **kwargs):
        return [
            dict(A=time - 1, B=time + 3, rallies=[dict(t0=time, t1=time, hits=1)], hits=1,
                 fault_like=False, serve_only=True, gap_after=5.0, serve_outcome=outcome,
                 serve_outcome_confidence=.8)
            for time, outcome in ((10., "ace"), (20., "double_fault"))
        ]

    monkeypatch.setattr(segment, "segment_match", serve_points)
    other = "A" if first_server == "B" else "B"
    match = api.analyze(str(video), dict(engine="real", work=str(work), first_server=first_server))

    assert [point["winner"] for point in match.points] == [first_server, other]
    assert [row["winner"] for row in match.score_timeline] == [first_server, other]
    assert match.score_timeline[0]["before"]["server"] == first_server
    pipeline_report = json.loads((work / "swingcut_report.json").read_text())
    assert pipeline_report["score_timeline_winners"][0]["score_before"]["server"] == first_server
    assert pipeline_report["final_score_measured"]["server"] == first_server
    session = json.loads((work / "session.json").read_text())
    assert session.get("first_server", "A") == first_server


def test_match_session_roundtrips_native_contact_times(match_with_cached_calls, monkeypatch):
    from opencourtvision import api
    from opencourtvision.editloop import segment

    video, work = match_with_cached_calls

    def segment_rows(*args, **kwargs):
        return [
            dict(A=8., B=18., rallies=[dict(t0=10.123, t1=11.0, hits=2), dict(t0=13.0, t1=14.736, hits=3)],
                 hits=5, fault_like=False, serve_only=False, gap_after=5.),
            dict(A=20., B=27., rallies=[dict(t0=22.426, t1=22.426, hits=1)], hits=1, fault_like=False,
                 serve_only=True, gap_after=0.),
        ]

    monkeypatch.setattr(segment, "segment_match", segment_rows)
    match = api.analyze(str(video), {"engine": "real", "work": str(work)})
    expected = [(10.123, 14.736), (22.426, 22.426)]
    assert [(point["first_hit"], point["last_hit"]) for point in match.points] == expected
    assert [(point["A"], point["B"]) for point in match.points] == [(8., 18.), (20., 27.)]
    with (work / "segments.csv").open(newline="") as handle:
        assert [(float(row["first_hit_s"]), float(row["last_hit_s"])) for row in csv.DictReader(handle)] == expected
