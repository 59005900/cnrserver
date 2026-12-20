from __future__ import annotations

import asyncio
import logging
import tomllib
from argparse import Namespace
from pathlib import Path
from typing import Any

from cnrserver.photon.matchbattle import COP, COUNTDOWN, IN_GAME, ROBBER, WAITING, MatchBattlePlugin

from . import ROOT
from . import bots as botlib

log = logging.getLogger("cnrbots.serverplugin")

SEEDS = ROOT / "seeds"
MODULE = __name__


def load_settings(seeds: str | Path = SEEDS) -> dict:
    path = Path(seeds) / "bots.toml"
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except OSError:
        log.warning("%s not found: bots use the built-in defaults (and stay off)", path)
        return {}


class BattleNowBots:
    def __init__(self, owner: "BotsPlugin", match: MatchBattlePlugin):
        self.owner = owner
        self.match = match
        self.manager: botlib.BotManager | None = None
        self.filled = False

    @property
    def cfg(self) -> dict:
        return self._manager().cfg

    def _manager(self) -> botlib.BotManager:
        if self.manager is None:
            self.manager = botlib.BotManager(self.match.room, self.owner.room_cfg(), clock=self.match.clock)
            self.manager.on_kill = self._kill
            self.manager.load_map(str(self.match.room.props.get("map") or ""))
        return self.manager

    @property
    def bots(self) -> dict:
        return self.manager.bots if self.manager else {}

    def on_create(self, actor) -> None:
        if self.owner.autofill:
            self._manager()

    def after_join(self, actor) -> None:
        if self.owner.autofill and not float(self.cfg["fill_after_seconds"]):
            self.fill()

    def on_leave(self, actor) -> None:
        if self.manager is None:
            return
        self.manager.on_leave(actor)
        if self.manager.bots and not any(not a.virtual for a in self.match.room.actors.values()):
            self.manager.remove_all()

    def on_raise_event(self, actor, code, data, params) -> None:
        if self.manager is not None:
            self.manager.on_event(actor, code, data, params)

    def on_tick(self, now: float) -> None:
        m = self.match
        if (self.owner.autofill and m.state == WAITING and not self.filled
                and now - m.created >= float(self.cfg["fill_after_seconds"])):
            self.fill()

    def on_round_starting(self) -> None:
        if self.owner.autofill and not self.filled:
            self.fill()

    def _spawn_state(self) -> int:
        return COUNTDOWN if self.match.round <= 1 else IN_GAME

    def on_state(self, state: int) -> None:
        if self.manager is None or not self.manager.bots:
            return
        if state == self._spawn_state():
            self.manager.respawn_all()
        self.manager.set_active(state == IN_GAME)

    def on_close(self) -> None:
        name = str(self.match.room.name)
        if self.owner.rooms.get(name) is self:
            del self.owner.rooms[name]
        if self.manager is not None:
            self.manager.stop()

    def team_counts(self) -> dict[int, int]:
        m = self.match
        counts = {COP: 0, ROBBER: 0}
        roster = m.roster()
        for avatar, team in roster.items():
            counts[int(team)] = counts.get(int(team), 0) + 1
        for avatar, st in m.stats.items():
            if avatar not in roster and not st.escaped:
                counts[st.team] += 1
        return counts

    def _room_full(self) -> bool:
        m = self.match
        roster = m.roster()
        return len(m.room.actors) + len(set(roster) - set(m.present())) >= (m.room.max_players or 12)

    def fill(self) -> None:
        if self.filled:
            return
        self.filled = True
        size = int(self.cfg.get("team_size", 4))
        counts = self.team_counts()
        for team in (COP, ROBBER):
            for _ in range(max(0, size - counts[team])):
                if self._room_full():
                    break
                self._join(team)
        self.match.refresh_player_list()
        if self._spawn_state() <= self.match.state <= IN_GAME:
            self.manager.respawn_all()
        self._started()

    def add(self, count: int = 1, difficulty: str | None = None, team: int | None = None) -> list:
        self.filled = True
        added = []
        for _ in range(count):
            if self._room_full():
                break
            counts = self.team_counts()
            t = team or (COP if counts[COP] <= counts[ROBBER] else ROBBER)
            bot = self._join(t, difficulty)
            if self._spawn_state() <= self.match.state <= IN_GAME:
                self.manager.instantiate(bot)
                self.manager.respawn(bot)
            added.append(bot)
        if added:
            self.match.refresh_player_list()
            self._started()
        return added

    def remove(self, count: int | None = None) -> int:
        if self.manager is None:
            return 0
        gone = list(self.manager.bots.values())[::-1][:count]
        for bot in gone:
            self.manager.remove(bot)
            self.match.on_leave(bot.actor)
        if not self.manager.bots:
            self.manager.stop()
        return len(gone)

    def _join(self, team: int, difficulty: str | None = None):
        bot = self._manager().add(team, difficulty=difficulty)
        self.match.add_virtual_player(bot.actor, team, name=bot.name, level=bot.level)
        return bot

    def _started(self) -> None:
        self.manager.set_active(self.match.state == IN_GAME)
        self.manager.start()

    def _kill(self, killer, victim, headshot: bool, hurts: dict) -> None:
        m = self.match

        def avatar(x) -> int:
            if isinstance(x, botlib.Bot):
                return x.avatar_id
            a = m.room.actors.get(int(x))
            return m.avatar_of(a) if a is not None else 0

        damages = [{"source": avatar(nr), "damage": int(d), "assist": avatar(nr) != avatar(killer)}
                   for nr, d in hurts.items()]
        m.player_over({"killer": avatar(killer), "killed": victim.avatar_id, "headshot": headshot,
                       "damages": damages})


class NetworkBots:
    def __init__(self, room: str, task: asyncio.Task, count: int, difficulty: str | None):
        self.room, self.task, self.count, self.difficulty = room, task, count, difficulty


class BotsPlugin:
    def __init__(self, settings: dict, host: Any = None):
        self.settings = settings
        self.host = host
        self.rooms: dict[str, BattleNowBots] = {}
        self.network: dict[str, NetworkBots] = {}

    @property
    def autofill(self) -> bool:
        s = self.settings
        return bool(s.get("enabled")) and bool((s.get("matchbattle") or {}).get("enabled", True))

    def room_cfg(self) -> dict:
        s = self.settings
        return {**s, **(s.get("matchbattle") or {})}

    def room_extension(self, plugin) -> BattleNowBots | None:
        if not isinstance(plugin, MatchBattlePlugin):
            return None
        ext = self.rooms[str(plugin.room.name)] = BattleNowBots(self, plugin)
        return ext

    def live(self, name: str) -> BattleNowBots | None:
        for key in [k for k, e in self.rooms.items() if e.match.room.removed]:
            del self.rooms[key]
        return self.rooms.get(str(name))

    def start_network(self, room: str, count: int, difficulty: str | None, master: str) -> NetworkBots:
        from . import botclient
        args = Namespace(room=room, server=master, enemies=count, mates=0, duel=False, difficulty=difficulty,
                         mix=None, gear=None, tiers=False, trace=False, sniff_armor=None, respawn=5.0,
                         cfg={k: self.settings[k] for k in ("experience", "brain_cache") if k in self.settings})
        task = asyncio.get_running_loop().create_task(botclient.run(args))
        nb = self.network[room] = NetworkBots(room, task, count, difficulty)
        task.add_done_callback(lambda t, r=room: self._network_done(r, t))
        return nb

    def _network_done(self, room: str, task: asyncio.Task) -> None:
        if self.network.get(room) is not None and self.network[room].task is task:
            del self.network[room]
        if not task.cancelled() and task.exception() is not None:
            log.error("network bots in room %r stopped: %r", room, task.exception())

    async def close(self) -> None:
        tasks = [nb.task for nb in self.network.values()]
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


def setup(host: Any) -> BotsPlugin:
    options = dict(host.options)
    seeds = options.pop("seeds", None)
    settings = load_settings(host.root / seeds if seeds else SEEDS)
    settings.update(options)
    plugin = BotsPlugin(settings, host)
    from . import commands
    host.add_room_extension(plugin.room_extension)
    log.info("bots loaded: Season Mode auto-fill %s (team size %s, difficulty %s)", "on" if plugin.autofill else "off",
             (settings.get("matchbattle") or {}).get("team_size", 4), settings.get("difficulty", "normal"))
    return plugin
