import ctypes
import gc
import hashlib
import json
from types import SimpleNamespace

import numpy as np
import pytest

from opencourtvision.ball._fixed_camera import native_coreml as native
from opencourtvision.ball.tracknet3 import _sha256


def make_bundle(directory):
    weights = directory / "checkpoint"
    weights.write_bytes(b"synthetic weights")
    (directory / native.LIBRARY).write_bytes(b"synthetic library")
    for size in native.SIZES:
        model = directory / native.model_name(size)
        model.mkdir()
        (model / "weights.bin").write_bytes(b"synthetic compiled weights")
    content = json.dumps(native.bundle_contents(directory, _sha256(weights))).encode()
    manifest = directory / f"runtime-{hashlib.sha256(content).hexdigest()}.json"
    manifest.write_bytes(content)
    return manifest, weights


@pytest.mark.parametrize("changed", ["model", "library", "checkpoint", "manifest", "symlink"])
def test_native_runtime_refuses_modified_bundle_before_loading_code(tmp_path, monkeypatch, changed):
    manifest, weights = make_bundle(tmp_path)
    monkeypatch.setattr(native.sys, "platform", "darwin")
    monkeypatch.setattr(native.ctypes, "CDLL", lambda *args: pytest.fail("loaded an unverified library"))
    target = tmp_path / native.model_name(native.SIZES[0]) / "weights.bin"
    if changed == "symlink":
        original = tmp_path / "alternate"
        target.rename(original)
        target.symlink_to(original)
    else:
        path = dict(model=target, library=tmp_path / native.LIBRARY, checkpoint=weights, manifest=manifest)[changed]
        path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        native.NativeRuntime(manifest, weights)


def test_native_predict_keeps_full_precision_conversion_and_releases_model(tmp_path):
    releases = []
    seen = []

    def predict(handle, inputs, inputs_len, outputs, outputs_len):
        seen.append((handle, inputs_len, outputs_len))
        dest = np.ctypeslib.as_array((ctypes.c_uint16 * outputs_len).from_address(outputs)).view(np.float16)
        dest[:] = np.ctypeslib.as_array((ctypes.c_uint16 * inputs_len).from_address(inputs)).view(np.float16)[0]
        return 0

    library = SimpleNamespace(ocv_tracknet_open=lambda *_: 17, ocv_tracknet_predict=predict,
                              ocv_tracknet_close=releases.append)
    runtime = SimpleNamespace(directory=tmp_path, checkpoint="synthetic", library=library)
    detector = native.NativeCoreMLTrackNet(runtime, (8, 4))
    batch = np.full((1, 27, 4, 8), 1.25, np.float16)
    result = detector._forward_batch(batch)
    assert result.shape == (8, 4, 8)
    assert result.dtype == np.float32
    assert np.all(result == 1.25)
    with pytest.raises(ValueError, match="input shape"):
        detector._forward_batch(batch[:, :, :-1])
    assert seen == [(17, 27 * 32, 8 * 32)]
    del detector
    gc.collect()
    assert releases == [17]


def test_only_explicit_cli_option_selects_a_native_library(tmp_path, monkeypatch):
    from opencourtvision.cli import reel

    calls = []
    config = tmp_path / "reel.json"
    config.write_text(json.dumps({"tracknet_native_runtime": "from-video-config"}))
    monkeypatch.setattr(reel, "build", lambda *args, **kwargs: calls.append(kwargs))
    reel.main([str(config)])
    reel.main([str(config), "--tracknet-native-runtime", "locally-selected-manifest"])
    assert calls == [{}, {"native_manifest": "locally-selected-manifest"}]


def test_native_option_falls_back_only_on_unavailability_with_an_explicit_cache(tmp_path, monkeypatch):
    from opencourtvision.reel import reel

    failure = FileNotFoundError("missing runtime")
    def unavailable(*args):
        raise failure

    monkeypatch.setattr(native, "NativeRuntime", unavailable)
    cfg = dict(source="unused.mp4", output="unused-out.mp4", ball_tracker="projected", moments=[], plan_only=True)
    with pytest.raises(FileNotFoundError):
        reel.build(cfg, tmp_path, native_manifest="missing.json")
    cfg["tracknet_coreml_cache"] = "local-python-backend"
    with pytest.warns(UserWarning, match="using the configured Core ML cache"):
        reel.build(cfg, tmp_path, native_manifest="missing.json")
    failure = ValueError("digest mismatch")
    with pytest.raises(ValueError, match="digest mismatch"):
        reel.build(cfg, tmp_path, native_manifest="invalid.json")
