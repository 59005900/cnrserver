from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from .codes import Ev, Err, GameProp, P
from .plugins import RoomPlugin
from .protocol16 import Byte, EventData

log = logging.getLogger("photon.matchbattle")

COP, ROBBER = 2, 3
WAITING, COUNTDOWN, IN_GAME, NEXT_ROUND, WAIT_RESULT, FINISHED = range(6)
STATE_NAMES = ["WaitingForGame", "Countdown", "InGame", "WaitingForNextRound", "WaitingForResult", "Finished"]
EV_PLAYER_OVER = 1
EV_SERIALIZE, EV_SERIALIZE_RELIABLE = 201, 206
MAX_VIEW_IDS = 1000
PLAYER_DEAD = 3

DEFAULT_RULES: dict[str, Any] = {
    "min_players": 1,
    "wait_seconds": 20.0,
    "start_delay": 5.0,
    "countdown_seconds": 5.0,
    "round_seconds": 120.0,
    "next_round_seconds": 5.0,
    "result_delay": 2.0,
    "target_wins": 4,
    "timeout_winner": "more_alive",
    "tie_winner": "cop",
    "time_sync_seconds": 1.0,
    "tick_seconds": 0.25,
}


@dataclass
class MatchHub:
    rules: dict = field(default_factory=lambda: dict(DEFAULT_RULES))
    rosters: dict[str, dict[int, int]] = field(default_factory=dict)
    results: dict[str, dict] = field(default_factory=dict)
    listeners: list[Callable[[dict], None]] = field(default_factory=list)
    active: set[str] = field(default_factory=set)

    def roster(self, game_id: str) -> dict[int, int] | None:
        return self.rosters.get(str(game_id))

    def set_roster(self, game_id, roster: dict[int, int]) -> None:
        self.rosters[str(game_id)] = dict(roster)

    def publish(self, result: dict) -> None:
        self.active.discard(str(result["game_id"]))
        self.results[str(result["game_id"])] = result
        if len(self.results) > 256:
            del self.results[next(iter(self.results))]
        for fn in list(self.listeners):
            try:
                fn(result)
            except Exception:
                log.exception("match result listener failed")


HUB = MatchHub()


def _varint(n: int) -> bytes:
    n &= (1 << 64) - 1
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _read_varint(buf: bytes, i: int) -> tuple[int, int]:
    shift = result = 0
    while shift < 64 and i < len(buf):
        b = buf[i]
        i += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, i
        shift += 7
    raise ValueError("invalid varint")


def _fields(buf: bytes):
    i = 0
    while i < len(buf):
        key, i = _read_varint(buf, i)
        num, wt = key >> 3, key & 7
        if wt == 0:
            v, i = _read_varint(buf, i)
        elif wt == 2:
            n, i = _read_varint(buf, i)
            if n > len(buf) - i:
                raise ValueError("truncated message")
            v, i = bytes(buf[i:i + n]), i + n
        elif wt == 1:
            v, i = buf[i:i + 8], i + 8
        elif wt == 5:
            v, i = buf[i:i + 4], i + 4
        else:
            raise ValueError(f"wire type {wt}")
        yield num, v


def _int32(v: int) -> int:
    v &= (1 << 64) - 1
    return v - (1 << 64) if v >= 1 << 63 else v


def encode_player_map(players: dict[int, int]) -> bytes:
    out = bytearray()
    for avatar, team in sorted(players.items()):
        entry = b"\x08" + _varint(int(avatar)) + b"\x10" + _varint(int(team))
        out += b"\x0a" + _varint(len(entry)) + entry
    return bytes(out)


def decode_kill_record(buf: bytes) -> dict:
    rec = {"killer": 0, "killed": 0, "headshot": False, "damages": []}
    for num, v in _fields(buf):
        if num == 1:
            rec["killer"] = v
        elif num == 2:
            rec["killed"] = v
        elif num == 3:
            rec["headshot"] = bool(v)
        elif num == 4:
            d = {"source": 0, "damage": 0, "assist": False}
            for n2, v2 in _fields(v):
                if n2 == 1:
                    d["source"] = v2
                elif n2 == 2:
                    d["damage"] = _int32(v2)
                elif n2 == 3:
                    d["assist"] = bool(v2)
            rec["damages"].append(d)
    return rec


def encode_kill_record(killer: int, killed: int, headshot: bool = False, damages=()) -> bytes:
    out = bytearray(b"\x08" + _varint(killer) + b"\x10" + _varint(killed))
    if headshot:
        out += b"\x18\x01"
    for src, dmg, assist in damages:
        d = b"\x08" + _varint(src) + b"\x10" + _varint(dmg) + (b"\x18\x01" if assist else b"")
        out += b"\x22" + _varint(len(d)) + d
    return bytes(out)


@dataclass
class PlayerStats:
    avatar_id: int
    team: int
    name: str = ""
    kill: int = 0
    death: int = 0
    assist: int = 0
    damage: int = 0
    hurt: int = 0
    head_shot: int = 0
    combo_kill: int = 0
    round_kills: int = 0
    escaped: bool = False
    joined: float = 0.0
    played: float = 0.0
    actor_nr: int = 0
    virtual: bool = False
    level: int = 0


class MatchBattlePlugin(RoomPlugin):
    name = "MatchBattle"
    version = "8.2.0-reforged"
    hub: MatchHub = HUB

    def __init__(self, room, world=None, hub: MatchHub | None = None, clock: Callable[[], float] = time.monotonic):
        super().__init__(room, world)
        self.hub = hub or getattr(world, "match_hub", HUB)
        self.clock = clock
        self.rules = {**DEFAULT_RULES, **self.hub.rules}
        self.game_id = str(room.name)
        self.state = WAITING
        self.round = 0
        self.wins = {COP: 0, ROBBER: 0}
        self.last_win = 0
        self.deadline = 0.0
        self.ready_since: float | None = None
        self.created = clock()
        self.started_at: float | None = None
        self.stats: dict[int, PlayerStats] = {}
        self.alive: set[int] = set()
        self.round_teams: dict[int, int] = {}
        self.match_over = False
        self.published = False
        self._last_sync = 0.0
        self._timer: asyncio.TimerHandle | None = None

    @staticmethod
    def avatar_of(actor) -> int:
        uid = str(actor.user_id or "")
        return int(uid) if uid.isdigit() else -int(actor.nr)

    def _roster(self) -> dict[int, int] | None:
        return self.hub.roster(self.game_id)

    def roster(self) -> dict[int, int]:
        return dict(self._roster() or {})

    def present(self) -> list[int]:
        return self._present()

    def _team_for(self, avatar: int) -> int:
        if avatar in self.stats:
            return self.stats[avatar].team
        roster = self._roster() or {}
        if avatar in roster:
            return int(roster[avatar])
        counts = {COP: 0, ROBBER: 0}
        for s in self.stats.values():
            if not s.escaped:
                counts[s.team] += 1
        return COP if counts[COP] <= counts[ROBBER] else ROBBER

    def _set_room(self, props: dict) -> None:
        self.room.set_room_props(props, None)
        actors = list(self.room.actors.values())
        if actors:
            self.room.send(actors, EventData(Ev.PROPERTIES_CHANGED,
                                             {P.TARGET_ACTOR_NR: 0, P.PROPERTIES: props, P.ACTOR_NR: 0}))

    def _set_actor(self, nr: int, props: dict) -> None:
        self.room.set_actor_props(nr, props, None)
        actors = list(self.room.actors.values())
        if actors:
            self.room.send(actors, EventData(Ev.PROPERTIES_CHANGED,
                                             {P.TARGET_ACTOR_NR: nr, P.PROPERTIES: props, P.ACTOR_NR: 0}))

    def _player_map(self) -> bytes:
        return encode_player_map({a: s.team for a, s in self.stats.items() if a > 0 and not s.escaped})

    def _initial_props(self) -> dict:
        return {"c1": WAITING, "c2": 0.0, "c3": 0, "c4": 0, "c5": 0, "c6": self._player_map(), "c7": Byte(0)}

    def on_create(self, actor, params):
        if self._roster() and self.avatar_of(actor) not in self._roster():
            return Err.GAME_CLOSED
        self.room.props.update(self._initial_props())
        self.notify("on_create", actor)
        self._admit(actor)
        self._start_timer()
        return None

    def on_join(self, actor, params):
        if self.state >= WAIT_RESULT:
            return Err.GAME_CLOSED
        avatar = self.avatar_of(actor)
        roster = self._roster()
        if roster and avatar not in roster:
            return Err.GAME_CLOSED
        if avatar in self.stats and not self.stats[avatar].escaped:
            return Err.GAME_CLOSED
        self._admit(actor)
        if self._timer is None:
            self._start_timer()
        return None

    def _admit(self, actor) -> None:
        avatar = self.avatar_of(actor)
        team = self._team_for(avatar)
        st = self.stats.get(avatar)
        if st is None:
            st = self.stats[avatar] = PlayerStats(avatar, team, joined=self.clock())
        else:
            st.escaped = False
            st.joined = self.clock()
        st.actor_nr = actor.nr
        st.name = str(actor.props.get("name") or actor.props.get(255) or st.name or "")
        actor.props["x"] = Byte(team)
        self.room.props["c6"] = self._player_map()
        log.info("match %s: avatar %s (actor %s) joins as %s", self.game_id, avatar, actor.nr,
                 "cop" if team == COP else "robber")

    def after_join(self, actor) -> None:
        self._set_actor(actor.nr, {"x": Byte(self.stats[self.avatar_of(actor)].team)})
        self._set_room({"c6": self.room.props["c6"]})
        self.notify("after_join", actor)
        self._maybe_ready()

    def on_leave(self, actor) -> None:
        avatar = self.avatar_of(actor)
        st = self.stats.get(avatar)
        if st is not None:
            st.played += self.clock() - st.joined
            if self.state < WAIT_RESULT and not self.match_over:
                st.escaped = True
        if self.state == WAITING:
            self.ready_since = None
        self.alive.discard(avatar)
        self.notify("on_leave", actor)
        if not self.room.actors:
            if self.state < WAIT_RESULT:
                self._finish_match(aborted=True)
            self._stop_timer()
            return
        if self.state < WAIT_RESULT:
            self._set_room({"c6": self._player_map()})
        if self.state == IN_GAME:
            self._check_elimination()

    def on_raise_event(self, actor, code, data, params) -> bool:
        between_rounds = self.state >= NEXT_ROUND or (self.state == COUNTDOWN and self.round > 1)
        if between_rounds and code in (EV_SERIALIZE, EV_SERIALIZE_RELIABLE) and isinstance(data, dict):
            for values in data.values():
                if (isinstance(values, (list, tuple)) and len(values) >= 9
                        and isinstance(values[0], int) and values[0] // MAX_VIEW_IDS == actor.nr
                        and values[7] != PLAYER_DEAD):
                    return False
        self.notify("on_raise_event", actor, code, data, params)
        if code == EV_PLAYER_OVER and isinstance(data, (bytes, bytearray)):
            try:
                self.player_over(decode_kill_record(bytes(data)), sender=actor)
            except Exception:
                log.exception("bad BattleKillRecord from actor %s", actor.nr)
        return True

    def on_set_properties(self, actor, target_actor, props) -> bool:
        if target_actor == 0 and any(k in props for k in ("c1", "c2", "c3", "c4", "c5", "c6", "c7")):
            return False
        return True

    def on_close(self) -> None:
        self.hub.active.discard(self.game_id)
        self._stop_timer()
        self.notify("on_close")

    def add_virtual_player(self, actor, team: int, name: str = "", level: int = 1) -> PlayerStats:
        avatar = self.avatar_of(actor)
        st = self.stats[avatar] = PlayerStats(avatar, int(team), name=name or str(actor.name or ""),
                                              joined=self.clock(), actor_nr=actor.nr, virtual=True,
                                              level=int(level))
        return st

    def refresh_player_list(self) -> None:
        self._set_room({"c6": self._player_map()})

    def player_over(self, rec: dict, sender=None) -> None:
        killed = rec["killed"] or (self.avatar_of(sender) if sender is not None else 0)
        killer = rec["killer"]
        if self.state != IN_GAME or killed not in self.alive:
            return
        self.alive.discard(killed)
        victim = self.stats.get(killed)
        if victim:
            victim.death += 1
            victim.hurt += sum(max(0, d["damage"]) for d in rec["damages"])
        k = self.stats.get(killer)
        if k and killer != killed:
            k.kill += 1
            k.round_kills += 1
            k.combo_kill = max(k.combo_kill, k.round_kills)
            if rec["headshot"]:
                k.head_shot += 1
        for d in rec["damages"]:
            s = self.stats.get(d["source"])
            if s is None or d["source"] == killed:
                continue
            s.damage += max(0, d["damage"])
            if d["assist"] and d["source"] != killer:
                s.assist += 1
        log.info("match %s round %d: %s killed %s%s", self.game_id, self.round, killer, killed,
                 " (headshot)" if rec["headshot"] else "")
        self._check_elimination()

    def _alive_by_team(self) -> dict[int, int]:
        out = {COP: 0, ROBBER: 0}
        for a in self.alive:
            out[self.stats[a].team] += 1
        return out

    def _check_elimination(self) -> None:
        if self.state != IN_GAME:
            return
        alive = self._alive_by_team()
        started = {t for t, n in self.round_teams.items() if n > 0}
        if len(started) < 2:
            return
        out = [t for t in started if alive[t] == 0]
        if len(out) == 2:
            self._end_round(self._tie_winner())
        elif len(out) == 1:
            self._end_round(ROBBER if out[0] == COP else COP)

    def _tie_winner(self) -> int:
        return ROBBER if self.rules.get("tie_winner") == "robber" else COP

    def _timeout_winner(self) -> int:
        rule = self.rules.get("timeout_winner", "more_alive")
        if rule in ("cop", "robber"):
            return COP if rule == "cop" else ROBBER
        alive = self._alive_by_team()
        if alive[COP] != alive[ROBBER]:
            return COP if alive[COP] > alive[ROBBER] else ROBBER
        return self._tie_winner()

    def _start_timer(self) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._timer = loop.call_later(float(self.rules["tick_seconds"]), self._on_timer)

    def _stop_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _on_timer(self) -> None:
        self._timer = None
        try:
            self.tick()
        except Exception:
            log.exception("match %s tick failed", self.game_id)
        if self.state != FINISHED and self.room.actors:
            self._start_timer()

    def _present(self) -> list[int]:
        return [self.avatar_of(a) for a in self.room.actors.values()]

    def _maybe_ready(self) -> None:
        if self.state != WAITING or self.ready_since is not None:
            return
        present = set(self._present())
        roster = self._roster()
        if roster and set(roster) <= present:
            self.ready_since = self.clock()

    def tick(self, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        r = self.rules
        self.notify("on_tick", now)
        if self.state == WAITING:
            self._maybe_ready()
            enough = len(self.room.actors) >= int(r["min_players"])
            if enough and self.ready_since is not None and now - self.ready_since >= float(r["start_delay"]):
                self._begin_round(now)
            elif enough and now - self.created >= float(r["wait_seconds"]):
                self._begin_round(now)
            return
        left = self.deadline - now
        if left <= 0:
            if self.state == COUNTDOWN:
                self._enter(IN_GAME, float(r["round_seconds"]), now)
                self._check_elimination()
            elif self.state == IN_GAME:
                self._end_round(self._timeout_winner(), now)
            elif self.state == NEXT_ROUND:
                if self.match_over:
                    self._finish_match(now=now)
                else:
                    self._begin_round(now)
            elif self.state == WAIT_RESULT:
                self._enter(FINISHED, 0.0, now, {Byte(GameProp.IS_OPEN): False})
                if self.world is not None:
                    self.world.room_changed(self.room)
            return
        sync = float(r.get("time_sync_seconds") or 0)
        if sync and self.state in (COUNTDOWN, IN_GAME) and now - self._last_sync >= sync:
            self._last_sync = now
            self._set_room({"c2": float(max(0.0, left))})

    def _enter(self, state: int, seconds: float, now: float | None = None, extra: dict | None = None) -> None:
        now = self.clock() if now is None else now
        self.state = state
        self.deadline = now + seconds
        self._last_sync = now
        self._set_room({**(extra or {}), "c1": state, "c2": float(seconds)})
        if state == IN_GAME:
            self._set_room({"c3": self.round})
        self.notify("on_state", state)
        log.info("match %s: %s (%.0fs) round %d score cops %d robbers %d", self.game_id, STATE_NAMES[state],
                 seconds, self.round, self.wins[COP], self.wins[ROBBER])

    def _begin_round(self, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        if self.started_at is None:
            self.started_at = now
            self.hub.active.add(self.game_id)
        self.notify("on_round_starting")
        self.round += 1
        present = set(self._present())
        self.alive = {a for a in present if a in self.stats}
        self.round_teams = {COP: 0, ROBBER: 0}
        for a in self.alive:
            self.round_teams[self.stats[a].team] += 1
            self.stats[a].round_kills = 0
        self._enter(COUNTDOWN, float(self.rules["countdown_seconds"]), now)

    def _end_round(self, winner: int, now: float | None = None) -> None:
        if self.state != IN_GAME:
            return
        self.wins[winner] += 1
        self.last_win = winner
        self.match_over = self.wins[winner] >= int(self.rules["target_wins"])
        if self.match_over:
            self.hub.active.discard(self.game_id)
        score_key = "c4" if winner == COP else "c5"
        self._set_room({score_key: self.wins[winner], "c7": Byte(winner)})
        self._enter(NEXT_ROUND, float(self.rules["next_round_seconds"]), now)

    def _finish_match(self, now: float | None = None, aborted: bool = False) -> None:
        now = self.clock() if now is None else now
        if not aborted:
            self._enter(WAIT_RESULT, float(self.rules["result_delay"]), now)
        else:
            self.state = FINISHED
        self.publish_result(now, aborted)

    def result(self, now: float | None = None, aborted: bool = False) -> dict:
        now = self.clock() if now is None else now
        present = {self.avatar_of(a) for a in self.room.actors.values()}
        players = {}
        for avatar, s in self.stats.items():
            played = s.played + (now - s.joined if avatar in present else 0.0)
            players[avatar] = {
                "avatar_id": avatar, "team": s.team, "name": s.name, "kill": s.kill, "death": s.death,
                "assist": s.assist, "damage": s.damage, "hurt": s.hurt, "head_shot": s.head_shot,
                "combo_kill": s.combo_kill, "escaped": s.escaped,
                "time": int(played),
            }
            if s.virtual:
                players[avatar].update(virtual=True, level=s.level or 1, escaped=False)
        cop, rob = self.wins[COP], self.wins[ROBBER]
        win = COP if cop > rob else ROBBER if rob > cop else 0
        return {
            "game_id": self.game_id, "rounds": self.round, "scores": {COP: cop, ROBBER: rob},
            "win_team": win, "aborted": aborted,
            "duration": int(now - (self.started_at if self.started_at is not None else self.created)),
            "players": players,
        }

    def publish_result(self, now: float | None = None, aborted: bool = False) -> None:
        if self.published:
            return
        self.published = True
        res = self.result(now, aborted)
        log.info("match %s over: cops %d robbers %d (%s)", self.game_id, res["scores"][COP],
                 res["scores"][ROBBER], "aborted" if aborted else "finished")
        self.hub.publish(res)
