from __future__ import annotations

import importlib
import logging
from typing import TYPE_CHECKING, Any

from .codes import Ev, P
from .protocol16 import EventData

if TYPE_CHECKING:
    from .rooms import Actor, Room

log = logging.getLogger("photon.plugins")


class RoomPlugin:
    name = "Relay"
    version = "1.0"

    def __init__(self, room: "Room", world: Any = None):
        self.room = room
        self.world = world
        self.extensions: list = []

    def attach(self, factories) -> None:
        for factory in factories or ():
            try:
                ext = factory(self)
            except Exception:
                log.exception("room %s: extension factory %r failed", self.room.name, factory)
                continue
            if ext is not None:
                self.extensions.append(ext)

    def notify(self, hook: str, *args) -> None:
        for ext in self.extensions:
            fn = getattr(ext, hook, None)
            if fn is None:
                continue
            try:
                fn(*args)
            except Exception:
                log.exception("room %s: extension %s.%s failed", self.room.name, type(ext).__name__, hook)

    def on_create(self, actor: "Actor", params: dict) -> int | None:
        return None

    def on_join(self, actor: "Actor", params: dict) -> int | None:
        return None

    def after_join(self, actor: "Actor") -> None:
        pass

    def on_leave(self, actor: "Actor") -> None:
        pass

    def on_raise_event(self, actor: "Actor", code: int, data: Any, params: dict) -> bool:
        return True

    def on_set_properties(self, actor: "Actor", target_actor: int, props: dict) -> bool:
        return True

    def on_close(self) -> None:
        pass

    def _set_room(self, props: dict) -> None:
        self.room.set_room_props(props, None)
        self.room.send(list(self.room.actors.values()), EventData(Ev.PROPERTIES_CHANGED,
                       {P.TARGET_ACTOR_NR: 0, P.PROPERTIES: props, P.ACTOR_NR: 0}))

    def broadcast(self, code: int, data: Any = None, receivers=None, reliable: bool = True) -> None:
        params = {} if data is None else {245: data}
        params[254] = 0
        actors = receivers if receivers is not None else list(self.room.actors.values())
        self.room.send(actors, EventData(code, params), reliable)


class RelayPlugin(RoomPlugin):
    pass


class PluginRegistry:
    def __init__(self, mapping: dict[str, str] | None = None, unknown: str = "allow"):
        self.classes: dict[str, type[RoomPlugin]] = {}
        self.unknown = unknown
        for name, target in (mapping or {}).items():
            self.classes[name] = self._load(target)

    @staticmethod
    def _load(target: str) -> type[RoomPlugin]:
        mod, _, cls = target.partition(":")
        return getattr(importlib.import_module(mod), cls)

    def register(self, name: str, cls: type[RoomPlugin]) -> None:
        self.classes[name] = cls

    def create(self, names: list[str], room: "Room", world: Any = None) -> RoomPlugin | None:
        plugin = None
        for n in names or []:
            if n in self.classes:
                plugin = self.classes[n](room, world)
                break
        else:
            if names and self.unknown != "allow":
                return None
            if names:
                log.info("room %s: unknown plugin(s) %s, using relay", room.name, names)
            plugin = RelayPlugin(room, world)
        plugin.attach(getattr(world, "room_extensions", ()))
        return plugin
