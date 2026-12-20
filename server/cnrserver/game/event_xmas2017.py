from __future__ import annotations

import logging
import random

from ..proto import message
from . import events, hooks, profile, rewards as R

COMMON = "riovox.protocol.common.client."
OK, PARAM_ERROR, FAILED, CLOSED = 200, 201, -1, -12
ACTIVITY_FLAG = 1
KEY = "xmas2017"
FIELDS = ("candy", "loginDays", "loginRewardGot", "dailyWatchAdsTimes", "lastLoginTime", "luckyLv2", "luckyLv3")
EPIC = (R.WEAPON, R.ARMOR)
log = logging.getLogger("cnrserver.game.event_xmas2017")


def state(rec) -> dict:
    s = rec.extra.setdefault(KEY, {})
    for f in FIELDS:
        s.setdefault(f, 0)
    return s


def xmas_message(rec):
    return message(COMMON + "Xmas2017")(**{f: state(rec)[f] for f in FIELDS})


def register(registry, game):
    seed = game.seeds.get("event_xmas2017", {})
    event = seed.get("event", {})
    def enabled():
        return bool(event.get("enabled", False))

    start, end = int(event.get("start", 0)), int(event.get("end", 4102444800))
    machines = {int(m["lv"]): m for m in seed.get("machine", [])}
    login_rewards = list(seed.get("login", {}).get("days", []))
    free_per_day = int(seed.get("free_spins", {}).get("per_day", 3))
    pity_stars = int(seed.get("free_spins", {}).get("pity_stars", 5))
    battle = seed.get("battle", {})

    def is_on() -> bool:
        return enabled() and start <= game.now() < end

    def sync(entity) -> None:
        if enabled():
            blob = xmas_message(profile.avatar_record(entity)).SerializeToString()
            entity.client.onServerActivityData(ACTIVITY_FLAG, start, end, blob)

    def add_candy(rec, n: int) -> None:
        s = state(rec)
        s["candy"] = max(0, s["candy"] + int(n))

    def grant(entity, items):
        rec = profile.avatar_record(entity)
        others = [i for i in items if int(i.get("type", 0)) != R.XMAS_CANDY]
        granted = R.grant(game, entity, others, save=False)
        for i in items:
            if int(i.get("type", 0)) == R.XMAS_CANDY:
                add_candy(rec, int(i.get("num", 0)))
                granted.rewards.add(type=R.XMAS_CANDY, num=int(i.get("num", 0)))
        return granted

    def book_candy(entity, fields) -> bool:
        if fields.get("type") != R.XMAS_CANDY or not is_on():
            return False
        add_candy(profile.avatar_record(entity), int(fields.get("num", 0)))
        return True

    def battle_settled(entity, rec, outcome, rw) -> None:
        if not is_on():
            return
        candy = int(battle.get("per_match", 0)) + int(round(int(rw.get("coins", 0)) * float(battle.get("per_coin", 0))))
        if candy <= 0:
            return
        add_candy(rec, candy)

    hooks.add(game, "event_status", lambda: ("Christmas 2017", *events.status(
        True, True, start, end, game.now())) if enabled() else None)
    hooks.add(game, "reward", book_candy)
    hooks.add(game, "battle_settled", battle_settled)

    def new_day(rec) -> None:
        s, today = state(rec), game.now() // 86400
        if s["lastLoginTime"] and s["lastLoginTime"] // 86400 == today:
            return
        s["loginDays"] = min(s["loginDays"] + 1, len(login_rewards))
        s["dailyWatchAdsTimes"] = 0
        s["lastLoginTime"] = game.now()

    @registry.on_created("Avatar")
    def login(entity) -> None:
        if not enabled():
            return
        if is_on():
            new_day(profile.avatar_record(entity))
            profile.save(game, entity)
        sync(entity)

    def draw(rec, machine, lv):
        s = state(rec)
        epics = [e for e in machine.get("epic", []) if not R.owned(rec, e)]
        fillers = machine.get("pool", [])
        star = f"luckyLv{lv}" if lv in (2, 3) else None
        if star and epics and s[star] + 1 >= pity_stars:
            return dict(random.choice(epics))
        share = float(machine.get("epic_rate", 0)) if epics else 0.0
        weights = [share] + [float(p["rate"]) for p in fillers]
        pick = random.choices(range(len(weights)), weights=weights)[0]
        return dict(random.choice(epics)) if pick == 0 else dict(fillers[pick - 1]["reward"])

    @registry.req("Avatar", "reqXmasSlots")
    def slots(entity, lv, is_free):
        free = 1 if is_free else 0
        reply = entity.client.onXmasSlotsResult
        rec = profile.avatar_record(entity)
        s = state(rec)
        if not is_on():
            return reply(CLOSED, lv, free, b"")
        machine = machines.get(lv)
        if machine is None:
            return reply(PARAM_ERROR, lv, free, b"")
        if free:
            if lv != 1 or s["dailyWatchAdsTimes"] >= free_per_day:
                return reply(FAILED, lv, free, b"")
        elif s["candy"] < int(machine["candy"]):
            return reply(FAILED, lv, free, b"")
        prize = draw(rec, machine, lv)
        if free:
            s["dailyWatchAdsTimes"] += 1
        else:
            s["candy"] -= int(machine["candy"])
        if lv in (2, 3):
            star = f"luckyLv{lv}"
            s[star] = 0 if int(prize.get("type", 0)) in EPIC else s[star] + 1
        granted = grant(entity, [prize])
        profile.save(game, entity)
        log.info("avatar %s: Xmas 2017 machine %d -> %s", rec.avatar_id, lv, prize,
                 extra={"avatar_id": rec.avatar_id})
        reply(OK, lv, free, granted.SerializeToString())
        sync(entity)

    @registry.req("Avatar", "reqGetXmasLoginReward")
    def login_reward(entity):
        reply = entity.client.onGetXmasLoginRewardResult
        rec = profile.avatar_record(entity)
        s = state(rec)
        if not is_on():
            return reply(CLOSED, b"")
        if s["loginRewardGot"] >= min(s["loginDays"], len(login_rewards)):
            return reply(FAILED, b"")
        granted = grant(entity, login_rewards[s["loginRewardGot"]])
        s["loginRewardGot"] += 1
        profile.save(game, entity)
        reply(OK, granted.SerializeToString())
        sync(entity)
