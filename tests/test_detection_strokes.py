"""Audio-aligned stroke labels on rendered pose fixtures."""

import json

import numpy as np
import pytest

from opencourtvision.cli.pose import main
from opencourtvision.detection.strokes import label_hits
from opencourtvision.pose import synthetic
from opencourtvision.pose.estimate import save_keypoints
from opencourtvision.pose.skeleton import J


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


def test_label_hits_command_withholds_low_confidence_coordinates(tmp_path):
    clip = synthetic.rally([
        {"t": 2.0, "kind": "serve"},
        {"t": 3.3, "kind": "forehand"},
        {"t": 4.6, "kind": "serve"},
    ])
    kp, fps = clip["kp"], clip["fps"]
    confidence = clip["conf"].copy()
    confidence[round(2 * fps), J["r_wrist"]] = 0.29
    confidence[round(3.3 * fps), J["r_wrist"]] = 0.30
    confidence[round(4.6 * fps), J["head"]] = np.nan
    keypoints = tmp_path / "near.npz"
    save_keypoints(keypoints, kp, confidence, fps)
    contacts = tmp_path / "contacts.json"
    contacts.write_text(json.dumps([
        {"time": 2.0, "phase": "service"},
        {"time": 3.3, "phase": "rally"},
        {"time": 4.6, "phase": "rally"},
    ]))
    output = tmp_path / "hits.json"

    main(["label-hits", str(keypoints), "--contacts", str(contacts), "--out", str(output)])

    rows = json.loads(output.read_text())
    assert rows[0] == {"time": 2.0, "label": "unknown", "confidence": 0.0, "player_side": None}
    assert rows[1]["label"] == "forehand"
    assert rows[2] == {"time": 4.6, "label": "unknown", "confidence": 0.0, "player_side": None}


def test_confidence_masks_wrist_speed_samples_without_mutating_keypoints():
    fps = 30.0
    frame = synthetic.rally([{"t": 2.0, "kind": "serve"}])["kp"][0]
    kp = np.repeat(frame[None], 120, axis=0)
    # A low-confidence excursion can look like a fast wrist while the
    # actual observed frames around it have a stationary wrist.
    kp[58, J["r_wrist"], 0] += 240
    confidence = np.ones(kp.shape[:2])
    confidence[58, J["r_wrist"]] = 0.1
    contacts = [{"time": 2.0, "phase": "rally"}]
    assert label_hits(kp, fps, contacts, player_side="near")[0]["label"] != "unknown"
    assert label_hits(kp, fps, contacts, player_side="near", joint_confidence=confidence)[0]["label"] == "unknown"
    assert kp[58, J["r_wrist"], 0] == frame[J["r_wrist"], 0] + 240
    with pytest.raises(ValueError, match="joint confidence"):
        label_hits(kp, fps, contacts, player_side="near", joint_confidence=confidence[:-1])
