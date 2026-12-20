from __future__ import annotations

from bisect import bisect_right

from google.protobuf import json_format

from ..proto import message
from . import hooks, profile
from .catalog import load

COMMON = "riovox.protocol.common.client."
COIN, GEM, GIFT_BOX, WEAPON, SKIN, WEAPON_TRY_CARD, WEAPON_CUT_CARD, DOUBLE_CARD, NICK_CARD = 1, 2, 3, 4, 5, 6, 7, 8, 9
GUILD_COIN, GUILD_FUND, EXP, TASK_ATP, GUILD_ATP, TEXTURE_PKG, ARMOR = 10, 11, 12, 13, 14, 15, 16
WEAPON_DEBRIS, ARMOR_DEBRIS, SKIN_DEBRIS, MAP_BLOCK, WEAPON_EFFECT, ARMOR_EFFECT, ARMOR_INLAY_CARD = 17, 18, 19, 20, 21, 22, 23
XMAS_CANDY, WEAPON_MOULD, WEAPON_SKIN_DEBRIS, WEAPON_INLAY_DEBRIS, GRADE_STONE, SYSTEM_WEAPON_DEBRIS = 24, 25, 26, 27, 28, 29
WEAPON_INLAY_CARD, WEAPON_SKIN, GRADE_CORE, WEAPON_COMPONENT, EASTER_EGG, VIP_DAY = 30, 31, 32, 33, 34, 35

BALANCES = {COIN: "coins", GEM: "gems", GIFT_BOX: "giftBoxes", GUILD_COIN: "guildCoin"}
COUNTERS = {DOUBLE_CARD: "doubleRewardCards", NICK_CARD: "nickNameCard", WEAPON_DEBRIS: "weaponDebris",
            ARMOR_DEBRIS: "armorDebris", SKIN_DEBRIS: "skinDebris", WEAPON_INLAY_DEBRIS: "weaponInlayDebris",
            GRADE_STONE: "weaponGradeStones"}
ITEM_COUNTERS = {WEAPON_EFFECT: "weaponEffects", ARMOR_EFFECT: "armorEffects", ARMOR_INLAY_CARD: "armorInlayCards",
                 WEAPON_INLAY_CARD: "weaponInlayCards", WEAPON_SKIN_DEBRIS: "weaponSkinDebris",
                 SYSTEM_WEAPON_DEBRIS: "systemWeaponDebris", GRADE_CORE: "weaponGradeCores",
                 WEAPON_COMPONENT: "weaponComponents"}
EXTERNAL = {GUILD_FUND, TASK_ATP, GUILD_ATP, XMAS_CANDY, EASTER_EGG}


def reward_list(items=()):
    rl = message(COMMON + "RewardList")()
    for item in items:
        rl.rewards.add(**_fields(item))
    return rl


def _fields(item) -> dict:
    if isinstance(item, dict):
        return {k: v for k, v in item.items() if v not in (None, 0, 0.0, b"")}
    return {f.name: v for f, v in item.ListFields()}


def owned(rec, item) -> bool:
    f = _fields(item)
    kind, item_id, data = f.get("type", 0), f.get("itemId", 0), rec.avatar_data
    if kind == WEAPON:
        return str(item_id) in data.get("systemWeapons", {})
    if kind == ARMOR:
        return str(item_id) in data.get("systemArmors", {})
    if kind == SKIN:
        return item_id in data.get("systemSkins", [])
    if kind == WEAPON_SKIN:
        return item_id in data.get("systemWeaponSkins", [])
    if kind == TEXTURE_PKG:
        return item_id in data.get("texturePkgs", [])
    if kind == WEAPON_MOULD:
        return item_id in data.get("activedSystemMoulds", [])
    if kind == MAP_BLOCK:
        return item_id in data.get("customMapBlocks", [])
    return False


def level_for_exp(game, current_level: int, exp: int) -> int:
    return max(current_level, bisect_right(game.levels, exp))


def grant(game, entity, items, save: bool = True):
    rec = profile.avatar_record(entity)
    data = rec.avatar_data
    props = data.setdefault("props", {})
    changes: dict[str, int] = {}

    def prop(name):
        return changes.get(name, entity.props.get(name, 0))

    granted = reward_list()
    for item in items:
        f = _fields(item)
        kind, num, item_id = f.get("type", 0), f.get("num", 0), f.get("itemId", 0)
        key = str(item_id)
        if kind in BALANCES:
            changes[BALANCES[kind]] = prop(BALANCES[kind]) + num
        elif kind == EXP:
            changes["exp"] = prop("exp") + num
            changes["level"] = level_for_exp(game, prop("level") or 1, changes["exp"])
        elif kind == VIP_DAY:
            start = max(prop("subscriptionExpiryTime"), game.now())
            changes["subscriptionExpiryTime"] = start + num * 86400
            changes["subscriptionLevel"] = max(prop("subscriptionLevel"), 1)
        elif kind in COUNTERS:
            props[COUNTERS[kind]] = props.get(COUNTERS[kind], 0) + num
        elif kind in ITEM_COUNTERS:
            table = props.setdefault(ITEM_COUNTERS[kind], {})
            table[key] = table.get(key, 0) + num
        elif kind == WEAPON:
            weapon = load(game).weapons.get(item_id)
            minimum = min(weapon.lvInfos) if weapon and weapon.lvInfos else 1
            grade = f.get("grade") or (weapon and weapon.defaultGrade) or 1
            entry = data.setdefault("systemWeapons", {}).setdefault(key, {"grade": grade})
            f["level"] = max(minimum, f.get("level", 0))
            entry["level"] = max(entry.get("level", 0), f["level"])
            props.get("weaponTryCards", {}).pop(key, None)
        elif kind == ARMOR:
            armors = data.setdefault("systemArmors", {})
            armor = message(COMMON + "SystemArmorExtraData")
            if armors.get(key):
                extra = json_format.ParseDict(armors[key], armor())
            elif f.get("extraData"):
                extra = armor.FromString(f["extraData"])
            else:
                from .armor import new_armor_data
                extra = new_armor_data(game)
            armors[key] = json_format.MessageToDict(extra)
            f["extraData"] = extra.SerializeToString()
        elif kind == WEAPON_TRY_CARD:
            cards = props.setdefault("weaponTryCards", {})
            if key not in data.get("systemWeapons", {}):
                old = cards.get(key, {})
                expire = max(int(old.get("expire", 0)), game.now()) + f.get("limit", 0)
                cards[key] = {"level": max(old.get("level", 0), f.get("level", 1)), "expire": str(expire)}
        elif kind == WEAPON_CUT_CARD:
            props.setdefault("weaponCutCards", {})[key] = {"cut": f.get("cut", 0.0),
                                                          "expire": str(game.now() + f.get("limit", 0))}
        elif kind in (SKIN, WEAPON_SKIN, TEXTURE_PKG, WEAPON_MOULD, MAP_BLOCK):
            field = {SKIN: "systemSkins", WEAPON_SKIN: "systemWeaponSkins", TEXTURE_PKG: "texturePkgs",
                     WEAPON_MOULD: "activedSystemMoulds", MAP_BLOCK: "customMapBlocks"}[kind]
            owned_list = data.setdefault(field, [])
            if item_id not in owned_list:
                owned_list.append(item_id)
        elif kind in EXTERNAL:
            for book in hooks.get(game, "reward"):
                if book(entity, f):
                    break
        else:
            continue
        granted.rewards.add(**{k: v for k, v in f.items() if k != "grade"})
    if changes:
        entity.set(**changes)
    if save:
        profile.save(game, entity)
    return granted
