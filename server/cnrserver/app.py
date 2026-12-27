from __future__ import annotations

import asyncio
import importlib
import logging
import time
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from . import plugins as addons
from .versions import DEFAULT_VERSION, VersionDefinition, load_version
from . import console
from .console import startup as console_startup
from .core import bans, logring
from .core.publichost import PublicHost, is_loopback, lookup
from .core.storage import SQLiteStorage
from .game.context import GameContext, load_seeds
from .game.store import AvatarStore
from .http.config import HttpConfig
from .kbe.accounts import SessionAuthenticator
from .kbe.config import KBEConfig
from .kbe.dispatch import Registry
from .kbe.server import start as start_kbe
from .kbe.service import KBEContext
from .photon.config import load_config as load_photon_config
from .photon.server import PhotonServer

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "server" / "config" / "cnrserver.toml"
if not DEFAULT_CONFIG.exists():
    DEFAULT_CONFIG = DEFAULT_CONFIG.with_suffix(".example.toml")

log = logging.getLogger("cnrserver")

_MODERN_MODULES = {"battle", "contest", "friends", "legion", "mail", "modes_abyss", "profile", "settings"}


def __getattr__(name: str):
    if name in _MODERN_MODULES:
        value = importlib.import_module(f".game.{name}", __package__)
    elif name == "register_all":
        value = importlib.import_module(".game", __package__).register_all
    elif name == "build_http":
        value = importlib.import_module(".http.app", __package__).build
    else:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    globals()[name] = value
    return value


def _abs(p: str) -> str:
    return p if p == ":memory:" or Path(p).is_absolute() else str(ROOT / p)


def load_config(path: str | Path = DEFAULT_CONFIG, public_host: str | None = None,
                version: str | None = None) -> dict[str, Any]:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    srv = raw.setdefault("server", {})
    if public_host:
        srv["public_host"] = public_host
    srv.setdefault("public_host", "127.0.0.1")
    definition = load_version(version if version is not None else srv.get("version"))
    srv["version"] = definition.id
    default_db = "cnr.sqlite" if definition.id == DEFAULT_VERSION else f"cnr-{definition.id}.sqlite"
    srv["storage"] = _abs(srv.get("storage", f"server/data/{default_db}"))
    if definition.profile == "modern":
        srv["seeds"] = _abs(srv.get("seeds", str(definition.seeds)))
        game = raw.setdefault("game", {})
        game.setdefault("catalog_path", str(definition.catalog_path))
        game["version"] = definition.id
    return raw


def kbe_config(raw: dict[str, Any]) -> KBEConfig:
    table = dict(raw.get("kbe", {}))
    known = {f.name for f in fields(KBEConfig)}
    unknown = set(table) - known
    if unknown:
        raise ValueError(f"unknown [kbe] keys: {sorted(unknown)}")
    if "message_table" in table:
        table["message_table"] = Path(_abs(table["message_table"]))
    if "entity_defs" in table:
        table["entity_defs"] = [Path(_abs(p)) for p in table["entity_defs"]]
    version = load_version(raw["server"].get("version"))
    table.setdefault("message_table", version.messages)
    table.setdefault("entity_defs", list(version.entities))
    table["server_errors"] = Path(_abs(table["server_errors"])) if "server_errors" in table else version.errors
    table["public_host"] = raw["server"]["public_host"]
    return KBEConfig(**table)


def http_config(raw: dict[str, Any], kbe: KBEConfig, photon: dict) -> HttpConfig:
    host = raw["server"]["public_host"]
    hraw = {k: v for k, v in raw.items() if k not in ("server", "kbe", "photon", "game", "plugins")}
    hraw["http"] = {**hraw.get("http", {}), "storage": raw["server"]["storage"]}
    # Game servers require an IPv4 address even when HTTP uses a hostname.
    hraw["public"] = {"host": host, **hraw.get("public", {})}
    servers = hraw["servers"] = dict(hraw.get("servers", {}))
    servers["KBE"] = {"protocol": "tcp", "host": host, "port": kbe.loginapp_port, **servers.get("KBE", {})}
    servers["Photon"] = {"protocol": "tcp", "host": host, "port": int(photon["roles"]["master"]["tcp"]),
                         **servers.get("Photon", {})}
    return HttpConfig.from_dict(hraw)


def load_http_config(path: str | Path = DEFAULT_CONFIG) -> HttpConfig:
    """The HTTP service settings from cnrserver.toml, built the same way as in the combined server."""
    raw = load_config(path)
    configure_modern(raw)
    raw["server"]["public_host"] = lookup(str(raw["server"]["public_host"]))
    kbe = kbe_config(raw)
    photon = load_photon_config(None, {**raw.get("photon", {}), "public_host": raw["server"]["public_host"]})
    return http_config(raw, kbe, photon)


@dataclass
class Running:
    http: Any
    kbe: Any
    photon: PhotonServer
    closers: list = field(default_factory=list)
    http_ctx: Any = None
    plugins: dict = field(default_factory=dict)
    plugin_closers: list = field(default_factory=list)
    public_host: str = ""
    public: Any = None
    config: dict = field(default_factory=dict)
    ports: dict = field(default_factory=dict)
    started: float = field(default_factory=time.time)
    stopped: asyncio.Event = field(default_factory=asyncio.Event)

    def request_stop(self) -> None:
        self.stopped.set()

    async def close(self) -> None:
        await addons.close(self.plugin_closers)
        await self.photon.stop()
        await self.kbe.close()
        await self.http.close()
        for c in self.closers:
            c()


def configure_modern(raw: dict) -> VersionDefinition:
    version = load_version(raw["server"].get("version"))
    if version.profile != "modern":
        raise ValueError(f"{version.id} does not provide modern HTTP or console services")
    from . import proto
    proto.configure(version.descriptors)
    return version


async def start(raw: dict[str, Any]) -> Running:
    version = configure_modern(raw)
    log.info("Game version %s (%s, %s)", version.id, version.profile, version.status)
    return await _start_modern(raw, version)


async def _start_modern(raw: dict, version: VersionDefinition) -> Running:
    from .game import battle, contest, friends, legion, mail, modes_abyss, profile, register_all, settings
    from .http.app import build as build_http

    srv = raw["server"]
    logring.install()
    public = PublicHost(str(srv["public_host"]))
    advertised = {**raw, "server": {**srv, "public_host": public.ip}}
    kbe = kbe_config(advertised)
    photon = load_photon_config(None, {**raw.get("photon", {}), "public_host": public.ip})
    hcfg = http_config(advertised, kbe, photon)
    # Services without their own [servers.<key>] host follow public_host when a DNS name changes address.
    public_set = "host" in raw.get("public", {})
    if public_set and is_loopback(raw["public"]["host"]) and not is_loopback(public.ip):
        log.warning("[public] host %s is a loopback address, so other devices cannot reach the web services; "
                    "remove it to use public_host (%s)", raw["public"]["host"], public.describe())
    follows = [key for key in hcfg.servers if "host" not in raw.get("servers", {}).get(key, {})
               and (key in ("KBE", "Photon") or not public_set)]

    storage = SQLiteStorage(srv["storage"])
    avatars = AvatarStore(srv["storage"])
    game = GameContext(storage, avatars, load_seeds(srv["seeds"]), raw.get("game", {}))
    settings.load(game)
    registry = Registry()
    register_all(registry, game)
    con = console.Console(game, storage, live=True)

    http_server, http_ctx = build_http(hcfg, storage)
    http_ctx.game = game
    legion.register_http(http_ctx, game)
    modes_abyss.register_http(http_ctx, game)
    friends.register_http(http_ctx, game)
    mail.register_http(http_ctx, game)
    if game.matchmaker:
        battle.register(http_ctx, game)
    await http_server.start()

    kctx = KBEContext(kbe)
    auth = SessionAuthenticator(storage, strict=bool(srv.get("require_session", True)),
                                error_code=kctx.error_id("SERVER_ERR_NAME_PASSWORD"))
    auth = bans.guard(auth, storage, kctx.error_id("SERVER_ERR_ACCOUNT_LOCK"))
    kbe_server = await start_kbe(kbe, registry=registry, auth=auth, ctx=kctx)

    photon_server = PhotonServer(photon)
    photon_server.world.abyss_hub = game.abyss_hub
    if game.abyss_hub is not None:
        game.abyss_hub.rules.setdefault("map_zip", str(version.map_zip))
    photon_server.world.survival_rules = {"map_zip": str(version.map_zip),
                                          **game.seeds.get("match_modes", {}).get("survival", {})}
    if game.matchmaker:
        photon_server.world.match_hub = game.matchmaker.hub
    loaded, plugin_closers = await addons.load(raw, ROOT, game=game, http=http_ctx, registry=registry,
                                               photon=photon_server, console=con)
    await photon_server.start()

    for key in ("ACCOUNT", "KBE", "Photon"):
        e = hcfg.servers[key]
        log.info("startCheck advertises %-7s %s://%s:%d", key, e.protocol, e.host, e.port)
    log.info("photon listening on %s", {f"{r}/{t}": p for (r, t), p in photon_server.ports.items()})
    def save_players():
        for uid, entity in list(game.online.items()):
            try:
                profile.save(game, entity)
            except Exception:
                log.exception("Failed to save user %s during shutdown", uid)

    closers = [game.matchmaker.close] if game.matchmaker else []
    ports = {"http": ", ".join(map(str, http_server.bound_ports)), "kbe loginapp": kbe.loginapp_port,
             "kbe baseapp": kbe.baseapp_port}
    ports.update({f"photon {role} {transport}": port for (role, transport), port in photon_server.ports.items()})
    running = Running(http_server, kbe_server, photon_server, [*closers, save_players, storage.close, avatars.close],
                      http_ctx=http_ctx,
                      plugins=loaded, plugin_closers=plugin_closers, public_host=public.describe(), config=raw,
                      ports=ports)

    def moved(ip: str) -> None:
        kbe.public_host = ip
        photon["public_host"] = ip
        for key in follows:
            hcfg.servers[key].host = ip
        running.public_host = public.describe()

    public.listeners.append(moved)
    running.public = public
    running.closers.insert(0, public.start(asyncio.get_running_loop()))
    running.closers.insert(0, contest.start_timer(game, asyncio.get_running_loop()))
    con.running = running
    running.closers[:0] = await console_startup.start(raw, con)
    return running
