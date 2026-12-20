from __future__ import annotations

import asyncio
import logging
import math
import random
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from . import maps
from .codes import Err, GameProp
from .entities import MONSTER, PLAYER, PROP, Entity, parse_own_update
from .plugins import RoomPlugin
from .protocol16 import Byte, IntArray

log = logging.getLogger("photon.abyss")

WAITING, COUNTDOWN, IN_GAME, NEXT_ROUND, WAIT_RESULT, FINISH = range(6)
IDLE, TRACE, ATTACK, DEAD = range(4)
NORMAL, WAIT_RESPAWN, ELIMINATED = 0, 1, 2
EV_CREATE, EV_UPDATE, EV_DESTROY, EV_PLAYER_INIT, EV_PICK_USE = 1, 2, 3, 4, 12
C_UPDATE, C_ATTACK, C_READY, C_HIT, C_HEAL, C_RESPAWN = 2, 8, 9, 10, 13, 15
GUARD = 8
READY_KEY = "5"

DEFAULT_RULES: dict[str, Any] = {
    "time_limit": 600.0, "countdown_seconds": 3.0, "first_wave_seconds": 5.0, "next_round_seconds": 8.0,
    "result_delay": 2.0, "tick_seconds": 0.2, "time_sync_seconds": 1.0, "corpse_seconds": 2.0,
    "spawn_interval": 0.6, "all_dead_seconds": 25.0, "final_respawn_seconds": 15.0, "max_alive": 14,
    "rounds": 3, "rounds_per_10_floors": 1, "wave_size": 6, "wave_size_per_floor": 0.3, "wave_size_per_player": 3,
    "monster": {"hp": 300, "attack": 6, "attack_freq": 0.8, "speed": 3.5, "armor": 0, "attack_distance": 2.2},
    "growth": {"hp": 0.12, "attack": 0.08, "speed": 0.01, "armor": 0.5},
    "types": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19],
    "types_unlocked_start": 6, "types_per_floor": 0.5, "attribute_chance": 0.15, "attributes": [1, 2, 3, 5],
    "guard": {"hp_scale": 6.0, "attack_scale": 2.0, "size": 2, "type": 19},
    "player": {"hp": 100.0, "lives": 3},
    "supplies_per_round": 2, "drop_chance": 0.12, "supply_num": 1, "kill_score": 10,
    "map_zip": None,
}


@dataclass
class ResultHub:
    rules: dict = field(default_factory=dict)
    results: dict[str, dict] = field(default_factory=dict)
    listeners: list[Callable[[dict], None]] = field(default_factory=list)

    def publish(self, result: dict) -> None:
        self.results[str(result["game_id"])] = result
        while len(self.results) > 256:
            del self.results[next(iter(self.results))]
        for fn in list(self.listeners):
            try:
                fn(result)
            except Exception:
                log.exception("abyss result listener failed")


HUB = ResultHub()


@dataclass
class Fighter:
    avatar: int
    actor_nr: int
    entity: Entity | None = None
    damage: float = 0.0
    kills: int = 0
    dead_since: float | None = None
    left: bool = False
    moved: bool = False


def _num(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


class AbyssPlugin(RoomPlugin):
    name = "Abyss"
    version = "8.2.0-reforged"

    def __init__(self, room, world=None, hub: ResultHub | None = None, clock: Callable[[], float] = time.monotonic,
                 rng: random.Random | None = None):
        super().__init__(room, world)
        self.hub = hub or getattr(world, "abyss_hub", HUB)
        self.rules = {**DEFAULT_RULES, **self.hub.rules}
        for key in ("monster", "growth", "guard", "player"):
            self.rules[key] = {**DEFAULT_RULES[key], **self.hub.rules.get(key, {})}
        self.clock = clock
        self.rng = rng or random.Random()
        self.game_id = str(room.name)
        self.state = WAITING
        self.round = 0
        self.rounds = 1
        self.deadline = 0.0
        self.time_left = float(self.rules["time_limit"])
        self.ready: dict[int, bool] = {}
        self.fighters: dict[int, Fighter] = {}
        self.entities: dict[int, Entity] = {}
        self.pending: list[dict] = []
        self.corpses: dict[int, float] = {}
        self.next_spawn = 0.0
        self.next_id = 1
        self.level = 1
        self.map: maps.VoxelMap | None = None
        self.win: bool | None = None
        self.published = False
        self._last = clock()
        self._last_sync = 0.0
        self._timer: asyncio.TimerHandle | None = None

    @staticmethod
    def avatar_of(actor) -> int:
        uid = str(actor.user_id or "")
        return int(uid) if uid.isdigit() else -int(actor.nr)

    def _send(self, code: int, data: Any, actors=None) -> None:
        targets = [a for a in (actors if actors is not None else self.room.actors.values())
                   if a.nr in self.fighters and self.fighters[a.nr].entity is not None]
        if targets:
            self.broadcast(code, data, targets)

    def _new_entity(self, etype: int, **values) -> Entity:
        e = Entity(self.next_id, etype)
        self.next_id += 1
        e.values.update(values)
        self.entities[e.id] = e
        return e

    def _announce(self, *ents: Entity, exclude: int | None = None) -> None:
        if ents:
            self._send(EV_CREATE, b"".join(e.create_record() for e in ents),
                       [a for a in self.room.actors.values() if a.nr != exclude])

    def _destroy(self, *ids: int) -> None:
        ids = [i for i in ids if self.entities.pop(i, None) is not None]
        if ids:
            self._send(EV_DESTROY, IntArray(ids))

    def _flush(self) -> None:
        dirty = [e for e in self.entities.values() if e.dirty]
        if dirty:
            self._send(EV_UPDATE, b"".join(e.update_record() for e in dirty))
            for e in dirty:
                e.dirty.clear()

    def _start_timer(self) -> None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._timer = loop.call_later(float(self.rules["tick_seconds"]), self._on_timer)

    def _on_timer(self) -> None:
        self._timer = None
        if self.state == FINISH and self.published:
            return
        try:
            self.tick(self.clock())
        except Exception:
            log.exception("abyss %s tick failed", self.game_id)
        if self.room.actors or self.state < FINISH:
            self._start_timer()

    def on_create(self, actor, params):
        props = self.room.props
        try:
            self.level = max(1, int(props.get("n", 1)))
        except (TypeError, ValueError):
            self.level = 1
        zip_path = self.rules.get("map_zip") or str(maps.DEFAULT_MAP_ZIP)
        self.map = maps.load(str(props.get("map", "23")), zip_path)
        self.rounds = int(self.rules["rounds"]) + int(self.rules["rounds_per_10_floors"]) * ((self.level - 1) // 10)
        props.update({"a0": Byte(WAITING), "a1": float(self.rules["time_limit"]), "a2": 0, "a3": 0.0, "a4": False})
        self._admit(actor)
        self._start_timer()
        return None

    def on_join(self, actor, params):
        if self.state != WAITING:
            return Err.GAME_CLOSED
        self._admit(actor)
        return None

    def _admit(self, actor) -> None:
        self.fighters[actor.nr] = Fighter(self.avatar_of(actor), actor.nr)
        self.ready[actor.nr] = actor.props.get(READY_KEY) == 1

    def on_leave(self, actor) -> None:
        f = self.fighters.get(actor.nr)
        self.ready.pop(actor.nr, None)
        if f is None:
            return
        f.left = True
        if f.entity is not None:
            self._destroy(f.entity.id)
            f.entity = None
        if self.state == WAITING:
            del self.fighters[actor.nr]
            self._maybe_start()
        elif self.state < WAIT_RESULT and not self.room.actors:
            self._finish(False)

    def on_close(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def on_set_properties(self, actor, target_actor, props) -> bool:
        if target_actor and READY_KEY in props and int(target_actor) in self.ready:
            self.ready[int(target_actor)] = int(_num(props.get(READY_KEY))) == 1
        return bool(target_actor) or not any(k in ("a0", "a1", "a2", "a3", "a4") for k in props)

    def on_raise_event(self, actor, code, data, params) -> bool:
        if code > 22:
            return True
        f = self.fighters.get(actor.nr)
        if f is None or self.state >= WAIT_RESULT:
            return False
        if code == C_READY:
            self._spawn_player(actor, f)
        elif f.entity is None:
            return False
        elif f.dead_since is not None and (code != C_RESPAWN or self._expired(f, self.clock())):
            return False
        elif code == C_UPDATE and isinstance(data, (list, tuple)):
            if len(data) == 3 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in data):
                if not f.moved and tuple(data) != f.entity["pos"]:
                    log.info("abyss %s actor %d received movement", self.game_id, actor.nr)
                    f.moved = True
                f.entity.set(pos=tuple(map(float, data)))
        elif code == C_UPDATE and isinstance(data, (bytes, bytearray)):
            try:
                changes = parse_own_update(f.entity, data)
            except (KeyError, IndexError, ValueError):
                return False
            changes = {k: v for k, v in changes.items() if k in ("pos", "rot", "yaw", "bag")}
            f.entity.set(**changes)
        elif code == C_ATTACK and isinstance(data, (list, tuple)) and len(data) == 5:
            if all(isinstance(v, int) for v in data):
                monster_id, player_id, damage, _slow, armor_cut = data
                if player_id == f.entity.id:
                    self._hit_monster(f, monster_id, damage, armor_cut)
        elif code == C_HIT and isinstance(data, (list, tuple)):
            if len(data) >= 3:
                hp = _num(data[1], math.nan)
                if not math.isfinite(hp):
                    return False
                hp = max(0.0, hp)
                f.entity.set(hp=hp, totalHp=max(f.entity["totalHp"], hp), armor=int(_num(data[2])))
                if hp == 0:
                    self._down(f)
            elif len(data) == 2:
                self._hurt(f, _num(data[1]))
        elif code == C_HEAL:
            f.entity.set(hp=min(max(0.0, _num(data)), f.entity["totalHp"]))
        elif code == C_RESPAWN and f.dead_since is not None and isinstance(data, (list, tuple)) and data:
            hp = max(1.0, _num(data[0], 100.0))
            f.entity.set(hp=hp, totalHp=hp, armor=int(_num(data[1])) if len(data) > 1 else 0, status=NORMAL)
            f.dead_since = None
        elif code == EV_PICK_USE and type(data) is int:
            self._pick(actor, data)
        return False

    def _spawn_player(self, actor, f: Fighter) -> None:
        if f.entity is None:
            pts = (self.map.points(maps.SOLO_BIRTH) if self.map else []) or [(32, 8, 32)]
            idx = sorted(self.fighters).index(actor.nr) % len(pts)
            x, y, z = pts[idx]
            p = self.rules["player"]
            f.entity = self._new_entity(PLAYER, pos=(float(x), float(y), float(z)), hp=float(p["hp"]),
                                        totalHp=float(p["hp"]), lives=int(p["lives"]), team=1, actorId=actor.nr)
            self._announce(f.entity, exclude=actor.nr)
        self.broadcast(EV_PLAYER_INIT, f.entity.create_record(), [actor])
        others = [e for e in self.entities.values() if e is not f.entity]
        if others:
            self.broadcast(EV_CREATE, b"".join(e.create_record() for e in others), [actor])

    def _hurt(self, f: Fighter, damage: float) -> None:
        e = f.entity
        if e is None or e["status"] != NORMAL or damage <= 0:
            return
        hp = max(0.0, e["hp"] - damage)
        e.set(hp=hp)
        if hp <= 0:
            self._down(f)

    def _down(self, f: Fighter) -> None:
        e = f.entity
        e.set(status=WAIT_RESPAWN, lives=max(0, e["lives"] - 1))
        f.dead_since = self.clock()
        log.info("abyss %s actor %d down, lives=%d", self.game_id, f.actor_nr, e["lives"])

    def _expired(self, f: Fighter, now: float) -> bool:
        key = "final_respawn_seconds" if f.entity["lives"] == 0 else "all_dead_seconds"
        return f.dead_since is not None and now - f.dead_since >= float(self.rules[key])

    def _pick(self, actor, eid: int) -> None:
        prop = self.entities.get(eid)
        if prop is None or prop.type != PROP:
            return
        self._destroy(eid)
        self.broadcast(EV_PICK_USE, IntArray([int(prop["propId"]), int(prop["num"])]), [actor])
        log.info("abyss %s actor %d collected %s", self.game_id, actor.nr, "health" if prop["propId"] == 0 else "ammo")

    def _stat(self, name: str) -> float:
        base, growth = self.rules["monster"][name], self.rules["growth"].get(name, 0.0)
        return base * (1 + growth * (self.level - 1)) if name != "armor" else base + growth * (self.level - 1)

    def _wave(self) -> list[dict]:
        r = self.rules
        players = max(1, sum(1 for f in self.fighters.values() if not f.left))
        size = int(r["wave_size"] + r["wave_size_per_floor"] * (self.level - 1) +
                   r["wave_size_per_player"] * (players - 1) + self.round)
        unlocked = int(r["types_unlocked_start"] + r["types_per_floor"] * (self.level - 1))
        pool = list(r["types"])[:max(1, unlocked)]
        out = []
        for _ in range(size):
            attr = self.rng.choice(r["attributes"]) if self.rng.random() < r["attribute_chance"] else 0
            out.append({"type": self.rng.choice(pool), "attribute": attr, "size": 1, "scale_hp": 1.0, "scale_atk": 1.0})
        if self.round == self.rounds - 1:
            g = r["guard"]
            out.append({"type": int(g["type"]), "attribute": GUARD, "size": int(g["size"]),
                        "scale_hp": float(g["hp_scale"]), "scale_atk": float(g["attack_scale"]), "guard": True})
        return out

    def _spawn_monster(self, spec: dict) -> Entity:
        key = maps.SUPPLY_POINT if spec.get("guard") else maps.MONSTER_POINT
        pts = (self.map.points(key) or self.map.points(maps.MONSTER_POINT)) if self.map else []
        x, y, z = self.rng.choice(pts) if pts else (32, 8, 32)
        hp = max(1, int(self._stat("hp") * spec["scale_hp"]))
        m = self._new_entity(MONSTER, pos=(x + 0.5, float(y), z + 0.5), hp=hp, totalHp=hp,
                             armor=int(self._stat("armor")), attack=max(1, int(self._stat("attack") * spec["scale_atk"])),
                             attackFreq=float(self.rules["monster"]["attack_freq"]), speed=float(self._stat("speed")),
                             type=int(spec["type"]), size=int(spec["size"]), attribute=int(spec["attribute"]),
                             state=IDLE, targetID=-1, nextPos=(x + 0.5, float(y), z + 0.5))
        m.dirty.clear()
        self._announce(m)
        return m

    def _monsters(self) -> list[Entity]:
        return [e for e in self.entities.values() if e.type == MONSTER and e["state"] != DEAD]

    def _spawn_supply(self, at=None) -> None:
        if at is None:
            pts = self.map.points(maps.SUPPLY_POINT) if self.map else []
            if not pts:
                return
            x, y, z = self.rng.choice(pts)
            at = (x + 0.5, float(y), z + 0.5)
        p = self._new_entity(PROP, pos=at, propId=self.rng.choice([0, 1]), num=int(self.rules["supply_num"]))
        p.dirty.clear()
        self._announce(p)

    def _hit_monster(self, f: Fighter, eid: int, damage: int, armor_cut: int) -> None:
        m = self.entities.get(eid)
        if m is None or m.type != MONSTER or m["state"] == DEAD or damage <= 0 or self.state not in (IN_GAME, NEXT_ROUND):
            return
        dealt = min(m["hp"], damage)
        if not f.damage:
            log.info("abyss %s actor %d first hit: %d damage against %d HP", self.game_id, f.actor_nr, dealt, m["hp"])
        f.damage += dealt
        hp = m["hp"] - dealt
        if armor_cut > 0:
            m.set(armor=max(0, m["armor"] - armor_cut))
        if f.entity is not None:
            f.entity.set(damageOutput=f.damage)
        if hp > 0:
            m.set(hp=hp)
            return
        m.set(hp=0, state=DEAD, targetID=-1)
        f.kills += 1
        if f.kills == 1:
            log.info("abyss %s actor %d first kill", self.game_id, f.actor_nr)
        if f.entity is not None:
            f.entity.set(score=f.entity["score"] + int(self.rules["kill_score"]))
        self.corpses[m.id] = self.clock() + float(self.rules["corpse_seconds"])
        if self.rng.random() < float(self.rules["drop_chance"]):
            self._spawn_supply(m["pos"])

    def _ai(self, dt: float) -> None:
        targets = [f.entity for f in self.fighters.values() if f.entity is not None and f.entity["status"] == NORMAL
                   and not f.left]
        dist_atk = float(self.rules["monster"]["attack_distance"])
        for m in self._monsters():
            if not targets:
                m.set(state=IDLE, targetID=-1)
                continue
            mx, my, mz = m["pos"]
            t = min(targets, key=lambda e: (e["pos"][0] - mx) ** 2 + (e["pos"][2] - mz) ** 2)
            tx, ty, tz = t["pos"]
            dx, dz = tx - mx, tz - mz
            d = math.hypot(dx, dz)
            reach = dist_atk * max(1, m["size"])
            if d <= reach:
                m.set(state=ATTACK, targetID=t.id, nextPos=(tx, ty, tz))
                continue
            step = min(d - reach * 0.8, m["speed"] * dt)
            nx, nz = mx + dx / d * step, mz + dz / d * step
            ny = self._walk(nx, nz, my)
            if ny is None:
                for cx, cz in ((nx, mz), (mx, nz)):
                    ny = self._walk(cx, cz, my)
                    if ny is not None:
                        nx, nz = cx, cz
                        break
            if ny is None:
                nx, nz, ny = mx + dx / d * step, mz + dz / d * step, max(my, ty)
            m.set(state=TRACE, targetID=t.id, pos=(nx, ny, nz), nextPos=(tx, ty, tz))

    def _walk(self, x: float, z: float, y: float):
        if self.map is None:
            return y
        return self.map.stand_y(x, z, y)

    def _maybe_start(self) -> None:
        if self.state == WAITING and self.ready and all(self.ready.values()):
            self.state = COUNTDOWN
            self.deadline = self.clock() + float(self.rules["countdown_seconds"])
            self.room.props[Byte(GameProp.IS_OPEN)] = False
            if self.world is not None and hasattr(self.world, "room_changed"):
                self.world.room_changed(self.room)
            self._set_room({"a0": Byte(COUNTDOWN), "a1": self.time_left})

    def _begin_round(self, now: float, first: bool) -> None:
        delay = float(self.rules["first_wave_seconds" if first else "next_round_seconds"])
        self.deadline = now + delay
        self.pending = self._wave()
        self.state = IN_GAME if first else NEXT_ROUND
        self._set_room({"a0": Byte(self.state), "a2": self.round, "a3": delay, "a1": self.time_left})
        for _ in range(int(self.rules["supplies_per_round"])):
            self._spawn_supply()

    def _finish(self, win: bool) -> None:
        if self.state >= WAIT_RESULT:
            return
        self.win = win
        self.state = WAIT_RESULT
        self.deadline = self.clock() + float(self.rules["result_delay"])
        self.pending.clear()
        self._set_room({"a0": Byte(WAIT_RESULT), "a1": max(0.0, self.time_left)})
        self.entities.clear()
        self.corpses.clear()

    def tick(self, now: float) -> None:
        dt = max(0.0, now - self._last)
        self._last = now
        if self.state == WAITING:
            self._maybe_start()
        elif self.state == COUNTDOWN and now >= self.deadline:
            self._begin_round(now, first=True)
        elif self.state in (IN_GAME, NEXT_ROUND):
            self._play(now, dt)
        elif self.state == WAIT_RESULT and now >= self.deadline:
            self.state = FINISH
            self._set_room({"a0": Byte(FINISH), "a4": bool(self.win), "a1": max(0.0, self.time_left)})
            self._publish()
        self._flush()

    def _play(self, now: float, dt: float) -> None:
        self.time_left = max(0.0, self.time_left - dt)
        if self.time_left <= 0:
            return self._finish(False)
        live = [f for f in self.fighters.values() if not f.left and f.entity is not None]
        for f in live:
            if self._expired(f, now):
                f.entity.set(status=ELIMINATED)
        if live and all(f.entity["status"] == ELIMINATED for f in live):
            self._flush()
            return self._finish(False)
        if now - self._last_sync >= float(self.rules["time_sync_seconds"]):
            self._last_sync = now
            self._set_room({"a1": self.time_left, "a3": max(0.0, self.deadline - now)})
        for eid, at in list(self.corpses.items()):
            if now >= at:
                del self.corpses[eid]
                self._destroy(eid)
        if now < self.deadline:
            return
        if self.state == NEXT_ROUND:
            self.state = IN_GAME
            self._set_room({"a0": Byte(IN_GAME)})
        if self.pending and now >= self.next_spawn and len(self._monsters()) < int(self.rules["max_alive"]):
            self._spawn_monster(self.pending.pop(0))
            self.next_spawn = now + float(self.rules["spawn_interval"])
        self._ai(dt)
        if not self.pending and not self._monsters() and not self.corpses:
            if self.round + 1 >= self.rounds:
                self._finish(True)
            else:
                self.round += 1
                self._begin_round(now, first=False)

    def _publish(self) -> None:
        if self.published:
            return
        self.published = True
        players = {f.avatar: {"damage": round(f.damage, 1), "kills": f.kills, "left": f.left,
                              "score": f.entity["score"] if f.entity else f.kills * int(self.rules["kill_score"])}
                   for f in self.fighters.values() if f.avatar > 0}
        self.hub.publish({"game_id": self.game_id, "mode": "abyss", "level": self.level, "win": bool(self.win),
                          "seconds": round(float(self.rules["time_limit"]) - self.time_left, 1),
                          "rounds": self.round + int(bool(self.win)), "players": players})
        log.info("abyss %s floor %d %s", self.game_id, self.level, "cleared" if self.win else "failed")
