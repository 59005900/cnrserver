from __future__ import annotations

import logging
import random

from ..proto import message
from . import events, hooks, profile, rewards as R

COMMON = "riovox.protocol.common.client."
OK, PARAM_ERROR, FAILED, ALREADY, CLOSED = 200, 201, -1, -2, -12
INT32_MAX = 2**31 - 1
KEY = "xmas2018"
log = logging.getLogger("cnrserver.game.event_xmas2018")


def state(rec) -> dict:
    return rec.extra.setdefault(KEY, {"candy": 0, "sloted": [], "ice_end": 0, "free_slot_day": 0})


def specials(rec):
    s = state(rec)
    return message(COMMON + "Xmas2018Specials")(candy=s["candy"], slotedItems=s["sloted"],
                                                iceSpecialEndTime=s["ice_end"], lastFreeSlotDay=s["free_slot_day"])


def register(registry, game):
    seed = game.seeds.get("event_xmas2018", {})
    event = seed.get("event", {})
    start, end = int(event.get("start", 0)), int(event.get("end", 4102444800))
    chest, vip, task_cfg = seed.get("chest", {}), seed.get("vip", {}), seed.get("tasks", {})
    items = {int(i["id"]): i for i in chest.get("items", [])}
    exchange = {int(x["index"]): x for x in seed.get("exchange", [])}
    task_ids = [int(t) for t in task_cfg.get("ids", [])]
    vip_task = int(task_cfg.get("vip_task", 20))
    candy_per_egg = float(task_cfg.get("candy_per_egg", 1))
    vip_daily = list(task_cfg.get("vip_daily_reward", []))

    def enabled() -> bool:
        return bool(event.get("enabled", True)) and events.owns_home(game, "xmas_2018")

    def is_on() -> bool:
        return enabled() and start <= game.now() < end

    def has_vip(rec) -> bool:
        return enabled() and game.now() < state(rec)["ice_end"]

    def sync(entity) -> None:
        if enabled():
            rec = profile.avatar_record(entity)
            entity.client.onSyncXmas2018Specials(start, end, specials(rec).SerializeToString())
        else:
            entity.client.onSyncXmas2018Specials(0, 0, b"")

    def book_candy(entity, fields) -> bool:
        if fields.get("type") != R.XMAS_CANDY or not is_on():
            return False
        s = state(profile.avatar_record(entity))
        s["candy"] = max(0, s["candy"] + int(fields.get("num", 0)))
        return True

    def daily_tasks(entity):
        return task_ids if is_on() else ()

    def task_current(entity, task_id):
        if task_id == vip_task and is_on():
            return int(has_vip(profile.avatar_record(entity)))
        return None

    def task_rewards(entity, task_id, rewards):
        # The 8.2.0 task table pays Easter rewards even when the Ice Carnival is selected.
        if not is_on() or task_id not in task_ids:
            return None
        if task_id == vip_task and vip_daily:
            return vip_daily
        out = []
        for r in rewards:
            f = R._fields(r)
            if f.get("type") == R.EASTER_EGG:
                f = {"type": R.XMAS_CANDY, "num": int(round(f.get("num", 0) * candy_per_egg))}
            out.append(f)
        return out

    hooks.add(game, "event_status", lambda: ("Ice Carnival (Christmas 2018)", *events.home_status(
        game, "xmas_2018", bool(event.get("enabled", True)), start, end)))
    hooks.add(game, "reward", book_candy)
    hooks.add(game, "daily_tasks", daily_tasks)
    hooks.add(game, "task_current", task_current)
    hooks.add(game, "task_rewards", task_rewards)

    def grant_vip(entity) -> None:
        # The free VIP grant replaces the original in-app purchase.
        rec = profile.avatar_record(entity)
        s = state(rec)
        if not vip.get("free", False) or not is_on() or has_vip(rec) or s.get("vip_granted"):
            return
        s["ice_end"] = min(game.now() + int(vip.get("days", 30)) * 86400, end, INT32_MAX)
        s["vip_granted"] = True
        if vip.get("gift"):
            granted = R.grant(game, entity, vip["gift"], save=False)
            entity.client.notifyReceiveReward(granted.SerializeToString())
        log.info("avatar %s: Ice Carnival VIP until %d", rec.avatar_id, s["ice_end"],
                 extra={"avatar_id": rec.avatar_id})

    @registry.on_created("Avatar")
    def login(entity) -> None:
        if not enabled():
            return sync(entity)
        grant_vip(entity)
        profile.save(game, entity)
        sync(entity)

    @registry.req("Avatar", "reqSlot2018XmasChest")
    def slot(entity):
        reply = entity.client.onReqSlot2018XmasChest
        rec = profile.avatar_record(entity)
        s = state(rec)
        if not is_on():
            return reply(CLOSED, s["candy"], 0, b"")
        left = [i for i in sorted(items) if i not in s["sloted"]]
        if not left:
            return reply(FAILED, s["candy"], 0, b"")
        cost = int(chest.get("base_candy", 50)) + int(chest.get("step_candy", 100)) * len(s["sloted"])
        if s["candy"] < cost:
            return reply(FAILED, s["candy"], 0, b"")
        pick = random.choices(left, weights=[float(items[i].get("weight", 1)) for i in left])[0]
        s["candy"] -= cost
        s["sloted"].append(pick)
        granted = R.grant(game, entity, [items[pick]["reward"]], save=False)
        profile.save(game, entity)
        reply(OK, s["candy"], pick, granted.SerializeToString())

    @registry.req("Avatar", "reqExchange2018XmasCandyForWeaponSkin")
    def exchange_candy(entity, index):
        reply = entity.client.onReqExchange2018XmasCandyForWeaponSkin
        rec = profile.avatar_record(entity)
        s = state(rec)
        if not is_on():
            return reply(CLOSED, index, s["candy"], 0)
        offer = exchange.get(index)
        if offer is None:
            return reply(PARAM_ERROR, index, s["candy"], 0)
        skin = int(offer["skin"])
        reward = {"type": R.WEAPON_SKIN, "itemId": skin, "num": 1}
        if R.owned(rec, reward):
            return reply(ALREADY, index, s["candy"], skin)
        if s["candy"] < int(offer["candy"]):
            return reply(FAILED, index, s["candy"], skin)
        s["candy"] -= int(offer["candy"])
        R.grant(game, entity, [reward], save=False)
        profile.save(game, entity)
        reply(OK, index, s["candy"], skin)
