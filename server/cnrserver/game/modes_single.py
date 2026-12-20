from __future__ import annotations

import logging

from . import profile, rewards, tasks

log = logging.getLogger("cnrserver.game.modes_single")

BUY_BLOOD, BUY_BULLET, LEVEL_FINISHED, KILL, PICK_COIN, PICK_BLOOD, PICK_BULLET, RESPAWN, USE_BLOOD, USE_BULLET, \
    GAME_OVER = range(11)
LAST_LEVEL = 4
GIFTBOX_POINTS = 300

DEFAULTS = {"blood_pak_coins": 100, "bullet_pak_coins": 100, "respawn_gems": 5, "respawn_limit": 5,
            "daily_point_limit": 1000, "exp_to_avatar": True, "coins_per_point": 1,
            "giftbox": [{"type": 1, "num": 500}]}


def rules(game) -> dict:
    return {**DEFAULTS, **game.seeds.get("match_modes", {}).get("single", {})}


def single_data(entity) -> dict:
    return profile.avatar_record(entity).avatar_data.setdefault("singleData", {})


def _award_points(game, entity, data, rec, amount):
    remaining = int(rules(game)["daily_point_limit"]) - tasks.limit(game, entity, 11)
    points = max(0, min(amount, remaining))
    tasks.add_limit(game, entity, 11, points)
    rec["point"] = rec.get("point", 0) + points
    data["totalPoint"] = data.get("totalPoint", 0) + points


def _close_run(game, entity, data: dict) -> None:
    rec = data.pop("record", None)
    if not rec:
        return
    r = rules(game)
    props = {}
    if r["exp_to_avatar"] and rec.get("exp"):
        from .progression import level_for_exp
        exp = entity.props.get("exp", 0) + int(rec["exp"])
        props.update(exp=exp, level=level_for_exp(game, entity.props, exp))
    coins = int(rec.get("point", 0)) * int(r["coins_per_point"])
    if coins:
        props["coins"] = entity.props.get("coins", 0) + coins
    if props:
        entity.set(**props)


def apply_action(game, entity, action: int, extra: int) -> int:
    r = rules(game)
    data = single_data(entity)
    rec = data.get("record")
    if rec is None and action != GAME_OVER:
        return 201

    def add(key, n):
        rec[key] = int(rec.get(key, 0)) + n

    if action in (BUY_BLOOD, BUY_BULLET):
        price = int(r["blood_pak_coins" if action == BUY_BLOOD else "bullet_pak_coins"])
        if entity.props.get("coins", 0) < price:
            return 201
        entity.set(coins=entity.props["coins"] - price)
    if action in (BUY_BLOOD, PICK_BLOOD):
        add("bloodPakNum", 1)
    elif action in (BUY_BULLET, PICK_BULLET):
        add("bulletPakNum", 1)
    elif action == USE_BLOOD:
        if not rec.get("bloodPakNum"):
            return 201
        add("bloodPakNum", -1)
    elif action == USE_BULLET:
        if not rec.get("bulletPakNum"):
            return 201
        add("bulletPakNum", -1)
    elif action == RESPAWN:
        if int(rec.get("respawnLimit", 0)) <= 0:
            return 201
        price = int(r["respawn_gems"])
        if entity.props.get("gems", 0) < price:
            return 201
        entity.set(gems=entity.props["gems"] - price)
        add("respawnLimit", -1)
    elif action == KILL:
        if extra < 0:
            return 201
        difficulty = int(rec.get("difficulty", 1))
        add("exp", difficulty * extra)
        _award_points(game, entity, data, rec, extra)
    elif action == LEVEL_FINISHED:
        difficulty, level = int(rec.get("difficulty", 1)), int(rec.get("level", 1))
        _award_points(game, entity, data, rec, difficulty * (level * 5 + 10))
        if level < LAST_LEVEL:
            rec["level"] = level + 1
        else:
            data["passDifficulty"] = max(int(data.get("passDifficulty", 0)), difficulty)
            data["highestScore"] = max(int(data.get("highestScore", 0)), int(rec.get("point", 0)) * 5)
            rec["level"] = 0
            _close_run(game, entity, data)
        if level == 1 and difficulty == 1:
            tasks.record(game, entity, "story_easy_1")
        tasks.record(game, entity, "story", value=(difficulty - 1) * LAST_LEVEL + level)
    elif action == GAME_OVER:
        _close_run(game, entity, data)
    elif action != PICK_COIN:
        return 201
    return 200


def register(registry, game) -> None:
    @registry.req("Avatar", "reqLoadSingleGame")
    def load(e, use_record: int, difficulty: int):
        data = single_data(e)
        if use_record and data.get("record"):
            e.client.onLoadSingleGameResult(200, 1, int(data["record"].get("difficulty", difficulty)))
            return
        if difficulty < 1 or difficulty > int(data.get("passDifficulty", 0)) + 1:
            log.info("Avatar(%s) story difficulty %d not unlocked; allowing", e.id, difficulty,
                     extra={"avatar_id": e.data.get("avatar_id")})
        data["record"] = {"level": 1, "difficulty": difficulty, "respawnLimit": int(rules(game)["respawn_limit"])}
        profile.save(game, e)
        e.client.onLoadSingleGameResult(200, 0, difficulty)

    @registry.req("Avatar", "notifySingleModeAction")
    def action(e, action: int, extra: int):
        code = apply_action(game, e, action, extra)
        if code == 200:
            profile.save(game, e)
        else:
            log.info("Avatar(%s) single action %d(%d) refused", e.id, action, extra,
                     extra={"avatar_id": e.data.get("avatar_id")})
        e.client.onSingleModeActionResult(code, action, extra)

    @registry.req("Avatar", "reqSingleModeCashGiftbox")
    def giftbox(e):
        data = single_data(e)
        if int(data.get("totalPoint", 0)) < GIFTBOX_POINTS:
            return e.client.onSingleModeCashGiftboxResult(201)
        data["totalPoint"] = int(data["totalPoint"]) - GIFTBOX_POINTS
        rewards.grant(game, e, rules(game)["giftbox"])
        e.client.onSingleModeCashGiftboxResult(200)
