"""Build the packaged OCV app for this platform (issue #269).

    python packaging/build.py

Creates dist/ocv/ (a one-directory PyInstaller bundle: `ocv` executable + libraries + data),
then smoke-tests the frozen executable with `--help` and `stages`. PyInstaller is a build-time
tool only -- it is deliberately not a project dependency: install it into the build environment
first (`pip install pyinstaller`), or use a throwaway venv. Platform notes (installers, signing,
the external ffmpeg dependency) live in packaging/README.md.
"""
import importlib.util
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = os.path.join(ROOT, "packaging", "ocv.spec")
BUNDLE = os.path.join(ROOT, "dist", "ocv", "ocv")


def _run(cmd):
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)


def main():
    if importlib.util.find_spec("PyInstaller") is None:
        print("PyInstaller is not installed in this environment.\n"
              "It is a build-time tool only; install it where you build releases:\n"
              "    pip install pyinstaller>=6\n"
              "then re-run: python packaging/build.py")
        return 2
    _run([sys.executable, "-m", "PyInstaller", "--noconfirm",
          "--distpath", os.path.join(ROOT, "dist"),
          "--workpath", os.path.join(ROOT, "build", "pyinstaller"), SPEC])
    out = subprocess.run([BUNDLE, "--help"], cwd=ROOT, check=True,
                         capture_output=True, text=True).stdout
    if "commands:" not in out:
        print("smoke test failed: frozen `ocv --help` did not list the commands")
        return 1
    stages = subprocess.run([BUNDLE, "stages"], cwd=ROOT, check=True,
                            capture_output=True, text=True).stdout
    if not stages.strip():
        print("smoke test failed: frozen `ocv stages` printed nothing")
        return 1
    print(f"bundle OK: {BUNDLE} ({sum(len(f) for _, _, f in os.walk(os.path.dirname(BUNDLE)))} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
