from __future__ import annotations

import logging

from .catalog import WEAPON_EFFECT_FIELDS, Edit, Reject, can_pay, charge, discounted, load

log = logging.getLogger(__name__)
OK, PARAM_ERROR = 200, 201
INVALID, ALREADY, NOT_EXIST, UPLIMIT, NOT_ENOUGH = -1, -2, -9, -10, -11
STONE, CORE = 28, 32
DEBRIS_EXCHANGE, COMPONENT_EXCHANGE = 29, 33
UGC_WEAPONS = 1


def inlay_slots(grade: int) -> int:
    return {2: 1, 3: 1, 4: 2, 5: 2, 6: 3}.get(int(grade), 0)


def take(counter, key, amount: int) -> None:
    have = counter.get(key, 0)
    if have < amount:
        raise Reject(NOT_ENOUGH)
    if have <= amount:
        del counter[key]
    else:
        counter[key] = have - amount


def custom_weapon(data, weapon_id):
    group = data.ugcItems.get(UGC_WEAPONS)
    if group is None or weapon_id not in group.weapons.properties:
        return None
    return group.weapons.properties[weapon_id]


def weapon_extra(data, weapon_id, system):
    if system:
        return data.systemWeapons[weapon_id] if weapon_id in data.systemWeapons else None
    prop = custom_weapon(data, weapon_id)
    return None if prop is None else prop.extraData


def pad_inlays(extra) -> int:
    slots = inlay_slots(extra.grade)
    while len(extra.inlayCards) < slots:
        extra.inlayCards.append(0)
    return slots


def register(registry, game):
    from . import tasks

    cfg = game.seeds["arsenal"]
    cat = load(game)

    def run(reply, fn, *args):
        try:
            fn(*args)
        except Reject as r:
            reply(r.code)

    @registry.req("Avatar", "reqUpgradeWeaponGrade")
    def upgrade_grade(e, system, weapon_id):
        reply = lambda code, grade=0: e.client.onReqUpgradeWeaponGrade(code, 1 if system else 0, weapon_id, grade)

        def go():
            with Edit(game, e) as data:
                extra = weapon_extra(data, weapon_id, system)
                if extra is None:
                    raise Reject(NOT_EXIST)
                if system:
                    item = cat.weapons.get(weapon_id)
                    if item is None:
                        raise Reject(PARAM_ERROR)
                    current, top = extra.grade or item.defaultGrade, item.maxGrade
                else:
                    current, top = extra.grade or 1, int(cfg["custom_max_grade"])
                target = current + 1
                if target > top:
                    raise Reject(UPLIMIT)
                cost = cfg["grade_costs"].get(str(target), {})
                stones, cores = int(cost.get("stones", 0)), int(cost.get("cores", 0))
                props = data.props
                if props.weaponGradeStones < stones:
                    raise Reject(NOT_ENOUGH)
                if cores:
                    take(props.weaponGradeCores, int(cost["core_grade"]), cores)
                props.weaponGradeStones -= stones
                extra.grade = target
                pad_inlays(extra)
            reply(OK, target)
            if target > 3:
                tasks.record(game, e, "weapon_grade_b")
        run(reply, go)

    @registry.req("Avatar", "reqUnlockWeaponSlots")
    def unlock_slots(e):
        def go():
            const = cat.const
            with Edit(game, e) as data:
                current = data.equippeds.weaponLimitNum
                if current >= const.maxWeaponSlotNum or current >= len(const.weaponSlotsUnLockCoinCost):
                    raise Reject(UPLIMIT)
                if e.props.get("level", 1) < const.weaponSlotsUnLockLv[current]:
                    raise Reject(INVALID)
                charge(e, 1, const.weaponSlotsUnLockCoinCost[current])
                data.equippeds.weaponLimitNum = current + 1
            e.client.onUnlockWeaponSlotsResult(OK, current + 1)
        run(lambda code: e.client.onUnlockWeaponSlotsResult(code, 0), go)

    @registry.req("Avatar", "reqExchangeSystemWeapon")
    def exchange_weapon(e, weapon_id):
        def go():
            item = cat.weapons.get(weapon_id)
            if item is None:
                raise Reject(PARAM_ERROR)
            if item.exchangeType not in (DEBRIS_EXCHANGE, COMPONENT_EXCHANGE) or not item.debris:
                raise Reject(INVALID)
            with Edit(game, e) as data:
                if weapon_id in data.systemWeapons:
                    raise Reject(ALREADY)
                if item.exchangeType == COMPONENT_EXCHANGE:
                    take(data.props.weaponComponents, item.defaultGrade, item.debris)
                else:
                    take(data.props.systemWeaponDebris, weapon_id, item.debris)
                entry = data.systemWeapons[weapon_id]
                entry.grade = item.defaultGrade
                entry.level = min(item.lvInfos) if item.lvInfos else 1
                data.props.weaponTryCards.pop(weapon_id, None)
            e.client.onReqExchangeSystemWeapon(OK, weapon_id)
        run(lambda code: e.client.onReqExchangeSystemWeapon(code, weapon_id), go)

    @registry.req("Avatar", "reqExchangeSystemWeaponComponent")
    def exchange_component(e, grade, num, target_type, target_grade):
        def go():
            rates = cfg["component_rates"].get(str(grade))
            if not rates or num < 1:
                raise Reject(PARAM_ERROR)
            if target_type == STONE:
                per = rates["stones"]
            elif target_type == CORE and target_grade in (4, 5):
                per = rates["core_a" if target_grade == 4 else "core_s"]
            else:
                raise Reject(PARAM_ERROR)
            gained = int(per) * num
            with Edit(game, e) as data:
                take(data.props.weaponComponents, grade, num)
                if target_type == STONE:
                    data.props.weaponGradeStones += gained
                else:
                    cores = data.props.weaponGradeCores
                    cores[target_grade] = cores.get(target_grade, 0) + gained
            e.client.onReqExchangeSystemWeaponComponent(OK, grade, num, target_type, target_grade, gained)
        run(lambda code: e.client.onReqExchangeSystemWeaponComponent(code, grade, num, target_type, target_grade, 0),
            go)

    @registry.req("Avatar", "reqActiveSystemWeaponSkin")
    def active_weapon_skin(e, skin_id, debris_exchange):
        def go():
            skin = cat.weapon_skins.get(skin_id)
            if skin is None:
                raise Reject(PARAM_ERROR)
            with Edit(game, e) as data:
                if skin_id in data.systemWeaponSkins:
                    raise Reject(ALREADY)
                if debris_exchange:
                    if not skin.debris:
                        raise Reject(INVALID)
                    take(data.props.weaponSkinDebris, skin_id, skin.debris)
                else:
                    if not skin.isShowStore or skin.isLimit or skin.activityFlag:
                        raise Reject(INVALID)
                    charge(e, skin.purchasedType, discounted(skin.price, skin.offRate))
                data.systemWeaponSkins.append(skin_id)
            e.client.onReqActiveSystemWeaponSkin(OK, skin_id, 1 if debris_exchange else 0)
        run(lambda code: e.client.onReqActiveSystemWeaponSkin(code, skin_id, 1 if debris_exchange else 0), go)

    @registry.req("Avatar", "reqEquippedSystemWeaponSkin")
    def equip_weapon_skin(e, skin_id):
        def go():
            skin = cat.weapon_skins.get(skin_id)
            if skin is None:
                raise Reject(PARAM_ERROR)
            with Edit(game, e) as data:
                if skin.weaponId not in data.systemWeapons:
                    raise Reject(NOT_EXIST)
                if not skin.isDefault and skin_id not in data.systemWeaponSkins:
                    raise Reject(NOT_EXIST)
                data.systemWeapons[skin.weaponId].skinId = skin_id
            e.client.onReqEquippedSystemWeaponSkin(OK, skin_id)
        run(lambda code: e.client.onReqEquippedSystemWeaponSkin(code, skin_id), go)

    @registry.req("Avatar", "reqActiveSystemMould")
    def active_mould(e, mould_id):
        def go():
            mould = cat.moulds.get(mould_id)
            if mould is None:
                raise Reject(PARAM_ERROR)
            with Edit(game, e) as data:
                if mould_id in data.activedSystemMoulds:
                    raise Reject(ALREADY)
                if mould.isVip and e.props.get("subscriptionExpiryTime", 0) <= game.now():
                    raise Reject(INVALID)
                if not mould.isFree and not mould.isVip:
                    charge(e, mould.purchasedType, discounted(mould.price, mould.offRate))
                data.activedSystemMoulds.append(mould_id)
            e.client.onActiveSystemMouldResult(OK, mould_id)
        run(lambda code: e.client.onActiveSystemMouldResult(code, mould_id), go)

    @registry.req("Avatar", "reqBuyWeaponEffect")
    def buy_effect(e, effect_id, num):
        def go():
            effect = cat.weapon_effects.get(effect_id)
            if effect is None or num < 1:
                raise Reject(PARAM_ERROR)
            if effect.isLimit or effect.activityFlag:
                raise Reject(INVALID)
            with Edit(game, e) as data:
                charge(e, effect.purchaseType, effect.price * num)
                owned = data.props.weaponEffects
                owned[effect_id] = owned.get(effect_id, 0) + num
            e.client.onBuyWeaponEffectResult(OK, effect_id, num)
        run(lambda code: e.client.onBuyWeaponEffectResult(code, effect_id, num), go)

    @registry.req("Avatar", "reqUseWeaponEffect")
    def use_effect(e, weapon_id, system, effect_id, buy):
        flags = (1 if system else 0, 1 if buy else 0)

        def go():
            effect = cat.weapon_effects.get(effect_id)
            if effect is None or effect.type not in WEAPON_EFFECT_FIELDS:
                raise Reject(PARAM_ERROR)
            with Edit(game, e) as data:
                prop = None if system else custom_weapon(data, weapon_id)
                if prop is None:
                    raise Reject(NOT_EXIST)
                if buy:
                    if effect.isLimit or effect.activityFlag:
                        raise Reject(INVALID)
                    charge(e, effect.purchaseType, effect.price)
                else:
                    owned = data.props.weaponEffects
                    if owned.get(effect_id, 0) < 1:
                        raise Reject(NOT_EXIST)
                    owned[effect_id] -= 1
                field = WEAPON_EFFECT_FIELDS[effect.type]
                setattr(prop, field, effect_id)
            e.client.onUseWeaponEffectResult(OK, weapon_id, flags[0], effect_id, flags[1])
        run(lambda code: e.client.onUseWeaponEffectResult(code, weapon_id, flags[0], effect_id, flags[1]), go)
