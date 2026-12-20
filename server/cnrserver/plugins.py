from __future__ import annotations

import importlib
import inspect
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("cnrserver.plugins")


@dataclass
class PluginHost:
    name: str
    options: dict
    config: dict
    root: Path
    game: Any
    http: Any
    registry: Any
    photon: Any
    console: Any = None
    closers: list = field(default_factory=list)

    @property
    def world(self):
        return self.photon.world

    @property
    def match_hub(self):
        return getattr(self.photon.world, "match_hub", None)

    def add_room_extension(self, factory: Callable[[Any], Any]) -> None:
        self.world.room_extensions.append(factory)

    def on_match_result(self, fn: Callable[[dict], None]) -> None:
        if self.match_hub is not None:
            self.match_hub.listeners.append(fn)

    def on_close(self, fn: Callable[[], Any]) -> None:
        self.closers.append(fn)


def _add_paths(paths, root: Path) -> None:
    for p in paths or ():
        full = Path(p) if Path(p).is_absolute() else root / p
        if str(full) not in sys.path:
            sys.path.insert(0, str(full))


async def load(raw: dict, root: Path, **parts) -> tuple[dict[str, Any], list]:
    table = raw.get("plugins") or {}
    loaded: dict[str, Any] = {}
    closers: list = []
    modules = list(table.get("modules") or [])
    if not modules:
        return loaded, closers
    _add_paths(table.get("path"), root)
    for name in modules:
        host = PluginHost(name=name, options=dict(table.get(name.split(".")[0]) or {}), config=raw, root=root,
                          **parts)
        try:
            mod = importlib.import_module(name)
            result = mod.setup(host)
            if inspect.isawaitable(result):
                result = await result
        except Exception:
            log.exception("plugin %s failed to load; the server runs without it", name)
            continue
        loaded[name] = result
        closers += host.closers
        if callable(getattr(result, "close", None)):
            closers.append(result.close)
        log.info("plugin %s loaded", name)
    return loaded, closers


async def close(closers: list) -> None:
    for fn in reversed(closers):
        try:
            r = fn()
            if inspect.isawaitable(r):
                await r
        except Exception:
            log.exception("plugin closer %r failed", fn)
