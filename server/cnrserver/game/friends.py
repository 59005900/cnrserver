from __future__ import annotations

from ..proto import message
from . import chat, profile, tasks

SOCIAL = "riovox.protocol.social.client."
MAX_ID = 2**63 - 1


def _avatar(game, uid):
    if not 0 < uid <= MAX_ID:
        return None
    online = game.online.get(uid)
    return profile.avatar_record(online) if online else game.avatars.get(uid)


def _info(target, rec):
    p = rec.props
    target.id, target.name, target.level = rec.avatar_id, p["name"], p["level"]
    target.introduction = p.get("introduction", "")
    target.iconId, target.iconMD5 = p.get("iconId", 0), p.get("icon", "")
    target.vipLevel = p.get("subscriptionLevel", 0)


def _state(target, online):
    if online and "state" in online.data:
        target.CopyFrom(online.data["state"])
    else:
        target.state = int(bool(online))


def _limit(count):
    return min(max(1, count or 20), 100)


def register_http(ctx, game):
    def push(uid, kind, other, **data):
        if uid in game.online:
            chat.notify(game.online[uid], [{"friend": {"notifyId": chat.next_id(game),
                                                       kind: {"friendId": other, **data}}}])

    def handle(name, req, session, context):
        uid = context.avatar_id(session)
        rec = _avatar(game, uid)
        desc = message(SOCIAL + "FriendSubResponse").DESCRIPTOR.fields_by_name[name]
        resp = message(desc.message_type.full_name)()
        if rec is None:
            return resp
        friends = rec.extra.get("friends", [])
        incoming = rec.extra.get("received", {})
        sent = rec.extra.get("sent", {})

        if name in ("getFriendList", "getFriendRecommendList"):
            ids = friends
            if name == "getFriendRecommendList":
                excluded = {uid, *friends, *map(int, sent), *map(int, incoming)}
                ids = game.avatars.recommendations(excluded, _limit(req.count))
            for peer in ids:
                other = _avatar(game, peer)
                if other:
                    row = resp.avatars.add()
                    _info(row.info, other)
                    _state(row.state, game.online.get(peer))
        elif name == "getFriendReqCount":
            resp.count = len(incoming)
        elif name == "getFriendReqList":
            pending = incoming if req.type else sent
            peers = sorted((int(k) for k in pending if not req.beginId or int(k) < req.beginId), reverse=True)
            count = _limit(req.count)
            for peer in peers[:count]:
                other = _avatar(game, peer)
                if other:
                    text, stamp = pending[str(peer)]
                    _info(resp.reqs.add(id=peer, reqInfo=text, createTime=stamp).avatarInfo, other)
            if len(peers) > count:
                resp.nextId = peers[count - 1]
        elif name == "addFriendReq":
            peer = req.toId
            other = _avatar(game, peer)
            resp.code = 2
            if (other and peer != uid and peer not in friends and str(peer) not in incoming
                    and str(peer) not in sent and len(req.reqInfo.encode()) <= 256):
                entry = [req.reqInfo, game.now()]
                rec.extra.setdefault("sent", {})[str(peer)] = entry
                other.extra.setdefault("received", {})[str(uid)] = entry
                game.avatars.save_many(rec, other)
                resp.code = 1
                push(peer, "friendReqAdded", uid, reqInfo=req.reqInfo)
        elif name in ("agreeFriendReq", "removeFriendReq"):
            accept = name == "agreeFriendReq"
            received = accept or bool(req.reqType)
            if accept:
                peer = resp.fromId = req.fromId
            else:
                peer = resp.avatarId = req.avatarId
            other = _avatar(game, peer)
            resp.code = 2
            if other and (incoming if received else sent).pop(str(peer), None):
                other.extra.get("sent" if received else "received", {}).pop(str(uid), None)
                if accept:
                    rec.extra.setdefault("friends", []).append(peer)
                    other.extra.setdefault("friends", []).append(uid)
                game.avatars.save_many(rec, other)
                resp.code = 1
                push(peer, "friendReqDeleted", uid, reqType=int(not received))
                if accept:
                    for player, friend in ((uid, peer), (peer, uid)):
                        push(player, "friendAdded", friend)
                        if player in game.online:
                            tasks.record(game, game.online[player], "friend")
        elif name == "deleteFriend":
            peer = resp.friendId = req.friendId
            other = _avatar(game, peer)
            resp.code = 3
            if other and peer in friends:
                friends.remove(peer)
                if uid in other.extra.get("friends", []):
                    other.extra["friends"].remove(uid)
                game.avatars.save_many(rec, other)
                resp.code = 1
                push(peer, "friendDeleted", uid)
        elif name == "getUnReadMsgCount":
            resp.unReadCount.update(game.avatars.unread(uid))
        elif name == "getMsgs" and 0 < req.avatarId <= MAX_ID:
            count = _limit(req.count)
            before = min(req.beginId or MAX_ID, MAX_ID)
            rows = game.avatars.messages(uid, req.avatarId, before, count + 1)
            for mid, sender, target, text, stamp, seen in rows[:count]:
                resp.msgs.add(id=mid, fromId=sender, toId=target, message=text, createTime=stamp, isRead=bool(seen))
            if len(rows) > count:
                resp.nextId = rows[count - 1][0]
        elif name == "setMsgReaded" and 0 < req.avatarId <= MAX_ID:
            game.avatars.mark_read(uid, req.avatarId, min(req.readedMaxMsgId, MAX_ID))
        return resp

    def public(req, session, context):
        states_only = req.DESCRIPTOR.name == "GetAvatarsStateRequest"
        resp = message(SOCIAL + ("GetAvatarsStateResponse" if states_only else "GetAvatarsShareDataResponse"))()
        for uid in dict.fromkeys(req.avatarIds):
            rec = _avatar(game, uid)
            if rec is None:
                continue
            if states_only:
                _state(resp.states[uid], game.online.get(uid))
            else:
                row = resp.avatars.add()
                _info(row.info, rec)
                if req.needState:
                    _state(row.state, game.online.get(uid))
        return resp

    def all_data(req, session, context):
        from . import season, legion
        resp = message(SOCIAL + "GetAvatarsAllDataResponse")(seasonIndex=req.seasonIndex or season.index(game))
        for uid in dict.fromkeys(req.avatarIds):
            rec = _avatar(game, uid)
            if rec is None:
                continue
            row = resp.avatars[uid]
            _info(row.info, rec)
            row.data.CopyFrom(profile.avatar_data_message(rec))
            row.battleLevel.CopyFrom(season.level_message(game, rec, req.seasonIndex))
            captain = legion.member_of(game, uid)
            if captain is not None:
                g = captain.extra["guild"]
                row.guildId, row.guildName, row.guildLevel = legion.guild_id(game, captain), g["name"], g.get("level", 1)
        return resp

    for key in message(SOCIAL + "FriendSubRequest").DESCRIPTOR.fields_by_name:
        ctx.social_friend[key] = lambda req, session, context, name=key: handle(name, req, session, context)
    ctx.social_public.update(getAvatarsShareData=public, getAvatarsState=public, getAvatarsAllData=all_data)
