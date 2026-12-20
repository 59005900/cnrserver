from __future__ import annotations

import random

from ..proto import message
from .arsenal import ALREADY, INVALID, NOT_EXIST, OK, PARAM_ERROR
from .catalog import COMMON, Edit, Reject, charge, load
from . import profile

ARMOR = 16
SPECIAL = (10, 11)
UGC_ARMORS = 7
DEFENSE = 0


def roll_lines(pool, count, keep=None, rng=random):
    """Roll `count` lines; line 0 is always Defense, later lines are other attributes."""
    item = message(COMMON + "ArmorPropertyItem")
    keep = {i: l for i, l in (keep or {}).items() if (i == 0) == (l.itemType == DEFENSE)}
    defence = [p for p in pool if p[0] == DEFENSE]
    used = {(l.itemType, l.weaponType) for l in keep.values()}
    choices = [p for p in pool if p[0] != DEFENSE and (p[0], p[1]) not in used]
    extra = [i for i in range(1, count) if i not in keep]
    rolls = iter(rng.sample(choices, min(len(extra), len(choices))))
    lines = []
    for i in range(count):
        if i in keep:
            lines.append(item(itemType=keep[i].itemType, weaponType=keep[i].weaponType, value=keep[i].value))
            continue
        roll = rng.choice(defence) if i == 0 and defence else next(rolls, None) if i else None
        if roll is not None:
            ptype, wtype, low, high = roll
            lines.append(item(itemType=ptype, weaponType=wtype, value=rng.randint(low, high)))
    return lines


def _copy(line):
    out = type(line)()
    out.CopyFrom(line)
    return out


def activate_attributes(entry, cfg, rng=random):
    count = sum(line.itemType not in SPECIAL for line in entry.properties)
    if not count:
        count = entry.maxItemNum or rng.choices((1, 2, 3), weights=cfg["attribute_line_weights"])[0]
        entry.properties.extend(roll_lines(cfg["pool"], count, rng=rng))
    entry.maxItemNum = count


def new_armor_data(game, rng=random):
    data = message(COMMON + "SystemArmorExtraData")()
    activate_attributes(data, game.seeds["armor"], rng)
    return data


def armor_entry(data, armor_id, system):
    if system:
        return data.systemArmors[armor_id] if armor_id in data.systemArmors else None
    group = data.ugcItems.get(UGC_ARMORS)
    if group is None or armor_id not in group.armors.properties:
        return None
    return group.armors.properties[armor_id]


def register(registry, game, rng=random):
    from . import tasks

    cfg = game.seeds["armor"]
    cat = load(game)

    @registry.req("Avatar", "reqBuySystemArmor")
    def buy(e, armor_id):
        try:
            item = cat.armors.get(armor_id)
            if item is None:
                raise Reject(PARAM_ERROR)
            if not item.isShowStore or item.isLimit or item.activityFlag:
                raise Reject(INVALID)
            with Edit(game, e) as data:
                if armor_id in data.systemArmors:
                    raise Reject(ALREADY)
                extra = new_armor_data(game, rng)
                if not item.isFree:
                    charge(e, item.purchaseType, item.purchasePrice)
                data.systemArmors[armor_id].CopyFrom(extra)
        except Reject as r:
            return e.client.onBuySystemArmorResult(r.code, armor_id, b"")
        e.client.onBuySystemArmorResult(OK, armor_id, extra.SerializeToString())

    @registry.req("Avatar", "reqEquippedArmor")
    def equip(e, armor_id, equipped, system):
        with Edit(game, e) as data:
            entry = armor_entry(data, armor_id, system)
            if system:
                kind = cat.armors[armor_id].armorType if armor_id in cat.armors else None
            else:
                kind = entry.type if entry is not None else None
            slots = data.equippeds.armors.equippeds
            if entry is not None and kind:
                current = slots.get(kind)
                if equipped:
                    slots[kind].id, slots[kind].isSystem = armor_id, bool(system)
                elif current is not None and current.id == armor_id and current.isSystem == bool(system):
                    del slots[kind]
            payload = data.equippeds.armors.SerializeToString()
        e.client.onEquippedListChanged(ARMOR, payload)

    @registry.req("Avatar", "reqArmorInlay")
    def inlay(e, armor_id, system, card_id, buy_card):
        flags = (1 if system else 0, 1 if buy_card else 0)
        try:
            card = cat.armor_cards.get(card_id)
            if card is None:
                raise Reject(PARAM_ERROR)
            with Edit(game, e) as data:
                entry = armor_entry(data, armor_id, system)
                if entry is None:
                    raise Reject(NOT_EXIST)
                if buy_card:
                    if card.isLimit or card.activityFlag:
                        raise Reject(INVALID)
                    charge(e, card.purchaseType, card.price)
                else:
                    owned = data.props.armorInlayCards
                    if owned.get(card_id, 0) < 1:
                        raise Reject(NOT_EXIST)
                    owned[card_id] -= 1
                line = next((l for l in entry.properties if l.itemType == SPECIAL[0]), None)
                if line is None:
                    line = entry.properties.add(itemType=SPECIAL[0], weaponType=0)
                line.value = card_id
        except Reject as r:
            return e.client.onArmorInlayResult(r.code, armor_id, flags[0], card_id, flags[1])
        e.client.onArmorInlayResult(OK, armor_id, flags[0], card_id, flags[1])

    @registry.req("Avatar", "reqReforgeArmor")
    def reforge(e, armor_id, system, free, locked):
        flags = (1 if system else 0, 1 if free else 0)
        try:
            locked = list(locked or [])
            prices = cfg["reforge_coins"]
            if len(locked) >= len(prices) or len(set(locked)) != len(locked):
                raise Reject(PARAM_ERROR)
            if system and (armor_id not in cat.armors or not cat.armors[armor_id].canRinse):
                raise Reject(INVALID)
            rec = profile.avatar_record(e)
            today = game.now() // 86400
            used = rec.extra.get("armor_free_reforge", [today, 0])
            used = used if used[0] == today else [today, 0]
            with Edit(game, e) as data:
                entry = armor_entry(data, armor_id, system)
                if entry is None:
                    raise Reject(NOT_EXIST)
                lines = [l for l in entry.properties if l.itemType not in SPECIAL]
                count = len(lines) or entry.maxItemNum
                if len(locked) >= count or any(not 0 <= i < len(lines) for i in locked):
                    raise Reject(PARAM_ERROR)
                fresh = roll_lines(cfg["pool"], count, keep={i: lines[i] for i in locked}, rng=rng)
                if free:
                    if used[1] >= int(cfg["free_reforges_per_day"]):
                        raise Reject(-10)
                    used[1] += 1
                else:
                    charge(e, 1, int(prices[len(locked)]))
                entry.maxItemNum = count
                del entry.tempProperties[:]
                entry.tempProperties.extend(fresh)
                payload = entry.SerializeToString()
            if free:
                rec.extra["armor_free_reforge"] = used
                profile.save(game, e)
        except Reject as r:
            return e.client.onReforgeArmorResult(r.code, armor_id, flags[0], flags[1], b"")
        e.client.onReforgeArmorResult(OK, armor_id, flags[0], flags[1], payload)
        tasks.record(game, e, "armor_reforge")

    @registry.req("Avatar", "reqReplaceArmorReforge")
    def replace(e, armor_id, system, keep_new):
        flag = 1 if system else 0
        try:
            with Edit(game, e) as data:
                entry = armor_entry(data, armor_id, system)
                if entry is None:
                    raise Reject(NOT_EXIST)
                if keep_new:
                    if not entry.tempProperties:
                        raise Reject(INVALID)
                    special = [_copy(l) for l in entry.properties if l.itemType in SPECIAL]
                    new = [_copy(l) for l in entry.tempProperties]
                    del entry.properties[:]
                    entry.properties.extend(new + special)
                del entry.tempProperties[:]
                payload = entry.SerializeToString()
        except Reject as r:
            return e.client.onReplaceArmorReforgeResult(r.code, armor_id, flag, b"")
        e.client.onReplaceArmorReforgeResult(OK, armor_id, flag, payload)
