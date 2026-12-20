from __future__ import annotations

from ..proto import message
from .armor import activate_attributes, armor_entry
from .arsenal import INVALID, NOT_EXIST, OK, PARAM_ERROR, UPLIMIT, custom_weapon
from .catalog import COMMON, Edit, Reject, charge, discounted
from .rewards import ARMOR_DEBRIS, SKIN_DEBRIS, WEAPON_DEBRIS

UGC_SKINS = 2
CAPE = 5
COIN, GEM = 1, 2
EDITABLE = ("type", "powerPoint", "fireRatePoint", "accuracyPoint", "clipPoint", "reloadTimePoint", "validRangePoint",
            "arpPoint", "moveSpeedPoint", "aimRate", "attackRangePoint")


def register(registry, game):
    from . import tasks

    weapons_cfg, armor_cfg = game.seeds["arsenal"], game.seeds["armor"]

    def pay_counter(data, field, amount):
        if getattr(data.props, field) < amount:
            raise Reject(-11)
        setattr(data.props, field, getattr(data.props, field) - amount)

    @registry.req("Avatar", "reqUpgradeCustomWeaponNew")
    def upgrade(e, weapon_id, level, kind):
        try:
            with Edit(game, e) as data:
                prop = custom_weapon(data, weapon_id)
                if prop is None:
                    raise Reject(NOT_EXIST)
                current = prop.extraData.level
                if level != current + 1:
                    raise Reject(PARAM_ERROR)
                if level > int(weapons_cfg["custom_max_level"]):
                    raise Reject(UPLIMIT)
                if level == 1:
                    tier = "3_high_zoom" if prop.type == 3 and prop.aimRate > 2 else str(prop.type)
                    amount = weapons_cfg["custom_activation"].get(tier, {}).get(str(kind))
                    if not amount:
                        raise Reject(INVALID)
                    if e.props.get("subscriptionExpiryTime", 0) > game.now():
                        amount = discounted(amount, weapons_cfg["custom_activation_vip_rate"])
                    if kind == WEAPON_DEBRIS:
                        pay_counter(data, "weaponDebris", amount)
                    else:
                        charge(e, kind, amount)
                else:
                    price = weapons_cfg["custom_upgrade"].get(str(int(prop.type)), {})
                    if kind == COIN and price.get("coins"):
                        charge(e, COIN, int(price["coins"]))
                    elif kind == GEM and price.get("gems"):
                        charge(e, GEM, int(price["gems"]))
                    elif kind == 3 and price.get("card"):
                        pay_counter(data, weapons_cfg["custom_upgrade_card_currency"], int(price["card"]))
                    else:
                        raise Reject(INVALID)
                prop.extraData.level = level
        except Reject as r:
            return e.client.onUpgradeCustomWeaponNewResult(r.code, weapon_id, level)
        e.client.onUpgradeCustomWeaponNewResult(OK, weapon_id, level)
        if level > 1:
            tasks.record(game, e, "weapon_upgrade")

    @registry.req("Avatar", "reqResetCustomWeaponAttribute")
    def reset(e, weapon_id, is_add, blob):
        try:
            try:
                wanted = message(COMMON + "WeaponProperty").FromString(bytes(blob))
            except Exception:
                raise Reject(PARAM_ERROR)
            with Edit(game, e) as data:
                prop = custom_weapon(data, weapon_id)
                if prop is None:
                    raise Reject(NOT_EXIST)
                for field in EDITABLE:
                    setattr(prop, field, getattr(wanted, field))
                if not is_add:
                    prop.resetTime += 1
                payload = prop.SerializeToString()
        except Reject as r:
            return e.client.onResetCustomWeaponAttributeResult(r.code, weapon_id, b"")
        e.client.onResetCustomWeaponAttributeResult(OK, weapon_id, payload)

    @registry.req("Avatar", "reqActiveCustomArmorNew")
    def active_armor(e, armor_id, kind):
        try:
            with Edit(game, e) as data:
                prop = armor_entry(data, armor_id, False)
                if prop is None:
                    raise Reject(NOT_EXIST)
                if prop.level >= 1:
                    raise Reject(-2)
                piece = "cape" if prop.type == CAPE else "armor"
                if kind == GEM:
                    charge(e, GEM, int(armor_cfg[f"custom_{piece}_gems"]))
                elif kind == ARMOR_DEBRIS:
                    pay_counter(data, "armorDebris", int(armor_cfg[f"custom_{piece}_debris"]))
                else:
                    raise Reject(INVALID)
                activate_attributes(prop, armor_cfg)
                prop.level = 1
                payload = prop.SerializeToString()
        except Reject as r:
            return e.client.onActiveCustomArmorNewResult(r.code, armor_id, b"")
        e.client.onActiveCustomArmorNewResult(OK, armor_id, payload)

    @registry.req("Avatar", "reqActiveCustomSkinNew")
    def active_skin(e, skin_id, kind):
        try:
            with Edit(game, e) as data:
                group = data.ugcItems.get(UGC_SKINS)
                if group is None or skin_id not in group.skins.properties:
                    raise Reject(NOT_EXIST)
                prop = group.skins.properties[skin_id]
                if prop.level >= 1:
                    raise Reject(-2)
                if kind == COIN:
                    charge(e, COIN, int(armor_cfg["custom_skin_coins"]))
                elif kind == SKIN_DEBRIS:
                    pay_counter(data, "skinDebris", int(armor_cfg["custom_skin_debris"]))
                else:
                    raise Reject(INVALID)
                prop.level = 1
        except Reject as r:
            return e.client.onActiveCustomSkinNewResult(r.code, skin_id)
        e.client.onActiveCustomSkinNewResult(OK, skin_id)
        tasks.record(game, e, "custom_skin")
