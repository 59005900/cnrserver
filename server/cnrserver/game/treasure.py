import logging
import random
from zipfile import ZipFile, BadZipFile

from google.protobuf.message import DecodeError

from ..proto import message
from . import hooks, profile, rewards as R
from .catalog import WEAPON_EFFECT_FIELDS
from .shop import DEFAULT_CONFIG

COMMON = "riovox.protocol.common.client."
SLOT_TYPES = {"weapon": 1, "activity": 2, "debris": 3, "weapon_effect": 4, "coin": 5, "grade": 6, "armor": 7,
              "armor_inlay_card": 8, "gem": 9}
GRADES = {2: "C", 3: "B", 4: "A", 5: "S", 6: "S"}
log = logging.getLogger(__name__)


DEFAULT_EFFECT_IDS = (225, 206, 203)


class Catalog:
    def __init__(self, path, extra_weapons=(), exclude_weapons=(), effect_ids=DEFAULT_EFFECT_IDS):
        self.weapons, self.wheel_weapons, self.armors, self.effects, self.armor_cards = {}, {}, [], [], []
        self.by_grade = {grade: [] for grade in "CBAS"}
        self.skins = [[], []]
        try:
            with ZipFile(path) as z:
                def table(name, msg, field):
                    return getattr(message(COMMON + msg).FromString(z.read(name)), field)
                plain = lambda v: not v.isLimit and not v.activityFlag  # noqa: E731
                weapons = table("system_weapon.data", "SystemWeapons", "weapons")
                exclude, extra = set(exclude_weapons), set(extra_weapons)
                self.weapons = {i: w for i, w in weapons.items() if w.name not in exclude
                                and w.isTryCardSlots and w.isShowStore and plain(w) and w.lvInfos}
                self.wheel_weapons = {**self.weapons, **{i: w for i, w in weapons.items()
                                                         if w.name in extra and w.name not in exclude and w.lvInfos}}
                missing = (extra | exclude) - {w.name for w in weapons.values()}
                if missing:
                    log.warning("treasure.toml: unknown weapon names %s", sorted(missing))
                for i, w in sorted(self.wheel_weapons.items()):
                    if 2 <= w.defaultGrade <= 5:
                        self.by_grade[GRADES[w.defaultGrade]].append(i)
                armors = table("system_armor.data", "SystemArmors", "armors")
                self.armors = sorted(i for i, a in armors.items() if a.isShowStore and plain(a))
                effects = table("weapon_effect.data", "AllWeaponEffect", "allEffects")
                self.effects = [i for i in effect_ids if i in effects and effects[i].type in WEAPON_EFFECT_FIELDS]
                inlay = table("armor_inlay.data", "InlayCardArmorMap", "cards")
                self.armor_cards = sorted(i for i, c in inlay.items() if plain(c))
                skins = table("system_weapon_skin.data", "SystemWeaponSkins", "skins")
                self.skins = [sorted((i, GRADES.get(s.grade, "C")) for i, s in skins.items()
                                     if s.activityFlag == f"ChestOnly#{n}") for n in (1, 2)]
        except (OSError, KeyError, BadZipFile, DecodeError) as exc:
            log.warning("Treasure catalogue unavailable: %s", exc)


def _catalog(game) -> Catalog:
    if not isinstance(getattr(game, "treasure_catalog", None), Catalog):
        wheel_cfg = game.seeds["treasure"]["wheel"]
        game.treasure_catalog = Catalog(game.config.get("catalog_path", DEFAULT_CONFIG),
                                        wheel_cfg.get("extra_weapons", ()), wheel_cfg.get("exclude_weapons", ()),
                                        wheel_cfg.get("weapon_effect_ids", DEFAULT_EFFECT_IDS))
    return game.treasure_catalog


def _fallback(game, kind, grade=None):
    fb = game.seeds["treasure"]["wheel"]["fallback"]
    return fb["weapon"][grade] if kind == "weapon" else fb["armor"]


def _slot_grade(game, index):
    cfg = game.seeds["treasure"]["wheel"]
    return cfg["weapon_grades"][cfg["layout"][:index].count("weapon")]


def _slot_item(game, index, rec=None):
    cat = _catalog(game)
    cfg = game.seeds["treasure"]["wheel"]
    name = cfg["layout"][index]
    item_id = 0
    if name == "weapon" and cat.wheel_weapons:
        grade = _slot_grade(game, index)
        pool = cat.by_grade[grade]
        owned = rec.avatar_data.get("systemWeapons", {}) if rec else {}
        free = [i for i in pool if str(i) not in owned]
        if not free:
            return {"type": SLOT_TYPES[_fallback(game, "weapon", grade)], "itemId": 0}
        item_id = random.choice(free)
    elif name == "armor" and cat.armors:
        owned = rec.avatar_data.get("systemArmors", {}) if rec else {}
        free = [i for i in cat.armors if str(i) not in owned]
        if not free:
            return {"type": SLOT_TYPES[_fallback(game, "armor")], "itemId": 0}
        item_id = random.choice(free)
    return {"type": SLOT_TYPES[name], "itemId": item_id}


def _slot_valid(game, rec, index, slot):
    cat = _catalog(game)
    name = game.seeds["treasure"]["wheel"]["layout"][index]
    if name == "weapon" and cat.wheel_weapons:
        grade = _slot_grade(game, index)
        owned = rec.avatar_data.get("systemWeapons", {})
        free = [i for i in cat.by_grade[grade] if str(i) not in owned]
        if not free:
            return slot == {"type": SLOT_TYPES[_fallback(game, "weapon", grade)], "itemId": 0}
        return slot["type"] == SLOT_TYPES["weapon"] and slot["itemId"] in free
    if name == "armor" and cat.armors:
        owned = rec.avatar_data.get("systemArmors", {})
        free = [i for i in cat.armors if str(i) not in owned]
        if not free:
            return slot == {"type": SLOT_TYPES[_fallback(game, "armor")], "itemId": 0}
        return slot["type"] == SLOT_TYPES["armor"] and slot["itemId"] in free
    return slot["type"] == SLOT_TYPES[name]


def wheel(game, rec):
    layout = game.seeds["treasure"]["wheel"]["layout"]
    slots = rec.extra.get("slot_wheel")
    changed = not slots or len(slots) != len(layout)
    if changed:
        slots = rec.extra["slot_wheel"] = [_slot_item(game, i, rec) for i in range(len(layout))]
    for i, slot in enumerate(slots):
        if not _slot_valid(game, rec, i, slot):
            slots[i] = _slot_item(game, i, rec)
            changed = True
    if changed:
        game.avatars.save(rec)
    return slots


def previews(game, rec=None):
    if rec is None:
        return [_slot_item(game, i) for i in range(len(game.seeds["treasure"]["wheel"]["layout"]))]
    return [dict(s) for s in wheel(game, rec)]


def _prize(game, rec, name, item_id):
    cfg = game.seeds["treasure"]["wheel"]
    cat = _catalog(game)
    if name == "coin":
        return {"type": R.COIN, "num": random.choice(cfg["coins"])}
    if name == "gem":
        return {"type": R.GEM, "num": random.choice(cfg["gems"])}
    if name == "grade":
        return {"type": R.GRADE_STONE, "num": random.choice(cfg["grade_stones"])}
    if name == "debris":
        return {"type": random.choice((R.WEAPON_DEBRIS, R.ARMOR_DEBRIS, R.SKIN_DEBRIS)),
                "num": random.choice(cfg["debris"])}
    if name == "activity":
        cards = cfg["activity"]
        owned = rec.avatar_data.get("systemWeapons", {})
        trials = [i for i in cat.weapons if str(i) not in owned]
        discounts = [i for i in trials if cat.weapons[i].isCutCardSlots]
        weights = dict(cards["weights"])
        if not trials:
            weights.pop("trial", None)
        if not discounts:
            weights.pop("discount", None)
        kind = random.choices(list(weights), weights=list(weights.values()))[0]
        if kind == "trial":
            wid = random.choice(trials)
            return {"type": R.WEAPON_TRY_CARD, "itemId": wid, "level": min(cat.weapons[wid].lvInfos),
                    "limit": cards["duration_seconds"], "num": 1}
        if kind == "discount":
            return {"type": R.WEAPON_CUT_CARD, "itemId": random.choice(discounts),
                    "limit": cards["duration_seconds"], "cut": cards["discount_multiplier"], "num": 1}
        return {"type": {"double_reward": R.DOUBLE_CARD, "nickname": R.NICK_CARD}[kind], "num": 1}
    if name == "weapon_effect" and cat.effects:
        return {"type": R.WEAPON_EFFECT, "itemId": random.choice(cat.effects), "num": random.choice(cfg["weapon_effects"])}
    if name == "armor_inlay_card" and cat.armor_cards:
        return {"type": R.ARMOR_INLAY_CARD, "itemId": random.choice(cat.armor_cards),
                "num": random.choice(cfg["armor_inlay_cards"])}
    if name == "weapon" and item_id in cat.wheel_weapons:
        if str(item_id) in rec.avatar_data.get("systemWeapons", {}):
            return {"type": R.COIN, "num": cfg["duplicate_weapon_coins"]}
        w = cat.wheel_weapons[item_id]
        return {"type": R.WEAPON, "itemId": item_id, "num": 1, "level": min(w.lvInfos), "grade": w.defaultGrade}
    if name == "armor" and item_id:
        if str(item_id) in rec.avatar_data.get("systemArmors", {}):
            return {"type": R.ARMOR_DEBRIS, "num": cfg["duplicate_armor_debris"]}
        return {"type": R.ARMOR, "itemId": item_id, "num": 1}
    return {"type": R.COIN, "num": random.choice(cfg["coins"])}


def draw_type(game):
    rates = game.seeds["treasure"]["wheel"]["rates"]
    names = list(rates)
    return random.choices(names, weights=[rates[n] for n in names])[0]


def draw_skin(game, chest):
    pool = _catalog(game).skins[chest]
    rates = game.seeds["treasure"]["skin_chest"][f"rates_{chest + 1}"]
    return random.choices(pool, weights=[rates[g] for _, g in pool])[0]


def register(registry, game):
    cfg = game.seeds["treasure"]
    layout = cfg["wheel"]["layout"]
    if layout.count("weapon") != 4 or sorted(cfg["wheel"]["weapon_grades"]) != sorted("CBAS"):
        raise ValueError("treasure.toml: expected one weapon slot each for C, B, A and S")
    if len(layout) != 12 or set(layout) != set(SLOT_TYPES) or set(cfg["wheel"]["rates"]) != set(SLOT_TYPES):
        raise ValueError("treasure.toml: the wheel needs 12 slots covering every prize type, and a rate per type")

    @registry.req("Avatar", "reqNewSlots")
    def primary(e, free):
        reply = e.client.onNewSlotsResult
        rec = profile.avatar_record(e)
        if free not in (0, 1):
            return reply(201, 0, b"", 0, b"")
        today = game.now() // 86400
        if free and (e.props["subscriptionExpiryTime"] <= game.now() or rec.extra.get("vip_draw_day") == today):
            return reply(-1, 1, b"", 0, b"")
        perk = None if free else next((p for p in hooks.get(game, "free_prop_slot") if p(e, False)), None)
        if not free and perk is None and e.props["giftBoxes"] < 1:
            return reply(-5, 0, b"", 0, b"")
        slots = wheel(game, rec)
        name = draw_type(game)
        index = random.choice([i for i, n in enumerate(layout) if n == name])
        shown = next(k for k, v in SLOT_TYPES.items() if v == slots[index]["type"])
        prize = _prize(game, rec, shown, slots[index]["itemId"])
        if free:
            rec.extra["vip_draw_day"] = today
        elif perk is not None:
            perk(e, True)
        else:
            e.set(giftBoxes=e.props["giftBoxes"] - 1)
        result = R.grant(game, e, [prize], save=False)
        slots[index] = _slot_item(game, index, rec)
        profile.save(game, e)
        reply(200, free, result.SerializeToString(), index,
              message(COMMON + "SlotShowItem")(**slots[index]).SerializeToString())

    @registry.req("Avatar", "reqSlotSystemWeaponSkinOrDebris")
    def skin(e, chest):
        reply = e.client.onReqSlotSystemWeaponSkinOrDebris
        chest_cfg = cfg["skin_chest"]
        if chest not in (0, 1) or not _catalog(game).skins[chest]:
            return reply(201, chest, 0, b"")
        if e.props["giftBoxes"] < chest_cfg["cost_gift_boxes"]:
            return reply(-5, chest, 0, b"")
        item, grade = draw_skin(game, chest)
        rec = profile.avatar_record(e)
        if item in rec.avatar_data.get("systemWeaponSkins", []):
            prize = {"type": R.WEAPON_DEBRIS, "num": chest_cfg["duplicate_debris"][grade]}
        else:
            prize = {"type": R.WEAPON_SKIN, "itemId": item, "num": 1}
        e.set(giftBoxes=e.props["giftBoxes"] - chest_cfg["cost_gift_boxes"])
        reply(200, chest, item, R.grant(game, e, [prize]).SerializeToString())
