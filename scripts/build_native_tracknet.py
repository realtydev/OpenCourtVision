"""Build a pinned, local macOS TrackNet runtime from the two existing Core ML exports."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from opencourtvision.ball._fixed_camera.native_coreml import LIBRARY, SIZES, bundle_contents, model_name
from opencourtvision.ball.tracknet3 import _sha256

COMPILE_MODEL = """
import CoreML
import Foundation
let url = try MLModel.compileModel(at: URL(fileURLWithPath: CommandLine.arguments[1]))
let config = MLModelConfiguration()
config.computeUnits = .cpuOnly
let model = try MLModel(contentsOf: url, configuration: config)
let metadata = model.modelDescription.metadata[.creatorDefinedKey] as? [String: String]
guard metadata?["checkpoint_sha256"] == CommandLine.arguments[3] else {
    throw NSError(domain: "TrackNet checkpoint metadata mismatch", code: 1)
}
try FileManager.default.moveItem(at: url, to: URL(fileURLWithPath: CommandLine.arguments[2]))
"""


def prepare(weights, cache, output):
    if sys.platform != "darwin":
        raise OSError("building the native Core ML runtime requires macOS and the Swift toolchain")
    if output.exists():
        raise FileExistsError(f"choose a new runtime directory: {output}")
    digest = _sha256(weights)
    packages = [cache / f"tracknetv3-{digest}-{w}x{h}-fp16.mlpackage" for w, h in SIZES]
    for package in packages:
        if not package.is_dir():
            raise FileNotFoundError(f"missing local export {package}; run the projected Core ML tracker first")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        bundle = Path(temp) / "runtime"
        bundle.mkdir(mode=0o700)
        subprocess.run(["swiftc", "-O", "-emit-library", Path(__file__).with_name("native_tracknet.swift"),
                        "-o", bundle / LIBRARY], check=True)
        for package, size in zip(packages, SIZES, strict=True):
            subprocess.run(["swift", "-e", COMPILE_MODEL, str(package), str(bundle / model_name(size)), digest], check=True)
        content = (json.dumps(bundle_contents(bundle, digest), sort_keys=True, indent=2) + "\n").encode()
        name = f"runtime-{hashlib.sha256(content).hexdigest()}.json"
        (bundle / name).write_bytes(content)
        bundle.rename(output)
    return output / name


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", required=True, type=Path)
    parser.add_argument("--coreml-cache", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    print(prepare(args.weights, args.coreml_cache, args.out))
