from __future__ import annotations

import random

from ..photon.abyss import ResultHub
from ..proto import message
from . import hooks, profile, rewards, tasks

SOCIAL = "riovox.protocol.social.client."
PRICES = (0, 3, 6, 9, 12, 15)
PAYOUT = (50, 60, 70, 80, 90, 100, 110, 120, 130, 150)


def settle(game, result):
    count = len(result["players"])
    team = count > 1
    level = result["level"]
    for uid, stats in result["players"].items():
        if stats["left"]:
            continue
        e = game.online.get(uid)
        rec = profile.avatar_record(e) if e else game.avatars.get(uid)
        if not rec:
            continue
        name = str(result["game_id"])
        if rec.extra.get("abyss_run", {}).get("id") == name:
            continue
        won = result["win"]
        rec.extra["abyss_run"] = {"id": name, "players": count, "won": won, "draws": 0}
        if won:
            data = rec.avatar_data.setdefault("abyssData", {})
            data["highLevel"] = max(level, data.get("highLevel", 0))
            best = rec.extra.get("abyss_best", {})
            seconds = int(result["seconds"])
            if (level, -seconds) > (best.get("level", 0), -best.get("lastTime", 0)):
                rec.extra["abyss_best"] = dict(level=level, lastTime=seconds, damageOutput=int(stats["damage"]),
                                               createTime=game.now())
        if e is None:
            game.avatars.save(rec)
            continue
        key = 14 if team else 13
        if won and tasks.limit(game, e, key) < 3:
            tasks.add_limit(game, e, key)
            amount = PAYOUT[min(len(PAYOUT) - 1, (level - 1) // 10)]
            rewards.grant(game, e, [{"type": rewards.COIN, "num": amount}, {"type": rewards.EXP, "num": amount}])
        profile.save(game, e)
        tasks.record_match(game, e, "zombie_team" if team else "zombie_single", won=won,
                           kills=stats["kills"], rounds=result["rounds"], seconds=int(result["seconds"]))


def register(registry, game):
    seed = game.seeds.get("match_modes", {})
    game.abyss_hub = ResultHub(rules=seed.get("abyss", {}), listeners=[lambda result: settle(game, result)])
    pool = seed.get("slots", {}).get("items", [{"type": rewards.COIN, "num": 100}])

    @registry.req("Avatar", "reqAbyssSlot")
    def draw(e, game_id, cost):
        rec = profile.avatar_record(e)
        run = rec.extra.get("abyss_run", {})
        count = run.get("players", 0)
        team = count > 1
        key = 16 if team else 15
        used = run.get("draws", 0)
        bonus = 0 if team else sum(extra(e) for extra in hooks.get(game, "abyss_single_free"))
        free = run.get("free", tasks.limit(game, e, key) < 3 + bonus)
        if (game_id != run.get("id") or not run.get("won") or used >= (5 if team else 3)
                or cost != PRICES[used + int(not free)] or e.props.get("gems", 0) < cost):
            return e.client.onReqAbyssSlot(201, game_id, cost, count, b"")
        run.update(draws=used + 1, free=free)
        if cost:
            e.set(gems=e.props["gems"] - cost)
        else:
            tasks.add_limit(game, e, key)
        reward = rewards.grant(game, e, [random.choice(pool)])
        e.client.onReqAbyssSlot(200, game_id, cost, count, reward.SerializeToString())


def register_http(ctx, game):
    def append(response, rec):
        info = response.rankInfos.add()
        info.info.id = rec.avatar_id
        for key in ("name", "level", "iconId"):
            if key in rec.props:
                setattr(info.info, key, rec.props[key])
        info.abyssData.CopyFrom(type(info.abyssData)(**rec.extra["abyss_best"]))

    def rank(sub, session, ctx):
        rows = game.avatars.abyss_ranking()
        response = message(SOCIAL + "GetAbyssRankListResponse")(nextRefreshTime=game.now() + 60)
        start = sub.beginIndex
        end = start + min(100, max(0, sub.count))
        for rec in rows[start:end]:
            append(response, rec)
        response.nextIndex = end if end < len(rows) else 0
        response.extraRank = next((i for i, rec in enumerate(rows, 1) if rec.avatar_id == sub.extraId), 0)
        return response

    def players(sub, session, ctx):
        response = message(SOCIAL + "GetAvatarAbyssRankResponse")()
        for uid in sub.avatarIds:
            rec = game.avatars.get(uid)
            if rec and rec.extra.get("abyss_best"):
                append(response, rec)
        return response

    ctx.social_public.update(getAbyssRankList=rank, getAvatarAbyssRank=players)
