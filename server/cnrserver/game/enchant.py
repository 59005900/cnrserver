from __future__ import annotations

import logging
import random

from ..proto import message
from .arsenal import NOT_EXIST, PARAM_ERROR, INVALID, NOT_ENOUGH, OK, pad_inlays, weapon_extra
from .catalog import COMMON, Edit, Reject, load

log = logging.getLogger(__name__)
CARD, INLAY_DEBRIS = 30, 27
SHORT = {"coins": -3, "gems": -4, "giftBoxes": -5}


def chest_pool(cards) -> dict[int, list[int]]:
    pool: dict[int, list[int]] = {}
    for card_id, card in sorted(cards.items()):
        if card.isSlots and not card.isLimit and not card.activityFlag and 1 <= card.grade <= 5:
            pool.setdefault(int(card.grade), []).append(card_id)
    return pool


def roll_card(pool, odds, rng=random) -> int:
    grades = [g for g in sorted(pool) if float(odds.get(str(g), 0)) > 0]
    if not grades:
        raise Reject(202)
    grade = rng.choices(grades, weights=[float(odds[str(g)]) for g in grades])[0]
    return rng.choice(pool[grade])


def register(registry, game, rng=random):
    cfg = game.seeds["enchant"]
    cat = load(game)
    pool = chest_pool(cat.weapon_cards)
    draws = {(int(d["kind"]), int(d["count"])): d for d in cfg["chest_draws"]}
    rewards = message(COMMON + "RewardList")

    @registry.req("Avatar", "reqSlotWeaponInlayCardOrDebris")
    def chest(e, kind, count):
        reply = e.client.onReqSlotWeaponInlayCardOrDebris
        draw = draws.get((kind, count))
        if draw is None:
            return reply(PARAM_ERROR, kind, count, b"")
        key, cost = draw["balance"], int(draw["cost"])
        if e.props.get(key, 0) < cost:
            return reply(SHORT.get(key, NOT_ENOUGH), kind, count, b"")
        if not pool or (count == 10 and not pool.get(4)):
            return reply(202, kind, count, b"")
        cards = [roll_card(pool, cfg["chest_odds"], rng) for _ in range(count)]
        if count == 10 and not any(cat.weapon_cards[c].grade == 4 for c in cards):
            lowest = min(range(count), key=lambda i: cat.weapon_cards[cards[i]].grade)
            if cat.weapon_cards[cards[lowest]].grade < 4:
                cards[lowest] = rng.choice(pool[4])
        result = rewards()
        with Edit(game, e) as data:
            props = data.props
            if count > 1:
                # The client hides the first result. Keep all ten cards visible without granting debris.
                result.rewards.add(type=INLAY_DEBRIS, num=0)
            for card in cards:
                props.weaponInlayCards[card] = props.weaponInlayCards.get(card, 0) + 1
                result.rewards.add(type=CARD, itemId=card, num=1)
            e.set(**{key: e.props[key] - cost})
        reply(OK, kind, count, result.SerializeToString())

    @registry.req("Avatar", "reqEquippedWeaponInlayCard")
    def equip(e, system, weapon_id, card_id, index):
        flag = 1 if system else 0
        try:
            card = cat.weapon_cards.get(card_id)
            if card is None:
                raise Reject(PARAM_ERROR)
            with Edit(game, e) as data:
                extra = weapon_extra(data, weapon_id, system)
                if extra is None:
                    raise Reject(NOT_EXIST)
                slots = pad_inlays(extra)
                if not 0 <= index < slots:
                    raise Reject(PARAM_ERROR)
                weapon_type = _weapon_type(cat, data, weapon_id, system)
                if card.weaponTypeLimit and not card.weaponTypeLimit & (1 << weapon_type):
                    raise Reject(INVALID)
                owned = data.props.weaponInlayCards
                have = owned.get(card_id, 0)
                if have < 1:
                    raise Reject(NOT_EXIST)
                extra.inlayCards[index] = card_id
                if have < 2:
                    del owned[card_id]
                else:
                    owned[card_id] = have - 1
        except Reject as r:
            return e.client.onReqEquippedWeaponInlayCard(r.code, flag, weapon_id, card_id, index)
        e.client.onReqEquippedWeaponInlayCard(OK, flag, weapon_id, card_id, index)

    @registry.req("Avatar", "reqDestroyWeaponInlayCardsForDebris")
    def decompose(e, card_id):
        card = cat.weapon_cards.get(card_id)
        if card is None:
            return e.client.onReqDestroyWeaponInlayCardsForDebris(PARAM_ERROR, 0, card_id)
        gain = int(cfg["decompose_debris"].get(str(int(card.grade)), 0))
        try:
            with Edit(game, e) as data:
                owned = data.props.weaponInlayCards
                if owned.get(card_id, 0) < 1:
                    raise Reject(NOT_EXIST)
                owned[card_id] -= 1
                data.props.weaponInlayDebris += gain
        except Reject as r:
            return e.client.onReqDestroyWeaponInlayCardsForDebris(r.code, 0, card_id)
        e.client.onReqDestroyWeaponInlayCardsForDebris(OK, gain, card_id)

    @registry.req("Avatar", "reqExchangeWeaponInlayDebrisForCards")
    def exchange(e):
        price = int(cfg["exchange_debris"])
        try:
            with Edit(game, e) as data:
                if data.props.weaponInlayDebris < price:
                    raise Reject(NOT_ENOUGH)
                card = roll_card(pool, cfg["chest_odds"], rng)
                data.props.weaponInlayDebris -= price
                owned = data.props.weaponInlayCards
                owned[card] = owned.get(card, 0) + 1
        except Reject as r:
            return e.client.onReqExchangeWeaponInlayDebrisForCards(r.code, 0, 0)
        e.client.onReqExchangeWeaponInlayDebrisForCards(OK, card, price)


def _weapon_type(cat, data, weapon_id, system) -> int:
    if system:
        item = cat.weapons.get(weapon_id)
        return int(item.weaponType) if item else 0
    from .arsenal import custom_weapon
    prop = custom_weapon(data, weapon_id)
    return int(prop.type) if prop else 0
