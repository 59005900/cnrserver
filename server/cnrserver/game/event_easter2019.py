from __future__ import annotations

import logging
import random

from ..proto import message
from . import events, hooks, profile, rewards as R

COMMON = "riovox.protocol.common.client."
OK, PARAM_ERROR, FAILED, ALREADY, CLOSED = 200, 201, -1, -2, -12
INT32_MAX = 2**31 - 1
log = logging.getLogger("cnrserver.game.event_easter2019")


def state(rec) -> dict:
    return rec.extra.setdefault("easter2019", {"eggs": 0, "sloted": [], "vip_end": 0, "free_slot_day": -1})


def day_start(now: int) -> int:
    return now // 86400 * 86400


def specials(rec):
    s = state(rec)
    return message(COMMON + "Easter2019Specials")(eggs=s["eggs"], slotedItems=s["sloted"], vipEndTime=s["vip_end"],
                                                  lastFreeSlotDay=s["free_slot_day"] if s["free_slot_day"] >= 0 else 0)


def register(registry, game):
    seed = game.seeds.get("event_easter2019", {})
    event = seed.get("event", {})
    start, end = int(event.get("start", 0)), int(event.get("end", 4102444800))
    chest, vip = seed.get("chest", {}), seed.get("vip", {})
    items = {int(i["id"]): i for i in chest.get("items", [])}
    exchange = {int(x["index"]): x for x in seed.get("exchange", [])}
    task_ids = [int(t) for t in seed.get("tasks", {}).get("ids", [])]
    vip_task = int(seed.get("tasks", {}).get("vip_task", 20))

    def enabled() -> bool:
        return bool(event.get("enabled", True)) and events.owns_home(game, "easter_2019")

    def is_on() -> bool:
        return enabled() and start <= game.now() < end

    def has_vip(rec) -> bool:
        return enabled() and game.now() < state(rec)["vip_end"]

    def sync(entity) -> None:
        if enabled():
            rec = profile.avatar_record(entity)
            entity.client.onSyncEaster2019Specials(start, end, start, end, specials(rec).SerializeToString())
        else:
            entity.client.onSyncEaster2019Specials(0, 0, 0, 0, b"")

    def book_eggs(entity, fields) -> bool:
        if fields.get("type") != R.EASTER_EGG:
            return False
        s = state(profile.avatar_record(entity))
        s["eggs"] = max(0, s["eggs"] + int(fields.get("num", 0)))
        return True

    def daily_tasks(entity):
        return task_ids if is_on() else ()

    def task_current(entity, task_id):
        if task_id == vip_task and enabled():
            return int(has_vip(profile.avatar_record(entity)))
        return None

    def free_prop_slot(entity, commit: bool) -> bool:
        rec = profile.avatar_record(entity)
        s, today = state(rec), day_start(game.now())
        if not has_vip(rec) or s["free_slot_day"] == today:
            return False
        if commit:
            s["free_slot_day"] = today
        return True

    def abyss_single_free(entity) -> int:
        return int(vip.get("abyss_single_free_bonus", 3)) if has_vip(profile.avatar_record(entity)) else 0

    hooks.add(game, "event_status", lambda: ("Easter Carnival 2019", *events.home_status(
        game, "easter_2019", bool(event.get("enabled", True)), start, end)))
    hooks.add(game, "reward", book_eggs)
    hooks.add(game, "daily_tasks", daily_tasks)
    hooks.add(game, "task_current", task_current)
    hooks.add(game, "free_prop_slot", free_prop_slot)
    hooks.add(game, "abyss_single_free", abyss_single_free)

    def grant_vip(entity) -> None:
        # The free VIP grant replaces the original in-app purchase.
        rec = profile.avatar_record(entity)
        s = state(rec)
        if not vip.get("free", False) or not is_on() or has_vip(rec):
            return
        if s.get("vip_granted") and not vip.get("renew", False):
            return
        s["vip_end"] = min(game.now() + int(vip.get("days", 15)) * 86400, end, INT32_MAX)
        first = not s.get("vip_granted")
        s["vip_granted"] = True
        if first and vip.get("gift"):
            granted = R.grant(game, entity, vip["gift"], save=False)
            entity.client.notifyReceiveReward(granted.SerializeToString())
        log.info("avatar %s: Easter 2019 VIP until %d", rec.avatar_id, s["vip_end"],
                 extra={"avatar_id": rec.avatar_id})

    @registry.on_created("Avatar")
    def login(entity) -> None:
        grant_vip(entity)
        profile.save(game, entity)
        sync(entity)

    @registry.req("Avatar", "reqSlot2019EasterChest")
    def slot(entity):
        reply = entity.client.onReqSlot2019EasterChest
        rec = profile.avatar_record(entity)
        s = state(rec)
        if not is_on():
            return reply(CLOSED, s["eggs"], 0, b"")
        left = [i for i in sorted(items) if i not in s["sloted"]]
        if not left:
            return reply(FAILED, s["eggs"], 0, b"")
        cost = int(chest.get("base_eggs", 50)) + int(chest.get("step_eggs", 100)) * len(s["sloted"])
        if s["eggs"] < cost:
            return reply(FAILED, s["eggs"], 0, b"")
        pick = random.choices(left, weights=[float(items[i].get("weight", 1)) for i in left])[0]
        s["eggs"] -= cost
        s["sloted"].append(pick)
        granted = R.grant(game, entity, [items[pick]["reward"]], save=False)
        profile.save(game, entity)
        reply(OK, s["eggs"], pick, granted.SerializeToString())

    @registry.req("Avatar", "reqExchange2019EasterEggs")
    def exchange_eggs(entity, index):
        reply = entity.client.onReqExchange2019EasterEggs
        rec = profile.avatar_record(entity)
        s = state(rec)
        if not is_on():
            return reply(CLOSED, index, s["eggs"], b"")
        offer = exchange.get(index)
        if offer is None:
            return reply(PARAM_ERROR, index, s["eggs"], b"")
        if R.owned(rec, offer["reward"]):
            return reply(ALREADY, index, s["eggs"], b"")
        if s["eggs"] < int(offer["eggs"]):
            return reply(FAILED, index, s["eggs"], b"")
        s["eggs"] -= int(offer["eggs"])
        granted = R.grant(game, entity, [offer["reward"]], save=False)
        profile.save(game, entity)
        reply(OK, index, s["eggs"], granted.SerializeToString())
