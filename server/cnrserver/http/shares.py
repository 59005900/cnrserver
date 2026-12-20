import gzip
import random
import time
import zlib
from functools import partial

from ..game import contest, profile, reports, workshop
from . import election
from ..game.catalog import COMMON
from ..proto import message
from .ugc import U, _file_data, _raw_md5, add_user_file, del_user_file


WEAPON, SKIN = 1, 2
PREVIEW_FIELDS = {WEAPON: 3, SKIN: 2, 3: 3, 7: 3, 9: 3, 10: 3}
PNG = b"\x89PNG\r\n\x1a\n"


def _varint(b, i):
    value = shift = 0
    while True:
        byte = b[i]
        i += 1
        value |= (byte & 0x7f) << shift
        shift += 7
        if byte < 0x80:
            return value, i


def embedded_preview(kind, content):
    field_number = PREVIEW_FIELDS.get(kind)
    if not field_number:
        return b""
    try:
        data = gzip.decompress(content)
    except (OSError, EOFError, zlib.error):
        data = content
    i = 0
    try:
        while i < len(data):
            key, i = _varint(data, i)
            field, wire = key >> 3, key & 7
            if wire == 0:
                _, i = _varint(data, i)
            elif wire == 2:
                size, i = _varint(data, i)
                value, i = data[i:i + size], i + size
                if field == field_number and len(value) == size and value.startswith(PNG):
                    return value
            elif wire in (1, 5):
                i += 8 if wire == 1 else 4
            else:
                return b""
    except IndexError:
        pass
    return b""


def backfill_previews(db):
    for row in db.query("SELECT id,kind,shadow,info,content FROM workshop WHERE kind IN (?,?) "
                        "AND (preview IS NULL OR length(preview)=0)", WEAPON, SKIN):
        preview = embedded_preview(row["kind"], row["content"] or b"")
        if preview:
            info = read(row, row["shadow"])
            info.previewMd5 = _raw_md5(preview)
            db.query("UPDATE workshop SET info=?,preview=? WHERE id=?", info.SerializeToString(), preview, row["id"])


def read(row, shadow=False):
    if row:
        return message(U + ("ShadowFileData" if shadow else "ShareFileData")).FromString(row["info"])


def own(db, uid, kind, index):
    return read(db.single("SELECT info FROM workshop WHERE shadow=0 AND owner=? AND kind=? AND idx=?",
                          uid, kind, index))


def save(db, info):
    db.query("UPDATE workshop SET info=? WHERE id=?", info.SerializeToString(), info.id)


def by_id(db, sid):
    return read(db.single("SELECT info FROM workshop WHERE shadow=0 AND id=?", sid))


def unpublish(db, uid, kind, index):
    info = own(db, uid, kind, index)
    if not info:
        return False
    if info.type == 8:
        for item in message(COMMON + "SuitConfig").FromString(info.config).items:
            child = by_id(db, item.shareId)
            if child and child.suitId == info.id:
                child.suitId = 0
                save(db, child)
    db.query("DELETE FROM workshop WHERE id=?", info.id)
    db.query("DELETE FROM workshop_versions WHERE id=?", info.id)
    db.query("DELETE FROM workshop_actions WHERE target=? AND action!='author'", info.id)
    db.query("DELETE FROM workshop_downloads WHERE share=?", info.id)
    if info.suitId:
        suit = db.single("SELECT idx FROM workshop WHERE id=? AND owner=? AND kind=8", info.suitId, uid)
        if suit:
            unpublish(db, uid, 8, suit["idx"])
            return True
    return False


def item_property(ctx, uid, kind, index):
    rec = workshop.avatar(ctx.game, uid)
    if rec and kind in workshop.GROUPS:
        group = profile.avatar_data_message(rec).ugcItems[kind]
        prop = getattr(group, workshop.GROUPS[kind]).properties.get(index)
        if prop is not None:
            return prop.SerializeToString(), getattr(prop, "type", 0)
    return b"", 0


def publish(ctx, uid, file, sub):
    db = ctx.storage.workshop
    now = int(time.time())
    info = own(db, uid, file.type, file.index) or message(U + "ShareFileData")(type=file.type, createTime=now)
    info.creator.details.id = uid
    rec = workshop.avatar(ctx.game, uid)
    if rec:
        info.creator.details.name = rec.props.get("name", "")
        info.creator.details.level = rec.props.get("level", 0)
    info.version += 1
    info.updateTime, info.name, info.detail = now, sub.name, sub.detail
    info.editVersion, info.size = sub.editVersion, len(file.content)
    info.property, info.subType = item_property(ctx, uid, file.type, file.index)
    info.isShareMould = getattr(sub, "isShareMould", False)
    preview = getattr(sub, "screenShot", None)
    if preview is None:
        preview = sub.preview
    if not preview:
        preview = embedded_preview(file.type, file.content)
    if file.type == 8:
        info.config = gzip.decompress(file.content)
        message(COMMON + "SuitConfig").FromString(info.config)
    info.previewMd5 = _raw_md5(preview) if preview else ""
    db.snapshot(uid, file.type, file.index, info, preview, file.content, notes=sub.versionInfo)
    return info


def copy(ctx, uid, row, res, shadow=False):
    if not row:
        res.errorCode = 1
        return
    info = read(row, shadow)
    add = add_user_file(message(U + "AddUserFileRequest")(type=info.type, content=row["content"],
                                                         initProperty=info.property), uid, ctx)
    if add.errorCode:
        res.errorCode = {1: 4, 2: 5, 3: 6}.get(add.errorCode, 3)
        return
    file = add.file
    file.isDownloaded = True
    if shadow:
        file.creatorId, file.shareId, file.shareVersion = info.creatorId, info.shareId, info.shareVersion
    else:
        file.creatorId, file.shareId, file.shareVersion = info.creator.details.id, info.id, info.version
        file.name = info.name
        info.downloads += 1
        save(ctx.storage.workshop, info)
        ctx.storage.workshop.query("INSERT OR REPLACE INTO workshop_downloads VALUES(?,?,?)", info.id, uid,
                                   ctx.game.now() if ctx.game else int(time.time()))
    ctx.storage.workshop.query("INSERT OR REPLACE INTO workshop_copies VALUES(?,?,?,?)", uid, file.type,
                               file.index, file.SerializeToString())
    res.file.CopyFrom(file)
    res.property = add.property


def suits(name, sub, res, uid, ctx):
    db = ctx.storage.workshop
    if name == "dropSuit":
        res.isSuccess = del_user_file(message(U + "DelUserFileRequest")(type=8, index=sub.index), uid, ctx).isSuccess
    elif name == "makeSuit":
        if election.locked(ctx, uid, 8, sub.index):
            return
        children = [by_id(db, sid) for sid in dict.fromkeys(sub.shareIds)]
        old = own(db, uid, 8, sub.index)
        if not children or any(not item or item.creator.details.id != uid or item.type not in (1, 2, 7)
                               or item.suitId and item.suitId != getattr(old, "id", None) for item in children):
            return
        cfg = message(COMMON + "SuitConfig")()
        for item in children:
            cfg.items.add(shareId=item.id, type=item.type, subType=item.subType)
        content = gzip.compress(cfg.SerializeToString(), mtime=0)
        index = sub.index
        if not ctx.storage.get_user_file(uid, 8, index):
            add = add_user_file(message(U + "AddUserFileRequest")(type=8, index=index, content=content), uid, ctx)
            if add.errorCode:
                return
            index = add.file.index
        file = ctx.storage.put_user_file(uid, 8, index, content, _raw_md5(content))
        info = publish(ctx, uid, file, sub)
        if old:
            for part in message(COMMON + "SuitConfig").FromString(old.config).items:
                child = by_id(db, part.shareId)
                if child and child.suitId == old.id:
                    child.suitId = 0
                    save(db, child)
        for item in children:
            item.suitId = info.id
            save(db, item)
        res.file.CopyFrom(_file_data(file, ctx))
        res.property.SetInParent()
        res.isSuccess = True
    else:
        suit = by_id(db, sub.suitId)
        if not suit or suit.type != 8:
            res.errorCode = 1
            return
        members = {child.shareId for child in message(COMMON + "SuitConfig").FromString(suit.config).items}
        selected = set(sub.itemIds) or members
        if not selected <= members:
            res.errorCode = 1
            return
        for sid in sorted(selected):
            result = message(U + "CopyShareFileResponse")()
            copy(ctx, uid, db.single("SELECT * FROM workshop WHERE id=? AND shadow=0", sid), result)
            if result.errorCode:
                for item in res.items.values():
                    del_user_file(message(U + "DelUserFileRequest")(type=item.file.type, index=item.file.index), uid, ctx)
                res.items.clear()
                res.errorCode = 3
                return
            res.items[sid].file.CopyFrom(result.file)
            res.items[sid].property = result.property


def handle(name, sub, uid, ctx):
    db = ctx.storage.workshop
    res = message(message(U + "SubResponse").DESCRIPTOR.fields_by_name[name].message_type.full_name)()
    if name in ("makeSuit", "dropSuit", "buySuit"):
        suits(name, sub, res, uid, ctx)
    elif name in ("addOrUpdateShareFile", "addShadowFile"):
        file = ctx.storage.get_user_file(uid, sub.type, sub.index)
        if not file:
            res.errorCode = 1 if name == "addShadowFile" else 2
        elif name == "addShadowFile":
            metadata = _file_data(file, ctx)
            prop, _ = item_property(ctx, uid, sub.type, sub.index)
            source = db.single("SELECT preview FROM workshop WHERE id=? AND shadow=0", metadata.shareId)
            preview = source["preview"] if source else b""
            info = message(U + "ShadowFileData")(ownerId=uid, type=sub.type, creatorId=metadata.creatorId,
                createTime=int(time.time()), shareId=metadata.shareId, shareVersion=metadata.shareVersion,
                previewMd5=_raw_md5(preview) if preview else "", property=prop)
            db.snapshot(uid, sub.type, sub.index, info, preview, file.content, shadow=True)
            res.shadowId, res.isDownloadable, res.contentMd5 = info.id, True, file.md5
            res.property, res.previewMd5 = prop, info.previewMd5
        elif sub.type == 8:
            res.errorCode = 3
        elif election.locked(ctx, uid, sub.type, sub.index):
            res.errorCode = 1
        else:
            info = publish(ctx, uid, file, sub)
            res.shareId, res.versionId = info.id, info.version
    elif name == "cancelShareFile":
        if not own(db, uid, sub.type, sub.index):
            res.errorCode = 2 if ctx.storage.get_user_file(uid, sub.type, sub.index) else 1
        else:
            res.isSuitDropped = unpublish(db, uid, sub.type, sub.index)
    elif name == "getShadowFile":
        info = read(db.single("SELECT info FROM workshop WHERE id=? AND shadow=1", sub.shadowId), True)
        if info:
            res.file.CopyFrom(info)
    elif name in ("copyShareFile", "copyShadowFile"):
        shadow = name == "copyShadowFile"
        sid = sub.shadowId if shadow else sub.shareId
        copy(ctx, uid, db.single("SELECT * FROM workshop WHERE id=? AND shadow=?", sid, shadow), res, shadow)
    elif name == "getShareFileVersionInfo":
        rows = db.query("SELECT * FROM workshop_versions WHERE id=? ORDER BY version", sub.shareId)
        if not sub.isIncreasing:
            rows.reverse()
        if sub.cursorId:
            rows = [r for r in rows if (r["version"] > sub.cursorId if sub.isIncreasing else r["version"] < sub.cursorId)]
        count = max(1, sub.count or 50)
        res.hasMore = len(rows) > count
        for row in rows[:count]:
            res.versionInfos.add(version=row["version"], info=row["info"], createTime=row["created"])
    elif name in ("getShareFile", "batchDownloadShareFiles", "viewShareFile"):
        for sid in dict.fromkeys(sub.shareIds):
            info = by_id(db, sid)
            if not info:
                continue
            if name == "getShareFile":
                res.files.append(info)
            elif name == "batchDownloadShareFiles":
                res.files[sid] = db.single("SELECT content FROM workshop WHERE id=?", sid)["content"]
            else:
                info.views += 1
                info.currentViews += 1
                save(db, info)
                res.isSuccess = True
        if name == "getShareFile":
            election.annotate(ctx, res.files)
    elif name == "rateShareFile":
        info = by_id(db, sub.shareId)
        if info and 1 <= sub.score <= 5:
            db.query("INSERT OR REPLACE INTO workshop_actions VALUES(?,'rate',?,?)", uid, info.id, sub.score)
            row = db.single("SELECT count(*),sum(value) FROM workshop_actions WHERE target=? AND action='rate'", info.id)
            info.reviews, info.score = row
            info.avgScore = info.score / info.reviews
            save(db, info)
            res.isSuccess = True
    elif name in ("getUserFollow", "addUserFollow", "delUserFollow"):
        follows(name, sub, res, uid, db)
    elif name == "complaint":
        reports.submit(sub, res, uid, ctx)
    elif name in ("joinElection", "quitElection"):
        election.entry(name, sub, res, uid, ctx)
    elif name in ("likeElectionItem", "unlikeElectionItem", "getElectionLikes"):
        election.vote(name, sub, res, uid, ctx)
    else:
        browse(name, sub, res, uid, ctx)
    return res


SHARES = {name: partial(handle, name) for name in (
    "addOrUpdateShareFile", "cancelShareFile", "copyShareFile", "getShareFileVersionInfo", "getShareFile",
    "searchShareFile", "getShareFileRank", "rateShareFile", "viewShareFile", "batchDownloadShareFiles",
    "getShadowFile", "addShadowFile", "copyShadowFile", "makeSuit", "dropSuit", "buySuit",
    "getUserFollow", "addUserFollow", "delUserFollow", "getUserInfoByIds", "searchUserInfo",
    "getUserFollowRank", "getUserRank", "complaint", "joinElection", "quitElection", "likeElectionItem",
    "unlikeElectionItem", "getElectionLikes", "getElectionLikeList")}


def follows(name, sub, res, uid, db):
    action = "author" if sub.type == 2 else "content"
    target = sub.followId
    if name == "getUserFollow":
        rows = db.query("SELECT action,target,value FROM workshop_actions WHERE uid=? AND action IN ('author','content') "
                        "ORDER BY target", uid)
        rows = [(a, t, v) for a, t, v in rows if (not sub.type or a == action)
                and (t >= target if sub.isFindAll else t == target)]
        count = max(1, sub.count or 50)
        res.hasMore = len(rows) > count
        for a, t, v in rows[:count]:
            res.follows.add(type=2 if a == "author" else 1, followId=t, subType=v)
    elif name == "delUserFollow":
        db.query("DELETE FROM workshop_actions WHERE uid=? AND action=? AND target=?", uid, action, target)
        res.isSuccess = True
    else:
        info = by_id(db, target) if sub.type == 1 else None
        if not info and (sub.type != 2 or not db.single("SELECT 1 FROM workshop WHERE shadow=0 AND owner=?", target)):
            res.errorCode = 2
            return
        subtype = info.type if info else 0
        db.query("INSERT OR REPLACE INTO workshop_actions VALUES(?,?,?,?)", uid, action, target, subtype)
        res.follow.type, res.follow.followId, res.follow.subType = sub.type, target, subtype


def browse(name, sub, res, uid, ctx):
    db = ctx.storage.workshop
    files = [read(row) for row in db.query("SELECT info FROM workshop WHERE shadow=0 ORDER BY id DESC")]
    start = max(0, getattr(sub, "cursorId", getattr(sub, "cursor", 0)))
    count = max(1, getattr(sub, "count", 0) or 50)
    key = getattr(sub, "keyword", "").casefold()
    if name in ("searchShareFile", "getShareFileRank", "getElectionLikeList"):
        order = election.annotate(ctx, files)
        kind = getattr(sub, "type", getattr(sub, "userfile", 0))
        subtype = getattr(sub, "subType", 0)
        files = [f for f in files if (not kind or f.type == kind) and (subtype <= 0 or f.subType == subtype)]
        if name == "searchShareFile":
            files = [f for f in files if (not sub.userId or f.creator.details.id == sub.userId)
                     and (key in f.name.casefold() or key in f.detail.casefold() or key == str(f.id))]
        elif name == "getElectionLikeList":
            event = contest.active(ctx.game)
            if not event:
                return
            res.serverDate = ctx.game.now()
            liked = {r[0] for r in db.query("SELECT share FROM contest_votes WHERE contest=? AND uid=? AND round=?",
                                            event.id, uid, 2 if res.serverDate >= event.secondPickTime else 1)}
            files = [f for f in files if f.electionId and f.id in liked]
        else:
            if sub.rank == 4:
                event = contest.active(ctx.game)
                order_index = {sid: i for i, sid in enumerate(order)}
                files = sorted((f for f in files if f.electionId), key=lambda f: order_index[f.id])
            for f in files:
                f.hotScore = f.downloads * 3 + f.score + f.views
            field = {1: "hotScore", 2: "avgScore", 3: "updateTime", 4: "electionLikeCount", 5: "downloads"}
            if sub.rank == 4 and event and ctx.game.now() <= event.officialFilterTime:
                random.Random(f"{event.id}/{uid}").shuffle(files)
            else:
                files.sort(key=lambda f: getattr(f, field.get(sub.rank, "updateTime")), reverse=True)
        res.files.extend(files[start:start + count])
        if start + count < len(files):
            if name == "getElectionLikeList":
                res.hasMoreData, res.nextCursor = True, start + count
            else:
                res.nextCursorId = start + count
    else:
        users = {f.creator.details.id: f.creator for f in reversed(files)}
        for author, total in db.query("SELECT target,count(*) FROM workshop_actions WHERE action='author' GROUP BY target"):
            if author in users:
                users[author].follows = total
        if name == "getUserInfoByIds":
            res.infos.extend(users[i] for i in sub.userIds if i in users)
            return
        ranked = [u for i, u in users.items() if key in u.details.name.casefold() or key == str(i)]
        ranked.sort(key=lambda u: u.follows, reverse=True)
        res.infos.extend(ranked[start:start + count])
        if start + count < len(ranked):
            if name == "searchUserInfo":
                res.hasMore = True
            elif name == "getUserRank":
                res.nextCursorId = start + count
