"""Court-sport evidence from projectively rendered paint."""

import shutil
import subprocess

import numpy as np
import pytest

from opencourtvision.framing.court_fit import COURTS, detect_pickleball, fit_court

cv2 = pytest.importorskip("cv2")


def painted_court(sport, corners, *, variant=None):
    model = COURTS[sport]
    width, length = model["W"], model["L"]
    x_lines, y_lines = model["xs"], model["ys"]
    lines = [((x, 0), (x, length)) for x in x_lines]
    lines += [((0, y), (width, y)) for y in y_lines]
    lines += model["seg"]
    if variant == "outline":
        lines = [lines[i] for i in (0, 1, 2, 5)]
    if variant == "one kitchen":
        del lines[3]
    if variant == "continuous centre":
        lines.append(((width / 2, y_lines[1]), (width / 2, y_lines[2])))
    if variant == "occluded":
        lines = lines[:-1]
    ground = np.float32([(0, 0), (width, 0), (width, length), (0, length)])
    homography = cv2.getPerspectiveTransform(ground, np.float32(corners))
    frame = np.full((360, 640, 3), (98, 114, 68), dtype=np.uint8)
    for line in lines:
        a, b = cv2.perspectiveTransform(np.float32([line]), homography)[0]
        cv2.line(frame, tuple(np.rint(a).astype(int)), tuple(np.rint(b).astype(int)), (238, 238, 238), 3, cv2.LINE_AA)
    return frame


END_ON = [(95, 319), (545, 319), (464, 65), (177, 65)]


@pytest.mark.parametrize(
    "corners",
    [
        END_ON,
        [(56, 318), (515, 297), (473, 70), (199, 79)],
        [(91, 264), (382, 327), (587, 131), (360, 80)],
        [(120, 320), (500, 320), (500, 50), (120, 50)],
    ],
)
def test_pickleball_needs_full_kitchen_and_split_centre_lines(corners):
    assert detect_pickleball(painted_court("pickleball", corners))


@pytest.mark.parametrize(
    ("sport", "variant"),
    [
        ("tennis", None),
        ("padel", None),
        ("pickleball", "outline"),
        ("pickleball", "one kitchen"),
        ("pickleball", "continuous centre"),
        ("pickleball", "occluded"),
    ],
)
def test_incomplete_or_different_court_evidence_abstains(sport, variant):
    assert not detect_pickleball(painted_court(sport, END_ON, variant=variant))


@pytest.mark.parametrize(("sport", "expected"), [("pickleball", True), ("tennis", False), ("padel", False)])
def test_baseline_endpoints_can_be_clipped_if_its_paint_remains_visible(sport, expected):
    corners = [(-100, 332), (680, 305), (380, 132), (185, 136)]
    assert detect_pickleball(painted_court(sport, corners)) is expected


def test_rulebook_dimensions_and_net_height():
    model = COURTS["pickleball"]
    assert (model["W"], model["L"], model["net_height_m"]) == pytest.approx((6.096, 13.4112, 0.8636))
    assert model["L"] / 2 - model["ys"][1] == pytest.approx(2.1336)


def test_missing_paint_and_clipped_baseline_abstain():
    assert not detect_pickleball(np.zeros((360, 640, 3), dtype=np.uint8))
    assert not detect_pickleball(painted_court("pickleball", [(70, 401), (560, 403), (464, 65), (177, 65)]))


def test_footage_prep_still_returns_a_metric_fit_and_debug_overlay():
    frame = painted_court("tennis", END_ON)
    fit, overlay = fit_court([frame, frame], "tennis")
    assert fit["detected"]
    assert fit["line_support"] >= 0.90
    np.testing.assert_allclose(fit["corners_px"], END_ON, atol=5)
    assert overlay.shape == frame.shape and not np.array_equal(overlay, frame)


@pytest.mark.parametrize(("variant", "expected"), [(None, True), ("continuous centre", False)])
def test_net_tape_and_local_occlusion_leave_enough_paint(variant, expected):
    frame = painted_court("pickleball", END_ON, variant=variant)
    cv2.line(frame, (115, 150), (525, 150), (194, 194, 194), 2)
    frame[270:300, 308:330] = (98, 114, 68)
    assert detect_pickleball(frame) is expected


@pytest.mark.parametrize(("sport", "expected"), [("pickleball", True), ("tennis", False)])
def test_scout_reads_compressed_court_frames(tmp_path, sport, expected):
    from opencourtvision.app.highlights import _detect_video_pickleball
    from opencourtvision.ffmpeg import ffmpeg_bin

    ffmpeg = ffmpeg_bin()
    if shutil.which(ffmpeg) is None:
        pytest.skip("ffmpeg")

    clip = tmp_path / "painted court.mp4"
    frame = painted_court(sport, END_ON)
    subprocess.run(
        [
            ffmpeg,
            "-v",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-s",
            "640x360",
            "-r",
            "1",
            "-i",
            "-",
            "-vf",
            "tpad=stop_mode=clone:stop_duration=7,format=yuv420p",
            "-c:v",
            "mpeg4",
            str(clip),
        ],
        input=frame.tobytes(),
        check=True,
        timeout=15,
    )
    assert _detect_video_pickleball(str(clip), 8.0) is expected
