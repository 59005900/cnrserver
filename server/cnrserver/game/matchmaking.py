from __future__ import annotations

import asyncio
import itertools
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from ..photon import matchbattle
from . import battle, tasks

log = logging.getLogger("cnrserver.game.matchmaking")

OK = 200
ALREADY_MATCHING = -301
COOLDOWN = -302
COP, ROBBER = matchbattle.COP, matchbattle.ROBBER


@dataclass
class Ticket:
    entity: Any
    avatar_id: int
    region: int
    rank: int
    since: float = field(default_factory=time.monotonic)


class Matchmaker:
    def __init__(self, game, hub: matchbattle.MatchHub):
        self.game = game
        self.hub = hub
        seed = game.seeds.get("match", {})
        self.cfg = {"gather_seconds": 4.0, "max_players": 12, "cooldown_seconds": 0, "region": -1,
                    **seed.get("matchmaking", {})}
        self.queue: dict[int, Ticket] = {}
        self.timers: dict[int, asyncio.TimerHandle] = {}
        self.games: dict[str, dict[int, Any]] = {}
        self.expiry: dict[str, asyncio.TimerHandle] = {}
        self.cooldown: dict[int, float] = {}
        self._ids = itertools.count(int(time.time()) * 1000)

    def close(self) -> None:
        for handle in (*self.timers.values(), *self.expiry.values()):
            handle.cancel()
        self.timers.clear()
        self.expiry.clear()
        if self.on_result in self.hub.listeners:
            self.hub.listeners.remove(self.on_result)

    def _release(self, game_id: str) -> dict[int, Any]:
        timer = self.expiry.pop(game_id, None)
        if timer is not None:
            timer.cancel()
        self.hub.rosters.pop(game_id, None)
        self.hub.active.discard(game_id)
        entities = self.games.pop(game_id, {})
        for e in entities.values():
            if e.data.get("match_game_id") == int(game_id):
                e.data.pop("match_game_id")
        return entities

    def req_match(self, entity, region: int, rank: int) -> None:
        avatar = int(entity.data.get("avatar_id") or entity.id)
        if avatar in self.queue or entity.data.get("match_game_id"):
            entity.client.onReqMatchResult(ALREADY_MATCHING, 0)
            return
        until = max(self.cooldown.get(avatar, 0), entity.data["avatar"].extra.get("next_match_time", 0))
        if until > self.game.now():
            entity.client.onReqMatchResult(COOLDOWN, int(until))
            return
        local_region = int(self.cfg["region"])
        region = local_region if local_region >= 0 else int(region)
        self.queue[avatar] = Ticket(entity, avatar, region, int(rank))
        entity.client.onReqMatchResult(OK, 0)
        log.info("avatar %s queued for a match (region %s, rank %s)", avatar, region, rank,
                 extra={"avatar_id": avatar})
        pool = self._pool(region)
        if len(pool) >= int(self.cfg["max_players"]):
            self.form(region)
        elif region not in self.timers:
            self._schedule(region)

    def _dequeue(self, avatar: int, entity) -> bool:
        ticket = self.queue.get(avatar)
        if ticket is None or ticket.entity is not entity:
            return False
        del self.queue[avatar]
        if not self._pool(ticket.region):
            timer = self.timers.pop(ticket.region, None)
            if timer:
                timer.cancel()
        return True

    def cancel(self, entity) -> None:
        avatar = int(entity.data.get("avatar_id") or entity.id)
        ok = self._dequeue(avatar, entity)
        entity.client.onCancelMatchResult(OK)
        log.info("avatar %s cancelled matching (%s)", avatar, "was queued" if ok else "not queued",
                 extra={"avatar_id": avatar})

    def left(self, entity) -> None:
        avatar = int(entity.data.get("avatar_id") or entity.id)
        game_id = entity.data.pop("match_game_id", None)
        escaped = entity.data.pop("match_escape_time", None)
        if str(game_id) in self.hub.active:
            escaped = self.game.now()
        gap = int(self.cfg.get("leave_cooldown_seconds", 600))
        if escaped is not None and gap > 0:
            rec = entity.data["avatar"]
            rec.extra["next_match_time"] = escaped + gap
            self.game.avatars.save(rec)
        log.info("avatar %s left its match battle", avatar, extra={"avatar_id": avatar})

    def gone(self, entity) -> None:
        avatar = int(entity.data.get("avatar_id") or entity.id)
        self._dequeue(avatar, entity)
        entity.data["gone"] = True

    def _pool(self, region: int) -> list[Ticket]:
        return [t for t in self.queue.values() if t.region == region]

    def _schedule(self, region: int) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self.timers[region] = loop.call_later(float(self.cfg["gather_seconds"]), self._fire, region)

    def _fire(self, region: int) -> None:
        self.timers.pop(region, None)
        self.form(region)

    def form(self, region: int) -> str | None:
        t = self.timers.pop(region, None)
        if t is not None:
            t.cancel()
        pool = sorted(self._pool(region), key=lambda t: (-t.rank, t.since))[: int(self.cfg["max_players"])]
        if not pool:
            return None
        game_id = str(next(self._ids))
        roster: dict[int, int] = {}
        for i, t in enumerate(pool):
            roster[t.avatar_id] = COP if i % 4 in (0, 3) else ROBBER
            self.queue.pop(t.avatar_id, None)
        self.hub.set_roster(game_id, roster)
        self.games[game_id] = {t.avatar_id: t.entity for t in pool}
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            self.expiry[game_id] = loop.call_later(float(self.cfg.get("assignment_ttl", 1800)),
                                                   self._release, game_id)
        for t in pool:
            t.entity.data.pop("match_escape_time", None)
            t.entity.data["match_game_id"] = int(game_id)
            t.entity.client.onMatchResult(OK, region, int(game_id))
        log.info("match %s formed: %s", game_id, roster)
        if self._pool(region):
            self._schedule(region)
        return game_id

    def on_result(self, result: dict) -> None:
        game_id = str(result["game_id"])
        if game_id not in self.games:
            return
        # Photon can finish the match before the client's leave notification reaches KBE.
        for avatar, player in result["players"].items():
            entity = self.games[game_id].get(avatar)
            if player["escaped"] and result["rounds"] and entity and entity.data.get("match_game_id") == int(game_id):
                entity.data["match_escape_time"] = self.game.now()
        entities = self._release(game_id)
        if result.get("aborted") and not result.get("rounds"):
            return
        result = {**result, "players": {a: p for a, p in result["players"].items()
                                        if a in entities or p.get("virtual")}}
        live = {a: e for a, e in entities.items() if not e.data.get("gone")}
        rewards = battle.settle(self.game, result, live)
        gap = float(self.cfg.get("cooldown_seconds") or 0)
        for avatar, rw in rewards.items():
            if gap and avatar in entities:
                self.cooldown[avatar] = time.time() + gap
            e = live.get(avatar)
            if e is None:
                continue
            e.client.onMatchBattleResult(OK, int(game_id), rw["coins"], rw["exp"], rw["rank"], rw["new_score"], 0)
            player = result["players"][avatar]
            if not player["escaped"]:
                tasks.record_match(self.game, e, "team", won=player["team"] == result["win_team"],
                                   kills=player["kill"], headshots=player["head_shot"], seconds=player["time"],
                                   rounds=result["rounds"])


def register(registry, game, hub: matchbattle.MatchHub | None = None) -> None:
    hub = hub or matchbattle.MatchHub()
    seed = game.seeds.get("match", {})
    hub.rules.update(seed.get("battle", {}))
    mm = game.matchmaker = Matchmaker(game, hub)
    hub.listeners.append(mm.on_result)

    @registry.req("Avatar", "reqMatch")
    def req_match(entity, region: int, rank: int) -> None:
        mm.req_match(entity, region, rank)

    @registry.req("Avatar", "reqCancelMatch")
    def req_cancel(entity) -> None:
        mm.cancel(entity)

    @registry.req("Avatar", "notifyLeaveMatchBattle")
    def notify_leave(entity) -> None:
        mm.left(entity)

    @registry.on_destroyed("Avatar")
    def destroyed(entity) -> None:
        mm.gone(entity)
