"""Published scoring intake uses invented labels and reads no media."""

import json
from pathlib import Path

import pytest

from benchmarks.eval_public_scoring import main
from opencourtvision import api
from opencourtvision.labels.points import parse_point_labels
from opencourtvision.labels.public_scoring import SCHEMA, load_public_matches, prepare_public_labels
from opencourtvision.scoring.rules import score_call, serve_side

VIDEO_ID = "fixture0001"


def local_export(winners=("A",) * 48, *, tiebreak="standard"):
    export = {
        "schema": "ocv.point_labels.v1",
        "match": {"sport": "tennis", "preset": "advantage", "first_server": "A",
                  "format": {"deuce_rule": "advantage", "tiebreak": tiebreak},
                  "teams": {"A": "Local private note"}},
        "video": {"name": "/invented/local/path.mp4"},
        "labeler": {"private_tag": "keep local"},
        "points": [
            {"idx": i + 1, "start": i * 2.0, "end": i * 2.0 + 1,
             "kind": "non_point" if w is None else "point", "winner": w,
             "winner_src": "user", "server_override": None, "sugg_winner": "B", "notes": "Local note"}
            for i, w in enumerate(winners)
        ],
    }
    labels = parse_point_labels(export)
    for point, state in zip(export["points"], labels.states()):
        point.update(server=state.server, side=serve_side(state, labels.fmt),
                     score_before=dict(sets=list(state.sets), games=list(state.games), pts=list(state.pts),
                                       tiebreak=bool(state.tb), call=score_call(state, labels.fmt)))
    return export


@pytest.fixture
def dataset(tmp_path):
    path = tmp_path / "manifest.json"
    row = {
        "video_id": VIDEO_ID, "source_url": f"https://www.youtube.com/watch?v={VIDEO_ID}",
        "sport": "tennis", "discipline": "singles", "title": "Invented example",
        "channel": "Invented example channel", "source_license": "Creative Commons Attribution",
        "label_license": "CC-BY-NC-4.0", "license_checked_on": "2026-11-28",
        "video_kind": "full_match", "observed_final_score": "6-0 6-0",
    }

    def write(**changes):
        path.write_text(json.dumps({"schema": SCHEMA, "matches": [row | changes]}))
        return path

    return write


def publish(manifest, document):
    manifest.with_name(f"{VIDEO_ID}.json").write_text(json.dumps(document))


def test_prepare_redacts_local_metadata_and_validate_replays_tennis_labels(dataset):
    manifest = dataset()
    export = local_export((None,) + ("A",) * 48)
    export["points"][1]["winner_src"] = "user_accepted_suggestion"
    document = prepare_public_labels(manifest, VIDEO_ID, export)
    text = json.dumps(document)
    assert set(document) == {"schema", "video", "match", "points"}
    assert document["video"] == {"id": VIDEO_ID}
    assert all(s not in text for s in ("Local", "private", "sugg_", "notes", ".mp4", "labeler"))
    publish(manifest, document)

    result = load_public_matches(manifest)[VIDEO_ID]
    assert result.verify() == []
    assert result.winners()[0] == "skip"
    assert result.final_score() == "6-0 6-0"


@pytest.mark.parametrize("change,error", [
    ({"source_license": "Standard YouTube License"}, "source CC BY"),
    ({"label_license": "CC-BY-4.0"}, "label licence"),
    ({"source_url": "https://www.youtube.com/watch?v=another0001"}, "matching YouTube"),
    ({"video_kind": "partial_or_practice"}, "requires a full"),
    ({"license_checked_on": "20261128"}, "YYYY-MM-DD"),
    ({"license_checked_on": "2026-02-30"}, "invalid licence check date"),
    ({"video_id": "../../match"}, "matching YouTube"),
])
def test_manifest_rejects_bad_provenance_before_touching_labels(dataset, change, error):
    with pytest.raises(ValueError, match=error):
        load_public_matches(dataset(**change))


def test_rejects_unreviewed_and_mislabeled_segments(dataset):
    manifest = dataset()
    export = local_export()
    export["points"][0]["winner_src"] = "machine"
    with pytest.raises(ValueError, match="human-confirmed"):
        prepare_public_labels(manifest, VIDEO_ID, export)
    export = local_export()
    export["verified"] = False
    with pytest.raises(ValueError, match="machine pre-label"):
        prepare_public_labels(manifest, VIDEO_ID, export)
    del export["verified"]
    export["points"][1]["score_before"]["pts"] = [0, 0]
    with pytest.raises(ValueError, match="rules replay"):
        prepare_public_labels(manifest, VIDEO_ID, export)


@pytest.mark.parametrize("count", [47, 49])
def test_rejects_incomplete_matches_and_points_after_match_end(dataset, count):
    with pytest.raises(ValueError, match="finish the match"):
        prepare_public_labels(dataset(), VIDEO_ID, local_export(("A",) * count))


def test_rejects_manifest_score_disagreement_and_nonpublic_fields(dataset):
    with pytest.raises(ValueError, match="independently observed"):
        prepare_public_labels(dataset(observed_final_score="6-1 6-0"), VIDEO_ID, local_export())

    manifest = dataset()
    clean = prepare_public_labels(manifest, VIDEO_ID, local_export())
    clean["points"][0]["notes"] = "Local note"
    publish(manifest, clean)
    with pytest.raises(ValueError, match="unexpected fields"):
        load_public_matches(manifest)


def test_serve_field_survives_public_prepare(dataset):
    manifest = dataset()
    export = local_export()
    export["points"][0]["serve"] = "ace"
    export["points"][1]["serve"] = "first_in"
    document = prepare_public_labels(manifest, VIDEO_ID, export)
    assert document["points"][0]["serve"] == "ace"
    assert document["points"][1]["serve"] == "first_in"
    publish(manifest, document)
    assert load_public_matches(manifest)[VIDEO_ID].segments[0].serve == "ace"

    export["points"][0]["serve"] = "third_serve"
    with pytest.raises(ValueError, match="bad serve"):
        prepare_public_labels(manifest, VIDEO_ID, export)


def test_deciding_match_tiebreak_uses_its_point_tally(dataset):
    sequence = ("A",) * 24 + ("B",) * 24 + ("A",) * 10
    partial = parse_point_labels(local_export(sequence[:-1], tiebreak="super_tiebreak"))
    assert partial.final_score() == "6-0 0-6 [9-0]"

    manifest = dataset(observed_final_score="6-0 0-6 10-0")
    document = prepare_public_labels(manifest, VIDEO_ID, local_export(sequence, tiebreak="super_tiebreak"))
    publish(manifest, document)
    assert load_public_matches(manifest)[VIDEO_ID].final_score() == "6-0 0-6 10-0"


def test_video_evaluation_only_grades_unambiguous_predictions(dataset, tmp_path, monkeypatch, capsys):
    manifest = dataset()
    export = local_export()
    export["points"][0]["end"] = 2.75
    publish(manifest, prepare_public_labels(manifest, VIDEO_ID, export))
    video = tmp_path / "local.mp4"
    video.touch()
    workdirs = []

    def analyze(path, opts):
        assert path == str(video)
        assert opts["engine"] == "real"
        assert "final" not in opts and "labels" not in opts
        workdirs.append(Path(opts["work"]))
        assert workdirs[-1].is_dir()
        points = [
            {"first_hit": 0.5, "winner": "A"},   # ambiguous exposure could also belong to this window
            {"first_hit": 2.25, "winner": "A"},  # inside windows 1 and 2
            {"first_hit": 3.5, "winner": "A"},   # outside every window
            {"first_hit": 4.2, "winner": "A"},   # two detections for window 3
            {"first_hit": 4.3, "winner": "B"},
            {"first_hit": 6.1, "winner": "A"},
            {"first_hit": 8.4, "winner": None},
        ]
        return api.MatchResult(points=points, meta={"mode": "rallies"})

    monkeypatch.setattr(api, "analyze", analyze)
    main([str(manifest), "--video-id", VIDEO_ID, "--video", str(video)])

    result = json.loads(capsys.readouterr().out)["videos"][VIDEO_ID]
    assert workdirs and not workdirs[0].exists()
    assert result["video_analysis"] == {
        "engine_mode": "rallies", "detections": 7, "matched_segments": 2,
        "detections_outside_label_windows": 1, "detections_in_multiple_label_windows": 1,
        "label_windows_with_multiple_detections": 1,
    }
    evaluation = result["evaluation"]
    assert evaluation["winner_coverage"] == pytest.approx(1 / 48)
    assert evaluation["winner_accuracy"] == 1.0
    assert evaluation["abstained_indices"][:4] == [1, 2, 3, 5]
    assert evaluation["replay"]["status"] == "insufficient_decisions"


def test_verify_committed_public_scoring_corpus():
    corpus = Path(__file__).resolve().parents[1] / "labels" / "cc_footage"
    manifest = corpus / "manifest.json"
    if manifest.exists() or any(corpus.glob("*.json")):
        matches = load_public_matches(manifest)
        assert {path.stem for path in corpus.glob("*.json")} == {"manifest", *matches}
