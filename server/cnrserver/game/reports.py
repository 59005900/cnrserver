import time

from ..core import BOT_ID_BASE
from . import contest

REASONS = ("Unspecified", "Violence or sexual content", "Improper content", "Illegal tools",
           "Illegal weapon", "Abusive language", "Unexpected state", "Other")


def reason(code):
    return REASONS[code] if 0 <= code < len(REASONS) else "Unknown"


# Reasons 1-3 identify Workshop shares and 4-7 identify players.
SHARE_REASONS = (1, 2, 3)
PLAYER_REASONS = (4, 5, 6, 7)


def target_kind(reason_code):
    if reason_code in SHARE_REASONS:
        return "share"
    return "player" if reason_code in PLAYER_REASONS else "unknown"


def player_count(game, uid):
    if not game.storage:
        return 0
    return game.storage.workshop.single("SELECT COUNT(*) FROM reports WHERE target=? AND reason BETWEEN 4 AND 7",
                                        uid)[0]


def submit(sub, res, uid, ctx):
    if not uid or not 0 < sub.targetId < 2**63:
        return
    target = sub.targetId
    if target > BOT_ID_BASE and not (
        (ctx.game and (target in ctx.game.online or ctx.game.avatars.get(target)))
        or ctx.storage.get_account(target)
        or ctx.storage.workshop.single("SELECT 1 FROM workshop WHERE id=? AND shadow=0", target)
    ):
        res.isSuccess = True
        return
    event = contest.active(ctx.game)
    now = ctx.game.now() if ctx.game else int(time.time())
    with ctx.storage.workshop.transaction() as conn:
        linked = event and target_kind(sub.type) != "player" and conn.execute("SELECT 1 FROM contest_entries WHERE contest=? AND share=?",
                                        (event.id, sub.targetId)).fetchone()
        data = (event.id if linked else 0, sub.targetId, uid, sub.type, sub.description[:1000])
        last = conn.execute("SELECT id FROM reports WHERE contest=? AND target=? AND reporter=? AND reason=? "
                            "AND description=? AND resolved=0", data).fetchone()
        if last:
            res.complaintId = last[0]
        else:
            res.complaintId = conn.execute(
                "INSERT INTO reports(contest,target,reporter,reason,description,created) VALUES(?,?,?,?,?,?)",
                (*data, now)).lastrowid
        res.isSuccess = True


def find(game, state="open", target=None, reporter=None, before=None, limit=51):
    if state not in ("open", "resolved", "all"):
        raise ValueError("Choose open, resolved or all reports.")
    sql = "SELECT * FROM reports WHERE 1"
    if state != "all":
        sql += " AND resolved" + ("=0" if state == "open" else ">0")
    args = []
    for condition, value in (("target=?", target), ("reporter=?", reporter), ("id<?", before)):
        if value:
            if not str(value).isdecimal() or len(str(value)) > 19 or not 0 < int(value) < 2**63:
                raise ValueError("Enter a valid numeric ID.")
            sql += " AND " + condition
            args.append(int(value))
    return game.storage.workshop.query(sql + " ORDER BY id DESC LIMIT ?", *args, limit)


def review(game, rid, action):
    if action not in ("resolve", "reopen"):
        raise ValueError("Choose resolve or reopen.")
    with game.storage.workshop.transaction() as conn:
        result = conn.execute("UPDATE reports SET resolved=? WHERE id=?",
                              (game.now() if action == "resolve" else 0, rid))
        if not result.rowcount:
            raise ValueError("Report not found.")
    return f"Report #{rid} " + ("resolved." if action == "resolve" else "reopened.")
