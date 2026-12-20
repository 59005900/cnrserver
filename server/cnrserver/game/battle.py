from __future__ import annotations

import logging
from typing import Any

from ..proto import message
from . import hooks, season

log = logging.getLogger("cnrserver.game.battle")

PHOTON = "riovox.protocol.photon.client."
SOCIAL = "riovox.protocol.social.client."
COMMON = "riovox.protocol.common.client."
COP, ROBBER = 2, 3
RATING_S, RATING_A, RATING_B = 1, 2, 3


def _seed(game) -> dict:
    return game.seeds.get("match", {})


def level_for(score: int, thresholds: list[int]) -> int:
    return 1 + sum(1 for t in thresholds if score >= t)


def battle_level(rec, game) -> dict:
    rank = _seed(game).get("rank", {})
    bl = rec.extra.setdefault("battle_level", {})
    bl.setdefault("score", int(rank.get("start_score", 0)))
    for k in ("win", "lose", "tie", "kill", "death", "assist", "time"):
        bl.setdefault(k, 0)
    bl["level"] = level_for(bl["score"], list(rank.get("thresholds", [])))
    bl["highestLevel"] = min(bl.get("highestLevel", bl["level"]), 1 + len(rank.get("thresholds", [])))
    return bl


def battle_level_message(bl: dict):
    games = bl["win"] + bl["lose"] + bl["tie"]
    return message(COMMON + "BattleLevel")(
        level=bl["level"], score=bl["score"], highestLevel=bl["highestLevel"],
        winRate=(bl["win"] / games) if games else 0.0,
        kd=(bl["kill"] / bl["death"]) if bl["death"] else float(bl["kill"]),
        win=bl["win"], lose=bl["lose"], tie=bl["tie"], kill=bl["kill"], death=bl["death"],
        assist=bl["assist"], time=bl["time"])


def reward_for(player: dict, win_team: int, rounds: int, seed: dict) -> dict:
    rw = seed.get("rewards", {})
    if player["escaped"]:
        base = rw.get("escape", {})
    elif win_team == 0:
        base = rw.get("tie", {})
    else:
        base = rw.get("win" if player["team"] == win_team else "lose", {})
    pk, pa = rw.get("per_kill", {}), rw.get("per_assist", {})
    out = {
        "coins": int(base.get("coins", 0)), "exp": int(base.get("exp", 0)), "score": int(base.get("score", 0)),
    }
    if not player["escaped"]:
        out["coins"] += player["kill"] * int(pk.get("coins", 0)) + player["assist"] * int(pa.get("coins", 0))
        out["exp"] += player["kill"] * int(pk.get("exp", 0)) + player["assist"] * int(pa.get("exp", 0))
    rating = rw.get("rating", {})
    per_round = (player["kill"] + player["assist"]) / max(1, rounds)
    if player["escaped"]:
        out["rating"] = RATING_B
    elif per_round >= float(rating.get("s", 1.5)):
        out["rating"] = RATING_S
    elif per_round >= float(rating.get("a", 0.75)):
        out["rating"] = RATING_A
    else:
        out["rating"] = RATING_B
    out["rating_score"] = int(round(per_round * 100))
    return out


def settle(game, result: dict, entities: dict[int, Any] | None = None) -> dict[int, dict]:
    entities = entities or {}
    seed = _seed(game)
    thresholds = list(seed.get("rank", {}).get("thresholds", []))
    win = int(result.get("win_team") or 0)
    rounds = int(result.get("rounds") or 1)
    pbr = message(PHOTON + "PhotonBattleResult")(lastTime=int(result.get("duration", 0)))
    pbr.scores[COP] = int(result["scores"].get(COP, 0))
    pbr.scores[ROBBER] = int(result["scores"].get(ROBBER, 0))
    pbr.normalWinScores[COP] = pbr.scores[COP]
    pbr.normalWinScores[ROBBER] = pbr.scores[ROBBER]
    rewards: dict[int, dict] = {}
    stamp = game.now()
    for avatar, p in result["players"].items():
        avatar = int(avatar)
        if avatar <= 0:
            continue
        entity = None if p.get("virtual") else entities.get(avatar)
        rec = None if p.get("virtual") else entity.data["avatar"] if entity is not None else game.avatars.get(avatar)
        rw = reward_for(p, win, rounds, seed)
        info = {"id": avatar, "name": p.get("name") or "", "level": int(p.get("level") or 1)}
        if rec is not None:
            season.rollover(game, rec)
            bl = battle_level(rec, game)
            old_level, old_score = bl["level"], bl["score"]
            bl["score"] = max(0, bl["score"] + rw["score"])
            bl["level"] = level_for(bl["score"], thresholds)
            bl["highestLevel"] = max(bl["highestLevel"], bl["level"])
            outcome = "lose" if p["escaped"] else ("tie" if win == 0 else "win" if p["team"] == win else "lose")
            bl[outcome] += 1
            for k in ("kill", "death", "assist"):
                bl[k] += int(p[k])
            bl["time"] += int(p["time"])
            season.remember_prize(game, rec)
            season.record(rec, 9, result.get("map_name", ""), outcome == "win", stamp,
                          kill=p["kill"], death=p["death"], assist=p["assist"], headShot=p["head_shot"],
                          damage=p["damage"], hurt=p["hurt"], comboKill=p["combo_kill"], lastTime=p["time"])
            props = entity.props if entity is not None else rec.props
            coins = int(props.get("coins", 0)) + rw["coins"]
            exp = int(props.get("exp", 0)) + rw["exp"]
            from .progression import level_for_exp
            level = level_for_exp(game, props, exp)
            rec.props.update(coins=coins, exp=exp, level=level)
            if entity is not None:
                entity.set(coins=coins, exp=exp, level=level)
            for settled in hooks.get(game, "battle_settled"):
                settled(entity, rec, outcome, rw)
            game.avatars.save(rec)
            info.update(name=str(rec.props.get("name", info["name"])), level=int(rec.props.get("level", 1)),
                        iconId=int(rec.props.get("iconId", 0)), iconMD5=str(rec.props.get("icon", "")))
            rw.update(rank=bl["level"], new_score=bl["score"], old_rank=old_level, old_score=old_score)
        else:
            rw.update(rank=1, new_score=0, old_rank=1, old_score=0)
        rewards[avatar] = rw
        st = pbr.playerStatistics[avatar]
        st.record.CopyFrom(message(PHOTON + "BattlePlayerRecord")(
            kill=p["kill"], death=p["death"], assist=p["assist"], damage=p["damage"], hurt=p["hurt"],
            headShot=p["head_shot"], team=p["team"], comboKill=p["combo_kill"],
            state=1 if p["escaped"] else 0, time=p["time"]))
        st.reward.CopyFrom(message(PHOTON + "BattlePlayerReward")(
            rating=rw["rating"], ratingScore=rw["rating_score"], coins=rw["coins"], exp=rw["exp"],
            rank=rw["rank"], score=rw["new_score"], oldRank=rw["old_rank"], oldScore=rw["old_score"],
            scoreChanged=rw["new_score"] - rw["old_score"]))
        st.info.CopyFrom(message(COMMON + "AvatarInfo")(**info))
    game.battles[int(result["game_id"])] = {"result": pbr, "time": stamp, "season": season.index(game)}
    if len(game.battles) > 256:
        del game.battles[next(iter(game.battles))]
    log.info("battle %s settled: %s", result["game_id"],
             {a: (r["coins"], r["exp"], r["rank"], r["new_score"]) for a, r in rewards.items()})
    return rewards


def get_battle_result(game, sub):
    b = game.battles.get(int(sub.battleId))
    resp = message(SOCIAL + "GetBattleResultResponse")(battleId=sub.battleId)
    if b is not None:
        resp.seasonIndex = b["season"]
        resp.createTime = b["time"]
        resp.result.CopyFrom(b["result"])
    else:
        resp.result.scores[COP] = 0
        resp.result.scores[ROBBER] = 0
    return resp


def make_battle_level_handler(game):
    def get_avatars_battle_level(sub, session, ctx):
        resp = message(SOCIAL + "GetAvatarsBattleLevelResponse")(seasonIndex=sub.seasonIndex or season.index(game))
        for avatar in sub.avatarIds:
            rec = game.avatars.get(int(avatar))
            resp.avatarsBattleLevel[avatar].CopyFrom(season.level_message(game, rec, sub.seasonIndex))
        return resp
    return get_avatars_battle_level


def register(ctx, game) -> None:
    season.register_http(ctx, game)
    ctx.social_public["getBattleResult"] = lambda sub, session, ctx: get_battle_result(game, sub)
    ctx.social_public["getAvatarsBattleLevel"] = make_battle_level_handler(game)
