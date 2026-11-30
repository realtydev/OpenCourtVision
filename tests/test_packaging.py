"""Issue #269: the installer packaging exists and points at the real CLI.

These are static tests (the bundle itself is built by packaging/build.py on a build machine,
not in the test suite): they pin the spec's entry point, the dispatch targets the frozen app
must carry, and the docs a release builder needs.
"""
import os

ROOT = os.path.join(os.path.dirname(__file__), "..")
PACKAGING = os.path.join(ROOT, "packaging")


def _read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def test_launcher_is_the_ocv_cli():
    src = _read(PACKAGING, "launcher.py")
    assert "from opencourtvision.cli.ocv import main" in src
    assert "sys.exit(main())" in src


def test_spec_builds_the_ocv_bundle_from_the_launcher():
    spec = _read(PACKAGING, "ocv.spec")
    assert "launcher.py" in spec and 'name="ocv"' in spec
    assert "collect_data_files" in spec                      # presets, schemas, UI statics ship


def test_spec_carries_every_cli_dispatch_target():
    from opencourtvision.cli.ocv import COMMANDS
    spec = _read(PACKAGING, "ocv.spec")
    for mod in set(COMMANDS.values()):
        dotted = mod if "." in mod else f"opencourtvision.cli.{mod}"
        assert f'"{dotted}"' in spec, f"spec is missing hidden import {dotted}"
    assert '"opencourtvision.stages"' in spec                # the `stages` command's lazy import


def test_build_script_smoke_tests_the_bundle():
    src = _read(PACKAGING, "build.py")
    assert "PyInstaller" in src and "ocv.spec" in src
    assert '"--help"' in src and '"stages"' in src           # a broken bundle fails the build


def test_packaging_readme_covers_the_platforms():
    readme = _read(PACKAGING, "README.md")
    for word in ("Windows", "macOS", "Linux", "ffmpeg"):
        assert word in readme
