from __future__ import annotations

from ..proto import message
from . import legion, profile

COMMON = "riovox.protocol.common.client."
FRIEND, GUILD, CUSTOM = 3, 4, 7
MAX_LEN = 512


def notify(entity, items) -> None:
    nl = message(COMMON + "ServerNotifyList")()
    for item in items:
        nl.list.add(**item)
    entity.client.onServerNotifyList(nl.SerializeToString())


def next_id(game):
    game.notify_id = max(game.now() * 1000, getattr(game, "notify_id", 0) + 1)
    return game.notify_id


def register(registry, game):
    @registry.on_created("Avatar")
    def pending(entity):
        rec = profile.avatar_record(entity)
        notes = [{"friend": {"notifyId": next_id(game),
                             "friendReqAdded": {"friendId": int(peer), "reqInfo": body[0]}}}
                 for peer, body in rec.extra.get("received", {}).items()]
        guild = rec.extra.get("guild", {})
        gid = legion.guild_id(game, rec) if guild else 0
        notes.extend({"guild": {"guildId": gid, "guildReqAdded": {"avatarId": int(peer)}}}
                     for peer in guild.get("requests", {}))
        for i in range(0, len(notes), 100):
            notify(entity, notes[i:i + 100])

    @registry.req("Avatar", "reqSendMessage")
    def send(entity, kind, target, text):
        reply = entity.client.onSendMessageResult
        uid = entity.data["avatar_id"]
        if kind not in (FRIEND, GUILD, CUSTOM) or not text or len(text) > MAX_LEN:
            return reply(201, kind, target, text, 0)
        msg_id, now = next_id(game), game.now()
        if kind == GUILD:
            captain = legion.member_of(game, uid)
            if not captain:
                return reply(-105, kind, target, text, 0)
            reply(200, kind, target, text, msg_id)
            note = {"guild": {"guildId": legion.guild_id(game, captain), "chat": {"avatarId": uid, "message": text,
                                                                     "createTime": now}}}
            for member in captain.extra["guild"]["members"]:
                if member in game.online:
                    notify(game.online[member], [note])
            return None
        if target == uid or target > 2**63 - 1 or game.avatars.get(target) is None:
            return reply(201, kind, target, text, 0)
        if kind == FRIEND:
            msg_id = game.avatars.add_message(uid, target, text, now)
        reply(200, kind, target, text, msg_id)
        body = {"chat": {"message": text, "msgId": msg_id, "createTime": now}} if kind == FRIEND \
            else {"custom": {"content": text}}
        if target in game.online:
            notify(game.online[target], [{"friend": {"notifyId": next_id(game),
                                                     "friendMessage": {"friendId": uid, **body}}}])
        return None
