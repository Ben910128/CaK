"""Open the multi-business SAS lab without modifying the TD workspace."""

import sys
from pathlib import Path

from start import main

if __name__ == "__main__":
    sys.argv[1:1] = ["--workspace", str(Path(__file__).resolve().parent / "advanced"), "--port", "8772"]
    main()
