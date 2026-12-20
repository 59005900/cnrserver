from __future__ import annotations

import inspect
import logging
import re
import secrets
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any, Callable

log = logging.getLogger("cnrserver.console")

Handler = Callable[["Console", list], "str | list[str] | None"]


class CommandError(Exception):
    pass


@dataclass
class Command:
    name: str
    fn: Handler
    usage: str = ""
    help: str = ""
    live_only: bool = False
    module: str = ""


COMMANDS: dict[str, Command] = {}
ALIASES: dict[str, str] = {}
INFO_LINES: list = []


def command(name: str, usage: str = "", help: str = "", *, aliases=(), live_only: bool = False):
    def deco(fn: Handler) -> Handler:
        COMMANDS[name] = Command(name, fn, usage or name, help, live_only, fn.__module__)
        for alias in aliases:
            ALIASES[alias] = name
        return fn

    return deco


def lookup(name: str) -> Command | None:
    name = name.lower()
    return COMMANDS.get(ALIASES.get(name, name))


@dataclass
class Console:
    game: Any
    storage: Any = None
    live: bool = False
    dry_run: bool = False
    running: Any = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def photon(self):
        return getattr(self.running, "photon", None)

    @property
    def kbe(self):
        return getattr(self.running, "kbe", None)

    def player(self, uid: int) -> "Player":
        return Player(self, uid)

    def room_players(self) -> dict[int, str]:
        out: dict[int, str] = {}
        photon = self.photon
        for room in list(photon.world.rooms.values()) if photon is not None else ():
            for actor in list(room.actors.values()):
                if not actor.virtual and str(actor.user_id).isdigit():
                    out[int(actor.user_id)] = room.name
        return out

    def lobby_online(self) -> set[int]:
        return {uid for uid, e in self.game.online.items() if getattr(e, "online", True)}

    def kick(self, uid: int, error: str = "SERVER_ERR_ACCOUNT_LOGIN_ANOTHER") -> bool:
        entity = self.game.online.get(uid)
        if entity is None:
            return False
        if hasattr(entity, "rnd_uuid"):
            entity.rnd_uuid = secrets.randbits(64)
        ch = getattr(entity, "data", {}).get("_channel")
        if ch is None:
            return False
        from ..kbe import protocol as P
        ch.send("Client_onKicked", P.build_uint16(error_id(error)))
        ch.close()
        log.info("console: kicked avatar %d (%s)", uid, error)
        return True


_ERRORS: dict[str, int] = {}


def error_id(name: str) -> int:
    if not _ERRORS:
        from ..kbe import protocol as P
        _ERRORS.update({e["name"]: int(e["id"]) for e in P.load_server_errors()})
    return _ERRORS[name]


class Player:
    def __init__(self, con: Console, uid: int) -> None:
        from ..game import profile
        self.con, self.uid, self._profile = con, uid, profile
        entity = con.game.online.get(uid)
        self.in_memory = entity is not None
        if entity is None:
            rec = con.game.avatars.get(uid)
            if rec is None:
                raise CommandError(f"no user {uid}")
            props = dict(rec.props)
            entity = SimpleNamespace(id=0, props=props, data={"avatar": rec, "avatar_id": uid}, client=None,
                                     set=props.update)
        self.entity = entity

    @property
    def connected(self) -> bool:
        return self.in_memory and bool(getattr(self.entity, "online", True))

    @property
    def record(self):
        return self._profile.avatar_record(self.entity)

    @property
    def props(self) -> dict:
        return self.entity.props

    def set(self, **values) -> None:
        typedef = getattr(self.entity, "typedef", None)
        known = {k: v for k, v in values.items() if typedef is None or k in typedef.props_by_name}
        if known:
            self.entity.set(**known)
        for k, v in values.items():
            if k not in known:
                self.record.props[k] = v

    def save(self) -> None:
        if not self.con.dry_run:
            self._profile.save(self.con.game, self.entity)

    def notify(self, method: str, *args) -> bool:
        if not self.connected:
            return False
        getattr(self.entity.client, method)(*args)
        return True

    def push_rewards(self, reward_list, chunk: int = 50) -> bool:
        if not self.connected or not len(reward_list.rewards):
            return False
        cls = type(reward_list)
        items = list(reward_list.rewards)
        for i in range(0, len(items), chunk):
            part = cls()
            part.rewards.extend(items[i:i + chunk])
            self.entity.client.notifyReceiveReward(part.SerializeToString())
        return True

    def describe(self) -> str:
        p = self.props
        where = "online" if self.connected else ("in memory, disconnected" if self.in_memory else "offline")
        room = self.con.room_players().get(self.uid)
        if room is not None:
            where = f"online, in room {room}" if self.connected else f"in room {room}, lobby disconnected"
        return f"{self.uid} {p.get('name', '?')} (Lv.{p.get('level', '?')}, {where})"


def arg(args: list, i: int, what: str) -> str:
    if i >= len(args):
        raise CommandError(f"missing {what}")
    return args[i]


def avatar_id(args: list, i: int = 0) -> int:
    text = arg(args, i, "user id")
    if not text.isdigit():
        raise CommandError(f"not a user id: {text!r}")
    return int(text)


def integer(text: str, what: str = "number") -> int:
    try:
        return int(text.replace("_", "").replace(",", ""))
    except ValueError:
        raise CommandError(f"not a {what}: {text!r}") from None


_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 7 * 86400, "y": 365 * 86400}


def duration(text: str) -> int | None:
    text = text.strip().lower()
    if text in ("perm", "permanent", "forever", "never", "0"):
        return None
    m = re.fullmatch(r"(\d+)([smhdwy]?)", text)
    if not m:
        raise CommandError(f"not a duration: {text!r} (use 30m, 12h, 7d, 2w, 1y or perm)")
    return int(m.group(1)) * _UNITS[m.group(2) or "s"]


def is_duration(text: str) -> bool:
    try:
        duration(text)
        return True
    except CommandError:
        return False


def options(args: list, *names: str, flags=()) -> tuple[list, dict]:
    rest, opts, i = [], {}, 0
    while i < len(args):
        a = args[i]
        if a.startswith("--") and a[2:] in flags:
            opts[a[2:]] = True
        elif a.startswith("--") and a[2:] in names:
            opts[a[2:]] = arg(args, i + 1, a)
            i += 1
        elif a.startswith("--") and len(a) > 2 and not a[2:].isdigit():
            raise CommandError(f"unknown option {a}")
        else:
            rest.append(a)
        i += 1
    return rest, opts


def when(ts: int | None) -> str:
    import time
    if not ts:
        return "never"
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(ts))


async def execute(con: Console, argv: list[str]) -> tuple[bool, str]:
    if not argv:
        return True, ""
    cmd = lookup(argv[0])
    if cmd is None:
        return False, f"unknown command {argv[0]!r}; try 'help'"
    if cmd.live_only and not con.live:
        return False, f"'{cmd.name}' needs the running server"
    try:
        out = cmd.fn(con, list(argv[1:]))
        if inspect.isawaitable(out):
            out = await out
    except CommandError as exc:
        return False, f"error: {exc}"
    except Exception as exc:
        log.error("console command %r failed (%s)", cmd.name, type(exc).__name__)
        return False, f"error: {type(exc).__name__}: {exc}"
    if out is None:
        return True, "ok"
    if isinstance(out, (list, tuple)):
        out = "\n".join(str(x) for x in out)
    return True, str(out)


def execute_sync(con: Console, argv: list[str]) -> tuple[bool, str]:
    import asyncio
    return asyncio.run(execute(con, argv))


MODULES = ["cnrserver.console.management", "cnrserver.console.builtin", "cnrserver.console.system", "cnrserver.core.bans", "cnrserver.game.mail"]


def load_commands(extra_modules=()) -> None:
    import importlib
    from .. import app  # noqa: F401
    for name in [*MODULES, *extra_modules]:
        try:
            importlib.import_module(name)
        except ImportError as exc:
            log.warning("console: cannot load command module %s: %s", name, exc)
