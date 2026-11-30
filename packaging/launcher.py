"""Frozen entry point for the packaged OCV app (issue #269).

PyInstaller's Analysis starts here; this simply hands over to the `ocv` umbrella CLI, exactly
like the `ocv` console script does for developers. Kept as a real file (not a -c string) so the
spec, the build script and the tests all point at one obvious entry.
"""
import sys

from opencourtvision.cli.ocv import main

if __name__ == "__main__":
    sys.exit(main())
