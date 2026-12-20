from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

DEFAULTS_PATH = Path(__file__).with_name("photon_defaults.json")


def _merge(base: dict, over: dict) -> dict:
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


class Config(dict):
    def get_path(self, path: str, default: Any = None) -> Any:
        cur: Any = self
        for part in path.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur


def load_config(path: str | Path | None = None, overrides: dict | None = None) -> Config:
    data = json.loads(DEFAULTS_PATH.read_text(encoding="utf-8"))
    if path:
        _merge(data, json.loads(Path(path).read_text(encoding="utf-8")))
    if overrides:
        _merge(data, copy.deepcopy(overrides))
    return Config(data)
