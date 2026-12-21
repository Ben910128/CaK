"""Isolated M3–M5 fixtures. No production data or approval records are bundled."""

import sys
from pathlib import Path

from start import main

if __name__ == "__main__":
    sys.argv[1:1] = [
        "--workspace",
        str(Path(__file__).resolve().parent / "discovery_lab"),
        "--port",
        "8773",
    ]
    main()
