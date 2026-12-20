from __future__ import annotations

import math
import random
import struct
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from cnrserver.photon.protocol16 import Byte, Short

SEEDS = Path(__file__).resolve().parents[1] / "seeds"
SERVER_SEEDS = Path(__file__).resolve().parents[2] / "server" / "seeds"
TIERS = ("easy", "normal", "hard", "elite", "pro")

MELEE, PISTOL, SNIPER, SHOTGUN, RIFLE, MACHINE, SMG = 1, 2, 3, 4, 5, 6, 7
DEFENSE, RELOAD, ACCURACY, FIRE_RATE, RANGE, CLIP, POWER, MOVE, ARP = range(9)
SPECIAL_1 = 10
ASSAULT, ADSORB, PENETRATION, MUST_KILL = 13, 15, 19, 20
AGILE, LONG, SHORT, RAGE, BALANCED, DRINK, WEAK, HARDCOVER, BERSERK, BATTER, HEROIC, CRACK, DYING = range(22, 35)
ARMOR_TYPES = (1, 2, 3, 4, 5)
CAPE = 5
NEW_PLAYER_SLOTS = (0, 0, 0, 0, 15, 40, 70, 100)
INLAY_SLOTS = {2: 1, 3: 1, 4: 2, 5: 2, 6: 3}
GRADE_POWER = {
    3: {1: 1, 2: 1, 3: 2, 4: 5, 5: 1, 6: 1, 7: 1, 11: 2},
    4: {1: 2, 2: 2, 3: 4, 4: 10, 5: 2, 6: 2, 7: 2, 11: 4},
    5: {1: 3, 2: 3, 3: 6, 4: 15, 5: 3, 6: 3, 7: 3, 11: 6},
}

FALLBACK_CARDS = {
    1: (5, 1, 1, 252), 2: (5, 2, 2, 252), 3: (5, 3, 3, 252), 4: (5, 4, 4, 252), 5: (5, 5, 5, 252),
    11: (1, 1, 1, 252), 12: (1, 2, 2, 252), 13: (1, 3, 3, 252), 14: (1, 4, 4, 252), 15: (1, 5, 5, 252),
    16: (6, 1, 1, 2302), 17: (6, 2, 2, 2302), 18: (6, 3, 3, 2302), 19: (6, 4, 4, 2302), 20: (6, 5, 5, 2302),
    26: (8, 5, 5, 254), 37: (22, 5, 100, 252), 43: (23, 5, 320, 252), 49: (24, 5, 320, 252), 53: (25, 5, 500, 254),
    57: (26, 5, 200, 2302), 61: (27, 5, 500, 2302), 73: (30, 5, 320, 2302), 77: (31, 5, 320, 254),
    79: (32, 5, 160, 2302),
}
FALLBACK_ARMOR_SETS = {"Cop": 1, "Robber": 6, "Punk": 63, "Assault": 68, "Nunn": 76, "Basketball": 93,
                       "Musical": 98, "Samurai": 103, "Summer": 108, "Angel": 117, "Asura": 138}
FALLBACK_ARMOR_CARDS = tuple(range(1, 11))
FALLBACK_ARMOR_POOL = [
    [0, 0, 1, 10], [1, 5, 1, 6], [1, 7, 1, 6], [1, 0, 1, 3], [2, 5, 1, 5], [2, 7, 1, 6], [2, 0, 1, 3],
    [3, 5, 1, 6], [3, 7, 1, 6], [3, 0, 1, 3], [5, 5, 1, 9], [5, 7, 1, 9], [5, 0, 1, 3], [6, 5, 1, 4],
    [6, 7, 1, 4], [6, 0, 1, 4], [7, 5, 1, 5], [7, 7, 1, 5], [7, 0, 1, 5], [8, 5, 1, 5], [8, 7, 1, 5], [8, 0, 1, 3],
]


@dataclass
class Skill:
    accuracy: float = 0.35
    reaction_seconds: float = 0.6
    turn_degrees_per_second: float = 400.0
    aim_seconds: float = 1.0
    burst: tuple[int, int] = (3, 7)
    burst_pause: tuple[float, float] = (0.3, 0.8)
    headshot_chance: float = 0.1
    tactics: float = 0.35
    hunt_chance: float = 0.6
    memory_seconds: float = 6.0
    roam_melee: bool = False
    pro: bool = False
    aim_error_degrees: float = 0.0
    lead_latency: float = 0.0
    retreat_hp: float = 0.35
    travel_hops: float = 0.0
    strafe_jumps: float = 0.0
    strafe_jump_chance: float = 0.0
    peek_jumps: float = 0.0
    view_distance: float = 0.0
    fire_range: float = 0.0


@dataclass
class WeaponPick:
    id: int
    name: str
    type: int
    level: int
    grade: int
    skin: int = 0
    cards: list[int] = field(default_factory=list)
    points: dict[str, float] = field(default_factory=dict)
    card_values: dict[int, int] = field(default_factory=dict)
    skin_property: tuple[int, int] = (0, 0)
    default_grade: int = 0
    role: str = ""
    skin_name: str = ""

    @property
    def kill_icon(self):
        return self.skin_name or f"{self.name}_1"


@dataclass
class ArmorPiece:
    id: int
    type: int
    attrs: list[tuple[int, int, int]] = field(default_factory=list)
    cards: list[int] = field(default_factory=list)


@dataclass
class Loadout:
    tier: str
    level: int
    skin: int
    weapons: list[WeaponPick]
    armour: list[ArmorPiece]
    skill: Skill
    icon: int = 0

    @property
    def armor(self) -> list[ArmorPiece]:
        return self.armour


@dataclass
class WeaponStats:
    power: int
    clip: int
    reload_seconds: float
    shot_interval: float
    spread_degrees: float
    valid_range: float
    arp: float
    move_speed: float
    near_distance: float
    long_range: float = 0.0
    near_range: float = 0.0
    headshot_bonus: float = 0.0
    body_bonus: float = 0.0
    drink_blood: float = 0.0
    weakness: float = 0.0
    hardcover: float = 0.0
    berserker: float = 0.0
    double_hit: float = 0.0
    heroic: float = 0.0
    agility: float = 0.0
    crack_shot: bool = False
    near_death: bool = False
    assault_odds: float = 0.0
    adsorb_odds: float = 0.0
    ignore_armor_odds: float = 0.0
    one_shot_odds: float = 0.0


@dataclass
class Hit:
    damage: int
    headshot: bool
    ignore_armor: bool = False


@dataclass
class Incoming:
    damage: int
    armor: int
    reduction: float
    weak_strike: bool = False


def _merged(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = _merged(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_config(path: str | Path | None = None) -> dict:
    p = Path(path) if path else SEEDS / "bot_tiers.toml"
    with open(p, "rb") as f:
        cfg = tomllib.load(f)
    tiers = cfg.get("tiers", {})
    for name in list(tiers):
        seen, t = {name}, tiers[name]
        while "base" in t:
            b = t["base"]
            if b in seen or b not in tiers:
                raise ValueError(f"bot tier {name!r}: bad base {b!r}")
            seen.add(b)
            t = _merged({k: v for k, v in tiers[b].items()}, {k: v for k, v in t.items() if k != "base"})
        tiers[name] = t
    pool = None
    seed = p.parent / cfg.get("armor_seed", "armor.toml")
    if not seed.exists():
        seed = SERVER_SEEDS / cfg.get("armor_seed", "armor.toml")
    try:
        with open(seed, "rb") as f:
            pool = tomllib.load(f).get("pool")
    except OSError:
        pass
    cfg["armor_pool"] = [list(map(int, row)) for row in (pool or FALLBACK_ARMOR_POOL)]
    return cfg


def parse_mix(text: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for part in str(text).replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        name, _, weight = part.partition("=")
        name = name.strip().lower()
        if name not in TIERS:
            raise ValueError(f"unknown bot tier {name!r} (expected one of {', '.join(TIERS)})")
        w = float(weight) if weight.strip() else 1.0
        if w < 0 or math.isnan(w):
            raise ValueError(f"bad weight for {name}: {weight!r}")
        out[name] = out.get(name, 0.0) + w
    return out


def pick_tier(cfg: dict, rng: random.Random, fixed: str | None = None, mix: str | dict | None = None) -> str:
    tiers = cfg.get("tiers", {})
    if fixed:
        fixed = str(fixed).strip().lower()
        if fixed not in tiers:
            raise ValueError(f"unknown bot tier {fixed!r}")
        return fixed
    weights = parse_mix(mix) if isinstance(mix, str) else dict(mix or cfg.get("default_mix") or {})
    names = [t for t in TIERS if t in tiers and weights.get(t, 0) > 0]
    if not names:
        return cfg.get("default_tier", "normal")
    return rng.choices(names, weights=[float(weights[t]) for t in names])[0]


def _catalog():
    try:
        from cnrserver.game import catalog
        from cnrserver.game.shop import DEFAULT_CONFIG
        cat = catalog._load(str(DEFAULT_CONFIG))
    except Exception:
        return None
    return cat if len(cat.weapons) else None


_POINTS = {"power": "powerPoint", "fire_rate": "fireRatePoint", "accuracy": "accuracyPoint", "clip": "clipPoint",
           "range": "validRangePoint", "reload": "reloadTimePoint", "arp": "arpPoint", "move": "moveSpeedPoint"}


@dataclass
class _W:
    id: int
    name: str
    type: int
    grade: int
    max_grade: int
    limited: bool
    flag: str
    levels: dict[int, dict[str, float]]


def _weapons(cat, cfg) -> list[_W]:
    if cat is None:
        return [_W(int(w["id"]), w["name"], int(w["type"]), int(w["grade"]), int(w.get("max_grade", w["grade"])),
                   False, "",
                   {int(w.get("level", 1)): {k: float(v) for k, v in w["lv"].items()}})
                for w in cfg.get("fallback_weapons", [])]
    out = []
    for w in cat.weapons.values():
        if not w.name or w.id >= 1000 or not len(w.lvInfos):
            continue
        levels = {int(k): {a: float(getattr(v, b)) for a, b in _POINTS.items()} for k, v in w.lvInfos.items()}
        out.append(_W(int(w.id), str(w.name), int(w.weaponType), int(w.defaultGrade),
                      max(int(w.maxGrade), int(w.defaultGrade)), bool(w.isLimit),
                      str(w.activityFlag), levels))
    return out


def _cards(cat) -> dict[int, tuple[int, int, int, int]]:
    if cat is None:
        return dict(FALLBACK_CARDS)
    return {int(c.id): (int(c.propertyType), int(c.grade), int(c.propertyValue), int(c.weaponTypeLimit))
            for c in cat.weapon_cards.values()
            if c.isSlots and not c.isLimit and not c.activityFlag and 1 <= c.grade <= 5}


def grade_power(weapon_type: int, grade: int, default_grade: int) -> int:
    return sum(GRADE_POWER.get(g, {}).get(weapon_type, 0) for g in range(default_grade + 1, grade + 1))


def _score(w: _W, level: int, grade: int) -> float:
    pt = w.levels[_snap_level(w.levels, level)]
    rate = pt["fire_rate"] - 20
    power = pt["power"] + grade_power(w.type, grade, w.grade)
    return power * rate / 8.0 if w.type != MELEE and rate > 0 else power


def _slots_for_level(cat, level: int) -> int:
    unlock = list(cat.const.weaponSlotsUnLockLv) if cat is not None and len(cat.const.weaponSlotsUnLockLv) else \
        list(NEW_PLAYER_SLOTS)
    return max(1, sum(1 for lv in unlock if lv <= level))


def _range(rng, pair, cast=int):
    lo, hi = pair if isinstance(pair, (list, tuple)) else (pair, pair)
    return rng.randint(int(lo), int(hi)) if cast is int else rng.uniform(float(lo), float(hi))


def _snap_level(levels: dict, want: int) -> int:
    keys = sorted(levels)
    below = [k for k in keys if k <= want]
    return below[-1] if below else keys[0]


def _pick_weapons(t: dict, rng, cat, cfg, cap: int) -> list[tuple[_W, int, int, dict]]:
    rows = _weapons(cat, cfg)
    exclude = set(cfg.get("exclude_weapons", []))
    flags = set(cfg.get("exclude_flags", []))
    rows = [w for w in rows if w.id not in exclude and w.flag not in flags]
    chosen: list[tuple[_W, int, int, dict]] = []
    used: set[int] = set()
    for slot in t.get("weapons", []):
        types, grades = set(slot.get("types", [])), set(slot.get("grades", []))
        limited = bool(slot.get("limited", False))
        pool = [w for w in rows if w.id not in used and w.type in types and (not grades or w.grade in grades)
                and (limited or not w.limited)]
        if not pool and cat is None:
            pool = [w for w in rows if w.id not in used and w.type in types]
            if not pool and not any(w.type in types for w in rows):
                pool = [w for w in rows if w.id not in used]
        want_lv = slot.get("level", t.get("weapon_level", [1, 1]))
        want_gr = slot.get("grade")

        def plan(w):
            lv = _snap_level(w.levels, _range(rng, want_lv))
            gr = w.grade if want_gr is None else min(max(_range(rng, want_gr), w.grade), w.max_grade)
            return w, lv, gr

        planned = [plan(w) for w in pool]
        if slot.get("top"):
            planned.sort(key=lambda p: (-_score(*p), p[0].id))
            planned = planned[:int(slot["top"])]
        by_id = {p[0].id: p for p in planned}
        preferred = [by_id[i] for i in slot.get("ids", []) if i in by_id]
        if not preferred:
            preferred = [plan(w) for w in pool if w.id in set(slot.get("ids", []))]
        rng.shuffle(preferred)
        rest = [p for p in planned if p[0].id not in {q[0].id for q in preferred}]
        rng.shuffle(rest)
        for p in (preferred + rest)[:int(slot.get("count", 1))]:
            chosen.append((*p, slot))
            used.add(p[0].id)
    return chosen[:cap]


def _pick_cards(w: WeaponPick, t: dict, rng, cards: dict, slot_cards: list | None = None) -> None:
    spec = t.get("cards", {})
    chance, grades = float(spec.get("fill_chance", 0)), set(spec.get("grades", [1, 2, 3, 4, 5])) - {6}
    usable = {cid: c for cid, c in cards.items() if c[1] in grades and (c[3] == 0 or c[3] & (1 << w.type))}
    prio = spec.get("priority", {})
    order = list(slot_cards) if slot_cards else list(prio.get(str(w.type), prio.get("default", [])))
    for _ in range(INLAY_SLOTS.get(w.grade, 0)):
        if rng.random() >= chance:
            continue
        taken = {cards[c][0] for c in w.cards}
        pick = None
        for ptype in order:
            if ptype in taken:
                continue
            cands = [(c[1], cid) for cid, c in usable.items() if c[0] == ptype]
            if cands:
                pick = max(cands)[1]
                break
        if pick is None:
            cands = [cid for cid, c in usable.items() if c[0] not in taken]
            if not cands:
                break
            pick = rng.choice(sorted(cands))
        w.cards.append(pick)
        ptype, _, value, _ = cards[pick]
        w.card_values[ptype] = w.card_values.get(ptype, 0) + value


def _pick_weapon_skin(w: WeaponPick, t: dict, rng, cat) -> None:
    if cat is None:
        return
    skins = [s for s in cat.weapon_skins.values() if s.weaponId == w.id]
    default = next((s for s in skins if s.isDefault), None)
    w.skin = int(default.id) if default else 0
    w.skin_name = default.name if default else ""
    extra = [s for s in skins if not s.isDefault]
    if not extra or rng.random() >= float(t.get("weapon_skin_chance", 0)):
        return
    if t.get("prefer_property_skins"):
        extra = [s for s in extra if s.propertyType and s.propertyValue] or extra
    s = rng.choice(extra)
    w.skin = int(s.id)
    w.skin_name = s.name
    if s.propertyType and s.propertyValue:
        w.skin_property = (int(s.propertyType), int(s.propertyValue))


def _armor_ids(cat, sets: list[str], rng) -> dict[int, int]:
    name = rng.choice(sets) if sets else ""
    if cat is None:
        base = FALLBACK_ARMOR_SETS.get(name) or FALLBACK_ARMOR_SETS["Cop"]
        return {t: base + t - 1 for t in ARMOR_TYPES}
    out: dict[int, int] = {}
    rows = sorted((a for a in cat.armors.values() if a.id < 1000 and not a.isLimit and not a.activityFlag),
                  key=lambda a: a.id)
    for t in ARMOR_TYPES:
        same = [a for a in rows if a.armorType == t]
        match = [a for a in same if name and a.name.startswith(name + "_")]
        pick = match[0] if match else (rng.choice(same) if same else None)
        if pick is not None:
            out[t] = int(pick.id)
    return out


def _armor_cards(cat) -> list[int]:
    if cat is None:
        return list(FALLBACK_ARMOR_CARDS)
    return sorted(int(c.id) for c in cat.armor_cards.values() if not c.isLimit and not c.activityFlag)


def _roll_lines(spec: dict, rng, pool: list[list[int]], count: int) -> list[tuple[int, int, int]]:
    prefer = set(spec.get("prefer_types", []))
    pw = float(spec.get("prefer_weight", 1.0))
    lo, hi = spec.get("roll", [0.0, 1.0])
    left = [row for row in pool if row[0] not in (SPECIAL_1, SPECIAL_1 + 1)]
    lines = []
    for _ in range(count):
        if not left:
            break
        row = rng.choices(left, weights=[pw if r[1] in prefer else 1.0 for r in left])[0]
        left = [r for r in left if (r[0], r[1]) != (row[0], row[1])]
        frac = rng.uniform(float(lo), float(hi))
        lines.append((row[0], row[1], max(row[2], min(row[3], row[2] + round((row[3] - row[2]) * frac)))))
    return lines


def _pick_armour(t: dict, rng, cat, cfg) -> list[ArmorPiece]:
    spec = t.get("armor", {})
    n = min(len(ARMOR_TYPES), max(0, _range(rng, spec.get("pieces", [0, 0]))))
    if not n:
        return []
    ids = _armor_ids(cat, list(spec.get("sets", [])), rng)
    types = sorted(rng.sample([a for a in ARMOR_TYPES if a in ids], min(n, len(ids))))
    pool = cfg.get("armor_pool") or FALLBACK_ARMOR_POOL
    maxima = {(r[0], r[1]): r[3] for r in pool}
    plan = spec.get("plan", {})
    pieces = []
    for at in types:
        if str(at) in plan:
            attrs = [(int(p), int(w), maxima[(int(p), int(w))]) for p, w in plan[str(at)] if (int(p), int(w)) in maxima]
        else:
            attrs = _roll_lines(spec, rng, pool, _range(rng, spec.get("lines", [1, 1])))
        pieces.append(ArmorPiece(ids[at], at, attrs))
    cards = _armor_cards(cat)
    if pieces and cards and rng.random() < float(spec.get("card_chance", 0)):
        holder = next((p for p in pieces if p.type == CAPE), pieces[-1])
        holder.cards.append(rng.choice(cards))
    return pieces


def build_loadout(tier: str, rng: random.Random | None = None, cfg: dict | None = None, catalog=...) -> Loadout:
    rng = rng or random.Random()
    cfg = cfg or load_config()
    cat = _catalog() if catalog is ... else catalog
    t = cfg["tiers"][tier]
    level = _range(rng, t.get("level", [1, 1]))
    skins = list(t.get("skins", [48]))
    if cat is not None:
        skins = [s for s in skins if s in cat.skins] or skins
    skin = int(rng.choice(skins))
    cap = min(int(t.get("max_weapons", 4)), _slots_for_level(cat, level))
    cards = _cards(cat)
    weapons = []
    for row, lv, grade, slot in _pick_weapons(t, rng, cat, cfg, cap):
        w = WeaponPick(row.id, row.name, row.type, lv, grade, points=dict(row.levels[lv]), default_grade=row.grade,
                       role=str(slot.get("role", "melee" if row.type == MELEE else "")))
        _pick_cards(w, t, rng, cards, slot.get("cards"))
        _pick_weapon_skin(w, t, rng, cat)
        weapons.append(w)
    sk = dict(t.get("skill", {}))
    for k in ("burst", "burst_pause"):
        if k in sk:
            sk[k] = tuple(sk[k])
    skill = Skill(**{k: v for k, v in sk.items() if k in Skill.__dataclass_fields__})
    return Loadout(tier, level, skin, weapons, _pick_armour(t, rng, cat, cfg), skill)


def armor_table(lo: Loadout) -> dict[int, dict[int, int]]:
    out: dict[int, dict[int, int]] = {}
    for piece in lo.armour:
        for p, w, v in piece.attrs:
            if p in (SPECIAL_1, SPECIAL_1 + 1):
                continue
            out.setdefault(w, {})[p] = out.setdefault(w, {}).get(p, 0) + v
    return out


def armor_value(lo: Loadout) -> int:
    return 100 + armor_table(lo).get(0, {}).get(DEFENSE, 0)


def stats(lo: Loadout, weapon: WeaponPick | int) -> WeaponStats:
    w = lo.weapons[weapon] if isinstance(weapon, int) else weapon
    arm = armor_table(lo)

    def a(p):
        return arm.get(w.type, {}).get(p, 0) + arm.get(0, {}).get(p, 0)

    c = w.card_values
    pt = w.points
    card = lambda p: c.get(p, 0) * 0.001
    skin = lambda p: w.skin_property[1] * 0.001 if w.skin_property[0] == p else 0.0
    rate = c.get(FIRE_RATE, 0) + pt.get("fire_rate", 0) + a(FIRE_RATE) - 20
    valid = max(math.exp((c.get(RANGE, 0) + pt.get("range", 0) + a(RANGE)) * -0.081), 0.01)
    gp = grade_power(w.type, w.grade, w.default_grade or w.grade)
    return WeaponStats(
        power=round(pt.get("power", 0) + gp) + a(POWER) + round(c.get(POWER, 0)),
        clip=round(pt.get("clip", 0)) + a(CLIP) + round(c.get(CLIP, 0)),
        reload_seconds=math.exp((c.get(RELOAD, 0) + pt.get("reload", 0) + a(RELOAD)) * -0.03) * 5 + 0.3,
        shot_interval=8.0 / rate if rate > 0 else 1.0,
        spread_degrees=math.exp((c.get(ACCURACY, 0) + pt.get("accuracy", 0) + a(ACCURACY) - 40) * -0.034) * 4,
        valid_range=valid,
        arp=c.get(ARP, 0) + pt.get("arp", 0) + a(ARP),
        move_speed=(c.get(MOVE, 0) + pt.get("move", 0) + a(MOVE)) * 0.0254,
        near_distance=0.5 * (-math.log(valid) / 0.081),
        long_range=card(LONG), near_range=card(SHORT), headshot_bonus=card(RAGE), body_bonus=card(BALANCED),
        drink_blood=card(DRINK), weakness=card(WEAK), hardcover=card(HARDCOVER), berserker=card(BERSERK),
        double_hit=card(BATTER), heroic=card(HEROIC), agility=card(AGILE),
        crack_shot=c.get(CRACK, 0) > 0, near_death=c.get(DYING, 0) > 0,
        assault_odds=skin(ASSAULT), adsorb_odds=skin(ADSORB), ignore_armor_odds=skin(PENETRATION),
        one_shot_odds=skin(MUST_KILL),
    )


MOTOR_MOVE_SPEED = 0.1
WEAPON_MOTOR_MAX = 1.5


def run_speed(move_speed: float, action: float = 1.0) -> float:
    return 60.0 * MOTOR_MOVE_SPEED * min(WEAPON_MOTOR_MAX, max(0.0, 0.2 * move_speed)) * action


def expected_dps(st: WeaponStats, distance: float, head_share: float = 0.0) -> float:
    falloff = max(0.0, 1 - 0.0788 * distance * st.valid_range)
    rng_bonus = st.near_range if distance < st.near_distance else st.long_range
    common = 1 + rng_bonus + st.drink_blood + st.hardcover + st.heroic + 0.8 * st.double_hit
    body = st.power * falloff * (common + st.body_bonus)
    head = 4 * st.power * falloff * (common + st.headshot_bonus)
    per_shot = body * (1 - head_share) + head * head_share
    half = math.degrees(math.atan2(0.35, max(0.5, distance)))
    p_hit = min(1.0, half / max(0.05, st.spread_degrees))
    return per_shot * p_hit / max(0.02, st.shot_interval)


def shot_damage(st: WeaponStats, distance: float, part: str = "body", *, pvp: bool = True, hp_frac: float = 1.0,
                bullet_count: int = 0, rng: random.Random | None = None, power_buff: float = 0.0) -> Hit:
    rng = rng or random.Random()
    head = part == "head"
    enhance = 1.5 if (bullet_count > 0 and bullet_count % 3 == 0 and rng.random() < st.assault_odds) else 1.0
    enhance += st.near_range if distance < st.near_distance else st.long_range
    enhance += st.headshot_bonus if head else st.body_bonus
    enhance += st.drink_blood + st.hardcover + power_buff
    if hp_frac < 0.3:
        enhance += st.berserker
    if hp_frac < 0.1 and st.near_death:
        enhance += 1.0
    if bullet_count > 1:
        enhance += st.double_hit
    if pvp:
        enhance += st.heroic
    falloff = max(0.0, 1 - 0.0788 * distance * st.valid_range)
    if head:
        mult = 10 if rng.random() * 100 < st.one_shot_odds * 100 else 4
        dmg = int(mult * st.power * falloff * enhance)
    else:
        dmg = int(st.power * falloff * enhance * (0.5 if part == "foot" else 1.0))
    return Hit(dmg, head, rng.random() < st.ignore_armor_odds)


def incoming(lo: Loadout, damage: float, attacker_arp: float, weapon_type: int = 0, *, armor: int | None = None,
             hp: int = 100, max_hp: int = 100, held: int = 0, shooting: bool = False, weakness: float = 0.0,
             ignore_armor: bool = False, wear: bool = True) -> Incoming:
    cur = armor_value(lo) if armor is None else armor
    raw = max(0.0, cur - attacker_arp) * 0.005
    red = min(max(raw, 0.0), 0.8)
    dmg = float(damage) if ignore_armor else damage * (1 - red)
    if shooting and 0 <= held < len(lo.weapons):
        agility = lo.weapons[held].card_values.get(AGILE, 0) * 0.001
        if agility > 0:
            dmg *= 1 - agility
    weak = weakness > 0 and hp / max(1, max_hp) < 0.5
    if weak:
        dmg *= 1 + weakness
    left = max(0, cur - int(damage * min(max(raw, 0.0), 0.75) * 0.5)) if wear else cur
    return Incoming(int(min(max(dmg, 1), hp)), left, red, weak)


def _vi(n: int) -> bytes:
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


def _f(num: int, v: int) -> bytes:
    return _vi(num << 3) + _vi(int(v))


def _m(num: int, body: bytes) -> bytes:
    return _vi(num << 3 | 2) + _vi(len(body)) + body


def weapon_sync(lo: Loadout) -> bytes:
    out = b""
    for w in lo.weapons:
        extra = _f(1, w.grade) + _f(2, w.level)
        if w.cards:
            extra += _m(3, b"".join(_vi(c) for c in w.cards))
        extra += _f(4, w.skin)
        item = _f(1, w.id) + _f(2, w.level) + _f(3, 1) + _m(4, _m(16, extra))
        out += _m(1, item)
    return out


def armor_sync(lo: Loadout) -> bytes:
    props = b""
    for piece in lo.armour:
        for p, w, v in piece.attrs:
            props += _m(1, _f(1, p) + _f(2, w) + _f(3, v))
        for card in piece.cards:
            props += _m(1, _f(1, SPECIAL_1) + _f(2, 0) + _f(3, card))
    equipped = b"".join(_m(1, _f(1, p.type) + _m(2, _f(1, p.id) + _f(2, 1))) for p in lo.armour)
    hides = b"".join(_m(4, _f(1, t) + _f(2, 0)) for t in ARMOR_TYPES)
    return props + _m(2, equipped) + hides


def instantiate_data(lo: Loadout) -> list:
    return [f"Skin_{lo.skin}", None, weapon_sync(lo), 1 if lo.icon < 0 else 0, lo.icon + 1, armor_sync(lo)]


def player_props(lo: Loadout, name: str, team: int, max_hp: int = 100, name_key=None) -> dict:
    props = {"a": int(lo.level), "x": Byte(team), "e": Short(0), "f": Short(0), "9": Short(max_hp),
             "d": Byte(0), "w": Short(1), "z": int(armor_value(lo))}
    if name_key is not None:
        props[name_key] = name
    return props


def encode_damage(attacker: int, hit_damage: int, weapon: WeaponPick, st: WeaponStats, headshot: bool = False,
                  ignore_armor: bool = False, adsorb: bool = False) -> bytes:
    fl = lambda num, v: _vi(num << 3 | 5) + struct.pack("<f", float(v))
    return (_f(1, attacker) + _f(2, hit_damage) + _m(3, weapon.kill_icon.encode()) + _f(4, weapon.type)
            + _f(5, weapon.level) + _f(6, headshot) + fl(7, st.arp) + _f(8, 0) + _f(9, adsorb)
            + _f(10, ignore_armor) + fl(11, st.weakness) + _f(12, 0))


def damage_payload(lo: Loadout, index: int, distance: float, part: str = "body", **kw) -> dict:
    w = lo.weapons[index]
    st = stats(lo, w)
    hit = shot_damage(st, distance, part, **kw)
    return {"damage": hit.damage, "weapon_name": w.kill_icon, "weapon_type": w.type, "weapon_level": w.level,
            "headshot": hit.headshot, "arp": float(st.arp), "weakness": st.weakness,
            "ignore_armor": hit.ignore_armor}


ARMOR_PARTS = ((2, (0, 3, 6)), (5, (1,)), (4, (4, 7)), (1, (2,)), (3, (5, 8)))
_model_cache: dict = {}


def merge_bytes(parts: list[bytes]) -> bytes:
    import gzip
    body = struct.pack("<i", len(parts)) + b"".join(struct.pack("<i", len(p)) for p in parts) + b"".join(parts)
    return gzip.compress(body, mtime=0)


def split_bytes(data: bytes) -> list[bytes]:
    import gzip
    if len(data) < 4:
        return []
    raw = gzip.decompress(data)
    n = struct.unpack_from("<i", raw, 0)[0]
    lengths = struct.unpack_from(f"<{n}i", raw, 4)
    out, o = [], 4 + 4 * n
    for ln in lengths:
        out.append(raw[o:o + ln])
        o += ln
    return out


def voxel_count(part: bytes) -> int:
    if len(part) < 12:
        return 0
    x, y, z = struct.unpack_from("<3i", part, 0)
    n = max(0, x) * max(0, y) * max(0, z)
    return sum(1 for b in part[12:12 + n] if b != 0xFF)


def _armor_zip() -> Path:
    from cnrserver.game.shop import DEFAULT_CONFIG
    return Path(DEFAULT_CONFIG).with_name("armor.zip")


def armor_model_data(lo: Loadout, names: dict[int, str] | None = None, zip_path: str | Path | None = None) -> bytes:
    if names is None:
        cat = _catalog()
        names = {a.id: str(cat.armors[a.id].name) for a in lo.armour if cat is not None and a.id in cat.armors}
    worn = {a.type: names.get(a.id, "") for a in lo.armour}
    key = (str(zip_path or ""), tuple(sorted(worn.items())))
    if key in _model_cache:
        return _model_cache[key]
    from zipfile import ZipFile
    ids, parts = [], []
    try:
        with ZipFile(zip_path or _armor_zip()) as z:
            files = set(z.namelist())
            for armor_type, part_ids in ARMOR_PARTS:
                name = worn.get(armor_type)
                if not name or f"Vox/{name}.voxs" not in files:
                    continue
                pieces = split_bytes(z.read(f"Vox/{name}.voxs"))
                for pid, part in zip(part_ids, pieces):
                    if voxel_count(part) > 0:
                        ids.append(pid)
                        parts.append(part)
    except (OSError, ValueError, struct.error, EOFError):
        ids, parts = [], []
    out = merge_bytes([bytes([len(ids), *ids]), *parts])
    _model_cache[key] = out
    return out
