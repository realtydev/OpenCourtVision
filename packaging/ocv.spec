# ruff: noqa
"""PyInstaller spec for the OCV desktop bundle (issue #269).

One-directory bundle named `ocv`: the `ocv` executable plus its libraries and data files in one
folder, which is what the platform installers wrap (see packaging/README.md). Build it with
packaging/build.py, not by hand.

The umbrella CLI dispatches to subcommand modules through importlib with string names, which
PyInstaller's static analysis cannot see -- hence the explicit hiddenimports for every dispatch
target. Package data (style presets, API schemas, UI statics, fonts) is collected wholesale.
Heavy optional engines (torch / mediapipe / umap stacks) are NOT bundled: they stay pip extras
for developer installs, and the bundled commands that need them say so at runtime.
"""
import os

from PyInstaller.utils.hooks import collect_data_files

ROOT = os.path.dirname(SPECPATH)

HIDDEN = [
    "opencourtvision.cli.eval",
    "opencourtvision.cli.pose",
    "opencourtvision.cli.swingcut",
    "opencourtvision.cli.match_start",
    "opencourtvision.cli.serve_attempts",
    "opencourtvision.cli.reel",
    "opencourtvision.cli.ui",
    "opencourtvision.importers.swingvision",
    "opencourtvision.story.highlight",
    "opencourtvision.stages",
]

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],
    binaries=[],
    datas=collect_data_files("opencourtvision"),
    hiddenimports=HIDDEN,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ocv", console=True)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="ocv")
