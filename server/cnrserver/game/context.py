from __future__ import annotations

import json
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .store import AvatarStore

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SEEDS = ROOT / "server" / "seeds"


def load_seeds(directory: str | Path = DEFAULT_SEEDS) -> dict[str, Any]:
    seeds: dict[str, Any] = {}
    for p in sorted(Path(directory).glob("*")):
        if p.suffix == ".json":
            seeds[p.stem] = json.loads(p.read_text(encoding="utf-8"))
        elif p.suffix == ".toml":
            with open(p, "rb") as f:
                seeds[p.stem] = tomllib.load(f)
    return seeds


@dataclass
class GameContext:
    storage: Any
    avatars: AvatarStore
    seeds: dict[str, Any]
    config: dict[str, Any] = field(default_factory=dict)
    matchmaker: Any = None
    abyss_hub: Any = None
    battles: dict[int, dict] = field(default_factory=dict)
    online: dict[int, Any] = field(default_factory=dict)
    levels: tuple[int, ...] = (0, 200)

    @staticmethod
    def now() -> int:
        return int(time.time())
