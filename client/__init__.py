"""Client package bootstrap for Arcade application."""

from __future__ import annotations

import sys
from pathlib import Path

CLIENT_DIR = Path(__file__).resolve().parent
if str(CLIENT_DIR) not in sys.path:  # ensure modules like `src` are importable
    sys.path.insert(0, str(CLIENT_DIR))
