from __future__ import annotations

from ..proto import message
from . import profile, rewards as R

COMMON = "riovox.protocol.common.client."
FAILED = -1


def packs_message(game, rec):
    msg = message(COMMON + "NewbieGiftPacks")()
    got = rec.extra.get("newbie", {})
    for pack in game.seeds.get("bonuses", {}).get("newbie", []):
        p = msg.packs[pack["level"]]
        p.unlockContent = pack.get("unlock", 0)
        for i, group in enumerate(pack["rewards"]):
            entry = p.rewards.add(hasReceived=i in got.get(str(pack["level"]), []))
            for r in group:
                entry.reward.rewards.add(**r)
    return msg


def register(registry, game):
    cfg = game.seeds.get("bonuses", {})

    @registry.on_created("Avatar")
    def login(entity):
        entity.client.onSyncNewbieGiftPacks(packs_message(game, profile.avatar_record(entity)).SerializeToString())

    @registry.req("Avatar", "reqReceiveNewbitRewards")
    def newbie(entity, level, indices):
        reply = entity.client.onReqReceiveNewbitRewards
        indices = list(indices)
        rec = profile.avatar_record(entity)
        pack = next((p for p in cfg.get("newbie", []) if p["level"] == level), None)
        if pack is None or not indices or any(not 0 <= i < len(pack["rewards"]) for i in indices):
            return reply(201, level, indices, b"")
        got = rec.extra.setdefault("newbie", {}).setdefault(str(level), [])
        if entity.props.get("level", 1) < level or any(i in got for i in indices):
            return reply(FAILED, level, indices, b"")
        items = [r for i in sorted(set(indices)) for r in pack["rewards"][i]]
        got.extend(sorted(set(indices)))
        granted = R.grant(game, entity, items)
        reply(200, level, indices, granted.SerializeToString())
        entity.client.onSyncNewbieGiftPacks(packs_message(game, rec).SerializeToString())

    @registry.req("Avatar", "reqReceiveFirstRechargeRewards")
    def first_recharge(entity):
        entity.client.onReqReceiveFirstRechargeRewards(FAILED, b"")

    @registry.req("Avatar", "reqTakeRechargeEncourageRewards")
    def recharge_encourage(entity, market_id, index):
        entity.client.onTakeRechargeEncourageRewards(FAILED, b"")

    @registry.req("Avatar", "reqTakeShareEncourageRewards")
    def share_encourage(entity, market_id, index):
        entity.client.onTakeShareEncourageRewards(FAILED, b"")

    @registry.req("Avatar", "reqShareCompetitionResult")
    def share_result(entity):
        entity.client.onShareCompetitionResult(FAILED, b"")

    @registry.req("Avatar", "reqExtendUgcItemLimit")
    def extend_ugc(entity, kind):
        """Unlock a Workshop type (limit 0, paid in gems) or add slots to it (paid in coins)."""
        ugc = cfg.get("ugc", {})
        reply = entity.client.onExtendUgcItemLimit
        if not 1 <= kind <= 10:
            return reply(201, kind, 0)
        rec = profile.avatar_record(entity)
        items = rec.avatar_data.get("ugcItems") or {}
        rec.avatar_data["ugcItems"] = items
        entry = items.setdefault(str(kind), {})
        limit = int(entry.get("limit") or 0)
        if limit == 0:
            currency, price = "gems", int(ugc.get("unlock_gems", {}).get(str(kind), 0))
            new_limit = int(ugc.get("default_limit", 10))
        else:
            prices = ugc.get("expand_coins", [500, 1000, 1500, 2000])
            step = int(ugc.get("step", 10))
            currency, price = "coins", int(prices[min(max(limit - 1, 0) // step, len(prices) - 1)])
            new_limit = limit + step
            if new_limit > int(ugc.get("max_limit", 100)):
                return reply(FAILED, kind, limit)
        if entity.props[currency] < price:
            return reply(-4 if currency == "gems" else -3, kind, limit)
        entry["limit"] = new_limit
        entity.set(**{currency: entity.props[currency] - price})
        profile.save(game, entity)
        reply(200, kind, new_limit)

    @registry.req("Avatar", "reqActiveCustomMapBlock")
    def map_block(entity, block_id):
        reply = entity.client.onActiveCustomMapBlockResult
        blocks = cfg.get("map_block", {})
        # MapEditModel..ctor lockBlockPriceDictionary: each locked block costs coins or gems.
        price = blocks.get("prices", {}).get(str(block_id), {"gems": blocks.get("cost_gems", 20)})
        currency, amount = ("coins", price["coins"]) if price.get("coins") else ("gems", price.get("gems", 0))
        rec = profile.avatar_record(entity)
        if block_id in (rec.avatar_data.get("customMapBlocks") or []):
            return reply(-2, block_id)
        if entity.props[currency] < amount:
            return reply(-3 if currency == "coins" else -4, block_id)
        entity.set(**{currency: entity.props[currency] - amount})
        R.grant(game, entity, [{"type": R.MAP_BLOCK, "itemId": block_id, "num": 1}])
        reply(200, block_id)
