"""Module entrypoint for `python -m rei.tts_sidecar`."""

from rei.tts_sidecar.server import main

if __name__ == "__main__":
    raise SystemExit(main())
