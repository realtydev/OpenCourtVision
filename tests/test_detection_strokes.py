"""Audio-aligned stroke labels on rendered pose fixtures."""

import json

import numpy as np

from opencourtvision.cli.pose import main
from opencourtvision.detection.strokes import label_hits
from opencourtvision.pose import synthetic
from opencourtvision.pose.estimate import save_keypoints


def test_same_raised_pose_labels_serve_and_rally_overhead_from_point_context():
    clip = synthetic.rally([
        {"t": 2.0, "kind": "serve"},
        {"t": 3.3, "kind": "forehand"},
        {"t": 4.6, "kind": "serve"},  # The same overhead motion well into live play.
    ], seed=4)
    contacts = [
        {"time": 2.0, "phase": "service"},
        {"time": 3.3, "phase": "rally"},
        {"time": 4.6, "phase": "rally"},
    ]

    hits = label_hits(clip["kp"], clip["fps"], contacts, player_side="near")

    assert [(hit["time"], hit["label"], hit["player_side"]) for hit in hits] == [
        (2.0, "serve", "near"), (3.3, "forehand", "near"), (4.6, "overhead", "near"),
    ]



def test_label_hits_command_writes_volley_and_unknown_rows(tmp_path):
    clip = synthetic.rally([
        {"t": 2.0, "kind": "forehand"},
        {"t": 3.3, "kind": "backhand"},
        {"t": 4.6, "kind": "serve"},
    ], seed=4)
    keypoints = tmp_path / "far.npz"
    save_keypoints(keypoints, clip["kp"], np.ones(clip["kp"].shape[:2]), clip["fps"])
    contacts = tmp_path / "contacts.json"
    contacts.write_text(json.dumps([
        {"time": 2.0, "phase": "rally", "airborne": True},
        {"time": 3.3, "phase": "rally", "airborne": False},
        {"time": 4.6},
        {"time": 30.0, "phase": "service"},
    ]))
    output = tmp_path / "hits.json"

    main(["label-hits", str(keypoints), "--contacts", str(contacts), "--player", "far", "--out", str(output)])

    rows = json.loads(output.read_text())
    assert [row["label"] for row in rows] == ["volley", "backhand", "unknown", "unknown"]
    assert rows[0]["player_side"] == "far" and 0 < rows[0]["confidence"] <= 1
    assert rows[-2:] == [
        {"time": 4.6, "label": "unknown", "confidence": 0.0, "player_side": None},
        {"time": 30.0, "label": "unknown", "confidence": 0.0, "player_side": None},
    ]


def test_service_context_allows_retries_and_requires_usable_pose():
    clip = synthetic.rally([{"t": 2.0, "kind": "serve"}, {"t": 3.3, "kind": "serve"}], seed=9)
    contacts = [{"time": time, "phase": "service"} for time in (2.0, 3.3, 4.1)]

    rows = label_hits(clip["kp"], clip["fps"], contacts, player_side="near")

    assert [row["label"] for row in rows] == ["serve", "serve", "unknown"]
    unavailable = label_hits(np.full_like(clip["kp"], np.nan), clip["fps"], contacts, player_side="near")
    assert all(row["player_side"] is None and row["confidence"] == 0.0 for row in unavailable)
