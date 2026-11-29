"""Exercise the CC footage to point labeler handoff without media or network access."""

import json

import pytest

from tools.labeler.make_seed import main


@pytest.fixture
def prelabels():
    return {
        "schema": "vamos-prelabel-v0",
        "video_id": "fixture0001",
        "video": "/local/data/tennis/fixture0001.mp4",
        "sport": "tennis",
        "video_kind": "full_match",
        "label_mode": "match",
        "rallies": [
            {"rally": 2, "start_s": 5.2, "end_s": 12.1, "winner": "A", "contacts": [{"verified": False}]},
            {"rally": 1, "start_s": -0.25, "end_s": 5.4, "server": "B", "court": {"private": True}},
        ],
    }


def _run(tmp_path, prelabels, *args):
    source = tmp_path / "prelabels.json"
    source.write_text(json.dumps(prelabels))
    out = tmp_path / "seed.json"
    main(["--prelabels", str(source), "--out", str(out), *args])
    return json.loads(out.read_text())


def test_prelabels_seed_uses_only_unlabeled_review_windows(tmp_path, prelabels):
    seed = _run(tmp_path, prelabels)
    assert seed["schema"] == "ocv.labeler_seed.v1"
    assert seed["video"] == "fixture0001.mp4"
    assert seed["verified"] is False
    assert seed["first_server"] is None
    assert seed["points"] == [
        {"start": 0.0, "end": 5.4, "src_idx": 1},
        {"start": 5.2, "end": 12.1, "src_idx": 2},
    ]


@pytest.mark.parametrize(("updates", "error"), [
    ({"video_kind": "partial_or_practice", "label_mode": "rallies"}, "full-match tennis"),
    ({"sport": "padel"}, "full-match tennis"),
    ({"rallies": []}, "no review windows"),
    ({"rallies": [{"rally": 1, "start_s": 2, "end_s": 1}]}, "invalid review interval"),
    ({"rallies": [{"rally": 1, "start_s": 1, "end_s": float("nan")}]}, "invalid review interval"),
    ({"rallies": [{"rally": 1, "start_s": 1, "end_s": 2}, {"rally": 1, "start_s": 3, "end_s": 4}]},
     "unique positive"),
])
def test_invalid_prelabels_do_not_produce_a_seed(tmp_path, prelabels, capsys, updates, error):
    with pytest.raises(SystemExit) as exc:
        _run(tmp_path, prelabels | updates)
    assert exc.value.code == 2
    assert error in capsys.readouterr().err
    assert not (tmp_path / "seed.json").exists()


def test_prelabels_seed_rejects_swingvision_inputs(tmp_path, prelabels, capsys):
    with pytest.raises(SystemExit) as exc:
        _run(tmp_path, prelabels, "--sv", "matches.json")
    assert exc.value.code == 2
    assert "--sv requires --segments" in capsys.readouterr().err


def test_legacy_csv_seed_still_runs(tmp_path):
    source = tmp_path / "segments.csv"
    source.write_text("idx,start_s,end_s\n1,2.123,6.456\n")
    out = tmp_path / "seed.json"
    main(["--segments", str(source), "--video", "match.mp4", "--out", str(out)])
    seed = json.loads(out.read_text())
    assert seed["video"] == "match.mp4"
    assert seed["points"] == [{"start": 2.123, "end": 6.456, "src_idx": 1, "sugg_kind": "non_point?"}]
