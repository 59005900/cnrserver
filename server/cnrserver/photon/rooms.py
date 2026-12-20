from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Iterable

from .codes import ActorProp, Caching, Ev, GameProp, P, Receivers
from .protocol16 import Byte, EventData, IntArray, Raw, StringArray

if TYPE_CHECKING:
    from .peer import ServerPeer
    from .plugins import RoomPlugin

log = logging.getLogger("photon.room")

DEFAULT_LOBBY = ("", 0)


@dataclass
class Actor:
    nr: int
    peer: "ServerPeer"
    props: dict
    user_id: str
    groups: set = field(default_factory=set)
    all_groups: bool = False
    joined_at: float = field(default_factory=time.monotonic)
    virtual: bool = False

    def in_group(self, group: int) -> bool:
        return group == 0 or self.all_groups or group in self.groups

    @property
    def name(self) -> str | None:
        return self.props.get(ActorProp.PLAYER_NAME)


class _NoPeer:
    envelope = None

    def __init__(self, user_id: str):
        self.user_id = user_id
        self.data: dict = {}

    def send_raw(self, data: bytes, reliable: bool = True, channel: int = 0) -> None:
        pass

    def send_event(self, ev, reliable: bool = True, channel: int = 0) -> None:
        pass

    def send_response(self, resp, channel: int = 0) -> None:
        pass


@dataclass
class CachedEvent:
    code: int
    actor_nr: int
    data: Any = None
    raw: bytes | None = None
    is_global: bool = False


def _props_match(data: Any, flt: dict) -> bool:
    if not isinstance(data, dict):
        return False
    return all(k in data and data[k] == v for k, v in flt.items())


def merge_props(target: dict, changes: dict) -> dict:
    applied = {}
    for k, v in changes.items():
        if v is None:
            target.pop(k, None)
        else:
            target[k] = v
        applied[k] = v
    return applied


def expected_ok(current: dict, expected: dict | None) -> bool:
    if not expected:
        return True
    return all(current.get(k) == v for k, v in expected.items())


class Room:
    def __init__(self, name: str, lobby: tuple = DEFAULT_LOBBY, props: dict | None = None, *,
                 cleanup_cache_on_leave: bool = True, suppress_room_events: bool = False,
                 publish_user_id: bool = False, player_ttl: int = 0, empty_room_ttl: int = 0,
                 plugin_names: list | None = None):
        self.name = name
        self.lobby = lobby
        self.props: dict = dict(props or {})
        self.actors: dict[int, Actor] = {}
        self.next_actor_nr = 1
        self.cleanup_cache_on_leave = cleanup_cache_on_leave
        self.suppress_room_events = suppress_room_events
        self.publish_user_id = publish_user_id
        self.player_ttl = player_ttl
        self.empty_room_ttl = empty_room_ttl
        self.plugin_names = list(plugin_names or [])
        self.plugin: "RoomPlugin | None" = None
        self.cache: list[CachedEvent] = []
        self.actor_cache: dict[tuple, CachedEvent] = {}
        self.created_at = time.monotonic()
        self.removed = False
        self.expiry_handle = None
        self.props.setdefault(Byte(GameProp.IS_OPEN), True)
        self.props.setdefault(Byte(GameProp.IS_VISIBLE), True)
        self.props.setdefault(Byte(GameProp.MAX_PLAYERS), Byte(0))

    @property
    def max_players(self) -> int:
        return int(self.props.get(GameProp.MAX_PLAYERS) or 0)

    @property
    def is_open(self) -> bool:
        return bool(self.props.get(GameProp.IS_OPEN, True))

    @property
    def is_visible(self) -> bool:
        return bool(self.props.get(GameProp.IS_VISIBLE, True))

    @property
    def master_client_id(self) -> int:
        return int(self.props.get(GameProp.MASTER_CLIENT_ID) or 0)

    @master_client_id.setter
    def master_client_id(self, nr: int) -> None:
        self.props[Byte(GameProp.MASTER_CLIENT_ID)] = int(nr)

    @property
    def player_count(self) -> int:
        return len(self.actors)

    def is_full(self) -> bool:
        return self.max_players > 0 and self.player_count >= self.max_players

    def lobby_keys(self) -> list:
        listed = self.props.get(GameProp.PROPS_LISTED_IN_LOBBY)
        return list(listed) if isinstance(listed, (list, tuple)) else []

    def lobby_props(self) -> dict:
        d = {
            Byte(GameProp.MAX_PLAYERS): Byte(min(self.max_players, 255)),
            Byte(GameProp.IS_OPEN): self.is_open,
            Byte(GameProp.IS_VISIBLE): self.is_visible,
            Byte(GameProp.PLAYER_COUNT): Byte(min(self.player_count, 255)),
        }
        for k in self.lobby_keys():
            if k in self.props:
                d[k] = self.props[k]
        return d

    def actor_list(self) -> IntArray:
        return IntArray(sorted(self.actors))

    def add_actor(self, peer: "ServerPeer", props: dict, user_id: str) -> Actor:
        if self.expiry_handle is not None:
            self.expiry_handle.cancel()
            self.expiry_handle = None
        nr = self.next_actor_nr
        self.next_actor_nr += 1
        props = dict(props or {})
        if self.publish_user_id and user_id:
            props[Byte(ActorProp.USER_ID)] = user_id
        actor = Actor(nr, peer, props, user_id)
        self.actors[nr] = actor
        if self.master_client_id not in self.actors:
            self.master_client_id = nr
        return actor

    def add_virtual_actor(self, props: dict, user_id: str, peer: Any = None) -> Actor:
        if self.expiry_handle is not None:
            self.expiry_handle.cancel()
            self.expiry_handle = None
        nr = self.next_actor_nr
        self.next_actor_nr += 1
        props = dict(props or {})
        if self.publish_user_id and user_id:
            props[Byte(ActorProp.USER_ID)] = user_id
        actor = Actor(nr, peer if peer is not None else _NoPeer(user_id), props, user_id, virtual=True)
        self.actors[nr] = actor
        return actor

    def remove_actor(self, nr: int) -> int | None:
        actor = self.actors.pop(nr, None)
        if actor is None:
            return None
        if self.cleanup_cache_on_leave:
            self.cache = [e for e in self.cache if e.is_global or e.actor_nr != nr]
            for key in [k for k in self.actor_cache if k[0] == nr]:
                del self.actor_cache[key]
        if self.master_client_id == nr:
            real = [n for n, a in self.actors.items() if not a.virtual]
            new = min(real or self.actors) if self.actors else 0
            self.master_client_id = new
            return new if new else None
        return None

    def make_event(self, code: int, sender: int, raw: bytes | None, data: Any = None,
                   extra: dict | None = None) -> EventData:
        params: dict = {}
        if raw is not None:
            params[P.DATA] = Raw(raw)
        elif data is not None:
            params[P.DATA] = data
        params[P.ACTOR_NR] = sender
        if extra:
            params.update(extra)
        return EventData(code, params)

    def select_receivers(self, sender: int, receivers: int = Receivers.OTHERS,
                         targets: Iterable[int] | None = None, group: int = 0) -> list[Actor]:
        if targets is not None:
            wanted = set(int(t) for t in targets)
            out = [a for nr, a in self.actors.items() if nr in wanted]
        elif receivers == Receivers.ALL:
            out = list(self.actors.values())
        elif receivers == Receivers.MASTER_CLIENT:
            m = self.actors.get(self.master_client_id)
            out = [m] if m else []
        else:
            out = [a for nr, a in self.actors.items() if nr != sender]
        if group:
            out = [a for a in out if a.in_group(group)]
        return out

    def send(self, actors: Iterable[Actor], ev: EventData, reliable: bool = True, channel: int = 0) -> None:
        actors = [a for a in actors if not a.virtual]
        if not actors:
            return
        data = actors[0].peer.envelope.encode_event(ev)
        for a in actors:
            a.peer.send_raw(data, reliable, channel)

    def apply_caching(self, option: int, code: int, sender: int, data: Any, raw: bytes | None,
                      targets: Iterable[int] | None, codec=None) -> bool:
        if option == Caching.DO_NOT_CACHE:
            return True
        if option in (Caching.ADD_TO_ROOM_CACHE, Caching.ADD_TO_ROOM_CACHE_GLOBAL):
            self.cache.append(CachedEvent(code, sender, data, raw, option == Caching.ADD_TO_ROOM_CACHE_GLOBAL))
            return True
        if option == Caching.REMOVE_FROM_ROOM_CACHE:
            self.remove_cached(code, targets, data)
            return False
        if option == Caching.REMOVE_FROM_ROOM_CACHE_FOR_ACTORS_LEFT:
            self.cache = [e for e in self.cache if e.actor_nr in self.actors or e.actor_nr == 0]
            return False
        key = (sender, code)
        if option == Caching.REMOVE_CACHE:
            self.actor_cache.pop(key, None)
            return False
        if option == Caching.REPLACE_CACHE:
            self.actor_cache[key] = CachedEvent(code, sender, data, raw)
            return True
        if option == Caching.MERGE_CACHE:
            old = self.actor_cache.get(key)
            if old is not None and isinstance(old.data, dict) and isinstance(data, dict) and codec is not None:
                merged = dict(old.data)
                merge_props(merged, data)
                self.actor_cache[key] = CachedEvent(code, sender, merged, codec.encode(merged))
            else:
                self.actor_cache[key] = CachedEvent(code, sender, data, raw)
            return True
        log.debug("room %s: caching option %s ignored", self.name, option)
        return False

    def remove_cached(self, code: int, actors: Iterable[int] | None, data_filter: Any) -> int:
        wanted = set(int(a) for a in actors) if actors is not None else None
        flt = data_filter if isinstance(data_filter, dict) and data_filter else None
        keep, removed = [], 0
        for e in self.cache:
            hit = ((code == 0 or e.code == code)
                   and (wanted is None or e.actor_nr in wanted)
                   and (flt is None or _props_match(e.data, flt)))
            if hit:
                removed += 1
            else:
                keep.append(e)
        self.cache = keep
        return removed

    def cached_events_for_join(self) -> list[EventData]:
        evs = [self.make_event(e.code, e.actor_nr, e.raw, e.data) for e in self.actor_cache.values()]
        evs += [self.make_event(e.code, e.actor_nr, e.raw, e.data) for e in self.cache]
        return evs

    def set_room_props(self, changes: dict, expected: dict | None) -> tuple[bool, dict]:
        if not expected_ok(self.props, expected):
            return False, {}
        mc = changes.get(GameProp.MASTER_CLIENT_ID)
        if mc is not None and int(mc) not in self.actors:
            return False, {}
        applied = {}
        for k, v in changes.items():
            if v is None and not isinstance(k, str):
                continue
            applied.update(merge_props(self.props, {k: v}))
        if GameProp.PROPS_LISTED_IN_LOBBY in applied and isinstance(applied[GameProp.PROPS_LISTED_IN_LOBBY], list):
            self.props[Byte(GameProp.PROPS_LISTED_IN_LOBBY)] = StringArray(applied[GameProp.PROPS_LISTED_IN_LOBBY])
        return True, applied

    def set_actor_props(self, nr: int, changes: dict, expected: dict | None) -> tuple[bool, dict]:
        actor = self.actors.get(nr)
        if actor is None or not expected_ok(actor.props, expected):
            return False, {}
        return True, merge_props(actor.props, changes)

    def actor_props_table(self, exclude: int | None = None) -> dict:
        return {nr: a.props for nr, a in self.actors.items() if nr != exclude}

    def leave_event(self, nr: int, new_master: int | None, inactive: bool = False) -> EventData:
        params = {P.ACTOR_NR: nr, P.ACTOR_LIST: self.actor_list(), P.IS_INACTIVE: inactive}
        if new_master:
            params[P.MASTER_CLIENT_ID] = new_master
        return EventData(Ev.LEAVE, params)

    def join_event(self, actor: Actor) -> EventData:
        return EventData(Ev.JOIN, {P.ACTOR_NR: actor.nr, P.PLAYER_PROPERTIES: actor.props,
                                   P.ACTOR_LIST: self.actor_list()})

    def __repr__(self) -> str:
        return f"<room {self.name!r} {self.player_count}/{self.max_players} master={self.master_client_id}>"
