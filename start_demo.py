"""Open the isolated demonstration project in the default browser."""

import sys

from start import main

if __name__ == "__main__":
    sys.argv[1:1] = ["--demo", "--port", "8768"]
    main()
