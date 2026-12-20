from __future__ import annotations

import asyncio
import logging
import secrets
import uuid
from typing import TYPE_CHECKING

from .codes import Ev, P
from .config import Config, load_config
from .lobby import Lobbies
from .plugins import PluginRegistry
from .protocol16 import EventData, Protocol16

if TYPE_CHECKING:
    from .peer import ServerPeer
    from .rooms import Room

log = logging.getLogger("photon.world")


class World:
    def __init__(self, config: Config | None = None, codec: Protocol16 | None = None):
        self.config = config or load_config()
        self.codec = codec or Protocol16()
        self.rooms: dict[str, "Room"] = {}
        self.tokens: dict[str, str] = {}
        self.master_peers: set["ServerPeer"] = set()
        self.lobbies = Lobbies(self.config.get_path("lobby.max_rooms_in_game_list", 500))
        self.plugins = PluginRegistry(self.config.get("plugins"),
                                      self.config.get_path("rooms.unknown_plugin", "allow"))
        self._tasks: list[asyncio.Task] = []
        self.room_extensions: list = []

    def address(self, role: str, transport: str) -> str:
        port = self.config.get_path(f"roles.{role}.{transport}")
        return f"{self.config['public_host']}:{port}"

    def issue_token(self, user_id: str) -> str:
        tok = secrets.token_hex(16)
        self.tokens[tok] = user_id
        return tok

    def user_for_token(self, token) -> str | None:
        return self.tokens.get(token) if isinstance(token, str) else None

    @staticmethod
    def new_user_id() -> str:
        return str(uuid.uuid4())

    def app_allowed(self, app_id: str | None, app_version: str | None) -> bool:
        ids = self.config.get_path("auth.app_ids") or []
        versions = self.config.get_path("auth.app_versions") or []
        return (not ids or app_id in ids) and (not versions or app_version in versions)

    def find_user(self, user_id: str) -> tuple[bool, str]:
        for room in self.rooms.values():
            for a in room.actors.values():
                if a.user_id == user_id:
                    return True, room.name
        online = any(p.user_id == user_id for p in self.master_peers)
        return online, ""

    def room_changed(self, room: "Room") -> None:
        self.lobbies.room_changed(room)

    def remove_room(self, room: "Room") -> None:
        if self.rooms.get(room.name) is room:
            del self.rooms[room.name]
        room.removed = True
        self.lobbies.room_removed(room)
        if room.plugin:
            room.plugin.on_close()
        log.info("room %r removed", room.name)

    def app_stats_event(self) -> EventData:
        in_rooms = sum(r.player_count for r in self.rooms.values())
        return EventData(Ev.APP_STATS, {P.PEER_COUNT: in_rooms,
                                        P.MASTER_PEER_COUNT: len(self.master_peers),
                                        P.GAME_COUNT: len(self.rooms)})

    def start(self) -> None:
        loop = asyncio.get_running_loop()
        self._tasks.append(loop.create_task(self._every(
            self.config.get_path("lobby.game_list_update_interval_ms", 1000) / 1000, self.lobbies.flush)))
        self._tasks.append(loop.create_task(self._every(
            self.config.get_path("lobby.app_stats_interval_ms", 5000) / 1000, self._send_app_stats)))

    def stop(self) -> None:
        for room in list(self.rooms.values()):
            self.remove_room(room)
        for t in self._tasks:
            t.cancel()
        self._tasks.clear()

    async def _every(self, seconds: float, fn) -> None:
        while True:
            await asyncio.sleep(seconds)
            try:
                fn()
            except Exception:
                log.exception("periodic job failed")

    def _send_app_stats(self) -> None:
        if not self.master_peers:
            return
        ev = self.app_stats_event()
        for p in list(self.master_peers):
            p.send_event(ev)
