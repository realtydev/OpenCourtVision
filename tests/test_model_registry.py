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
    text = NOTICE.read_text()
    for row in reg["models"]:
        assert f"| {row['id']} |" in text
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


def _override_registry(tmp_path, code_license, weights_license, *, public_engine=True, public_bundle=False):
    path = tmp_path / "registry.yaml"
    path.write_text(
        "schema: ocv.model_registry.v1\n"
        "models:\n"
        "  - id: synthetic-detector\n"
        f"    code_license: {code_license}\n"
        f"    weights_license: {weights_license}\n"
        f"    public_engine: {str(public_engine).lower()}\n"
        f"    public_bundle: {str(public_bundle).lower()}\n"
    )
    return load_registry(path)


def test_permissive_byo_fixture_requires_an_explicit_local_file(tmp_path):
    reg = _override_registry(tmp_path, "Apache-2.0", "Apache-2.0")
    assert prepare("synthetic-detector", registry=reg)["weights"] is None

    local = tmp_path / "mock.weights"
    local.write_bytes(b"synthetic")
    actual = prepare("synthetic-detector", weights_path=local, registry=reg)
    assert actual["weights"] == str(local)
    assert actual["public_bundle"] is False


@pytest.mark.parametrize(("code_license", "weights_license", "public_engine", "public_bundle", "error"), [
    ("GPL-3.0-only", "Apache-2.0", False, False, "not loaded by the public engine"),
    ("GPL-3.0-only", "Apache-2.0", True, False, "code.*licence"),
    ("no-license", "Apache-2.0", True, False, "code.*licence"),
    ("MIT", "GPL-3.0-only", True, False, "weights.*licence"),
    ("MIT", "null", True, False, "weights.*licence"),
    ("Apache-2.0", "unclear", True, True, "unclear.*bundled"),
])
def test_override_registry_enforces_code_and_weight_policy(
    tmp_path, code_license, weights_license, public_engine, public_bundle, error,
):
    reg = _override_registry(tmp_path, code_license, weights_license, public_engine=public_engine, public_bundle=public_bundle)

    local = tmp_path / "mock.weights"
    local.write_bytes(b"synthetic")
    with pytest.raises(RegistryError, match=error):
        prepare("synthetic-detector", weights_path=local, registry=reg)
