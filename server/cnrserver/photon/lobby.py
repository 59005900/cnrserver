from __future__ import annotations

import itertools
import logging
import random
from typing import TYPE_CHECKING

from .codes import Ev, GameProp, LobbyType, MatchmakingMode, P
from .protocol16 import Byte, EventData

if TYPE_CHECKING:
    from .peer import ServerPeer
    from .rooms import Room

log = logging.getLogger("photon.lobby")


def lobby_key(params: dict) -> tuple:
    name = params.get(P.LOBBY_NAME) or ""
    typ = int(params.get(P.LOBBY_TYPE) or 0)
    return (name, typ)


class Lobbies:
    def __init__(self, max_rooms_in_list: int = 500):
        self.members: dict[tuple, set] = {}
        self.dirty: dict[tuple, dict] = {}
        self.max_rooms = max_rooms_in_list
        self._serial = itertools.count()

    def join(self, peer: "ServerPeer", key: tuple, rooms: list["Room"]) -> None:
        self.leave(peer)
        self.members.setdefault(key, set()).add(peer)
        peer.data["lobby"] = key
        if key[1] != LobbyType.SQL_LOBBY:
            listed = [r for r in rooms if r.lobby == key and r.is_visible and not r.removed]
            table = {r.name: r.lobby_props() for r in listed[:self.max_rooms]}
            peer.send_event(EventData(Ev.GAME_LIST, {P.GAME_LIST: table}))

    def leave(self, peer: "ServerPeer") -> None:
        key = peer.data.pop("lobby", None)
        if key is not None:
            self.members.get(key, set()).discard(peer)

    def room_changed(self, room: "Room") -> None:
        props = room.lobby_props() if room.is_visible and not room.removed else {Byte(GameProp.REMOVED): True}
        self.dirty.setdefault(room.lobby, {})[room.name] = props

    def room_removed(self, room: "Room") -> None:
        self.dirty.setdefault(room.lobby, {})[room.name] = {Byte(GameProp.REMOVED): True}

    def flush(self) -> None:
        dirty, self.dirty = self.dirty, {}
        for key, table in dirty.items():
            peers = self.members.get(key)
            if not peers or key[1] == LobbyType.SQL_LOBBY:
                continue
            ev = EventData(Ev.GAME_LIST_UPDATE, {P.GAME_LIST: table})
            data = None
            for p in list(peers):
                if data is None:
                    data = p.envelope.encode_event(ev)
                p.send_raw(data)

    def match_random(self, rooms: list["Room"], key: tuple, expected: dict | None,
                     max_players: int = 0, mode: int = MatchmakingMode.FILL_ROOM) -> "Room | None":
        cands = []
        for r in rooms:
            if r.removed or r.lobby != key or not r.is_open or not r.is_visible or r.is_full():
                continue
            if max_players and r.max_players != max_players:
                continue
            if expected and not all(r.props.get(k) == v for k, v in expected.items()):
                continue
            cands.append(r)
        if not cands:
            return None
        if mode == MatchmakingMode.RANDOM_MATCHING:
            return random.choice(cands)
        if mode == MatchmakingMode.SERIAL_MATCHING:
            return cands[next(self._serial) % len(cands)]
        return min(cands, key=lambda r: r.created_at)
