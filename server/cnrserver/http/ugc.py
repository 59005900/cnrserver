from __future__ import annotations

import gzip
import logging
import time
import zlib

from google.protobuf.message import DecodeError

from .. import proto
from ..core.storage import md5_hex
from ..game import contest, profile, workshop
from . import election
from .context import SUCCESS, TOKEN_INVALID, HttpContext, TokenInvalid, answer_oneof, proto_response, tag_request
from .server import Response

log = logging.getLogger("cnrserver.http.ugc")
U = "riovox.protocol.ugc.client."
USER_FILE_TYPE = "riovox.protocol.common.enum.UserFileType"


EMPTY_GZIP = gzip.compress(b"", mtime=0)


def _stored(content: bytes) -> bytes:
    """The client retries a 0-byte download every second forever, so an empty file is kept as an empty gzip."""
    return content or EMPTY_GZIP


def _raw_md5(content: bytes) -> str:
    try:
        return md5_hex(gzip.decompress(content))
    except (OSError, EOFError, zlib.error):
        return md5_hex(content)


def _file_data(rec, ctx):
    db = ctx.storage.workshop
    key = rec.avatar_id, rec.type, rec.index
    row = db.single("SELECT source FROM workshop_copies WHERE uid=? AND kind=? AND idx=?", *key)
    file = proto.message(U + "UserFileData")(type=rec.type, index=rec.index, creatorId=rec.avatar_id, md5=rec.md5,
                                             createTime=rec.create_time, updateTime=rec.update_time)

    if row:
        source = proto.message(U + "UserFileData").FromString(row["source"])
        file.creatorId, file.isDownloaded = source.creatorId, True
        file.shareId, file.shareVersion, file.name = source.shareId, source.shareVersion, source.name
    row = db.single("SELECT info FROM workshop WHERE owner=? AND kind=? AND idx=? AND shadow=0", *key)
    if row:
        share = proto.message(U + "ShareFileData").FromString(row["info"])
        file.shareId, file.shareVersion, file.name = share.id, share.version, share.name
        file.description, file.suitId = share.detail, share.suitId
        event = contest.active(ctx.game)
        if event and rec.type in event.fileTypes and db.single(
                "SELECT 1 FROM contest_entries WHERE contest=? AND share=?", event.id, share.id):
            file.electionId = event.id
    return file


def get_user_file(sub, avatar_id, ctx: HttpContext):
    res = proto.message(U + "GetUserFileResponse")()
    if not avatar_id:
        return res
    files = ctx.storage.list_user_files(avatar_id, sub.type or None)
    files = [f for f in files if (f.index >= sub.fileIndex if sub.isFindAll else f.index == sub.fileIndex)]
    if sub.count > 0:
        res.hasMore = len(files) > sub.count
        files = files[:sub.count]
    res.files.extend(_file_data(f, ctx) for f in files)
    return res


def add_user_file(sub, avatar_id, ctx: HttpContext):
    res = proto.message(U + "AddUserFileResponse")()
    if not avatar_id:
        res.errorCode = 1
        return res
    if sub.type not in range(1, 11):
        res.errorCode = 3
        return res
    owner = workshop.avatar(ctx.game, avatar_id)
    data = profile.avatar_data_message(owner) if owner and sub.type in workshop.GROUPS else None
    used = {f.index for f in ctx.storage.list_user_files(avatar_id, sub.type)}
    if data is not None:
        group = data.ugcItems[sub.type]
        used.update(getattr(group, workshop.GROUPS[sub.type]).properties)
        start = group.nextId or 1
    else:
        start = 1
    index = sub.index or next(i for i in range(start, start + len(used) + 1) if i not in used)
    if index in used or index >= 0xffffffff:
        res.errorCode = 6
        return res
    if data is not None:
        try:
            prop = workshop.ensure(ctx.game, data, sub.type, index, sub.initProperty, enforce_limit=True, rec=owner)
            res.property = prop.SerializeToString()
        except OverflowError:
            res.errorCode = 2
            return res
        except (DecodeError, ValueError):
            res.errorCode = 5
            return res
    rec = ctx.storage.put_user_file(avatar_id, sub.type, index, _stored(sub.content), _raw_md5(sub.content))
    if data is not None:
        workshop.persist(ctx.game, owner, data)
    res.file.CopyFrom(_file_data(rec, ctx))
    return res


def mod_user_file(sub, avatar_id, ctx: HttpContext):
    res = proto.message(U + "ModUserFileResponse")()
    if avatar_id and ctx.storage.get_user_file(avatar_id, sub.type, sub.index):
        rec = ctx.storage.put_user_file(avatar_id, sub.type, sub.index, _stored(sub.content), _raw_md5(sub.content))
        res.isSuccess, res.md5, res.updateTime = True, rec.md5, rec.update_time
    return res


def del_user_file(sub, avatar_id, ctx: HttpContext):
    ok = bool(avatar_id) and ctx.storage.delete_user_file(avatar_id, sub.type, sub.index)
    dropped = False
    if ok:
        from .shares import unpublish
        dropped = unpublish(ctx.storage.workshop, avatar_id, sub.type, sub.index)
        ctx.storage.workshop.query("DELETE FROM workshop_copies WHERE uid=? AND kind=? AND idx=?",
                                   avatar_id, sub.type, sub.index)
        workshop.remove(ctx.game, workshop.avatar(ctx.game, avatar_id), sub.type, sub.index)
    return proto.message(U + "DelUserFileResponse")(isSuccess=ok, isSuitDropped=dropped)


PREFAB_TYPES = (9, 10)  # UserFile_MapPrefab, UserFile_WeaponPrefab


def _free_prefab_info(kind, ctx):
    """Copies are free here (see shares), so every prefab type always reports free copies left."""
    count = int(ctx.game.seeds["bonuses"]["ugc"].get("free_prefab_copies", 99)) if ctx.game else 99
    return proto.message(U + "FreePrefabInfo")(type=kind, updateTime=int(time.time()), freeCount=count)


def get_free_prefabs(sub, avatar_id, ctx: HttpContext):
    kinds = (sub.type,) if sub.type in PREFAB_TYPES else PREFAB_TYPES
    return proto.message(U + "GetFreePrefabsResponse")(infos=[_free_prefab_info(k, ctx) for k in kinds])


def watch_ads_for_free_prefab(sub, avatar_id, ctx: HttpContext):
    kind = sub.type if sub.type in PREFAB_TYPES else PREFAB_TYPES[0]
    return proto.message(U + "WatchAdsForFreePrefabResponse")(isSuccess=True, info=_free_prefab_info(kind, ctx))


USER_ICON, GUILD_ICON = 5, 6  # UserFile_UserIcon, UserFile_GuildIcon


def _icon_md5(ctx, uid, kind, icon_id):
    """System icons are positive ids with no file; custom icons are -index of the player's own upload."""
    if icon_id >= 0:
        return ""
    rec = ctx.storage.get_user_file(uid, kind, -icon_id)
    return rec.md5 if rec else None


def set_user_icon(sub, avatar_id, ctx: HttpContext):
    res = proto.message(U + "SetUserIconResponse")()
    md5 = _icon_md5(ctx, avatar_id, USER_ICON, sub.iconId) if avatar_id and ctx.game else None
    if md5 is None:
        return res
    entity = ctx.game.online.get(avatar_id)
    if entity is not None:
        entity.set(iconId=sub.iconId, icon=md5)
        profile.save(ctx.game, entity)
        entity.client.onAvatarIconUpdate(avatar_id, sub.iconId, md5)
    else:
        rec = ctx.game.avatars.get(avatar_id)
        if rec is None:
            return res
        rec.props.update(iconId=sub.iconId, icon=md5)
        ctx.game.avatars.save(rec)
    res.isSuccess = True
    return res


def set_guild_icon(sub, avatar_id, ctx: HttpContext):
    from ..game import legion
    res = proto.message(U + "SetGuildIconResponse")()
    captain = legion.member_of(ctx.game, avatar_id) if avatar_id and ctx.game else None
    if captain is None or legion.guild_id(ctx.game, captain) != sub.guildId \
            or legion.position(captain, avatar_id) not in (legion.CAPTAIN, legion.VICE):
        return res
    md5 = _icon_md5(ctx, avatar_id, GUILD_ICON, sub.iconId)
    if md5 is None:
        return res
    g = captain.extra["guild"]
    g.update(iconId=sub.iconId, icon=md5, icon_owner=avatar_id)
    legion._store(ctx.game, captain)
    # The client refreshes the guild icon only after this notification.
    from ..game import chat
    note = {"guild": {"guildId": sub.guildId, "guildIconChanged": {"iconId": sub.iconId, "iconMD5": md5}}}
    for uid in g["members"]:
        member = ctx.game.online.get(uid)
        if member is not None:
            chat.notify(member, [note])
    res.isSuccess = True
    return res


def _shown_icon(ctx, kind, target):
    """Show/UserFile_UserIcon/{avatarId} and Show/UserFile_GuildIcon/{guildId} serve the equipped custom icon."""
    if ctx.game is None:
        return None
    if kind == USER_ICON:
        entity = ctx.game.online.get(target)
        props = entity.props if entity is not None else getattr(ctx.game.avatars.get(target), "props", {})
        owner, icon_id = target, int(props.get("iconId", 0))
    else:
        from ..game import legion
        captain = legion.by_id(ctx.game, target)
        g = captain.extra["guild"] if captain else {}
        owner, icon_id = g.get("icon_owner", 0), int(g.get("iconId", 0))
    rec = ctx.storage.get_user_file(owner, kind, -icon_id) if icon_id < 0 and owner else None
    if rec is None:
        return None
    # The client expects uncompressed icon previews.
    try:
        return gzip.decompress(rec.content)
    except (OSError, EOFError, zlib.error):
        return rec.content


HANDLERS = {
    "setUserIcon": set_user_icon,
    "setGuildIcon": set_guild_icon,
    "getFreePrefabs": get_free_prefabs,
    "watchAdsForFreePrefab": watch_ads_for_free_prefab,
    "getUserFile": get_user_file,
    "addUserFile": add_user_file,
    "modUserFile": mod_user_file,
    "delUserFile": del_user_file,
    "suspectUserFile": lambda sub, uid, ctx: proto.message(U + "SuspectUserFileResponse")(
        isNotExists=not ctx.storage.get_user_file(uid, sub.type, sub.index)),
}


def _file_type(text: str) -> int | None:
    """Accept a number or an enum name with or without the underscore (UserFile_Skin, UserFileSkin)."""
    if text.isdigit():
        return int(text)
    wanted = text.replace("_", "").lower()
    for value in proto._pool.FindEnumTypeByName(USER_FILE_TYPE).values:
        if value.name.replace("_", "").lower() == wanted:
            return value.number
    return None


def register(router, ctx: HttpContext) -> None:
    from .shares import SHARES, backfill_previews
    handlers = {**HANDLERS, **SHARES}
    backfill_previews(ctx.storage.workshop)
    election.migrate(ctx.storage.workshop)
    req_cls = proto.message(U + "WebRequest")
    resp_cls = proto.message(U + "WebResponse")
    sub_resp_cls = proto.message(U + "SubResponse")

    def process(req):
        try:
            msg = req_cls.FromString(req.body)
        except Exception:
            return proto_response(resp_cls(errorCode=3))
        try:
            session = ctx.session(msg.token)
        except TokenInvalid:
            return proto_response(resp_cls(errorCode=TOKEN_INVALID))
        tag_request(req, session.account_id, ctx.avatar_id(session))
        sub, which = answer_oneof(msg.request, sub_resp_cls, handlers, ctx.avatar_id(session), ctx)
        req.state["route"] += f":{which}"
        return proto_response(resp_cls(errorCode=SUCCESS, response=sub))

    def download(req):
        parts = [p for p in req.path.split("/") if p]
        if len(parts) == 6 and parts[1].lower() == "user" and parts[5].isdigit():
            # User/{avatar}/{secret}/... or User/{secret}/{avatar}/...: clients fill the format both ways.
            ftype = _file_type(parts[4])
            for owner in (parts[2], parts[3]):
                rec = ctx.storage.get_user_file(int(owner), ftype, int(parts[5])) \
                    if ftype is not None and owner.isdigit() else None
                if rec is not None:
                    return Response(200, _stored(rec.content))
        if len(parts) == 5 and parts[2].lower() in ("preview", "data"):
            # Share/Preview/{type}/{id}: the thumbnail path the client builds puts the part before the type.
            parts = [parts[0], parts[1], parts[3], parts[4], parts[2]]
        if len(parts) in (4, 5) and parts[1].lower() in ("share", "shadow", "show") and parts[3].isdigit():
            part = parts[4].lower() if len(parts) == 5 else "preview"
            kind = _file_type(parts[2])
            if parts[1].lower() == "show" and kind in (USER_ICON, GUILD_ICON):
                content = _shown_icon(ctx, kind, int(parts[3]))
                return Response(200, content) if content else Response.text(404, "no such file")
            if part in ("preview", "data"):
                row = ctx.storage.workshop.single("SELECT preview,content FROM workshop WHERE id=? AND kind=? AND shadow=?",
                                                  int(parts[3]), _file_type(parts[2]), parts[1].lower() == "shadow")
                if row:
                    return Response(200, _stored(row["preview" if part == "preview" else "content"]))
        return Response.text(404, "no such file")

    router.add("POST", "/Process", process, "ugc")
    router.add_prefix("GET", "/ugc/", download, "ugc.s3")
