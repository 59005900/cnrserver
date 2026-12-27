from __future__ import annotations

import importlib
import inspect
from importlib.machinery import PathFinder
import logging
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .versions import DEFAULT_VERSION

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
    def version(self) -> str:
        return self.config.get("server", {}).get("version", DEFAULT_VERSION)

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


def supported_versions(name: str) -> list[str]:
    # Avoid importing parent packages before checking compatibility.
    spec = None
    search_path = None
    fullname = ""
    for part in name.split("."):
        fullname = f"{fullname}.{part}" if fullname else part
        spec = PathFinder.find_spec(fullname, search_path)
        if spec is None:
            raise ModuleNotFoundError(name)
        search_path = spec.submodule_search_locations
    if not spec.origin:
        raise ModuleNotFoundError(name)
    source = Path(spec.origin)
    path = (source.with_name("plugin.toml") if spec.submodule_search_locations is not None
            else source.with_suffix(".plugin.toml"))
    if not path.exists():
        return ["8.2.0"]
    with path.open("rb") as file:
        versions = tomllib.load(file).get("server_versions")
    if not isinstance(versions, list) or not all(isinstance(v, str) for v in versions):
        raise ValueError(f"{path}: server_versions must be a list of version strings")
    return versions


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
            supported = supported_versions(name)
            if host.version not in supported:
                log.warning("Skipping plugin %s for %s (supports %s)", name, host.version, supported)
                continue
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
