#!/usr/bin/env python3
"""Root executable CLI entrypoint for Remote Job Agent operations."""

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from agent.cli_ops import main

if __name__ == "__main__":
    sys.exit(main())
