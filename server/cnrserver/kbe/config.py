from __future__ import annotations

import json
from dataclasses import dataclass, field, fields
from pathlib import Path

from .messages import DEFAULT_TABLE

DEFS_DIR = Path(__file__).resolve().parents[3] / "protocol" / "kbe"


@dataclass
class KBEConfig:
    bind_host: str = "0.0.0.0"
    public_host: str = "127.0.0.1"
    loginapp_port: int = 20013
    baseapp_port: int = 20015

    server_version: str | None = None
    server_script_version: str | None = None
    strict_versions: bool = False

    message_table: Path = DEFAULT_TABLE
    server_errors: Path | None = None
    entity_defs: list[Path] = field(default_factory=lambda: [DEFS_DIR / "avatar.json"])
    proxy_entity_type: str = "Avatar"
    require_loginapp: bool = True
    pending_login_ttl: float = 60.0
    first_entity_id: int = 1
    props_before_proxies: bool = False

    @classmethod
    def from_file(cls, path: str | Path) -> "KBEConfig":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        known = {f.name for f in fields(cls)}
        unknown = set(raw) - known
        if unknown:
            raise ValueError(f"unknown KBE config keys: {sorted(unknown)}")
        if "message_table" in raw:
            raw["message_table"] = Path(raw["message_table"])
        if "entity_defs" in raw:
            raw["entity_defs"] = [Path(p) for p in raw["entity_defs"]]
        return cls(**raw)
