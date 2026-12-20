from bisect import bisect_right
from zipfile import ZipFile, BadZipFile

from google.protobuf.message import DecodeError

from ..proto import message
from . import profile, battle, season, tasks
from .shop import DEFAULT_CONFIG


def level_for_exp(game, props, exp):
    return max(props.get("level", 1), bisect_right(game.levels, exp))


def register(registry, game):
    try:
        with ZipFile(game.config.get("catalog_path", DEFAULT_CONFIG)) as z:
            rules = message("riovox.protocol.common.client.ConstDataDefine").FromString(z.read("const.data"))
            game.levels = tuple(rules.levelExperience[:rules.maxLevel])
    except (OSError, KeyError, BadZipFile, DecodeError):
        pass

    @registry.req("Avatar", "reqCompetitionResult")
    def finish(e, payload):
        result = message("riovox.protocol.common.client.CompetitionResult").FromString(payload)
        rec = profile.avatar_record(e)
        if not result.createTime or result.createTime <= rec.extra.get("last_classic", 0):
            return e.client.onCompetitionResult(201, 0, 0, 0, 0, 0)
        player = dict(escaped=False, team=1, kill=min(result.killedNum, 500), assist=min(result.assistNum, 500))
        rw = battle.reward_for(player, 1 if result.isWin else 2, 1, game.seeds.get("match", {}))
        exp = e.props["exp"] + rw["exp"]
        rec.extra["last_classic"] = result.createTime
        season.record(rec, result.mode, result.mapName, result.isWin, result.createTime,
                      kill=result.killedNum, assist=result.assistNum, death=result.deathNum,
                      headShot=result.headShotNum, damage=result.damageOutput, hurt=result.hurt,
                      comboKill=result.maxKillNum, extra=result.strongholdNum, lastTime=result.lastTime)
        e.set(exp=exp, level=level_for_exp(game, e.props, exp), coins=e.props["coins"] + rw["coins"])
        profile.save(game, e)
        e.client.onCompetitionResult(200, rw["rating"], rw["coins"], rw["exp"], 0, 0)
        mode = {1: "stronghold", 2: "team", 3: "deathmatch", 8: "survival", 11: "custom"}.get(result.mode, "other")
        tasks.record_match(game, e, mode, won=result.isWin, kills=player["kill"], headshots=result.headShotNum,
                           multi_kills=sum(result.multiKillNum.values()), seconds=result.lastTime, rounds=1,
                           custom_map=result.isCustomMap)
