"""Track ball positions in an opt-in fixed-camera video segment."""

from math import isfinite

import cv2
import numpy as np

from ._fixed_camera.anchored_rebounds import recover_anchored_rebounds, recover_projected_rebounds
from ._fixed_camera.background_observations import reject_background_observations
from ._fixed_camera.ball_color import refine_with_ball_color
from ._fixed_camera.bounce_filter import filter_bounces
from ._fixed_camera.budget_crop import recover_from_budget_crop
from ._fixed_camera.contact_observations import recover_contact_observations
from ._fixed_camera.crop_recovery import recover_from_center_crop
from ._fixed_camera.disrupted_flights import repair_track_switches, suppress_visible_edge_crossings
from ._fixed_camera.faint_flight import recover_faint_flights, recover_neutral_flights
from ._fixed_camera.fast_crop import recover_from_fast_crop
from ._fixed_camera.flight_observations import recover_flight_observations
from ._fixed_camera.offscreen_lobs import suppress_offscreen_lobs
from ._fixed_camera.peak_consensus import reconcile_peak_choices
from ._fixed_camera.residual_localization import bridge_transient_positions, refine_streak_centers
from ._fixed_camera.trajectory_candidates import reselect_trajectory
from ._fixed_camera.weak_candidates import WeakCandidateTrackNet
from .gap_estimate import estimate_short_gaps, support_estimates_with_image
from .tracker import BallEngine
from .tracknet3 import H, TrackNetV3, W, resolve_weights

ANALYSIS_SIZE = (960, 540)
ESTIMATE_VARIANT = "ocv_hybrid_estimated"
PIXEL_VARIANT = "ocv_hybrid_image_support"
CROP_VARIANT = "ocv_hybrid_image_crop"
FAST_CROP_VARIANT = "ocv_hybrid_fast_crop"
TILE_VARIANT = "ocv_hybrid_budget_crop"
DETAIL_VARIANT = "ocv_hybrid_detail_crop"
WEAK_VARIANT = "ocv_hybrid_weak_crop"
TRAJECTORY_VARIANT = "ocv_hybrid_trajectory_crop"
COLOR_VARIANT = "ocv_hybrid_trajectory_color"
RESIDUAL_VARIANT = "ocv_hybrid_residual"
BOUNDARY_VARIANT = "ocv_hybrid_boundary"
PROJECTED_REBOUND_VARIANT = "ocv_hybrid_projected_rebound"
BOUNDARY_VARIANTS = (BOUNDARY_VARIANT, PROJECTED_REBOUND_VARIANT)
RESIDUAL_VARIANTS = (RESIDUAL_VARIANT, *BOUNDARY_VARIANTS)
COLOR_VARIANTS = (COLOR_VARIANT, *RESIDUAL_VARIANTS)
TRAJECTORY_VARIANTS = (TRAJECTORY_VARIANT, *COLOR_VARIANTS)
LINKED_VARIANTS = (WEAK_VARIANT, *TRAJECTORY_VARIANTS)
DETAIL_VARIANTS = (DETAIL_VARIANT, *LINKED_VARIANTS)
FAST_VARIANTS = (FAST_CROP_VARIANT, TILE_VARIANT, *DETAIL_VARIANTS)
RECOVERY_VARIANTS = (ESTIMATE_VARIANT, PIXEL_VARIANT, CROP_VARIANT, *FAST_VARIANTS)
DETAIL_SIZE = (384, 216)


def run_hybrid(detector, frames, fps):
    engine = BallEngine(tracknet=detector, fps=fps, tracking_mode="tracknet_hybrid")
    result = engine.run(frames)
    return result["pos"], result["bounces"]


class _OriginalPeaks:
    """Replay the original blob selection without another model forward."""

    bg = True

    def __init__(self, rows):
        self.rows = iter(rows)

    def detect_with_weak_peaks(self, frames):
        return [next(self.rows) for _ in frames]


def run_recovery(variant, detector, detail, frames, fps, size):
    """Run a fixed-camera variant and return positions, bounces, original observations, and stage diagnostics."""
    sources = {}
    rejected = []
    if variant in LINKED_VARIANTS:
        wrapper = WeakCandidateTrackNet(detector, collect_peaks=variant in TRAJECTORY_VARIANTS)
        linked, _ = run_hybrid(wrapper, frames, fps)
        observed, bounces = run_hybrid(_OriginalPeaks(wrapper.original_peaks), frames, fps)
    else:
        linked = None
        observed, bounces = run_hybrid(detector, frames, fps)
    pos, recovered = estimate_short_gaps(observed, fps, size)
    if variant == ESTIMATE_VARIANT:
        return pos, bounces, observed, {"motion_estimate": recovered}, rejected
    pos, recovered = support_estimates_with_image(frames, observed, pos, recovered)
    sources["image_supported_recovery"] = recovered
    if linked is not None:
        stronger = np.isfinite(linked).all(axis=1) & np.any(linked != observed, axis=1)
        pos[stronger] = linked[stronger]
        sources["motion_linked_heatmap"] = stronger
    if variant == CROP_VARIANT:
        crop, mask, bounces = recover_from_center_crop(detector, frames, observed, bounces, fps)
        pos[mask] = crop[mask]
        sources["center_crop_observation"] = mask
    if variant in FAST_VARIANTS:
        crop, mask, bounces = recover_from_fast_crop(frames, observed, bounces, fps)
        pos[mask] = crop[mask]
        sources["fast_crop_observation"] = mask
        bounces, rejected = filter_bounces(crop, bounces, fps)
    if variant == TILE_VARIANT:
        crop, mask = recover_from_budget_crop(detector, frames, observed, fps)
        pos[mask] = crop[mask]
        sources["native_tile_observation"] = mask
    if variant in DETAIL_VARIANTS:
        crop, mask, _ = recover_from_center_crop(detail, frames, observed, [], fps, crop_size=DETAIL_SIZE, center_y=0.4)
        pos[mask] = crop[mask]
        sources["detail_crop_observation"] = mask
    if variant in TRAJECTORY_VARIANTS:
        pos, trajectory = reselect_trajectory(frames, wrapper.peak_rows, pos, fps, protected=mask)
        sources["trajectory_observation"] = trajectory
        bounces = recover_anchored_rebounds(frames, linked, wrapper.component_rows, bounces, fps)
    if variant in COLOR_VARIANTS:
        pos, measured, removed = refine_with_ball_color(frames, pos, wrapper.peak_rows)
        sources["color_verified_observation"] = measured
        sources["color_rejected_observation"] = removed
    if variant in RESIDUAL_VARIANTS:
        bridged_positions, bridged = bridge_transient_positions(frames, pos, fps)
        pos, flight = recover_flight_observations(frames, pos, wrapper.peak_rows)
        pos[bridged] = bridged_positions[bridged]
        sources["flight_observation"] = flight & ~bridged
        sources["bridged_transient_observation"] = bridged
        pos, recentered = refine_streak_centers(frames, pos, fps)
        sources["streak_center_observation"] = recentered
        pos, removed = reject_background_observations(frames, pos, wrapper.peak_rows)
        sources["background_rejected_observation"] = removed
    if variant in BOUNDARY_VARIANTS:
        pos, reconciled = reconcile_peak_choices(pos, wrapper.peak_rows, size[0], fps, removed)
        sources["reconciled_peak_observation"] = reconciled
        projected = variant == PROJECTED_REBOUND_VARIANT
        if projected:
            pos, contacts = recover_contact_observations(frames, pos, fps)
            sources["contact_color_observation"] = contacts
        pos, suppressed = suppress_offscreen_lobs(pos, size, fps, project_exit=projected)
        sources["offscreen_rejected_observation"] = suppressed
    if variant == PROJECTED_REBOUND_VARIANT:
        pos, faint = recover_faint_flights(frames, pos, fps)
        sources["faint_flight_observation"] = faint
        pos, switched = repair_track_switches(frames, pos, fps)
        sources["reconnected_flight_observation"] = switched
        pos, offscreen = suppress_visible_edge_crossings(frames, pos, fps)
        sources["visually_offscreen_observation"] = offscreen
        pos, neutral = recover_neutral_flights(frames, pos, fps)
        sources["neutral_flight_observation"] = neutral
        bounces = recover_projected_rebounds(observed, wrapper.component_rows, bounces, fps)
    return pos, bounces, observed, sources, rejected


class ProjectedBallTracker:
    """Run the benchmarked projected-rebound variant on BGR video frames at source cadence."""

    def __init__(self, weights=None, device=None, coreml_cache=None, *, native_runtime=None):
        if native_runtime is not None:
            from ._fixed_camera.native_coreml import NativeCoreMLTrackNet

            self._detector = NativeCoreMLTrackNet(native_runtime, (W, H))
            self._detail = NativeCoreMLTrackNet(native_runtime, DETAIL_SIZE)
        elif coreml_cache is not None:
            from ._fixed_camera.coreml_tracknet import CoreMLTrackNet

            weights = resolve_weights(weights)
            self._detector = CoreMLTrackNet(weights, coreml_cache, (W, H))
            self._detail = CoreMLTrackNet(weights, coreml_cache, DETAIL_SIZE)
        else:
            self._detector = TrackNetV3(weights=weights, device=device, fast_mps=True)
            self._detail = TrackNetV3(weights=weights, device=self._detector.device, fast_mps=True, input_size=DETAIL_SIZE)

    def track(self, frames, fps):
        """Return an (n, 2) array of source-pixel positions, with NaN rows for missing balls."""
        if not isfinite(fps) or fps <= 0:
            raise ValueError("fixed-camera tracking requires a positive frame rate")
        source_size = None
        analysis_frames = []
        for frame in frames:
            size = frame.shape[1::-1]
            if source_size is None:
                source_size = size
            elif size != source_size:
                raise ValueError("fixed-camera tracking requires frames of the same size")
            analysis_frames.append(frame if size == ANALYSIS_SIZE else cv2.resize(frame, ANALYSIS_SIZE, interpolation=cv2.INTER_AREA))
        if not analysis_frames:
            return np.empty((0, 2))

        sample = analysis_frames[::max(1, len(analysis_frames) // 24)]
        # The evaluator uses the standard TrackNet median for the full frame,
        # including when the Core ML backend consumes that background.
        TrackNetV3.set_background(self._detector, sample)
        pos, _, _, _, _ = run_recovery(
            PROJECTED_REBOUND_VARIANT, self._detector, self._detail, analysis_frames, fps, ANALYSIS_SIZE
        )
        return pos if source_size == ANALYSIS_SIZE else pos * (np.asarray(source_size) / ANALYSIS_SIZE)
