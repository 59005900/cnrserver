from datetime import datetime, timezone

from ..proto import message
from . import chat, contest, friends, legion, mail, profile

COMMON = "riovox.protocol.common.client."
SOCIAL = "riovox.protocol.social.client."
HISTORY_LIMIT = 100


def index(game):
    return game.seeds.get("season", {}).get("index", 0)


def status(game) -> tuple[str, bool, str]:
    from .events import status as window_status
    seed = game.seeds.get("season", {})
    start, end = int(seed.get("start_time", 0)), int(seed.get("end_time", 2**31 - 1))
    active, window = window_status(True, True, start, end if end < 2**31 - 1 else 4102444800, game.now())
    now = datetime.fromtimestamp(game.now(), timezone.utc)
    daily = seed.get("open_second", 0) <= now.hour * 3600 + now.minute * 60 + now.second <= seed.get("close_second", 86399)
    active = active and daily and now.isoweekday() in seed.get("weekdays", range(1, 8))
    return "Season", active, window


def prizes(game, number):
    override = getattr(game, "overrides", {}).get(f"season_prizes:{number}")
    if override is not None:
        return {int(tier): items for tier, items in override.items()}
    return file_prizes(game, number)


def file_prizes(game, number):
    seed = game.seeds["season"]
    tables = seed.get("rewards", {})
    if str(number) in tables:
        return {int(tier): items for tier, items in tables[str(number)].items()}
    return {tier: [{"type": 1, "num": coins}] for tier, coins in enumerate(seed.get("coins", []), 1)}


def config(game):
    seed = game.seeds["season"]
    interval = (seed["open_second"] << 32) | seed["close_second"]
    result = message(COMMON + "BattleSeason")(
        index=index(game), startTime=seed["start_time"], endTime=seed["end_time"],
        weeklyOpenTime={day: interval for day in seed["weekdays"]},
        playerNum=game.seeds["match"]["matchmaking"]["max_players"])
    for tier, items in prizes(game, index(game)).items():
        for item in items:
            result.rewards[tier].rewards.add(**item)
    return result


def played(bl):
    return any(bl.get(k) for k in ("win", "lose", "tie"))


def rollover(game, rec):
    current = index(game)
    if not current:
        return
    old = rec.extra.get("battle_season", current)
    if old < current:
        bl = rec.extra.pop("battle_level", {})
        prize = rec.extra.pop("season_prize", None)
        if played(bl):
            # Old saves have a placeholder coin amount and may exceed Master.
            if f"season_prizes:{old}" in getattr(game, "overrides", {}):
                prize = prizes(game, old).get(min(bl["highestLevel"], 6))
            elif isinstance(prize, int):
                if str(old) in game.seeds["season"].get("rewards", {}):
                    prize = prizes(game, old).get(min(bl["highestLevel"], 6))
                else:
                    prize = [{"type": 1, "num": prize}] if prize else []
            rec.extra.setdefault("battle_seasons", {})[str(old)] = bl
            if prize:
                mail.send(game, [rec.avatar_id], f"Season {old} reward",
                          f"Highest rank reached: {bl['highestLevel']}", prize)
    rec.extra["battle_season"] = current


def remember_prize(game, rec):
    tier = rec.extra["battle_level"]["highestLevel"]
    rec.extra["season_prize"] = [dict(item) for item in file_prizes(game, index(game)).get(tier, [])]


def register(registry, game):
    contest.register(game)

    @registry.on_created("Avatar")
    def login(entity):
        items = []
        if index(game):
            rec = profile.avatar_record(entity)
            if rec.extra.get("battle_season") != index(game):
                rollover(game, rec)
                if played(rec.extra.get("battle_level", {})):
                    remember_prize(game, rec)
                game.avatars.save(rec)
            items.append({"config": {"battleSeason": config(game)}})
        election = contest.schedule(game)
        if election:
            items.append({"config": {"electionInfo": election}})
        if items:
            chat.notify(entity, items)


def stats(game, rec, requested):
    if rec is None:
        return {}
    if (requested or index(game)) == rec.extra.get("battle_season", index(game)):
        return rec.extra.get("battle_level", {})
    return rec.extra.get("battle_seasons", {}).get(str(requested), {})


def level_message(game, rec, requested):
    from . import battle
    bl = stats(game, rec, requested)
    if bl:
        return battle.battle_level_message(bl)
    return message(COMMON + "BattleLevel")(level=1, highestLevel=1)


def record(rec, mode, map_name, won, stamp, **values):
    history = rec.extra.setdefault("competition_history", [])
    fields = {k: min(v, 2**31 - 1) for k, v in values.items()}
    history.insert(0, dict(mode=mode, mapName=map_name, isWin=won, createTime=stamp, **fields))
    del history[HISTORY_LIMIT:]


def register_http(ctx, game):
    def append(response, rec):
        row = response.rankInfos.add()
        friends._info(row.info, rec)
        row.battleLevel.CopyFrom(level_message(game, rec, response.seasonIndex))
        captain = legion.member_of(game, rec.avatar_id)
        if captain:
            guild = captain.extra["guild"]
            row.guildId, row.guildName, row.guildLevel = legion.guild_id(game, captain), guild["name"], guild.get("level", 1)

    def ranks(sub, session, context):
        requested = sub.seasonIndex or index(game)
        resp = message(SOCIAL + "GetBattleLevelRankListResponse")(
            seasonIndex=requested, nextRefreshTime=game.now() + 60)
        rows = []
        for rec in game.avatars.battle_participants():
            bl = stats(game, rec, requested)
            if played(bl):
                rows.append((-bl["score"], -bl["win"], rec.avatar_id, rec))
        rows.sort()
        start = sub.beginIndex
        end = start + min(100, max(0, sub.count))
        for _, _, _, rec in rows[start:end]:
            append(resp, rec)
        resp.nextIndex = end if start < end < len(rows) else 0
        resp.extraRank = next((i for i, row in enumerate(rows, 1) if row[2] == sub.extraId), 0)
        return resp

    def players(sub, session, context):
        resp = message(SOCIAL + "GetAvatarBattleRankResponse")(seasonIndex=sub.seasonIndex or index(game))
        for uid in dict.fromkeys(sub.avatarIds):
            rec = game.avatars.get(uid)
            if rec:
                append(resp, rec)
        return resp

    def recent(sub, session, context):
        rec = game.avatars.get(sub.avatarId)
        history = rec.extra.get("competition_history", []) if rec else []
        rows = [r for r in history if not sub.mode or r["mode"] == sub.mode]
        return message(SOCIAL + "GetAvatarLastCompetitionListResponse")(records=rows[:sub.count])

    ctx.social_public.update(getBattleLevelRankList=ranks, getAvatarBattleRank=players,
                             getAvatarLastCompetitionList=recent)
