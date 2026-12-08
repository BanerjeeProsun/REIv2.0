"""Module entrypoint for `python -m rei.tts_sidecar`."""

import sys

from rei.tts_sidecar.server import main

if __name__ == "__main__":
    sys.stdout = sys.stderr
    raise SystemExit(main())
