"""Public model registry: bring-your-own files, no downloads, no copyleft weights.
"""
from pathlib import Path

import pytest

from opencourtvision.models import registry
from opencourtvision.models.registry import RegistryError, load_registry, prepare, registry_path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "models" / "registry.yaml"
NOTICE = ROOT / "NOTICE"


def test_registry_resolves_from_an_installed_package(tmp_path, monkeypatch):
    package = tmp_path / "site-packages" / "opencourtvision" / "models"
    package.mkdir(parents=True)
    packaged_registry = package / "registry.yaml"
    packaged_registry.write_bytes(REGISTRY.read_bytes())
    monkeypatch.setattr(registry, "__file__", str(package / "registry.py"))
    monkeypatch.delenv("OCV_MODEL_REGISTRY", raising=False)
    monkeypatch.chdir(tmp_path)

    assert registry_path() == packaged_registry.resolve()
    assert load_registry() == load_registry(REGISTRY) | {"path": str(packaged_registry.resolve())}


def test_registry_preserves_override_precedence_and_checkout_fallback(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OCV_MODEL_REGISTRY", "env.yaml")
    cwd_registry = tmp_path / "models" / "registry.yaml"
    cwd_registry.parent.mkdir()
    cwd_registry.touch()

    assert registry_path("explicit.yaml") == Path("explicit.yaml")
    assert registry_path() == Path("env.yaml")
    monkeypatch.delenv("OCV_MODEL_REGISTRY")
    assert registry_path() == cwd_registry.resolve()
    cwd_registry.unlink()
    assert registry_path() == REGISTRY.resolve()


def test_registry_loads_and_notice_names_every_model():
    reg = load_registry(REGISTRY)
    assert reg["schema"] == "ocv.model_registry.v1"
    ids = [row["id"] for row in reg["models"]]
    assert ids == [
        "tracknetv3", "osnet-x1-0", "rf-detr-nano", "mediapipe-pose",
        "mlx-whisper", "yolo11-pose", "boxmot", "yastrebksv-tracknet",
    ]
    text = REGISTRY.read_text() + NOTICE.read_text()
    for row in reg["models"]:
        assert row["id"] in text
        assert "http://" not in str(row) and "https://" not in str(row)
        assert row["public_bundle"] is False


def test_copyleft_and_research_weights_are_refused(tmp_path):
    blob = tmp_path / "weights.bin"
    blob.write_bytes(b"not-a-real-weight")
    with pytest.raises(RegistryError):
        prepare("yolo11-pose", weights_path=blob)
    with pytest.raises(RegistryError):
        prepare("boxmot")
    with pytest.raises(RegistryError):
        prepare("osnet-x1-0", weights_path=blob)
    with pytest.raises(RegistryError):
        prepare("yastrebksv-tracknet", weights_path=blob)


def test_bring_your_own_local_file_only(tmp_path):
    reg = load_registry(REGISTRY)
    missing = prepare("tracknetv3", registry=reg)
    assert missing["weights"] is None and missing["public_bundle"] is False
    blob = tmp_path / "TrackNet_best.pt"
    blob.write_bytes(b"local-file")
    got = prepare("tracknetv3", weights_path=blob, registry=reg)
    assert got["weights"] == str(blob)
    with pytest.raises(RegistryError):
        prepare("tracknetv3", weights_path=tmp_path / "absent.pt", registry=reg)
