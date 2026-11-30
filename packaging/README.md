# Packaging OCV for non-developers (issue #269)

v1 ships as a proper installer (app download) for desktop, and through the app stores for
mobile and wearables -- not PyPI-first. The Python package stays for developers
(`pip install opencourtvision`); non-developers install the app.

## What ships

A one-directory bundle of the `ocv` app (the same CLI developers run, including `ocv ui`, the
local labeling/review app), built with PyInstaller from `packaging/ocv.spec`:

```
python packaging/build.py     # -> dist/ocv/  (ocv executable + libraries + data files)
```

`build.py` smoke-tests the frozen executable (`ocv --help`, `ocv stages`) so a broken bundle
fails the build, not the user. PyInstaller is a build-time tool only and is deliberately not a
project dependency -- install it in the build environment (`pip install pyinstaller>=6`).

Heavy optional engines (the torch / mediapipe / umap stacks behind the `ball`, `players`,
`pose`, `embed` extras) are not in the base bundle; the bundled commands that need them report
the missing extra at runtime. The core pipeline (numpy/scipy/OpenCV) is bundled.

## Per platform

- **Windows**: build on Windows, then wrap `dist/ocv/` in an installer (Inno Setup or NSIS)
  so users get a Start-menu app and an uninstaller. Sign the installer (Authenticode) or
  SmartScreen will warn on first run.
- **macOS**: build on macOS; wrap the bundle as `OCV.app` (PyInstaller `--windowed`/BUNDLE for
  the UI entry, or a thin .app shell around the CLI bundle), then sign + notarize or Gatekeeper
  will block it. Apple Silicon and Intel builds are separate artifacts.
- **Linux**: the `dist/ocv/` folder tarballs directly; an AppImage wrapper is the friendly
  download format.

## ffmpeg is external

The bundle does not embed ffmpeg. OCV already locates it at runtime (`$OCV_FFMPEG`, `~/bin`,
then `PATH`) and the install docs (issue #260) walk users through the static builds. Release
installers should either bundle a licensed static ffmpeg next to the executable or check for
it on first run and point at those instructions -- deciding that is a release-checklist item,
not a code path.

## Not covered here

- Mobile / wearable apps ship through their app stores as native apps (see `apps/`), not
  through this bundle.
- A CI release workflow (build on tag, attach artifacts) is the follow-up once the first
  hand-built release is validated.
- Code signing certificates and store accounts are release operations, not code.
