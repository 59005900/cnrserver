from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT.parent / "server"

try:
    import cnrserver  # noqa: F401
except ImportError:
    sys.path.insert(0, str(SERVER))
