from ..game import contest, profile, workshop
from ..proto import message


def migrate(db):
    # Older servers kept the contest ID and a single round of votes on each share.
    with db.transaction() as conn:
        for sid, owner, kind, blob in conn.execute("SELECT id,owner,kind,info FROM workshop WHERE shadow=0"):
            info = message("riovox.protocol.ugc.client.ShareFileData").FromString(blob)
            if info.electionId:
                inserted = conn.execute("INSERT OR IGNORE INTO contest_entries VALUES(?,?,?,?)",
                                        (info.electionId, sid, owner, kind))
                if inserted.rowcount:
                    conn.execute("INSERT OR IGNORE INTO contest_votes "
                                 "SELECT ?,uid,1,target FROM workshop_actions WHERE action='like' AND target=?",
                                 (info.electionId, sid))
                conn.execute("DELETE FROM workshop_actions WHERE action='like' AND target=?", (sid,))
                info.electionId = info.electionLikeCount = 0
                conn.execute("UPDATE workshop SET info=? WHERE id=?", (info.SerializeToString(), sid))


def annotate(ctx, files):
    event = contest.active(ctx.game)
    if not event:
        return {}
    counts = contest.visible(ctx.game, event)
    for file in files:
        if file.id in counts and file.type in event.fileTypes:
            file.electionId = event.id
            file.electionLikeCount = counts[file.id]
    return counts


def locked(ctx, uid, kind, index):
    event = contest.active(ctx.game)
    if not event or ctx.game.now() <= event.officialFilterTime:
        return False
    db = ctx.storage.workshop
    row = db.single("SELECT id,info FROM workshop WHERE owner=? AND kind=? AND idx=? AND shadow=0", uid, kind, index)
    if not row:
        return False
    suit = message("riovox.protocol.ugc.client.ShareFileData").FromString(row[1]).suitId
    return bool(db.single("SELECT 1 FROM contest_entries WHERE contest=? AND share IN (?,?)", event.id, row[0], suit))


def entry(name, sub, res, uid, ctx):
    event = contest.active(ctx.game)
    joining = name == "joinElection"
    if not event or not uid:
        if joining:
            res.errorCode = 4
        return
    key = (uid, sub.type, sub.index)
    activated = True
    if joining and sub.type in (1, 2, 7):
        rec = workshop.avatar(ctx.game, uid)
        activated = False
        if rec:
            group = profile.avatar_data_message(rec).ugcItems[sub.type]
            prop = getattr(group, workshop.GROUPS[sub.type]).properties.get(sub.index)
            activated = bool(prop and (prop.extraData.level if sub.type == 1 else prop.level))
    with ctx.storage.workshop.transaction() as conn:
        row = conn.execute("SELECT id,info FROM workshop WHERE owner=? AND kind=? AND idx=? AND shadow=0", key).fetchone()
        if not joining:
            if row:
                res.isSuccess = bool(conn.execute("DELETE FROM contest_entries WHERE contest=? AND share=?",
                                                   (event.id, row[0])).rowcount)
            return
        file = conn.execute("SELECT create_time FROM user_files WHERE avatar_id=? AND type=? AND idx=?", key).fetchone()
        if not file:
            res.errorCode = 1
        elif conn.execute("SELECT 1 FROM workshop_copies WHERE uid=? AND kind=? AND idx=?", key).fetchone():
            res.errorCode = 2
        elif not row:
            res.errorCode = 3
        elif sub.type not in event.fileTypes:
            res.errorCode = 5
        elif not activated:
            res.errorCode = 3
        elif file[0] < event.validTime:
            res.errorCode = 6
        elif ctx.game.now() > event.officialFilterTime:
            res.errorCode = 7
        else:
            share = message("riovox.protocol.ugc.client.ShareFileData").FromString(row[1])
            if not share.name.strip() or not share.detail.strip():
                res.errorCode = 3
                return
            if conn.execute("SELECT 1 FROM contest_bans WHERE contest=? AND owner=? AND kind=?",
                            (event.id, uid, sub.type)).fetchone():
                res.errorCode = 9
                return
            current = conn.execute("SELECT share FROM contest_entries WHERE contest=? AND owner=? AND kind=?",
                                   (event.id, uid, sub.type)).fetchone()
            if current:
                res.errorCode = 8 if current[0] == row[0] else 9
            else:
                conn.execute("INSERT INTO contest_entries VALUES(?,?,?,?)", (event.id, row[0], uid, sub.type))
                res.electionId = event.id


def vote(name, sub, res, uid, ctx):
    event = contest.active(ctx.game)
    if not event or not uid:
        res.errorCode = 1
        return
    sid = sub.shareId
    if not 0 < sid < 2**63:
        res.errorCode = 2
        return
    now = ctx.game.now()
    adding = name == "likeElectionItem"
    if adding:
        player = ctx.game.online.get(uid) or workshop.avatar(ctx.game, uid)
        level = player.props.get("level", 1) if player else 0
    counts = contest.visible(ctx.game, event)
    if sid not in counts:
        res.errorCode = 2
        return
    stage = 2 if now >= event.secondPickTime else 1
    key = (event.id, uid, stage, sid)
    with ctx.storage.workshop.transaction() as conn:
        row = conn.execute("SELECT kind FROM contest_entries WHERE contest=? AND share=?", (event.id, sid)).fetchone()
        if not row:
            res.errorCode = 2
            return
        voted = conn.execute("SELECT 1 FROM contest_votes WHERE contest=? AND uid=? AND round=? AND share=?",
                             key).fetchone()
        if name == "getElectionLikes":
            res.likeCount = counts[sid]
            res.isLiked = bool(voted)
        elif not contest.voting(event, now):
            res.errorCode = 4
        elif adding and level < ctx.game.seeds["contest"]["minimum_level"]:
            res.errorCode = 5
        elif adding == bool(voted):
            res.errorCode = 3
        elif adding:
            conn.execute("INSERT INTO contest_votes VALUES(?,?,?,?)", key)
            conn.execute("INSERT OR IGNORE INTO workshop_actions VALUES(?,'content',?,?)", (uid, sid, row[0]))
            res.follow.type, res.follow.followId, res.follow.subType = 1, sid, row[0]
        else:
            conn.execute("DELETE FROM contest_votes WHERE contest=? AND uid=? AND round=? AND share=?", key)
