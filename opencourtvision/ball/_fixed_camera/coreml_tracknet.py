"""Optional Apple Neural Engine backend for fixed-camera ball tracking."""

from pathlib import Path
from tempfile import TemporaryDirectory

import cv2
import numpy as np

from opencourtvision.ball.tracknet3 import SEQ_LEN, TrackNetV3, _sha256

_FP16_RGB = (np.arange(256, dtype=np.float32) / 255).astype(np.float16).view(np.uint16)


def _resize(frame, size):
    return frame if frame.shape[1::-1] == size else cv2.resize(frame, size, interpolation=cv2.INTER_AREA)


def _median_background(frames, size):
    """Select the middle native pixel values before widening the RGB median."""
    samples = np.stack([_resize(frame, size) for frame in frames], axis=-1)
    middle = samples.shape[-1] // 2
    if samples.shape[-1] % 2:
        samples.partition(middle, axis=-1)
        return samples[..., ::-1, middle].astype(np.float32)
    samples.partition((middle - 1, middle), axis=-1)
    lower = samples[..., ::-1, middle - 1].astype(np.float32)
    return (lower + samples[..., ::-1, middle]) * 0.5


def _pack_input(frames, background, size):
    """Pack directly into the Core ML input, preserving the rounded FP16 values."""
    width, height = size
    batch = np.empty((1, 3 * (SEQ_LEN + 1), height, width), dtype=np.float16)
    batch[0, :3] = background.transpose(2, 0, 1) / 255
    if size == (512, 288) and len(frames) > 1 and all(frame.shape == (540, 960, 3) for frame in frames):
        # At the benchmark scale each input frame boundary aligns with an
        # output row. Resizing the strip once preserves all frame boundaries.
        strip = _resize(np.concatenate(frames, axis=0), (width, height * len(frames)))
        pixels = cv2.LUT(strip, _FP16_RGB).reshape(len(frames), height, width, 3)
        planes = batch[0, 3:3 * (len(frames) + 1)].reshape(len(frames), 3, height, width).view(np.uint16)
        planes[:] = pixels[..., ::-1].transpose(0, 3, 1, 2)
    else:
        for index, frame in enumerate(frames, 1):
            image = cv2.LUT(_resize(frame, size), _FP16_RGB)
            # Copy the FP16 bit patterns from interleaved BGR to planar RGB.
            channels = batch[0, index * 3:(index + 1) * 3].view(np.uint16)
            cv2.mixChannels([image], list(channels), [2, 0, 1, 1, 0, 2])
    last = len(frames) * 3
    padding = batch[0, last + 3:].reshape(-1, 3, height, width)
    padding[:] = batch[0, last:last + 3]
    return batch


class CoreMLTrackNet(TrackNetV3):
    """Export the pinned local checkpoint on first use and reuse it by hash and input size."""

    def __init__(self, weights, cache, input_size):
        try:
            import coremltools as ct
        except ImportError as exc:
            raise ValueError("install coremltools to use the optional Core ML ball tracker backend") from exc

        super().__init__(weights=weights, device="cpu", input_size=input_size)
        width, height = self.input_size
        digest = _sha256(weights)
        cache = Path(cache)
        cache.mkdir(parents=True, exist_ok=True)
        package = cache / f"tracknetv3-{digest}-{width}x{height}-fp16.mlpackage"
        if not package.exists():
            self._export(ct, package, digest)
        self.runner = ct.models.MLModel(str(package), compute_units=ct.ComputeUnit.CPU_AND_NE)
        if self.runner.user_defined_metadata.get("checkpoint_sha256") != digest:
            raise ValueError(f"{package}: cached model checkpoint hash disagrees")

    def _export(self, ct, package, digest):
        torch = self.torch
        for layer in self.net.modules():
            if isinstance(getattr(layer, "conv", None), torch.nn.Conv2d) and isinstance(
                getattr(layer, "bn", None), torch.nn.BatchNorm2d
            ):
                layer.conv = torch.nn.utils.fuse_conv_bn_eval(layer.conv, layer.bn)
                layer.bn = torch.nn.Identity()
        width, height = self.input_size
        shape = (1, 3 * (SEQ_LEN + 1), height, width)
        with torch.no_grad():
            model = torch.jit.trace(self.net, torch.zeros(shape), check_trace=False)
        exported = ct.convert(
            model,
            convert_to="mlprogram",
            inputs=[ct.TensorType(name="images", shape=shape, dtype=np.float16)],
            outputs=[ct.TensorType(name="heatmaps", dtype=np.float16)],
            minimum_deployment_target=ct.target.macOS13,
            compute_precision=ct.precision.FLOAT16,
            compute_units=ct.ComputeUnit.CPU_AND_NE,
        )
        exported.user_defined_metadata["checkpoint_sha256"] = digest
        with TemporaryDirectory(dir=package.parent) as temp:
            staged = Path(temp) / package.name
            exported.save(str(staged))
            try:
                staged.rename(package)
            except OSError:
                if not package.is_dir():
                    raise

    def _forward_batch(self, batch):
        output = self.runner.predict({"images": np.ascontiguousarray(batch, dtype=np.float16)})
        return output["heatmaps"][0].astype(np.float32)

    def set_background(self, frames_bgr):
        self.bg = _median_background(frames_bgr, self.input_size)

    def heatmaps(self, frames_bgr):
        frames = list(frames_bgr)
        if not frames:
            return np.zeros((0, *self.input_size[::-1]), np.float32)
        if self.bg is None:
            self.set_background(frames)
        maps = self._forward_batch(_pack_input(frames, self.bg, self.input_size))
        self.windows_run += 1
        return maps[:len(frames)]
