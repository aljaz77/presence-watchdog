"""Entry point for the packaged .exe files (see presence_watchdog.spec)."""

import sys

from presence_watchdog.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
