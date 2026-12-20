from __future__ import annotations

import logging

from . import chat, offers as O, profile, rewards as R
from .armor import new_armor_data
from .arsenal import ALREADY, INVALID, OK, PARAM_ERROR, UPLIMIT
from .catalog import Edit, Reject, can_pay, charge, discounted, load

log = logging.getLogger(__name__)
TRY_CARD, CUT_CARD = 6, 7


def _sellable(item) -> bool:
    return item.isShowStore and not item.isLimit and not item.activityFlag


def register(registry, game):
    cat = load(game)
    offers = game.seeds.get("store", {})

    @registry.req("Avatar", "reqBuyTexturePkg")
    def texture(e, pkg_id):
        try:
            pkg = cat.texture_pkgs.get(pkg_id)
            if pkg is None:
                raise Reject(PARAM_ERROR)
            with Edit(game, e) as data:
                if pkg_id in data.texturePkgs:
                    raise Reject(ALREADY)
                charge(e, pkg.purchasedType, pkg.price)
                data.texturePkgs.append(pkg_id)
        except Reject as r:
            return e.client.onBuyTexturePkgResult(r.code, pkg_id)
        e.client.onBuyTexturePkgResult(OK, pkg_id)

    @registry.req("Avatar", "reqBuySystemItemGroup")
    def buy_all(e, weapon_ids, skin_ids, armor_ids, weapon_skin_ids):
        lists = [list(weapon_ids), list(skin_ids), list(armor_ids), list(weapon_skin_ids)]
        try:
            armor_data = []
            with Edit(game, e) as data:
                totals: dict[int, int] = {}

                def add(kind, price):
                    totals[kind] = totals.get(kind, 0) + price

                for wid in lists[0]:
                    item = cat.weapons.get(wid)
                    if item is None or not item.lvInfos:
                        raise Reject(PARAM_ERROR)
                    if not _sellable(item) or item.unLockLv > e.props.get("level", 1):
                        raise Reject(INVALID)
                    if wid in data.systemWeapons:
                        raise Reject(ALREADY)
                    level = min(item.lvInfos)
                    info = item.lvInfos[level]
                    add(info.purchasedType, 0 if item.isFree else discounted(info.price, info.offRate))
                    entry = data.systemWeapons[wid]
                    entry.grade, entry.level = item.defaultGrade, level
                    data.props.weaponTryCards.pop(wid, None)
                for sid in lists[1]:
                    item = cat.skins.get(sid)
                    if item is None:
                        raise Reject(PARAM_ERROR)
                    if not _sellable(item) or item.unLockLv > e.props.get("level", 1):
                        raise Reject(INVALID)
                    if sid in data.systemSkins:
                        raise Reject(ALREADY)
                    add(item.purchasedType, 0 if item.isFree else discounted(item.price, item.offRate))
                    data.systemSkins.append(sid)
                for aid in lists[2]:
                    item = cat.armors.get(aid)
                    if item is None:
                        raise Reject(PARAM_ERROR)
                    if not _sellable(item):
                        raise Reject(INVALID)
                    if aid in data.systemArmors:
                        raise Reject(ALREADY)
                    add(item.purchaseType, 0 if item.isFree else item.purchasePrice)
                    extra = new_armor_data(game)
                    data.systemArmors[aid].CopyFrom(extra)
                    armor_data.append(extra.SerializeToString())
                for kid in lists[3]:
                    item = cat.weapon_skins.get(kid)
                    if item is None:
                        raise Reject(PARAM_ERROR)
                    if not _sellable(item):
                        raise Reject(INVALID)
                    if kid in data.systemWeaponSkins:
                        raise Reject(ALREADY)
                    add(item.purchasedType, discounted(item.price, item.offRate))
                    data.systemWeaponSkins.append(kid)
                for kind, total in totals.items():
                    code = can_pay(e, kind, total)
                    if code:
                        raise Reject(code)
                for kind, total in totals.items():
                    charge(e, kind, total)
        except Reject as r:
            return e.client.onBuySystemItemGroupResult(r.code, *lists, [])
        e.client.onBuySystemItemGroupResult(OK, *lists, armor_data)

    @registry.on_created("Avatar")
    def push_limited(e):
        bought = profile.avatar_record(e).extra.get("limited_bought", {})
        items = [{"config": {"limitedPurchase": O.message(game, o, bought.get(str(o["itemIndex"]), 0))}}
                 for o in O.current(game)]
        if items:
            chat.notify(e, items)

    @registry.req("Avatar", "reqBuyLimitedPurchase")
    def limited(e, index):
        offer = O.find(game, index)
        if offer is None:
            return e.client.onBuyLimitedPurchase(PARAM_ERROR, index, b"")
        rec = profile.avatar_record(e)
        bought = rec.extra.setdefault("limited_bought", {})
        if bought.get(str(index), 0) >= int(offer.get("perPlayer", 1)) or O.sold(game, index) >= int(offer["totalCount"]):
            return e.client.onBuyLimitedPurchase(UPLIMIT, index, b"")
        reward = offer["reward"]
        if int(reward.get("type", 0)) == R.WEAPON and str(reward.get("itemId")) in rec.avatar_data.get("systemWeapons", {}):
            return e.client.onBuyLimitedPurchase(ALREADY, index, b"")
        try:
            charge(e, int(offer["propsType"]), int(offer["currentPrice"]))
        except Reject as r:
            return e.client.onBuyLimitedPurchase(r.code, index, b"")
        bought[str(index)] = bought.get(str(index), 0) + 1
        O.record_sale(game, index)
        granted = R.grant(game, e, [reward])
        log.info("%s bought limited offer %s for %s", e.id, index, offer["currentPrice"])
        e.client.onBuyLimitedPurchase(OK, index, granted.SerializeToString())

    @registry.req("Avatar", "reqBuyNewbitPurchase")
    def newbie(e, level, index):
        offer = next((o for o in offers.get("newbie", [])
                      if int(o["level"]) == level and int(o["index"]) == index), None)
        if offer is None:
            return e.client.onReqBuyNewbitPurchase(PARAM_ERROR, level, index, b"")
        rec = profile.avatar_record(e)
        key = f"{level}:{index}"
        bought = rec.extra.setdefault("newbie_bought", [])
        if key in bought:
            return e.client.onReqBuyNewbitPurchase(-7, level, index, b"")
        try:
            charge(e, int(offer["propsType"]), int(offer["price"]))
        except Reject as r:
            return e.client.onReqBuyNewbitPurchase(r.code, level, index, b"")
        bought.append(key)
        granted = R.grant(game, e, [offer["reward"]])
        e.client.onReqBuyNewbitPurchase(OK, level, index, granted.SerializeToString())

    @registry.req("Avatar", "reqAddProps")
    def add_props(e, _a, _b, props_type, value):
        # A developer cheat in the client (Avatar.reqAddProps). The original server ignored it for players.
        log.warning("Avatar(%s).reqAddProps(%d, %d) ignored", e.id if hasattr(e, "id") else "?", props_type, value,
                    extra={"avatar_id": (getattr(e, "data", None) or {}).get("avatar_id")})

    @registry.req("Avatar", "notifyPropsExpired")
    def expired(e, props_type, item_id):
        if props_type == TRY_CARD:
            rec = profile.avatar_record(e)
            if profile.expire_trials(game, rec):
                profile.save(game, e)
            return
        if props_type != CUT_CARD:
            return
        try:
            with Edit(game, e) as data:
                cards = data.props.weaponCutCards
                card = cards.get(item_id)
                if card is None or card.expire > game.now():
                    raise Reject(0)
                del cards[item_id]
        except Reject:
            pass
