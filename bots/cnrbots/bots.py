from __future__ import annotations

import asyncio
import itertools
import logging
import math
import random
import struct
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from cnrserver.core import BOT_ID_BASE
from cnrserver.game.names import COMBOS
from cnrserver.photon import maps
from cnrserver.photon.codes import ActorProp, Ev, P
from cnrserver.photon.customtypes import Quaternion, Vector3
from cnrserver.photon.peer import server_time
from cnrserver.photon.protocol16 import Byte, EventData, Short

from . import botbrain, botloadout, botnav, bottactics

log = logging.getLogger("cnrbots.bots")

EV_RPC, EV_SERIALIZE, EV_INSTANTIATE = 200, 201, 202
DEATH_PLATFORM_EAST = (44.0, 13.0, 77.0, 80.0)
RPC_ARMOR_DATA_SYNC, RPC_CUSTOM, RPC_FIRE_STATUS_SYNC = 0, 3, 5
RPC_NAMES = {0: "ArmorDataSync", 3: "CustomRPC", 5: "FireStatusSync"}
MAX_VIEW_IDS = 1000
SCENE_VIEW_ID = 1
IDLE, WALK, DEAD = 1, 2, 3
ACTION_PROP = "w"
STAND, JUMP = 1, 6
FIRE_IDLE, FIRE_FIRE, FIRE_RELOAD = 1, 2, 3
COP, ROBBER = 2, 3
MELEE_TYPE, THROW_TYPE = 1, 8
VOID_DEPTH = 256.0

DEFAULTS: dict[str, Any] = {
    "enabled": False,
    "tick_seconds": 0.15,
    "fill_after_seconds": 0.0,
    "names": [],
    "levels": [1, 30],
    "skins": [48, 49, 50, 51, 52, 53],
    "weapons": [3, 10],
    "difficulty": "normal",
    "difficulties": {"normal": {"accuracy": 0.35, "damage_scale": 1.0, "headshot_chance": 0.1,
                                "reaction_seconds": 0.6, "shots_per_second": 6.0, "aim_seconds": 1.0,
                                "turn_degrees_per_second": 400.0, "burst": [3, 7], "burst_pause": [0.3, 0.8],
                                "magazine": 30, "reload_seconds": 2.0, "memory_seconds": 6.0,
                                "hunt_chance": 0.6, "tactics": 0.5, "retreat_hp": 0.35}},
    "mix": {},
    "roam": {"interior": 3.0, "choke": 1.5, "cover": 0.5, "high": 1.0, "long_range_high": 3.0,
             "building_chance": 0.5, "rooms_per_visit": 3, "hold_seconds": [1.5, 4.0], "search_seconds": 12.0, "spread_penalty": 2.0, "team_radius": 35.0},
    "weapon_ranges": {"1": [1.5, 2.5], "2": [12.0, 30.0], "3": [28.0, 60.0], "4": [5.0, 14.0],
                      "5": [16.0, 65.0], "6": [14.0, 40.0], "7": [10.0, 30.0], "default": [14.0, 40.0]},
    "tiers": False,
    "max_hp": 100,
    "move_points": 215.0,
    "strafe_speed": 1.0,
    "view_distance": 45.0,
    "fire_range": 40.0,
    "routes_per_tick": 1,
    "jump_height": 2.0,
    "eye_height": 1.7,
    "eye_forward": 0.3,
    "chest_height": 1.2,
    "look_ahead": 5.0,
    "pitch_degrees_per_second": 180.0,
    "switch_seconds": 0.5,
    "switch_stickiness": 1.15,
    "indoor_bonus": 1.25,
    "matchbattle": {"enabled": True, "team_size": 4},
}

_ids = itertools.count(1)


def pb_varint(n: int) -> bytes:
    n &= (1 << 64) - 1
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if not n:
            out.append(b)
            return bytes(out)
        out.append(b | 0x80)


def pb_int32(v) -> int:
    if isinstance(v, (bytes, bytearray)):
        return 0
    v &= (1 << 64) - 1
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >= 1 << 31 else v


def pb_fields(buf: bytes):
    i, n = 0, len(buf)
    while i < n:
        key, i = _read_varint(buf, i)
        num, wt = key >> 3, key & 7
        if wt == 0:
            v, i = _read_varint(buf, i)
        elif wt == 2:
            size, i = _read_varint(buf, i)
            if size > n - i:
                raise ValueError("truncated message")
            v, i = bytes(buf[i:i + size]), i + size
        elif wt == 5:
            v, i = bytes(buf[i:i + 4]), i + 4
        elif wt == 1:
            v, i = bytes(buf[i:i + 8]), i + 8
        else:
            raise ValueError(f"wire type {wt}")
        yield num, v


def _read_varint(buf: bytes, i: int) -> tuple[int, int]:
    shift = result = 0
    while i < len(buf) and shift < 70:
        b = buf[i]
        i += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, i
        shift += 7
    raise ValueError("invalid varint")


def _key(num: int, wt: int) -> bytes:
    return pb_varint(num << 3 | wt)


def _pb_int(num: int, v: int) -> bytes:
    return _key(num, 0) + pb_varint(int(v))


def _pb_bool(num: int, v: bool) -> bytes:
    return _key(num, 0) + (b"\x01" if v else b"\x00")


def _pb_float(num: int, v: float) -> bytes:
    return _key(num, 5) + struct.pack("<f", float(v))


def _pb_bytes(num: int, v: bytes) -> bytes:
    return _key(num, 2) + pb_varint(len(v)) + v


def encode_damage(attacker: int, damage: int, weapon_name: str, weapon_type: int, weapon_level: int = 1,
                  headshot: bool = False, arp: float = 0.0) -> bytes:
    return (_pb_int(1, attacker) + _pb_int(2, damage) + _pb_bytes(3, weapon_name.encode()) + _pb_int(4, weapon_type)
            + _pb_int(5, weapon_level) + _pb_bool(6, headshot) + _pb_float(7, arp) + _pb_bool(8, False)
            + _pb_bool(9, False) + _pb_bool(10, False) + _pb_float(11, 0.0) + _pb_bool(12, False))


def decode_damage(buf: bytes) -> dict:
    out = {"attacker": 0, "damage": 0, "weapon": "", "weapon_type": 0, "headshot": False}
    for num, v in pb_fields(buf):
        if num == 1:
            out["attacker"] = pb_int32(v)
        elif num == 2:
            out["damage"] = pb_int32(v)
        elif num == 3:
            out["weapon"] = bytes(v).decode("utf-8", "replace")
        elif num == 4:
            out["weapon_type"] = pb_int32(v)
        elif num == 5:
            out["weapon_level"] = pb_int32(v)
        elif num == 6:
            out["headshot"] = bool(v)
        elif num == 7 and isinstance(v, bytes) and len(v) == 4:
            out["arp"] = struct.unpack("<f", v)[0]
        elif num == 10:
            out["ignore_armor"] = bool(v)
        elif num == 11 and isinstance(v, bytes) and len(v) == 4:
            out["weakness"] = struct.unpack("<f", v)[0]
    return out


def encode_death(dead: int, killer: int, headshot: bool, hurts: list[tuple[int, int, bool]], weapon_name: str,
                 weapon_type: int, weapon_level: int = 1) -> bytes:
    out = bytearray(_pb_int(1, dead) + _pb_int(2, killer) + _pb_bool(3, headshot))
    for actor, hurt, assist in hurts:
        out += _pb_bytes(4, _pb_int(1, actor) + _pb_int(2, hurt) + _pb_bool(3, assist))
    out += (_pb_bytes(5, weapon_name.encode()) + _pb_int(6, weapon_type) + _pb_int(7, weapon_level)
            + _pb_int(8, 0) + _pb_bool(9, False) + _pb_int(10, -1))
    return bytes(out)


def decode_death(buf: bytes) -> dict:
    out = {"dead": 0, "killer": 0, "headshot": False, "hurts": []}
    for num, v in pb_fields(buf):
        if num == 1:
            out["dead"] = pb_int32(v)
        elif num == 2:
            out["killer"] = pb_int32(v)
        elif num == 3:
            out["headshot"] = bool(v)
        elif num == 4:
            h = {"id": 0, "hurt": 0, "assist": False}
            for n2, v2 in pb_fields(v):
                if n2 == 1:
                    h["id"] = pb_int32(v2)
                elif n2 == 2:
                    h["hurt"] = pb_int32(v2)
                elif n2 == 3:
                    h["assist"] = bool(v2)
            out["hurts"].append(h)
    return out


def encode_weapons(items: list[tuple[int, int]]) -> bytes:
    out = bytearray()
    for wid, level in items:
        out += _pb_bytes(1, _pb_int(1, wid) + _pb_int(2, level) + _pb_bool(3, True))
    return bytes(out)


class BotPeer:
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

    def __repr__(self) -> str:
        return f"<bot {self.user_id}>"


@dataclass
class Weapon:
    id: int
    name: str
    type: int
    power: float
    arp: float
    level: int = 1


@dataclass
class Bot:
    avatar_id: int
    name: str
    team: int
    level: int
    skin: str
    weapon: Weapon
    actor: Any = None
    hp: float = 100.0
    max_hp: int = 100
    alive: bool = False
    pos: tuple[float, float, float] = (0.0, 0.0, 0.0)
    yaw: float = 0.0
    pitch: float = 0.0
    status: int = IDLE
    firing: bool = False
    next_shot: float = 0.0
    protected_until: float = 0.0
    camera: tuple | None = None
    seen_at: dict = field(default_factory=dict)
    goal: tuple[float, float, float] | None = None
    goal_until: float = 0.0
    path: list = field(default_factory=list)
    path_goal: tuple[float, float, float] | None = None
    path_until: float = 0.0
    target: int | None = None
    aim_since: float = 0.0
    memory: tuple | None = None
    strafe_dir: int = 0
    strafe_until: float = 0.0
    ammo: int = 30
    reload_until: float = 0.0
    burst_left: int = 0
    burst_pause_until: float = 0.0
    kills: int = 0
    deaths: int = 0
    hurts: dict = field(default_factory=dict)
    instantiated: bool = False
    vy: float = 0.0
    stepped: bool = False
    tier: str = "normal"
    loadout: Any = None
    windex: int = 0
    stats: Any = None
    armor: int = 100
    shot_count: int = 0
    mags: dict = field(default_factory=dict)
    wstats: list = field(default_factory=list)
    switch_until: float = 0.0
    switched_at: float = -99.0
    look_yaw: float | None = None
    look_until: float = 0.0
    skill: dict = field(default_factory=dict)
    route: set = field(default_factory=set)
    via: Any = None
    cover: tuple | None = None
    retreated: bool = False
    dwell: int = 0
    hold_until: float = 0.0
    lost: tuple | None = None
    visited: deque = field(default_factory=lambda: deque(maxlen=4))
    roamed: dict = field(default_factory=lambda: {"roam": 0, "roam_roofed": 0, "buildings": set()})
    first_shot: dict = field(default_factory=dict)
    burst_shots: int = 0
    last_shot: float = -99.0
    brain: dict = field(default_factory=dict)
    brain_kind: str | None = None
    brain_on: bool = False
    target_d: float | None = None
    gaze: tuple | None = None
    jumping: bool = False
    next_hop: float = 0.0
    jump_at: float = 0.0
    hit_at: float = -99.0
    still_pos: tuple | None = None
    still_since: float = 0.0
    blocked_since: float | None = None
    escape: tuple | None = None
    bad_cover: tuple | None = None
    cs_since: float | None = None

    @property
    def nr(self) -> int:
        return self.actor.nr

    @property
    def view_id(self) -> int:
        return self.actor.nr * MAX_VIEW_IDS + 1


@dataclass
class Human:
    nr: int
    protected_until: float = field(default=0.0, kw_only=True)
    pos: tuple[float, float, float] | None = None
    team: int = 0
    status: int = IDLE
    hp: int = 100
    speed: float = 0.0
    seen: float = 0.0


class BotManager:
    def __init__(self, room, cfg: dict, *, rng: random.Random | None = None,
                 clock: Callable[[], float] | None = None, catalog: Callable[[int], Weapon | None] | None = None):
        self.room = room
        self.cfg = {**DEFAULTS, **cfg}
        self.rng = rng or random.Random()
        self.clock = clock or (lambda: asyncio.get_event_loop().time())
        self.catalog = catalog or weapon_from_catalog
        self.bots: dict[int, Bot] = {}
        self.humans: dict[int, Human] = {}
        self.active = False
        self.scene_view = SCENE_VIEW_ID
        self.map: maps.VoxelMap | None = None
        self.nav: botnav.Navigator | None = None
        self.walker: botnav.Walker | None = None
        self._plans = 1
        self.on_kill: Callable[[Bot | int, Bot | int, bool, dict], None] | None = None
        self._timer: asyncio.TimerHandle | None = None
        self._last = None
        diff = self.cfg["difficulties"].get(self.cfg["difficulty"]) or {}
        self.skill = {**DEFAULTS["difficulties"]["normal"], **diff}
        self.brain = botbrain.Brain(self, self.cfg.get("brain_config"))
        self.tiers: dict | None = None
        if self.cfg.get("tiers"):
            t = self.cfg["tiers"]
            self.tiers = t if isinstance(t, dict) and "tiers" in t else botloadout.load_config()

    def load_map(self, name: str) -> None:
        zip_path = self.cfg.get("map_zip") or str(maps.DEFAULT_MAP_ZIP)
        self.map = maps.load(str(name), zip_path) if name else None
        self.nav = botnav.for_map(self.map, up=float(self.cfg.get("jump_height", botnav.JUMP))) if self.map else None
        self.walker = self.nav.walker if self.nav else None
        if self.nav:
            self.nav.info
        if self.cfg.get("brain", "utility") != "legacy":
            self.brain.load_map(self.nav, wait=bool(self.cfg.get("brain_wait", False)))

    def new_id(self) -> int:
        return BOT_ID_BASE + next(_ids)

    def add(self, team: int, avatar_id: int | None = None, difficulty: str | None = None) -> Bot:
        avatar_id = avatar_id or self.new_id()
        names = list(self.cfg.get("names") or [])
        used = {b.name for b in self.bots.values()}
        free = [n for n in names if n not in used]
        if free:
            name = self.rng.choice(free)
        else:
            name = self.rng.choice(COMBOS)
            while name in used:
                name = self.rng.choice(COMBOS)
        lo, hi = (list(self.cfg["levels"]) + [1, 1])[:2]
        weapon = None
        for wid in self.rng.sample(list(self.cfg["weapons"]), len(self.cfg["weapons"])):
            weapon = self.catalog(int(wid))
            if weapon:
                break
        weapon = weapon or Weapon(3, "AK47", 5, 23.0, 77.0)
        skin = self.rng.choice(list(self.cfg["skins"]) or [48])
        bot = Bot(avatar_id, name, team, self.rng.randint(int(lo), int(hi)), f"Skin_{skin}", weapon,
                  max_hp=int(self.cfg["max_hp"]))
        bot.tier = self.pick_difficulty(difficulty)
        bot.skill = self.skill if bot.tier == self.cfg["difficulty"] else \
            {**DEFAULTS["difficulties"]["normal"], **(self.cfg["difficulties"].get(bot.tier) or {})}
        bot.hp = float(bot.max_hp)
        props = {Byte(ActorProp.PLAYER_NAME): name, "a": bot.level, "x": Byte(team), "e": Short(0),
                 "f": Short(0), "9": Short(bot.max_hp), "d": Byte(0), "w": Short(1)}
        if self.tiers:
            self._equip(bot)
            props = botloadout.player_props(bot.loadout, name, team, bot.max_hp, Byte(ActorProp.PLAYER_NAME))
            props["d"] = Byte(bot.windex)
        actor = self.room.add_virtual_actor(props, str(avatar_id), BotPeer(str(avatar_id)))
        bot.actor = actor
        self.bots[actor.nr] = bot
        self.room.send(self._humans(), self.room.join_event(actor))
        log.info("room %s: bot %s %r (actor %s, %s, level %s) joins as %s with %s", self.room.name, avatar_id, name,
                 actor.nr, bot.tier, bot.level, "cop" if team == COP else "robber", bot.weapon.name)
        return bot

    def _equip(self, bot: Bot) -> None:
        gear = self.cfg.get("gear")
        lo = botloadout.build_loadout(gear or bot.tier, self.rng, self.tiers)
        if gear and gear != bot.tier:
            lo.skill = botloadout.build_loadout(bot.tier, self.rng, self.tiers).skill
        bot.loadout, bot.level, bot.skin = lo, lo.level, f"Skin_{lo.skin}"
        bot.armor = botloadout.armor_value(lo)
        sk = {**DEFAULTS["difficulties"]["normal"], **(self.cfg["difficulties"].get(bot.tier) or {})}
        sk.update({k: (list(v) if isinstance(v, tuple) else v) for k, v in vars(lo.skill).items()})
        bot.skill = sk
        bot.wstats = [botloadout.stats(lo, w) for w in lo.weapons]
        bot.mags = {i: max(1, st.clip) for i, st in enumerate(bot.wstats)}
        self._wield(bot, self._main_gun(bot), announce=False)

    def _main_gun(self, bot: Bot) -> int:
        guns = [i for i, w in enumerate(bot.loadout.weapons) if w.type not in (MELEE_TYPE, THROW_TYPE)]
        return guns[0] if guns else 0

    def _wield(self, bot: Bot, index: int, now: float | None = None, announce: bool = True) -> None:
        lo = bot.loadout
        if bot.stats is not None and bot.windex in bot.mags:
            bot.mags[bot.windex] = bot.ammo
        bot.windex = index
        w = lo.weapons[index]
        st = bot.stats = botloadout.stats(lo, w)
        bot.weapon = Weapon(w.id, w.name, w.type, float(st.power), float(st.arp), w.level)
        bot.skill.update(magazine=max(1, st.clip), reload_seconds=st.reload_seconds,
                         shots_per_second=1.0 / max(0.02, st.shot_interval), damage_scale=1.0)
        bot.ammo = bot.mags.get(index, max(1, st.clip))
        bot.burst_left, bot.shot_count, bot.reload_until = 0, 0, 0.0
        if announce:
            now = self.clock() if now is None else now
            self._stop_firing(bot, now)
            bot.switch_until = now + float(self.cfg.get("switch_seconds", 0.5))
            bot.switched_at = now
            self._set_props(bot, {"d": Byte(index)})

    def _indoors(self, pos) -> bool:
        if not self.nav or not pos:
            return False
        info = self.nav.info
        i = info.at(pos)
        return bool(i is not None and info.roofed[i])

    def _weapon_score(self, bot: Bot, i: int, distance: float, indoors: bool, enemies: int) -> float:
        w = bot.loadout.weapons[i]
        st = bot.wstats[i] if i < len(bot.wstats) else botloadout.stats(bot.loadout, w)
        table = self.cfg.get("weapon_ranges") or {}
        _, reach = table.get(str(w.type)) or table.get("default") or [16.0, 40.0]
        score = botloadout.expected_dps(st, distance, float(bot.skill.get("headshot_chance", 0.1)))
        if distance > float(reach):
            score *= 0.2
        if indoors and (w.role == "indoor" or w.type == 7):
            score *= float(self.cfg.get("indoor_bonus", 1.25))
        if enemies > 1:
            score *= 1.0 + 0.05 * (enemies - 1) * min(2.0, st.clip / 40.0)
        ammo = bot.ammo if i == bot.windex else bot.mags.get(i, 1)
        if ammo <= 0:
            score *= 0.1
        if i == bot.windex:
            score *= float(self.cfg.get("switch_stickiness", 1.15))
        return score

    def _fastest(self, bot: Bot) -> int:
        n = len(bot.loadout.weapons)
        return max(range(n), key=lambda i: (round(self._run_speed(bot, i), 6), i == bot.windex,
                                            bot.loadout.weapons[i].type == MELEE_TYPE))

    def _pick_weapon(self, bot: Bot, distance: float | None, now: float, enemies: int = 1) -> None:
        if not bot.loadout or len(bot.loadout.weapons) < 2:
            return
        ws = bot.loadout.weapons
        holding_gun = ws[bot.windex].type not in (MELEE_TYPE, THROW_TYPE)
        if now - bot.switched_at < 1.5 and (holding_gun or distance is None or distance <= 3.0):
            return
        melee = [i for i, w in enumerate(ws) if w.type == MELEE_TYPE]
        guns = [i for i, w in enumerate(ws) if w.type not in (MELEE_TYPE, THROW_TYPE)]
        want = bot.windex
        if distance is None:
            if bot.skill.get("roam_melee"):
                want = self._fastest(bot)
            elif not holding_gun and guns:
                want = self._main_gun(bot)
        else:
            skilled = float(bot.skill.get("tactics", 0.5)) >= 0.5
            if melee and distance <= 2.2 and skilled:
                want = melee[0]
            elif guns and (skilled or not holding_gun):
                indoors = self._indoors(bot.pos)
                want = max(guns, key=lambda i: self._weapon_score(bot, i, distance, indoors, enemies))
        if want != bot.windex:
            self._wield(bot, want, now)

    def pick_difficulty(self, name: str | None = None) -> str:
        if self.tiers:
            name = str(name or self.cfg.get("difficulty") or "random")
            return botloadout.pick_tier(self.tiers, self.rng, None if name == "random" else name,
                                        self.cfg.get("mix") or None)
        diffs = self.cfg["difficulties"]
        name = str(name or self.cfg.get("difficulty") or "normal")
        if name != "random":
            return name if name in diffs else "normal"
        mix = {k: float(v) for k, v in (self.cfg.get("mix") or {}).items() if k in diffs and float(v) > 0}
        mix = mix or {k: 1.0 for k in diffs}
        names = sorted(mix)
        return self.rng.choices(names, [mix[k] for k in names])[0]

    def remove(self, bot: Bot) -> None:
        self.bots.pop(bot.nr, None)
        new_master = self.room.remove_actor(bot.nr)
        humans = self._humans()
        if humans:
            self.room.send(humans, self.room.leave_event(bot.nr, new_master))

    def remove_all(self) -> None:
        for bot in list(self.bots.values()):
            self.remove(bot)
        self.stop()

    def is_bot(self, actor) -> bool:
        return getattr(actor, "virtual", False)

    def _humans(self) -> list:
        return [a for a in self.room.actors.values() if not getattr(a, "virtual", False)]

    def start(self) -> None:
        if self._timer is not None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._timer = loop.call_later(float(self.cfg["tick_seconds"]), self._on_timer)

    def stop(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _on_timer(self) -> None:
        self._timer = None
        try:
            self.tick()
        except Exception:
            log.exception("room %s: bot tick failed", self.room.name)
        if self.bots and self._humans():
            self.start()

    def _event(self, bot: Bot, code: int, data, receivers=None, reliable: bool = True) -> None:
        actors = self._humans() if receivers is None else receivers
        if actors:
            self.room.send(actors, EventData(code, {P.DATA: data, P.ACTOR_NR: bot.nr}), reliable)

    def _rpc(self, bot: Bot, view_id: int, index: int, args: list, receivers=None) -> None:
        self._event(bot, EV_RPC, {Byte(0): view_id, Byte(2): server_time(), Byte(5): Byte(index), Byte(4): args},
                    receivers)

    def _custom_rpc(self, bot: Bot, method: str, args: list, receivers=None) -> None:
        self._rpc(bot, self.scene_view, RPC_CUSTOM, [method, *args], receivers)

    def _set_props(self, bot: Bot, props: dict) -> None:
        self.room.set_actor_props(bot.nr, props, None)
        self.room.send(self._humans(), EventData(Ev.PROPERTIES_CHANGED,
                                                 {P.TARGET_ACTOR_NR: bot.nr, P.PROPERTIES: props, P.ACTOR_NR: bot.nr}))

    def instantiate(self, bot: Bot) -> None:
        from cnrserver.photon.rooms import CachedEvent
        data = botloadout.instantiate_data(bot.loadout) if bot.loadout else \
            [bot.skin, None, encode_weapons([(bot.weapon.id, 1)]), 0, 1, b""]
        ev = {Byte(0): "NewPlayer", Byte(5): data, Byte(6): server_time(), Byte(7): bot.view_id}
        self.room.cache.append(CachedEvent(EV_INSTANTIATE, bot.nr, ev, None))
        self._event(bot, EV_INSTANTIATE, ev)
        bot.instantiated = True

    def serialize(self, bot: Bot, receivers=None) -> None:
        x, y, z = bot.pos
        half = bot.yaw / 2
        values = [bot.view_id, False, None, Vector3(x, y + maps.SKIN, z), Quaternion(0.0, math.sin(half), 0.0, math.cos(half)),
                  float(bot.pitch), Byte(max(0, min(255, round(bot.hp)))), Byte(DEAD if not bot.alive else bot.status),
                  Byte(bot.team)]
        self._event(bot, EV_SERIALIZE, {Byte(0): server_time(), Byte(1): Short(0), Short(10): values},
                    receivers, reliable=False)

    def spawn_points(self, team: int) -> list[tuple[float, float, float]]:
        if self.map:
            pts = self.map.points(maps.TEAM_A_BIRTH if team == COP else maps.TEAM_B_BIRTH)
            if pts:
                return [(float(x), float(y), float(z)) for x, y, z in pts]
        return [(8.0 + 4 * i, 8.0, 8.0 if team == COP else 56.0) for i in range(6)]

    def respawn_all(self) -> None:
        self.brain.reset_round()
        used: dict[int, int] = {}
        for bot in self.bots.values():
            pts = self.spawn_points(bot.team)
            i = used.get(bot.team, self.rng.randrange(len(pts)))
            used[bot.team] = i + 1
            x, y, z = pts[i % len(pts)]
            bot.pos = self.walker.spawn(x, y, z) if self.walker else (x, y, z)
            bot.vy = 0.0
            bot.hp = float(bot.max_hp)
            bot.alive = True
            bot.status = IDLE
            bot.hurts.clear()
            bot.seen_at.clear()
            self._reset_mind(bot)
            self._face_spawn(bot)
            if not bot.instantiated:
                self.instantiate(bot)
            self.serialize(bot)

    def protect_spawn(self, bot):
        bot.protected_until = self.clock() + 2.0
        self._set_props(bot, {"c": True})

    def respawn(self, bot: Bot) -> None:
        camera = bot.camera
        pts = self.spawn_points(bot.team)
        x, y, z = pts[self.rng.randrange(len(pts))]
        bot.pos = self.walker.spawn(x, y, z) if self.walker else (x, y, z)
        bot.vy = 0.0
        bot.hp, bot.alive, bot.status = float(bot.max_hp), True, IDLE
        bot.hurts.clear()
        bot.seen_at.clear()
        self._reset_mind(bot)
        self._face_spawn(bot)
        self.protect_spawn(bot)
        if camera:
            key, _, last, observed = camera
            age = max(0.0, self.clock() - observed)
            belief = self.brain.beliefs.get(bot.team)
            if belief is not None and age < 5.0:
                belief.p.setdefault(key, belief.base.copy())
                belief.observe(key, last, 1.5 + 7.5 * age, 0.95)
                log.info("Death camera actor %s last saw %s at %s %.2fs ago", bot.nr, key, last, age)
        log.info("Respawn actor %s at %s yaw %.1f", bot.nr, bot.pos, math.degrees(bot.yaw))
        self.serialize(bot)

    def _face_spawn(self, bot: Bot) -> None:
        bot.yaw = self._threat_heading(bot, self.clock()) or 0.0
        bot.pitch = 0.0
        bot.brain["spawn_face_until"] = self.clock() + 1.0

    def _reset_mind(self, bot: Bot) -> None:
        bot.camera = None
        bot.gaze = None
        bot.pitch = 0.0
        bot.next_shot = bot.switch_until = 0.0
        bot.goal = bot.path_goal = bot.target = bot.memory = bot.via = bot.cover = bot.lost = None
        bot.hold_until, bot.dwell = 0.0, 0
        bot.shot_count = 0
        bot.look_yaw = None
        if bot.jumping:
            self._land(bot)
        bot.escape = bot.still_pos = bot.blocked_since = bot.bad_cover = bot.cs_since = bot.target_d = None
        bot.brain = {}
        bot.hit_at = -99.0
        if bot.loadout:
            bot.armor = botloadout.armor_value(bot.loadout)
            bot.mags = {i: max(1, botloadout.stats(bot.loadout, w).clip) for i, w in enumerate(bot.loadout.weapons)}
            bot.stats = None
            self._wield(bot, self._main_gun(bot), announce=bot.windex != self._main_gun(bot) and bot.instantiated)
        bot.path = []
        bot.route = set()
        bot.retreated = False
        bot.first_shot.clear()
        bot.burst_shots = 0
        bot.ammo = int(bot.skill.get("magazine", 30))
        bot.burst_left = 0
        bot.reload_until = bot.burst_pause_until = 0.0

    def set_active(self, active: bool) -> None:
        self.active = active
        if not active:
            for bot in self.bots.values():
                self._stop_firing(bot)
                if bot.alive:
                    bot.status = IDLE
                    bot.vy = 0.0
                    if bot.jumping:
                        self._land(bot)

    def on_event(self, actor, code: int, data, params: dict) -> None:
        if code == EV_SERIALIZE and isinstance(data, dict):
            self._read_serialize(actor, data)
        elif code == EV_RPC and isinstance(data, dict):
            self._read_rpc(actor, data, params)

    def on_leave(self, actor) -> None:
        self.humans.pop(actor.nr, None)

    def _read_serialize(self, actor, data: dict) -> None:
        for key, values in data.items():
            if int(key) < 10 or not isinstance(values, (list, tuple)) or len(values) < 9:
                continue
            if not isinstance(values[3], Vector3):
                continue
            h = self.humans.setdefault(actor.nr, Human(actor.nr))
            p = values[3]
            now = self.clock()
            if h.status == DEAD and values[7] != DEAD and values[6]:
                h.protected_until = now + 2.0
            if h.pos is not None and now > h.seen:
                h.speed = math.dist(h.pos[::2], (p.x, p.z)) / max(0.05, now - h.seen)
            h.pos, h.seen = (p.x, p.y - maps.SKIN, p.z), now
            h.hp, h.status, h.team = int(values[6] or 0), int(values[7] or 0), int(values[8] or 0)

    def _read_rpc(self, actor, data: dict, params: dict) -> None:
        index = data.get(5)
        method = RPC_NAMES.get(int(index)) if index is not None else data.get(3)
        args = data.get(4) or []
        view = int(data.get(0) or 0)
        if method == "CustomRPC" and args:
            if view and view < MAX_VIEW_IDS:
                self.scene_view = view
            name = args[0]
            targets = params.get(P.ACTOR_LIST)
            if name == "PlayerDamageStrOnline" and len(args) > 1 and isinstance(args[1], (bytes, bytearray)):
                for nr in (targets or []):
                    bot = self.bots.get(int(nr))
                    if bot:
                        self.damage_bot(bot, actor.nr, decode_damage(bytes(args[1])))
            elif name == "AddOneKill" and len(args) > 1 and isinstance(args[1], (bytes, bytearray)):
                death = decode_death(bytes(args[1]))
                killer = self.bots.get(death["killer"])
                if killer and death["dead"] not in self.bots:
                    killer.kills += 1
                    self._set_props(killer, {"e": Short(killer.kills)})
                h = self.humans.get(death["dead"])
                if h:
                    h.status = DEAD
                    if h.team in (COP, ROBBER):
                        self._enemy_down(COP if h.team == ROBBER else ROBBER, h.nr)
        elif method == "FireStatusSync" and args and args[0] == FIRE_FIRE:
            h = self.humans.get(actor.nr)
            if h and h.pos:
                self._noise(h.team, actor.nr, h.pos, self.clock())
        elif method == "ArmorDataSync" and len(args) >= 1 and args[0] is True:
            bot = self.bots.get(view // MAX_VIEW_IDS)
            if bot:
                data = botloadout.armor_model_data(bot.loadout) if bot.loadout else botloadout.merge_bytes([b"\x00"])
                self._rpc(bot, bot.view_id, RPC_ARMOR_DATA_SYNC, [False, data], [actor])

    def protected(self, who, now: float) -> bool:
        if isinstance(who, Human):
            actor = self.room.actors.get(who.nr)
            if actor and "c" in actor.props:
                return bool(actor.props["c"])
        return now < getattr(who, "protected_until", 0.0)

    def damage_bot(self, bot: Bot, attacker: int, dmg: dict) -> None:
        if not bot.alive or not self.active or self.protected(bot, self.clock()):
            return
        amount = max(0, int(dmg.get("damage", 0)))
        attacker_bot = self.bots.get(attacker)
        if attacker_bot and attacker_bot.team == bot.team:
            return
        h = self.humans.get(attacker)
        if h and h.team == bot.team:
            return
        if bot.loadout:
            inc = botloadout.incoming(bot.loadout, amount, float(dmg.get("arp", 0.0)), int(dmg.get("weapon_type", 0)),
                                      armor=bot.armor, hp=max(1, int(bot.hp)), max_hp=bot.max_hp, held=bot.windex,
                                      shooting=bot.firing, weakness=float(dmg.get("weakness", 0.0)),
                                      ignore_armor=bool(dmg.get("ignore_armor")))
            amount, bot.armor = inc.damage, inc.armor
        bot.hp -= amount
        bot.hurts[attacker] = bot.hurts.get(attacker, 0) + amount
        if bot.hp <= 0:
            self.kill(bot, attacker, bool(dmg.get("headshot")), dmg.get("weapon") or "",
                      int(dmg.get("weapon_type") or 0), int(dmg.get("weapon_level", 1)))
        else:
            src = self.bots.get(attacker) or self.humans.get(attacker)
            if src and src.pos and bot.target is None:
                bot.memory = (src.pos, self.clock())
                bot.path = []
            now = self.clock()
            if src and src.pos:
                self.brain.shot_at(bot.team, attacker, src.pos, bot.pos, now)
            bot.hit_at = now
            if bot.cover is not None:
                bot.bad_cover = (bot.cover[0], now + 4.0)
                bot.cover = None
            bot.brain.pop("goal", None)
            bot.brain["next"] = 0.0

    def kill(self, bot: Bot, killer: int, headshot: bool, weapon_name: str, weapon_type: int,
             weapon_level: int = 1) -> None:
        bot.alive = False
        bot.hp = 0
        bot.status = DEAD
        bot.deaths += 1
        self._stop_firing(bot)
        hurts = [(a, d, a != killer) for a, d in bot.hurts.items()]
        payload = encode_death(bot.nr, killer, headshot, hurts, weapon_name, weapon_type, weapon_level)
        self._custom_rpc(bot, "AddOneKill", [payload])
        self._set_props(bot, {"f": Short(bot.deaths)})
        self.serialize(bot)
        k = self.bots.get(killer)
        if k:
            k.kills += 1
            self._set_props(k, {"e": Short(k.kills)})
        src = k or self.humans.get(killer)
        if src is not None and getattr(src, "pos", None):
            now = self.clock()
            if killer != bot.nr:
                bot.camera = (killer, now + 5.0, src.pos, now)
            self.brain.shot_at(bot.team, killer, src.pos, bot.pos, now)
            self.brain.died(bot, src.pos, not isinstance(src, Bot))
        if bot.team in (COP, ROBBER):
            self._enemy_down(COP if bot.team == ROBBER else ROBBER, bot.nr)
        if self.on_kill:
            self.on_kill(k or killer, bot, headshot, dict(bot.hurts))

    def tick(self, now: float | None = None) -> None:
        now = self.clock() if now is None else now
        dt = 0.0 if self._last is None else max(0.0, min(1.0, now - self._last))
        self._last = now
        self._plans = int(self.cfg.get("routes_per_tick", 1))
        self._now = now
        if self.active and self.bots:
            self.brain.update(now, dt)
        for bot in list(self.bots.values()):
            if bot.protected_until and now >= bot.protected_until:
                bot.protected_until = 0.0
                self._set_props(bot, {"c": False})
            if not bot.alive and bot.camera:
                key, end, _, _ = bot.camera
                src = self.bots.get(key) or self.humans.get(key)
                if not src or src.status == DEAD:
                    bot.camera = None
                elif now <= end and src.pos is not None:
                    bot.camera = (key, end, src.pos, now)
            bot.stepped = False
            bot.gaze = None
            if bot.alive and self.active:
                self._escape_step(bot, now, dt)
                self._think(bot, now, dt)
                self._look(bot, dt)
                self._watchdog(bot, now)
            if bot.alive and not bot.stepped and (self.active or bot.jumping):
                self._fall(bot, dt)
            if bot.jumping and ((bot.vy == 0.0 and now - bot.jump_at >= 0.35) or not bot.alive):
                self._land(bot)
            if bot.instantiated:
                self.serialize(bot)

    def _enemies(self, bot: Bot) -> list[tuple[int, tuple[float, float, float], Any]]:
        out = []
        for h in self.humans.values():
            if h.pos and h.status != DEAD and h.team and h.team != bot.team and h.nr in self.room.actors:
                out.append((h.nr, h.pos, h))
        for b in self.bots.values():
            if b.alive and b.team != bot.team:
                out.append((b.nr, b.pos, b))
        return out

    def line_of_sight(self, a: tuple[float, float, float], b: tuple[float, float, float]) -> bool:
        if not self.map:
            return True
        eye = float(self.cfg["eye_height"])
        ax, ay, az = a[0], a[1] + eye, a[2]
        bx, by, bz = b[0], b[1] + eye, b[2]
        dist = math.dist((ax, ay, az), (bx, by, bz))
        steps = max(1, int(dist / 0.25))
        solid = self.map.point_solid
        for i in range(1, steps):
            t = i / steps
            if solid(ax + (bx - ax) * t, ay + (by - ay) * t, az + (bz - az) * t):
                return False
        return True

    BODY_POINTS = ((1.75, 0.0), (1.55, 0.0), (1.25, 0.0), (0.85, 0.0), (0.4, 0.0), (1.25, 0.32), (1.25, -0.32))
    HEAD_POINTS = 2

    def _ray_clear(self, ax, ay, az, bx, by, bz) -> bool:
        dist = math.dist((ax, ay, az), (bx, by, bz))
        steps = max(1, int(dist / 0.2))
        solid = self.map.point_solid
        for i in range(1, steps):
            t = i / steps
            if solid(ax + (bx - ax) * t, ay + (by - ay) * t, az + (bz - az) * t):
                return False
        return True

    def _sees(self, a, b, first: bool) -> tuple[int, bool]:
        dx, dz = b[0] - a[0], b[2] - a[2]
        n = math.hypot(dx, dz) or 1.0
        ux, uz = dx / n, dz / n
        fwd, eye = float(self.cfg.get("eye_forward", 0.3)), float(self.cfg["eye_height"])
        ax, ay, az = a[0] + ux * fwd, a[1] + eye, a[2] + uz * fwd
        seen, head = 0, False
        for i, (h, side) in enumerate(self.BODY_POINTS):
            if self._ray_clear(ax, ay, az, b[0] - uz * side, b[1] + h, b[2] + ux * side):
                seen += 1
                head = head or i < self.HEAD_POINTS
                if first:
                    break
        return seen, head

    def exposure(self, a: tuple[float, float, float], b: tuple[float, float, float],
                 first: bool = False) -> tuple[float, bool]:
        if not self.map:
            return 1.0, True
        total = len(self.BODY_POINTS)
        seen, head = self._sees(a, b, first)
        if seen and first:
            return seen / total, head
        back, back_head = self._sees(b, a, first)
        if back:
            seen, head = max(seen, back), True
        return seen / total, head

    def _ranges(self, bot: Bot) -> tuple[float, float]:
        table = self.cfg.get("weapon_ranges") or {}
        pref, reach = table.get(str(bot.weapon.type)) or table.get("default") or [16.0, 40.0]
        return float(pref), min(float(reach), float(bot.skill.get("fire_range") or self.cfg["fire_range"]))

    def uses_brain(self, bot: Bot) -> bool:
        kind = bot.brain_kind or self.cfg.get("brain", "utility")
        return kind != "legacy" and self.brain.ready() and bool(self.brain.beliefs)

    def _think(self, bot: Bot, now: float, dt: float) -> None:
        if self.cfg.get("half_match") and bot.pos[0] < self.cfg["arena"][0]:
            if "entry" not in bot.brain:
                edge = self.cfg["arena"][0]
                model = self.brain.model
                bot.brain["entry"] = (min((tuple(p) for p in model.pos if p[0] >= edge + 2),
                                          key=lambda p: math.dist(p, bot.pos))
                                      if model is not None else (edge + 2, *bot.pos[1:]))
            self._go(bot, bot.brain["entry"], now, dt)
            return
        bot.brain_on = self.uses_brain(bot)
        if bot.brain_on:
            self.brain.think(bot, now, dt)
            return
        sk = bot.skill
        tactics = float(sk.get("tactics", 0.5))
        enemies = self._enemies(bot)
        visible = []
        for key, pos, who in enemies:
            d = math.dist(bot.pos, pos)
            if d <= float(self.cfg["view_distance"]) and self.exposure(bot.pos, pos, first=True)[0] > 0:
                visible.append((d, key, pos, who))
            else:
                bot.seen_at.pop(key, None)
        target = None
        if visible:
            visible.sort(key=lambda v: (self.protected(v[3], now), v[0] * (0.6 if v[1] == bot.target else 1.0)))
            target = visible[0]
            if target[1] != bot.target:
                bot.target, bot.aim_since = target[1], self._acquire_time(bot, target[2], now)
        else:
            bot.target = None

        if target:
            d, key, pos, who = target
            if bot.memory is None or now - bot.memory[1] > 1.0:
                self._call_out(bot, pos, now)
            bot.memory, bot.via, bot.lost = (pos, now), None, None
            bot.look_yaw = None
            self._pick_weapon(bot, d, now, enemies=len(visible))
            want = math.atan2(pos[0] - bot.pos[0], pos[2] - bot.pos[2])
            self._turn(bot, want, dt)
            bot.pitch = self._pitch_to(bot, pos)
            pref, reach = self._ranges(bot)
            if bot.cover is None:
                hurt = bot.hp < bot.max_hp * float(sk.get("retreat_hp", 0.35)) and not bot.retreated
                reloading = now < bot.reload_until
                if (hurt or reloading) and pref > 3 and self.rng.random() < tactics:
                    spot = self._find_cover(bot, pos, 7.0 if hurt else 4.0)
                    if spot:
                        stay = self.rng.uniform(2.5, 4.5) if hurt else bot.reload_until - now + 0.2
                        bot.cover = (spot, now + stay)
                        bot.retreated = bot.retreated or hurt
            if bot.cover and now < bot.cover[1]:
                self._go(bot, bot.cover[0], now, dt)
            else:
                bot.cover = None
                if d > pref * 1.25:
                    self._go(bot, pos, now, dt)
                elif d < pref * 0.6 and pref > 3:
                    away = (bot.pos[0] - (pos[0] - bot.pos[0]), bot.pos[1], bot.pos[2] - (pos[2] - bot.pos[2]))
                    if not self._step(bot, away, dt, float(self.cfg.get("strafe_speed", 1.0)), face=False):
                        self._strafe(bot, want, now, dt)
                else:
                    self._strafe(bot, want, now, dt)
            first = bot.seen_at.setdefault(key, now)
            aimed = abs(_angle(want - bot.yaw)) < math.radians(12)
            if not self.protected(who, now) and d <= reach and aimed and now >= bot.switch_until and now - first >= float(sk["reaction_seconds"]):
                self._shoot(bot, key, who, d, now)
            else:
                self._stop_firing(bot, now)
            return

        self._stop_firing(bot, now)
        if bot.cover and now < bot.cover[1]:
            self._go(bot, bot.cover[0], now, dt)
            return
        bot.cover = None
        memory_s = float(sk.get("memory_seconds", 6.0))
        if bot.memory and now - bot.memory[1] < memory_s:
            spot = bot.memory[0]
            self._pick_weapon(bot, None, now)
            if bot.via is None and self.nav and self.rng.random() < tactics * 0.5:
                bot.via = self._flank_point(bot, spot) or False
            if bot.via:
                self._go(bot, bot.via, now, dt)
                if math.dist(bot.pos[::2], bot.via[::2]) < 1.5:
                    bot.via = False
            else:
                self._go(bot, spot, now, dt)
            if math.dist(bot.pos, spot) < 30.0:
                bot.gaze = spot
            if math.dist(bot.pos[::2], spot[::2]) < 1.5:
                bot.memory, bot.lost = None, (spot, now)
            return
        if bot.memory:
            bot.memory, bot.lost, bot.via = None, (bot.memory[0], now), None
            bot.goal = None
        self._roam(bot, now, dt)

    def _roam(self, bot: Bot, now: float, dt: float) -> None:
        self._roam_tally(bot)
        self._pick_weapon(bot, None, now)
        if now < bot.hold_until:
            bot.status = IDLE
            self._look_around(bot, now, dt)
            return
        if bot.goal is not None and math.dist(bot.pos[::2], bot.goal[::2]) < 1.5 and self.nav:
            info = self.nav.info
            i = info.at(bot.pos)
            if i is not None and (info.roofed[i] or info.cover[i] >= 3) and self.rng.random() < 0.7:
                lo, hi = (list(self.cfg["roam"].get("hold_seconds", [1.5, 4.0])) + [1.5, 4.0])[:2]
                bot.hold_until, bot.goal = now + self.rng.uniform(float(lo), float(hi)), None
                bot.status = IDLE
                return
        if bot.goal is None or now > bot.goal_until or math.dist(bot.pos[::2], bot.goal[::2]) < 1.5:
            bot.goal, bot.goal_until = self._roam_goal(bot, now), now + self.rng.uniform(8, 16)
        self._go(bot, bot.goal, now, dt)
        if bot.status == WALK:
            self._maybe_hop(bot, now, "travel_hops", dt)

    def _call_out(self, bot: Bot, pos, now: float) -> None:
        radius = float(self.cfg["roam"].get("team_radius", 35.0))
        for mate in self.bots.values():
            if (mate is not bot and mate.alive and mate.team == bot.team and mate.target is None
                    and float(mate.skill.get("tactics", 0.5)) >= 0.3 and math.dist(mate.pos, pos) <= radius
                    and (mate.memory is None or mate.memory[1] < now - 2.0)):
                mate.memory, mate.via = (pos, now), None

    def _find_cover(self, bot: Bot, threat, radius: float):
        if not self.nav:
            return None
        info = self.nav.info
        here = math.dist(bot.pos[::2], threat[::2])
        cand = [i for i in info.near(bot.pos, radius) if info.cover[i] >= 2]
        bad = getattr(bot, "bad_cover", None)
        if bad is not None and self.clock() < bad[1]:
            cand = [i for i in cand if math.dist(info.pos(i)[::2], bad[0][::2]) > 1.5]
        cand.sort(key=lambda i: math.dist(bot.pos[::2], info.pos(i)[::2]))
        checks = 0
        for i in cand:
            p = info.pos(i)
            if math.dist(p[::2], threat[::2]) < here - 1.0 or abs(p[1] - bot.pos[1]) > 2.0:
                continue
            checks += 1
            if not self.line_of_sight(threat, p):
                return p
            if checks >= 10:
                break
        return None

    def _flank_point(self, bot: Bot, spot):
        dx, dz = spot[0] - bot.pos[0], spot[2] - bot.pos[2]
        d = math.hypot(dx, dz)
        if d < 12:
            return None
        side = self.rng.choice((-1, 1)) * min(10.0, d / 2)
        mid = (bot.pos[0] + dx / 2 - dz / d * side, bot.pos[1], bot.pos[2] + dz / 2 + dx / d * side)
        i = self.nav.info.sample_near(self.rng, mid, 5.0, self.cfg["roam"])
        return self.nav.info.pos(i) if i is not None else None

    def _roam_tally(self, bot: Bot) -> None:
        if not self.nav:
            return
        info = self.nav.info
        i = info.at(bot.pos)
        bot.roamed["roam"] += 1
        if i is not None and info.roofed[i]:
            bot.roamed["roam_roofed"] += 1
            b = info.building[i]
            if b >= 0:
                bot.roamed["buildings"].add(b)
                if not bot.visited or bot.visited[-1] != b:
                    bot.visited.append(b)

    def _roam_goal(self, bot: Bot, now: float = 0.0) -> tuple[float, float, float]:
        roam = self.cfg["roam"]
        sk = bot.skill
        tactics = float(sk.get("tactics", 0.5))
        rng = self.rng
        if not self.nav or not self.nav.info.cells:
            enemies = self._enemies(bot)
            if enemies:
                pos = min(enemies, key=lambda e: math.dist(bot.pos, e[1]))[1]
                return (pos[0] + rng.uniform(-5, 5), pos[1], pos[2] + rng.uniform(-5, 5))
            return rng.choice(self.spawn_points(ROBBER if bot.team == COP else COP))
        info = self.nav.info
        w = dict(roam)
        if bot.weapon.type in (3, 5):
            w["high"] = float(roam.get("long_range_high", 3.0))
        if bot.lost and now - bot.lost[1] < float(roam.get("search_seconds", 12.0)) and rng.random() < 0.7:
            i = info.sample_near(rng, bot.lost[0], 8.0, {**w, "interior": w.get("interior", 3.0) * 2, "cover": 2.0})
            if i is not None:
                return info.pos(i)
        mates = sorted((b for b in self.bots.values() if b.team == bot.team and b.alive and b.goal), key=lambda b: b.nr)
        if mates and mates[0] is not bot and rng.random() < tactics * 0.6:
            i = info.sample_near(rng, mates[0].goal, 5.0, w)
            if i is not None:
                return info.pos(i)
        here = info.at(bot.pos)
        b = info.building[here] if here is not None else -1
        if b >= 0 and bot.dwell < int(roam.get("rooms_per_visit", 3)) and len(info.buildings[b]) > 8:
            bot.dwell += 1
            far = [j for j in info.buildings[b] if math.dist(info.pos(j)[::2], bot.pos[::2]) > 3]
            if far:
                return info.pos(rng.choice(far))
        bot.dwell = 0
        if info.buildings and rng.random() < float(roam.get("building_chance", 0.45)):
            fresh = [b for b in range(len(info.buildings)) if b not in bot.visited] or list(range(len(info.buildings)))
            def appeal(k):
                c = info.pos(info.buildings[k][0])
                return math.sqrt(len(info.buildings[k])) / (1.0 + math.dist(c[::2], bot.pos[::2]) / 15.0)
            b = rng.choices(fresh, [appeal(k) for k in fresh])[0]
            return info.pos(rng.choice(info.buildings[b]))
        enemies = self._enemies(bot)
        if enemies and rng.random() < float(sk.get("hunt_chance", 0.6)) * 0.6:
            pos = min(enemies, key=lambda e: math.dist(bot.pos, e[1]))[1]
            i = info.sample_near(rng, pos, 10.0, w)
            if i is not None:
                return info.pos(i)
        i = info.sample(rng, w)
        return info.pos(i) if i is not None else bot.pos

    def _turn(self, bot: Bot, want: float, dt: float) -> None:
        rate = math.radians(float(bot.skill.get("turn_degrees_per_second", 400.0))) * max(dt, 0.05)
        diff = _angle(want - bot.yaw)
        bot.yaw = _angle(bot.yaw + max(-rate, min(rate, diff)))

    def _go(self, bot: Bot, goal: tuple[float, float, float], now: float, dt: float) -> None:
        if self.nav is None:
            self._step(bot, goal, dt)
            return
        stale = (not bot.path or bot.path_goal is None or math.dist(goal, bot.path_goal) > 2.5
                 or now > bot.path_until)
        if stale and self._plans > 0:
            self._plans -= 1
            penalty = float(self.cfg["roam"].get("spread_penalty", 2.0))
            avoid: dict = {}
            if penalty > 0:
                for mate in self.bots.values():
                    if mate is not bot and mate.team == bot.team and mate.alive:
                        for n in mate.route:
                            avoid[n] = penalty
            if getattr(bot, "brain_on", False):
                for n, c in (self.brain.avoid(bot) or {}).items():
                    avoid[n] = avoid.get(n, 0.0) + c
            bot.path = self.nav.path(bot.pos, goal, avoid or None) or []
            bot.route = set(self.nav.last_nodes)
            bot.path_goal, bot.path_until = goal, now + self.rng.uniform(2.5, 5.0)
        while bot.path and math.dist(bot.pos[::2], bot.path[0][::2]) < 0.02:
            bot.path.pop(0)
        if not bot.path:
            self._step(bot, goal, dt)
            return
        start = bot.pos
        if not self._step(bot, bot.path[0], dt):
            bot.path = []
            return
        self._carry_on(bot, start, self._run_speed(bot) * dt, dt)

    def _inside_arena(self, start, pos):
        bounds = self.cfg.get("arena")
        if not bounds:
            return True
        x0, z0, x1, z1 = bounds
        if self.cfg.get("half_match") and start[0] < x0:
            return True
        return x0 <= pos[0] <= x1 and z0 <= pos[2] <= z1

    def _carry_on(self, bot: Bot, start, budget: float, dt: float) -> None:
        if self.walker is None or self.map is None:
            return
        y = start[1]
        left = budget - math.dist(start[::2], bot.pos[::2])
        while left > 0.02 and bot.path and math.dist(bot.pos[::2], bot.path[0][::2]) < 0.02 \
                and abs(bot.pos[1] - y) < 1e-6 and bot.vy == 0.0:
            bot.path.pop(0)
            if not bot.path:
                return
            best, lo, hi = None, 0.0, left
            for _ in range(7):
                want = hi if best is None and lo == 0.0 and hi == left else (lo + hi) / 2
                pos, vy, _ok = self.walker.advance(bot.pos, bot.path[0], want, 0.0, dt)
                moved = math.dist(pos[::2], bot.pos[::2])
                if moved > 1e-3 and abs(pos[1] - y) < 1e-6 and vy == 0.0 and self._inside_arena(bot.pos, pos) \
                        and self.map.sweep_free(start[0], start[2], pos[0], pos[2], y):
                    best, lo = (pos, moved), want
                    if want == left:
                        break
                else:
                    hi = want
            if best is None:
                return
            bot.pos, left = best[0], left - best[1]

    def _step(self, bot: Bot, target: tuple[float, float, float], dt: float, scale: float = 1.0,
              face: bool = True) -> bool:
        if bot.stepped:
            return False
        bot.stepped = True
        dist = math.dist(bot.pos[::2], target[::2])
        step = min(dist, self._run_speed(bot) * scale * dt)
        if step <= 1e-3:
            bot.status = IDLE
            self._fall(bot, dt)
            return dt == 0
        start_xz, start_y = bot.pos[::2], bot.pos[1]
        result = self._step_once(bot, target, dt, step, face)
        if bot.pos[::2] == start_xz and abs(bot.pos[1] - start_y) < 1e-6 and bot.vy == 0.0:
            if bot.blocked_since is None:
                bot.blocked_since = getattr(self, "_now", 0.0)
        else:
            bot.blocked_since = None
        return result

    def _step_once(self, bot: Bot, target, dt: float, step: float, face: bool) -> bool:
        dist = math.dist(bot.pos[::2], target[::2])
        heading = math.atan2(target[0] - bot.pos[0], target[2] - bot.pos[2])
        start = bot.pos
        for turn in (0.0, 0.5, -0.5, 1.0, -1.0):
            a = heading + turn
            goal = (start[0] + math.sin(a) * step, start[1], start[2] + math.cos(a) * step)
            if self.walker is None:
                pos, vy, ok = goal, 0.0, True
            else:
                pos, vy, ok = self.walker.advance(start, goal, step, bot.vy, dt)
                if pos[::2] != start[::2] and self.walker.map.ground(pos[0], pos[2], pos[1], 0.0, VOID_DEPTH) is None:
                    if turn == -1.0:
                        bot.status = IDLE
                        return False
                    continue
            if not self._inside_arena(start, pos):
                bot.status = IDLE
                return False
            if pos[::2] != start[::2] or pos[1] > start[1] + 1e-6 or turn == -1.0:
                bot.pos, bot.vy = pos, vy
                moved = pos[::2] != start[::2]
                rose = pos[1] > start[1] + 1e-6 and vy == 0.0
                bot.status = WALK if moved else IDLE
                if rose:
                    self._jump_anim(bot)
                return ok and turn == 0.0 and (moved or rose)
        return False

    def _run_speed(self, bot: Bot, index: int | None = None) -> float:
        if bot.loadout is not None and bot.wstats:
            st = bot.wstats[bot.windex if index is None else index]
            return botloadout.run_speed(st.move_speed)
        if bot.stats is not None:
            return botloadout.run_speed(bot.stats.move_speed)
        return botloadout.run_speed(float(self.cfg.get("move_points", 215.0)) * 0.0254)

    def _open_headings(self, bot: Bot) -> list[tuple[float, float]]:
        key = (round(bot.pos[0]), round(bot.pos[1] * 2), round(bot.pos[2]))
        cache = self.__dict__.setdefault("_open_cache", {})
        out = cache.get(key)
        if out is None:
            out = []
            eye = float(self.cfg["eye_height"])
            x, y, z = bot.pos[0], bot.pos[1] + eye, bot.pos[2]
            for k in range(16):
                a = k * math.pi / 8
                sx, sz = math.sin(a), math.cos(a)
                d = 0.5
                while d < 30.0 and not (self.map and self.map.point_solid(x + sx * d, y, z + sz * d)):
                    d += 0.5
                out.append((a, d))
            if len(cache) > 20000:
                cache.clear()
            cache[key] = out
        return out

    def _look_around(self, bot: Bot, now: float, dt: float) -> None:
        if bot.look_yaw is None or now >= bot.look_until:
            opts = [(a, d) for a, d in self._open_headings(bot) if d >= 6.0]
            if not opts:
                opts = sorted(self._open_headings(bot), key=lambda o: -o[1])[:3]
            toward = self._threat_heading(bot, now)
            weights = []
            for a, d in opts:
                w = min(d, 20.0) * (0.5 if bot.look_yaw is not None and abs(_angle(a - bot.look_yaw)) < 0.3 else 1.0)
                if toward is not None:
                    w *= 0.15 + max(0.0, math.cos(_angle(a - toward))) ** 2
                weights.append(w)
            bot.look_yaw = self.rng.choices([a for a, _ in opts], weights)[0]
            bot.look_until = now + self.rng.uniform(2.5, 5.0)
        self._turn(bot, bot.look_yaw, dt)

    def _fall(self, bot: Bot, dt: float) -> None:
        if self.walker is not None:
            bot.pos, bot.vy, _ = self.walker.advance(bot.pos, bot.pos, 0.0, bot.vy, dt)

    STILL_UNDER_FIRE = {"pro": 0.45}

    def _in_danger(self, bot: Bot, now: float) -> bool:
        return bot.target is not None or now - bot.hit_at < 2.0

    def _watchdog(self, bot: Bot, now: float) -> None:
        if bot.still_pos is None or math.dist(bot.still_pos, bot.pos) > 0.1:
            bot.still_pos, bot.still_since = bot.pos, now
            return
        if bot.escape is not None or bot.cover is not None and not self._in_danger(bot, now):
            return
        limit = self.STILL_UNDER_FIRE.get("pro" if bot.skill.get("pro") else bot.tier, 1.0)
        stuck = bot.blocked_since is not None and now - bot.blocked_since > 1.0
        if (self._in_danger(bot, now) and now - bot.still_since > limit) or stuck:
            self._start_escape(bot, now)

    def _start_escape(self, bot: Bot, now: float) -> None:
        threat = None
        if bot.target is not None:
            for key, pos, _ in self._enemies(bot):
                if key == bot.target:
                    threat = pos
        elif bot.memory is not None:
            threat = bot.memory[0]
        spot = self._find_cover(bot, threat, 6.0) if threat is not None else None
        if spot is None:
            base = math.atan2(threat[0] - bot.pos[0], threat[2] - bot.pos[2]) if threat else self.rng.uniform(-math.pi, math.pi)
            a = base + self.rng.choice((-1, 1)) * math.pi / 2 + self.rng.uniform(-0.4, 0.4)
            spot = (bot.pos[0] + math.sin(a) * 3.0, bot.pos[1], bot.pos[2] + math.cos(a) * 3.0)
        bot.escape = (spot, now + 0.9)
        bot.path, bot.blocked_since = [], None
        bot.brain["next"] = 0.0
        bot.still_pos, bot.still_since = bot.pos, now
        self._jump(bot)

    def _escape_step(self, bot: Bot, now: float, dt: float) -> None:
        if bot.escape is None:
            return
        spot, until = bot.escape
        if now >= until or math.dist(bot.pos[::2], spot[::2]) < 0.4:
            bot.escape = None
            return
        if not self._step(bot, spot, dt, face=False) and bot.pos == bot.still_pos:
            a = self.rng.uniform(-math.pi, math.pi)
            bot.escape = ((bot.pos[0] + math.sin(a) * 3.0, bot.pos[1], bot.pos[2] + math.cos(a) * 3.0), until)

    def _enemy_down(self, team: int, victim: int) -> None:
        self.brain.enemy_down(team, victim)
        for b in self.bots.values():
            if b.team == team and b.alive:
                b.brain["next"] = 0.0

    def _acquire_time(self, bot: Bot, pos, now: float) -> float:
        want = math.atan2(pos[0] - bot.pos[0], pos[2] - bot.pos[2])
        if abs(_angle(want - bot.yaw)) < math.radians(3.0):
            return now - float(bot.skill.get("aim_seconds", 1.0))
        return now

    def _pitch_to(self, bot: Bot, pos, height: float | None = None) -> float:
        h = float(self.cfg.get("chest_height", 1.2)) if height is None else height
        dy = (pos[1] + h) - (bot.pos[1] + float(self.cfg["eye_height"]))
        return -math.degrees(math.atan2(dy, max(0.1, math.dist(bot.pos[::2], pos[::2]))))

    def _ahead(self, bot: Bot):
        if not bot.path:
            return bot.path_goal
        want = float(self.cfg.get("look_ahead", 5.0))
        prev, gone = bot.pos, 0.0
        for p in bot.path:
            seg = math.dist(prev[::2], p[::2])
            if gone + seg >= want:
                t = (want - gone) / max(1e-6, seg)
                return (prev[0] + (p[0] - prev[0]) * t, prev[1] + (p[1] - prev[1]) * t, prev[2] + (p[2] - prev[2]) * t)
            gone, prev = gone + seg, p
        return prev

    def _threat_heading(self, bot: Bot, now: float) -> float | None:
        spot = None
        if bot.lost is not None and now - bot.lost[1] < 30.0:
            spot = bot.lost[0]
        if spot is None and bot.team in (COP, ROBBER):
            pts = self.spawn_points(ROBBER if bot.team == COP else COP)
            if pts:
                spot = (sum(p[0] for p in pts) / len(pts), 0.0, sum(p[2] for p in pts) / len(pts))
        if spot is None or math.dist(spot[::2], bot.pos[::2]) < 1.0:
            return None
        return math.atan2(spot[0] - bot.pos[0], spot[2] - bot.pos[2])

    def _look(self, bot: Bot, dt: float) -> None:
        if bot.target is not None:
            bot.brain.pop("spawn_face_until", None)
            return
        if bot.gaze is None and self.clock() < bot.brain.get("spawn_face_until", 0.0):
            bot.yaw = self._threat_heading(bot, self.clock()) or 0.0
            bot.pitch = 0.0
            return
        point = bot.gaze
        if point is None and bot.status == WALK:
            point = self._ahead(bot)
        want = 0.0
        if point is not None and math.dist(point[::2], bot.pos[::2]) > 0.5:
            self._turn(bot, math.atan2(point[0] - bot.pos[0], point[2] - bot.pos[2]), dt)
            want = self._pitch_to(bot, point, None if bot.gaze is not None else float(self.cfg["eye_height"]))
            want = max(-30.0, min(30.0, want))
        rate = float(self.cfg.get("pitch_degrees_per_second", 180.0)) * max(dt, 0.05)
        bot.pitch += max(-rate, min(rate, want - bot.pitch))

    def _on_ground(self, bot: Bot) -> bool:
        if bot.vy != 0.0:
            return False
        if self.walker is None:
            return True
        s = self.walker.support(bot.pos[0], bot.pos[2], bot.pos[1])
        return s is not None and abs(s - bot.pos[1]) < 1e-3

    def _jump(self, bot: Bot) -> bool:
        if not self._on_ground(bot):
            return False
        h = float(self.cfg.get("jump_height", 2.0))
        if self.map is not None and not self.map.body_free(bot.pos[0], bot.pos[1] + h, bot.pos[2], step=0.0):
            return False
        bot.vy = math.sqrt(2.0 * botnav.GRAVITY * h)
        self._jump_anim(bot)
        return True

    def _jump_anim(self, bot: Bot) -> None:
        if not bot.jumping:
            bot.jumping, bot.jump_at = True, getattr(self, "_now", 0.0)
            if bot.instantiated:
                self._set_props(bot, {ACTION_PROP: Short(JUMP)})

    def _land(self, bot: Bot) -> None:
        bot.jumping = False
        if bot.instantiated:
            self._set_props(bot, {ACTION_PROP: Short(STAND)})

    def _maybe_hop(self, bot: Bot, now: float, rate_key: str, dt: float) -> None:
        rate = float(bot.skill.get(rate_key, 0.0))
        if rate > 0 and now >= bot.next_hop and self.rng.random() < rate * max(dt, 0.05):
            if self._jump(bot):
                bot.next_hop = now + 1.2

    def _strafe(self, bot: Bot, facing: float, now: float, dt: float) -> None:
        if now >= bot.strafe_until:
            bot.strafe_dir = self.rng.choice((-1, 0, 1, 1, -1))
            bot.strafe_until = now + self.rng.uniform(0.5, 1.4)
        if not bot.strafe_dir:
            bot.status = IDLE
            return
        self._maybe_hop(bot, now, "strafe_jumps", dt)
        a = facing + bot.strafe_dir * math.pi / 2
        side = (bot.pos[0] + math.sin(a) * 2, bot.pos[1], bot.pos[2] + math.cos(a) * 2)
        if not self._step(bot, side, dt, float(self.cfg.get("strafe_speed", 1.0)), face=False):
            bot.strafe_dir = -bot.strafe_dir

    def _shoot(self, bot: Bot, key: int, who, distance: float, now: float) -> None:
        sk = bot.skill
        if now < bot.reload_until or now < bot.next_shot:
            return
        if bot.ammo <= 0:
            self._start_reload(bot, now)
            return
        if bot.burst_left <= 0:
            if now < bot.burst_pause_until:
                self._stop_firing(bot, now)
                return
            lo, hi = (list(sk.get("burst", [3, 7])) + [3, 7])[:2]
            bot.burst_left = self.rng.randint(int(lo), int(hi))
            bot.shot_count = 0
        bot.next_shot = now + 1.0 / max(0.1, float(sk["shots_per_second"]))
        bot.ammo -= 1
        bot.burst_left -= 1
        if bot.burst_left <= 0:
            lo, hi = (list(sk.get("burst_pause", [0.3, 0.8])) + [0.3, 0.8])[:2]
            bot.burst_pause_until = now + self.rng.uniform(float(lo), float(hi))
        if not bot.firing:
            bot.firing = True
            self._rpc(bot, bot.view_id, RPC_FIRE_STATUS_SYNC, [FIRE_FIRE])
        bot.first_shot.setdefault(key, now)
        self._noise(bot.team, bot.nr, bot.pos, now)
        _, reach = self._ranges(bot)
        falloff = max(0.2, 1.0 - distance / max(1.0, reach) * 0.6)
        aim_s = float(sk.get("aim_seconds", 1.0))
        settle = 1.0 if aim_s <= 0 else 0.5 + 0.5 * min(1.0, (now - bot.aim_since) / aim_s)
        moving = 0.8 if bot.vy != 0.0 else 0.85 if bot.status == WALK else 1.0
        speed = getattr(who, "speed", 0.0) if not isinstance(who, Bot) else (self._run_speed(who) if who.status == WALK else 0.0)
        target_moving = 1.0 - min(0.35, speed * 0.06) - (0.1 if getattr(who, "vy", 0.0) != 0.0 else 0.0)
        tpos = getattr(who, "pos", None)
        shown, head_shown = self.exposure(bot.pos, tpos) if tpos else (1.0, True)
        if not shown:
            return
        cover = 0.55 + 0.45 * shown
        if self.rng.random() > float(sk["accuracy"]) * falloff * settle * moving * target_moving * cover:
            return
        headshot = head_shown and self.rng.random() < float(sk["headshot_chance"])
        self._apply_hit(bot, key, who, distance, headshot)

    def _start_reload(self, bot: Bot, now: float) -> None:
        bot.ammo = int(bot.skill.get("magazine", 30))
        bot.reload_until = now + float(bot.skill.get("reload_seconds", 2.0))
        bot.burst_shots = 0
        bot.firing = True
        self._rpc(bot, bot.view_id, RPC_FIRE_STATUS_SYNC, [FIRE_RELOAD])
        bot.firing = False

    def _noise(self, team: int, key: int, pos, now: float) -> None:
        if pos is None:
            return
        self.brain.gunfire(team, now)
        heard = {}
        for b in self.bots.values():
            if b.alive and b.team != team and math.dist(b.pos, pos) <= bottactics.HEAR_SHOTS:
                h = float(self.brain.tier(b).get("hearing", 1.0))
                heard[b.team] = max(heard.get(b.team, 0.0), h)
        for t, h in heard.items():
            self.brain.gunfire(t, now)
            if h > 0:
                self.brain.heard(t, key, pos, 3.0, 0.8 * h)

    def _apply_hit(self, bot: Bot, key: int, who, distance: float, headshot: bool) -> None:
        sk = bot.skill
        ignore_armor, weakness = False, 0.0
        if bot.loadout:
            w = bot.loadout.weapons[bot.windex]
            hit = botloadout.shot_damage(bot.stats, distance, "head" if headshot else "body",
                                         hp_frac=bot.hp / max(1, bot.max_hp), bullet_count=bot.shot_count, rng=self.rng)
            bot.shot_count += 1
            damage, ignore_armor, weakness = max(1, hit.damage), hit.ignore_armor, bot.stats.weakness
        else:
            damage = max(1, int(round(bot.weapon.power * float(sk["damage_scale"]) * (4 if headshot else 1))))
        icon = w.kill_icon if bot.loadout else f"{bot.weapon.name}_1"
        if isinstance(who, Bot):
            self.damage_bot(who, bot.nr, {"damage": damage, "headshot": headshot, "weapon": icon,
                                          "weapon_level": bot.weapon.level,
                                          "weapon_type": bot.weapon.type, "arp": bot.weapon.arp,
                                          "ignore_armor": ignore_armor, "weakness": weakness})
        else:
            target = self.room.actors.get(key)
            if target is not None:
                if bot.loadout:
                    payload = botloadout.encode_damage(bot.nr, damage, w, bot.stats, headshot, ignore_armor)
                else:
                    payload = encode_damage(bot.nr, damage, icon, bot.weapon.type, bot.weapon.level,
                                            headshot, bot.weapon.arp)
                self._custom_rpc(bot, "PlayerDamageStrOnline", [payload], [target])

    def _stop_firing(self, bot: Bot, now: float | None = None) -> None:
        if bot.firing:
            bot.firing = False
            self._rpc(bot, bot.view_id, RPC_FIRE_STATUS_SYNC, [FIRE_IDLE])


def _angle(a: float) -> float:
    return (a + math.pi) % (2 * math.pi) - math.pi


def weapon_from_catalog(weapon_id: int) -> Weapon | None:
    try:
        from cnrserver.game import catalog
        from cnrserver.game.shop import DEFAULT_CONFIG
        w = catalog._load(str(DEFAULT_CONFIG)).weapons.get(int(weapon_id))
    except Exception:
        return None
    if w is None or not w.name:
        return None
    lv = w.lvInfos.get(1) if 1 in w.lvInfos else None
    return Weapon(int(w.id), str(w.name), int(w.weaponType), float(lv.powerPoint) if lv else 20.0,
                  float(lv.arpPoint) if lv else 50.0)
