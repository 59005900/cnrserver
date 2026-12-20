from zipfile import BadZipFile, ZipFile

from google.protobuf.message import DecodeError

from ..proto import message
from . import profile, rewards as R, tasks
from .shop import DEFAULT_CONFIG

SOCIAL = "riovox.protocol.social.client."
COMMON = "riovox.protocol.common.client."
CAPTAIN, VICE, MEMBER = 0, 1, 9
NORMAL, DISBANDING = 0, 3
OK, PARAM, NO_COINS, NO_GEMS = 200, 201, -3, -4
NO_GUILD, NO_RIGHT, UPGRADE_NOT_MET, LIMIT = -105, -110, -112, -12


def guild_cfg(game):
    return game.seeds.get("guild", {})


def groups(game):
    for saved in game.avatars.guilds():
        online = game.online.get(saved.avatar_id)
        yield profile.avatar_record(online) if online else saved


def guild_id(game, captain):
    g = captain.extra["guild"]
    if not g.get("id"):
        g["id"] = game.avatars.next_id("guild")
        game.avatars.save(captain)
    return g["id"]


def number_legions(game):
    for captain in sorted(groups(game), key=lambda c: (c.extra["guild"].get("time", 0), c.avatar_id)):
        guild_id(game, captain)


def by_id(game, gid):
    return next((c for c in groups(game) if guild_id(game, c) == gid), None)


def member_of(game, uid):
    return next((r for r in groups(game) if uid in r.extra["guild"]["members"]), None)


def position(captain, uid):
    if uid == captain.avatar_id:
        return CAPTAIN
    return captain.extra["guild"].get("positions", {}).get(str(uid), MEMBER)


def info(game, captain):
    g = captain.extra["guild"]
    return dict(dbid=guild_id(game, captain), name=g["name"], lv=g.get("level", 1), avatarNum=len(g["members"]),
                declaration=g["declaration"], bulletin=g.get("bulletin", ""), regtime=g["time"],
                atp=g.get("atp", 0), coins=g.get("coins", 0), captain=captain.props["name"],
                state=g.get("state", NORMAL), last=g.get("last", 0), iconId=g.get("iconId", 0), icon=g.get("icon", ""))


def publish(game, captain):
    group = captain.extra["guild"]
    roster = [{"dbid": uid, "type": position(captain, uid), "atp": group.get("member_atp", {}).get(str(uid), 0)}
              for uid in group["members"]]
    for uid in group["members"]:
        e = game.online.get(uid)
        if e:
            e.client.onEnterGuildResult(OK, info(game, captain), 0)
            e.client.onGuildAvatarList({"values": roster})


def _store(game, captain):
    game.avatars.save(captain)
    publish(game, captain)


def _dissolve(game, captain):
    members = captain.extra["guild"]["members"]
    del captain.extra["guild"]
    game.avatars.save(captain)
    for uid in members:
        e = game.online.get(uid)
        if e:
            e.client.onQuitGuildResult(OK, 2)
            e.client.onEnterGuildResult(NO_GUILD, {}, 0)


def expire(game):
    for captain in list(groups(game)):
        g = captain.extra["guild"]
        if g.get("state") == DISBANDING and g.get("last", 0) <= game.now():
            _dissolve(game, captain)


def _move_captain(game, captain, uid):
    online = game.online.get(uid)
    target = profile.avatar_record(online) if online else game.avatars.get(uid)
    if target is None:
        return None
    g = captain.extra.pop("guild")
    g.setdefault("positions", {}).pop(str(uid), None)
    g["positions"][str(captain.avatar_id)] = MEMBER
    target.extra["guild"] = g
    game.avatars.save_many(captain, target)
    return target


def _store_items(game):
    try:
        with ZipFile(game.config.get("catalog_path", DEFAULT_CONFIG)) as z:
            return dict(message(COMMON + "AllGuildStoreItems").FromString(z.read("guild_store.data")).items)
    except (OSError, KeyError, BadZipFile, DecodeError):
        return {}


def _const(game):
    try:
        with ZipFile(game.config.get("catalog_path", DEFAULT_CONFIG)) as z:
            return message(COMMON + "ConstDataDefine").FromString(z.read("const.data"))
    except (OSError, KeyError, BadZipFile, DecodeError):
        return message(COMMON + "ConstDataDefine")(guildDailySignLimitNum=1, guildDailyCoinDonateLimitNum=3,
                                                    guildDailyGemDonateLimitNum=10)


def register(registry, game):
    cfg = guild_cfg(game)
    const = _const(game)
    shop_items = _store_items(game)
    number_legions(game)

    def mine(e):
        expire(game)
        return member_of(game, e.data["avatar_id"])

    def contribute(captain, uid, activity=0, funds=0):
        g = captain.extra["guild"]
        g["atp"] = g.get("atp", 0) + activity
        g["coins"] = g.get("coins", 0) + funds
        atp = g.setdefault("member_atp", {})
        atp[str(uid)] = atp.get(str(uid), 0) + activity

    @registry.on_created("Avatar")
    def login(e):
        uid = e.data["avatar_id"]
        game.online[uid] = e
        captain = mine(e)
        if captain:
            publish(game, captain)
        else:
            e.client.onEnterGuildResult(NO_GUILD, {}, 0)

    @registry.on_destroyed("Avatar")
    def logout(e):
        uid = e.data.get("avatar_id")
        if game.online.get(uid) is e:
            game.online.pop(uid)

    @registry.req("Avatar", "reqCreateGuild")
    def create(e, name, declaration):
        rec = profile.avatar_record(e)
        reply = e.client.onCreateGuildResult
        name = name.strip()
        if e.props["level"] < cfg.get("create_min_level", 2):
            return reply(-101)
        if not name or len(name.encode()) > 24 or len(declaration.encode()) > 256:
            return reply(-102)
        if mine(e):
            return reply(-104)
        if any(c.extra["guild"]["name"].casefold() == name.casefold() for c in groups(game)):
            return reply(-103)
        if e.props["gems"] < cfg.get("create_gems", 50):
            return reply(NO_GEMS)
        rec.extra["guild"] = dict(id=game.avatars.next_id("guild"), name=name, declaration=declaration, time=game.now(), members=[rec.avatar_id],
                                  requests={}, level=1, coins=0, atp=0, member_atp={}, positions={}, state=NORMAL,
                                  last=0)
        e.set(gems=e.props["gems"] - cfg.get("create_gems", 50))
        profile.save(game, e)
        reply(OK)
        publish(game, rec)

    @registry.req("Avatar", "reqQuitGuild")
    def quit_guild(e):
        uid = e.data["avatar_id"]
        captain = mine(e)
        if not captain or captain.avatar_id == uid:
            return e.client.onQuitGuildResult(NO_RIGHT if captain else NO_GUILD, 0)
        captain.extra["guild"]["members"].remove(uid)
        captain.extra["guild"].get("positions", {}).pop(str(uid), None)
        game.avatars.save(captain)
        e.client.onQuitGuildResult(OK, 0)
        e.client.onEnterGuildResult(NO_GUILD, {}, 0)
        publish(game, captain)

    def update(e, field, value):
        captain = mine(e)
        if captain and position(captain, e.data["avatar_id"]) in (CAPTAIN, VICE) and len(value.encode()) <= 256:
            captain.extra["guild"][field] = value
            _store(game, captain)

    for method, field in [("reqUpdateGuildBulletin", "bulletin"), ("reqUpdateGuildDeclaration", "declaration")]:
        registry.req("Avatar", method)(lambda e, text, key=field: update(e, key, text))

    @registry.req("Avatar", "reqGuildDonate")
    def donate(e, coin_times, gem_times):
        reply = e.client.onGuildDonateResult
        d = cfg.get("donate", {})
        captain = mine(e)
        if not captain:
            return reply(NO_GUILD, coin_times, gem_times)
        if coin_times < 0 or gem_times < 0 or coin_times + gem_times == 0:
            return reply(PARAM, coin_times, gem_times)
        if (tasks.limit(game, e, 2) + coin_times > const.guildDailyCoinDonateLimitNum or
                tasks.limit(game, e, 3) + gem_times > const.guildDailyGemDonateLimitNum):
            return reply(LIMIT, coin_times, gem_times)
        coins, gems = coin_times * d.get("coin_cost", 200), gem_times * d.get("gem_cost", 2)
        if e.props["coins"] < coins:
            return reply(NO_COINS, coin_times, gem_times)
        if e.props["gems"] < gems:
            return reply(NO_GEMS, coin_times, gem_times)
        times = coin_times + gem_times
        e.set(coins=e.props["coins"] - coins, gems=e.props["gems"] - gems,
              guildCoin=e.props["guildCoin"] + times * d.get("guild_coin", 200))
        tasks.add_limit(game, e, 2, coin_times)
        tasks.add_limit(game, e, 3, gem_times)
        contribute(captain, e.data["avatar_id"], times * d.get("activity", 10), times * d.get("funds", 200))
        profile.save(game, e)
        reply(OK, coin_times, gem_times)
        _store(game, captain)

    @registry.req("Avatar", "reqGuildSignIn")
    def sign_in(e):
        reply = e.client.onGuildSignInResult
        s = cfg.get("sign_in", {})
        captain = mine(e)
        if not captain:
            return reply(NO_GUILD)
        if tasks.limit(game, e, 1) >= const.guildDailySignLimitNum:
            return reply(LIMIT)
        tasks.add_limit(game, e, 1)
        e.set(guildCoin=e.props["guildCoin"] + s.get("guild_coin", 100))
        contribute(captain, e.data["avatar_id"], s.get("activity", 10), s.get("funds", 50))
        profile.save(game, e)
        reply(OK)
        _store(game, captain)
        tasks.record(game, e, "guild_signin")

    @registry.req("Avatar", "reqAddGuildFunds")
    def supply(e, coins, gems):
        reply = e.client.onAddGuildFundsResult
        s = cfg.get("supply", {})
        captain = mine(e)
        if not captain:
            return reply(NO_GUILD, coins, gems)
        if coins < 0 or gems < 0 or coins + gems == 0:
            return reply(PARAM, coins, gems)
        if e.props["coins"] < coins:
            return reply(NO_COINS, coins, gems)
        if e.props["gems"] < gems:
            return reply(NO_GEMS, coins, gems)
        e.set(coins=e.props["coins"] - coins, gems=e.props["gems"] - gems)
        contribute(captain, e.data["avatar_id"], 0, coins * s.get("coin_funds", 1) + gems * s.get("gem_funds", 100))
        profile.save(game, e)
        reply(OK, coins, gems)
        _store(game, captain)

    @registry.req("Avatar", "reqUpgradeGuild")
    def upgrade(e):
        reply = e.client.onUpgradeGuildResult
        captain = mine(e)
        if not captain:
            return reply(NO_GUILD, 0)
        g = captain.extra["guild"]
        level = g.get("level", 1)
        if position(captain, e.data["avatar_id"]) not in (CAPTAIN, VICE):
            return reply(NO_RIGHT, level)
        need_atp, need_funds = cfg.get("upgrade_activity", []), cfg.get("upgrade_funds", [])
        if (level >= cfg.get("max_level", 5) or level > len(need_funds) or g.get("atp", 0) < need_atp[level - 1]
                or g.get("coins", 0) < need_funds[level - 1]):
            return reply(UPGRADE_NOT_MET, level)
        g["coins"] -= need_funds[level - 1]
        g["level"] = level + 1
        reply(OK, level + 1)
        _store(game, captain)

    @registry.req("Avatar", "reqKickGuild")
    def kick(e, avatar_id):
        reply = e.client.onKickGuildResult
        uid = e.data["avatar_id"]
        captain = mine(e)
        if not captain:
            return reply(NO_GUILD, avatar_id)
        g = captain.extra["guild"]
        if avatar_id not in g["members"] or avatar_id == uid:
            return reply(PARAM, avatar_id)
        if position(captain, uid) not in (CAPTAIN, VICE) or position(captain, avatar_id) <= position(captain, uid):
            return reply(NO_RIGHT, avatar_id)
        g["members"].remove(avatar_id)
        g.get("positions", {}).pop(str(avatar_id), None)
        reply(OK, avatar_id)
        target = game.online.get(avatar_id)
        if target:
            target.client.onQuitGuildResult(OK, 1)
            target.client.onEnterGuildResult(NO_GUILD, {}, 0)
        _store(game, captain)

    @registry.req("Avatar", "reqAppointGuildAvatar")
    def appoint(e, avatar_id, pos):
        reply = e.client.onAppointGuildAvatarResult
        uid = e.data["avatar_id"]
        captain = mine(e)
        if not captain:
            return reply(NO_GUILD)
        if captain.avatar_id != uid:
            return reply(NO_RIGHT)
        g = captain.extra["guild"]
        if avatar_id not in g["members"] or avatar_id == uid or pos not in (CAPTAIN, VICE, MEMBER):
            return reply(PARAM)
        if pos == CAPTAIN:
            new_captain = _move_captain(game, captain, avatar_id)
            if new_captain is None:
                return reply(PARAM)
            reply(OK)
            return publish(game, new_captain)
        g.setdefault("positions", {})[str(avatar_id)] = pos
        reply(OK)
        _store(game, captain)

    @registry.req("Avatar", "reqDisbandGuild")
    def disband(e, is_disband):
        reply = e.client.onDisbandGuildResult
        captain = mine(e)
        flag = 1 if is_disband else 0
        if not captain:
            return reply(NO_GUILD, flag)
        if captain.avatar_id != e.data["avatar_id"]:
            return reply(NO_RIGHT, flag)
        g = captain.extra["guild"]
        if flag:
            g["state"], g["last"] = DISBANDING, game.now() + int(cfg.get("disband", {}).get("delay_seconds", 86400))
        else:
            g["state"], g["last"] = NORMAL, 0
        reply(OK, flag)
        if flag and g["last"] <= game.now():
            return _dissolve(game, captain)
        _store(game, captain)

    @registry.req("Avatar", "reqBuyGuildItem")
    def buy(e, item_id):
        reply = e.client.onBuyGuildItemResult
        captain = mine(e)
        item = shop_items.get(item_id)
        if not captain:
            return reply(NO_GUILD, item_id, b"")
        if item is None:
            return reply(PARAM, item_id, b"")
        g = captain.extra["guild"]
        if (g.get("level", 1) < item.guildLv or
                g.get("member_atp", {}).get(str(e.data["avatar_id"]), 0) < item.guildAtp):
            return reply(NO_RIGHT, item_id, b"")
        double_card = any(r.type == R.DOUBLE_CARD for r in item.props.rewards)
        if double_card and tasks.limit(game, e, 10) >= cfg.get("store", {}).get("double_card_daily_limit", 1):
            return reply(LIMIT, item_id, b"")
        if any(R.owned(profile.avatar_record(e), r) for r in item.props.rewards):
            return reply(-2, item_id, b"")
        currency, short = R.BALANCES.get(item.purchasedType, "guildCoin"), -11
        if e.props.get(currency, 0) < item.price:
            return reply({"coins": NO_COINS, "gems": NO_GEMS}.get(currency, short), item_id, b"")
        e.set(**{currency: e.props[currency] - item.price})
        if double_card:
            tasks.add_limit(game, e, 10)
        reply(OK, item_id, R.grant(game, e, list(item.props.rewards)).SerializeToString())


def register_http(ctx, game):
    def handle(name, req, session, context):
        uid = context.avatar_id(session)
        expire(game)
        resp = message(SOCIAL + name[0].upper() + name[1:] + "Response")()
        join_level = guild_cfg(game).get("join_min_level", 2)
        if name in ("getGuildInfos", "getGuildRecommendList", "getGuildRankList"):
            rows = list(groups(game))
            if name == "getGuildInfos":
                names = {s.casefold() for s in req.guildNames}
                rows = [c for c in rows if guild_id(game, c) in req.guildIds or c.extra["guild"]["name"].casefold() in names]
            else:
                if name == "getGuildRankList":
                    rows.sort(key=lambda c: (-c.extra["guild"].get("level", 1), -c.extra["guild"].get("atp", 0)))
                start = max(0, getattr(req, "beginRank", 1) - 1)
                rows = rows[start:start + max(0, req.count or 20)]
            for c in rows:
                g = c.extra["guild"]
                resp.guilds.add(id=guild_id(game, c), name=g["name"], level=g.get("level", 1), avatarNum=len(g["members"]),
                                captain=c.props["name"], declaration=g["declaration"], regTime=g["time"],
                                bulletin=g.get("bulletin", ""), joinLvLimit=join_level,
                                activityPoint=g.get("atp", 0), coins=g.get("coins", 0), state=g.get("state", 0),
                                last=g.get("last", 0), iconId=g.get("iconId", 0), iconMd5=g.get("icon", ""))
            return resp
        if name == "getGuildJoinLimit":
            resp.joinLvLimit = join_level
            return resp
        captain = member_of(game, uid)
        if name == "addGuildReq":
            applicant = game.avatars.get(uid)
            target = by_id(game, req.guildId)
            resp.code = 2
            if captain:
                resp.code = 4
            elif target and applicant and applicant.props["level"] >= join_level and len(req.reqInfo.encode()) <= 256:
                target.extra["guild"]["requests"][str(uid)] = [req.reqInfo, game.now()]
                game.avatars.save(target)
                resp.code = 1
            return resp
        if name in ("agreeGuildReq", "removeGuildReq"):
            resp.code = 2
            if captain and position(captain, uid) in (CAPTAIN, VICE):
                g = captain.extra["guild"]
                if g["requests"].pop(str(req.avatarId), None):
                    if name == "removeGuildReq":
                        resp.avatarId = req.avatarId
                        resp.code = 1
                    elif member_of(game, req.avatarId):
                        resp.code = 4
                    else:
                        g["members"].append(req.avatarId)
                        resp.code = 1
                    game.avatars.save(captain)
                    publish(game, captain)
            return resp
        if not captain:
            return resp
        g = captain.extra["guild"]
        if name == "getGuildReqList" and position(captain, uid) in (CAPTAIN, VICE):
            for key, (text, stamp) in list(g["requests"].items())[:max(0, req.count or 20)]:
                rec = game.avatars.get(int(key))
                if rec:
                    row = resp.reqs.add(id=rec.avatar_id, reqInfo=text, createTime=stamp).avatarInfo
                    row.id, row.name, row.level = rec.avatar_id, rec.props["name"], rec.props["level"]
        elif name == "getGuildMembersInfo":
            for key in g["members"]:
                if req.memberIds and key not in req.memberIds:
                    continue
                rec = game.avatars.get(key)
                if rec:
                    atp = g.get("member_atp", {}).get(str(key), 0)
                    member = resp.members.add(type=position(captain, key), activity=atp, recentlyActivity=atp)
                    member.shareData.info.id = key
                    member.shareData.info.name = rec.props["name"]
                    member.shareData.info.level = rec.props["level"]
                    member.shareData.state.state = int(key in game.online)
        return resp

    for key in ("getGuildInfos", "getGuildRankList", "getGuildRecommendList", "getGuildReqList",
                "getGuildJoinLimit", "getGuildMembersInfo", "addGuildReq", "agreeGuildReq", "removeGuildReq"):
        handlers = ctx.social_public if key in ("getGuildInfos", "getGuildRankList") else ctx.social_guild
        handlers[key] = lambda req, session, context, name=key: handle(name, req, session, context)
