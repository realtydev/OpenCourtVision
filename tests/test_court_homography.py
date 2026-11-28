"""Projective court geometry coverage with synthetic corner coordinates."""

import numpy as np

from opencourtvision.pose.court import apply, homography


def test_court_homography_round_trips_four_corners():
    # Corners as seen from behind the near baseline, near-left first.
    image_px = np.array([[162, 610], [1110, 594], [876, 275], [436, 281]])
    court_m = np.array([[0, 0], [10.97, 0], [10.97, 23.77], [0, 23.77]])
    image_to_court = homography(image_px, court_m)
    court_to_image = np.linalg.inv(image_to_court)

    projected = apply(image_to_court, image_px)
    np.testing.assert_allclose(projected, court_m, rtol=0, atol=1e-6)
    np.testing.assert_allclose(apply(court_to_image, court_m), image_px, rtol=0, atol=1e-6)
    np.testing.assert_allclose(apply(court_to_image, projected), image_px, rtol=0, atol=1e-6)
