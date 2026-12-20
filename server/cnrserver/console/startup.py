from __future__ import annotations

import logging
import secrets
from pathlib import Path
from typing import Any

from . import Console, load_commands

log = logging.getLogger("cnrserver.console")

ROOT = Path(__file__).resolve().parents[3]
DEFAULTS = {"enabled": True, "stdin": True, "token": "",
            "token_file": "server/data/console.token", "history_file": "server/data/console.history",
            "modules": []}


def settings(raw: dict[str, Any]) -> dict[str, Any]:
    cfg = {**DEFAULTS, **raw.get("console", {})}
    for key in ("token_file", "history_file"):
        p = Path(cfg[key])
        cfg[key] = str(p if p.is_absolute() else ROOT / p)
    return cfg


def read_token(cfg: dict[str, Any]) -> str:
    if cfg.get("token"):
        return str(cfg["token"])
    path = Path(cfg["token_file"])
    token = path.read_text(encoding="utf-8").strip() if path.exists() else ""
    if token:
        return token
    if path.exists():
        log.warning("console: %s was empty; writing a new token", path)
    path.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(24)
    path.write_text(token + "\n", encoding="utf-8")
    log.info("console: wrote a new token to %s", path)
    return token


async def start(raw: dict[str, Any], con: Console) -> list:
    from . import terminal
    cfg = settings(raw)
    load_commands(cfg.get("modules", ()))
    closers: list = []
    if not cfg["enabled"]:
        return closers
    if cfg.get("stdin", True):
        prompt = terminal.start(con, cfg["history_file"])
        if prompt is not None:
            closers.append(prompt.close)
    return closers
