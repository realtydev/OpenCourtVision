"""Optional Apple Neural Engine backend for the fixed-camera benchmark."""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from opencourtvision.ball.tracknet3 import SEQ_LEN, TrackNetV3, _sha256


class CoreMLTrackNet(TrackNetV3):
    """Export the pinned local checkpoint on first use and reuse it by hash and input size."""

    def __init__(self, weights, cache, input_size):
        try:
            import coremltools as ct
        except ImportError as exc:
            raise ValueError("install coremltools to use the optional Core ML benchmark backend") from exc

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
