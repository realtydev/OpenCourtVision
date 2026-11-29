"""Load ``models/registry.yaml`` and resolve a bring-your-own weight file.

The public engine never downloads a checkpoint. An entry whose licence cannot be
redistributed under MIT (AGPL, GPL, no licence, research-only, non-commercial)
is refused. Unclear checkpoints may be used only from a local path the caller
already has, and they are never bundled.
"""
import os
from pathlib import Path

# SPDX identifiers used for the MIT, Apache-2.0 and BSD policy in CONTRIBUTING.md.
_PERMISSIVE_LICENSES = frozenset({"MIT", "Apache-2.0", "0BSD", "BSD-2-Clause", "BSD-3-Clause"})
_SCALAR = {"true": True, "false": False, "null": None, "~": None, "": None}


class RegistryError(Exception):
    """The public engine will not load this model."""


def _scalar(value):
    text = value.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    return _SCALAR.get(text, text)


def parse_registry(text):
    """Parse the small registry dialect: a top-level map and one list of maps."""
    root = {}
    models = []
    current = None
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if raw.startswith("  - "):
            if current is not None:
                models.append(current)
            current = {}
            rest = raw.strip()[2:]
            key, _, value = rest.partition(":")
            if not _:
                raise RegistryError(f"bad registry list item: {raw!r}")
            current[key.strip()] = _scalar(value)
            continue
        if raw.startswith("    ") and current is not None:
            key, _, value = raw.strip().partition(":")
            if not _:
                raise RegistryError(f"bad registry field: {raw!r}")
            current[key.strip()] = _scalar(value)
            continue
        if not raw.startswith(" "):
            key, _, value = raw.partition(":")
            if not _:
                raise RegistryError(f"bad registry line: {raw!r}")
            if value.strip():
                root[key.strip()] = _scalar(value)
            continue
        raise RegistryError(f"bad registry line: {raw!r}")
    if current is not None:
        models.append(current)
    root["models"] = models
    return root


def registry_path(explicit=None):
    if explicit:
        return Path(explicit)
    env = os.environ.get("OCV_MODEL_REGISTRY")
    if env:
        return Path(env)
    cwd = Path.cwd() / "models" / "registry.yaml"
    if cwd.is_file():
        return cwd
    module = Path(__file__).resolve()
    checkout = module.parents[2] / "models" / "registry.yaml"
    if checkout.is_file():
        return checkout
    return module.with_name("registry.yaml")


def load_registry(path=None):
    file = registry_path(path)
    if not file.is_file():
        raise RegistryError(f"model registry not found: {file}")
    data = parse_registry(file.read_text())
    if data.get("schema") != "ocv.model_registry.v1":
        raise RegistryError("model registry schema is not ocv.model_registry.v1")
    rows = data.get("models") or []
    if not rows or any("id" not in row or "code_license" not in row for row in rows):
        raise RegistryError("model registry entries need id and code_license")
    return {"schema": data["schema"], "path": str(file), "models": rows}


def prepare(model_id, weights_path=None, registry=None):
    """Return a local weight path for ``model_id``, or None when only the code is needed.

    Refuses copyleft, unlicensed, and research-only weights. Does not open a network
    connection and does not create a file.
    """
    reg = registry or load_registry()
    matches = [row for row in reg["models"] if row.get("id") == model_id]
    if not matches:
        raise RegistryError(f"unknown model {model_id!r}")
    row = matches[0]
    if row.get("public_engine") is not True:
        raise RegistryError(
            f"{model_id} is not loaded by the public engine ({row.get('code_license')})"
        )
    code_license = row.get("code_license")
    if code_license not in _PERMISSIVE_LICENSES:
        raise RegistryError(f"{model_id} code licence ({code_license}) is outside the public engine policy")
    weights_license = row.get("weights_license")
    if weights_license == "unclear":
        if row.get("public_bundle"):
            raise RegistryError(f"{model_id} unclear weights cannot be bundled")
    elif weights_license not in _PERMISSIVE_LICENSES:
        raise RegistryError(f"{model_id} weights licence ({weights_license}) is outside the public engine policy")
    path = weights_path or (os.environ.get(row["byo_env"]) if row.get("byo_env") else None)
    if not path:
        return {"id": model_id, "weights": None, "code_license": row["code_license"],
                "weights_license": row.get("weights_license"), "public_bundle": False}
    file = Path(path)
    if not file.is_file():
        raise RegistryError(f"bring-your-own weights for {model_id} are not a file")
    return {"id": model_id, "weights": str(file), "code_license": row["code_license"],
            "weights_license": row.get("weights_license"), "public_bundle": bool(row.get("public_bundle"))}
