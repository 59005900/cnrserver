import sys
from pathlib import Path

BOTS_DIR = Path(__file__).resolve().parents[1]
SERVER_DIR = BOTS_DIR.parent / "server"
for p in (SERVER_DIR, BOTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
