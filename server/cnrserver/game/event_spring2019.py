from __future__ import annotations

import logging
import random

from ..proto import message
from . import events, hooks, profile, rewards as R

log = logging.getLogger("cnrserver.game.event_spring2019")
COMMON = "riovox.protocol.common.client."
OK, BAD_PARAM, FAILED, NO_GEMS, CLOSED = 200, 201, -1, -4, -12
PERMANENT = (R.WEAPON, R.ARMOR, R.WEAPON_SKIN, R.SKIN)
KEY = "spring_festival_2019"


def state(rec) -> dict:
    return rec.extra.get(KEY) or {"lastFreeSlotDay": 0, "slotedItems": []}


def sync_message(rec):
    st = state(rec)
    return message(COMMON + "SpringFestival2019")(lastFreeSlotDay=st["lastFreeSlotDay"],
                                                  slotedItems=st["slotedItems"])


def draw(pool) -> dict:
    return random.choices(pool, weights=[float(p["rate"]) for p in pool])[0]


def register(registry, game) -> None:
    cfg = game.seeds.get("event_spring2019", {}).get("spring_festival_2019", {})
    def enabled():
        return bool(game.config.get("spring_festival_2019", cfg.get("enabled", True)))

    start, end = int(cfg.get("start", 0)), int(cfg.get("end", 4102444800))
    pool = cfg.get("pool", [])
    duplicate = {int(k): v for k, v in cfg.get("duplicate", {}).items()}
    paid_gems = int(cfg.get("paid_gems", 0))
    if enabled() and not pool:
        raise ValueError("event_spring2019.toml: spring_festival_2019.pool is empty")

    hooks.add(game, "event_status", lambda: ("Spring Festival 2019", *events.status(
        enabled(), True, start, end, game.now())))

    def is_open() -> bool:
        return enabled() and start <= game.now() < end

    @registry.req("Avatar", "reqSlotSF2019Chest")
    def slot(entity, use_free):
        rec = profile.avatar_record(entity)
        st = state(rec)
        today = game.now() // 86400 * 86400

        def fail(code):
            entity.client.onReqSlotSF2019Chest(code, st["lastFreeSlotDay"], 0, 0, b"")

        if not is_open():
            return fail(CLOSED)
        if use_free not in (0, 1):
            return fail(BAD_PARAM)
        if use_free and st["lastFreeSlotDay"] == today:
            return fail(FAILED)
        if not use_free and paid_gems <= 0:
            return fail(BAD_PARAM)
        if not use_free and entity.props["gems"] < paid_gems:
            return fail(NO_GEMS)

        entry = draw(pool)
        prize = dict(entry["reward"])
        add = 0
        if prize["type"] in PERMANENT and R.owned(rec, prize):
            dup = dict(duplicate.get(prize["type"], {"type": R.COIN, "num": 1000}))
            if dup["type"] == R.SYSTEM_WEAPON_DEBRIS:
                dup.setdefault("itemId", prize.get("itemId", 0))
            prize = dup
        elif prize["type"] in PERMANENT and entry["id"] not in st["slotedItems"]:
            st["slotedItems"].append(entry["id"])
            add = 1

        rec.extra[KEY] = st
        if use_free:
            st["lastFreeSlotDay"] = today
        else:
            entity.set(gems=entity.props["gems"] - paid_gems)
        granted = R.grant(game, entity, [prize], save=False)
        profile.save(game, entity)
        log.info("avatar %s: Spring Chest entry %d -> %s", entity.data.get("avatar_id"), entry["id"], prize,
                 extra={"avatar_id": entity.data.get("avatar_id")})
        entity.client.onReqSlotSF2019Chest(OK, st["lastFreeSlotDay"], add, int(entry["id"]),
                                           granted.SerializeToString())

    @registry.on_created("Avatar")
    def push(entity) -> None:
        if enabled():
            blob = sync_message(profile.avatar_record(entity)).SerializeToString()
            entity.client.onSyncSpringFestival2019(start, end, start, end, blob)
