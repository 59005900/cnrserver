from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass, field

from .. import console
from ..proto import message
from . import rewards as R

log = logging.getLogger("cnrserver.game.mail")

M = "riovox.protocol.message.client."
COMMON = "riovox.protocol.common.client."
OFFICIAL = 1
SUCCESS, NOT_EXISTS, DUPLICATED = 0, 1, 2

_SCHEMA = """
CREATE TABLE IF NOT EXISTS mail_deliveries (delivery_key TEXT PRIMARY KEY, mail_id INTEGER);
CREATE TABLE IF NOT EXISTS mails (
    id          INTEGER PRIMARY KEY,
    scope       TEXT    NOT NULL,              -- 'all' (every player, also later ones) or 'one'
    title       TEXT    NOT NULL DEFAULT '',
    header      TEXT    NOT NULL DEFAULT '',
    body        TEXT    NOT NULL DEFAULT '[]', -- common.client.MessageItem list as protobuf JSON
    attachments TEXT    NOT NULL DEFAULT '[]', -- common.client.Reward dicts
    created     INTEGER NOT NULL,
    expires     INTEGER NOT NULL DEFAULT 0,    -- unix seconds; 0 = never
    sender      TEXT    NOT NULL DEFAULT '',
    deleted     INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS mailbox (
    avatar_id INTEGER NOT NULL,
    mail_id   INTEGER NOT NULL,
    read_at   INTEGER NOT NULL DEFAULT 0,      -- 0 = unread; read = attachments collected
    deleted   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (avatar_id, mail_id)
);
CREATE INDEX IF NOT EXISTS mailbox_mail ON mailbox(mail_id);
"""


@dataclass
class Mail:
    id: int
    scope: str
    title: str
    header: str
    body: list
    attachments: list
    created: int
    expires: int
    sender: str = ""
    deleted: int = 0
    read_at: int = 0
    extra: dict = field(default_factory=dict)


_COLS = "m.id, m.scope, m.title, m.header, m.body, m.attachments, m.created, m.expires, m.sender, m.deleted"


def _mail(row, read_at=0) -> Mail:
    return Mail(row[0], row[1], row[2], row[3], json.loads(row[4]), json.loads(row[5]), row[6], row[7], row[8],
                row[9], read_at)


class MailStore:
    def __init__(self, db, lock: threading.Lock) -> None:
        self._db, self._lock = db, lock
        with self._lock:
            self._db.executescript(_SCHEMA)
            if "mail_id" not in {r[1] for r in self._db.execute("PRAGMA table_info(mail_deliveries)")}:
                self._db.execute("ALTER TABLE mail_deliveries ADD COLUMN mail_id INTEGER")

    def clear_announcements(self, contest_id):
        prefix = f"contest/{contest_id}/news/%"
        with self._lock, self._db:
            self._db.execute("BEGIN")
            self._db.execute("UPDATE mails SET deleted=1 WHERE id IN "
                             "(SELECT mail_id FROM mail_deliveries WHERE delivery_key LIKE ?)", (prefix,))
            self._db.execute("DELETE FROM mail_deliveries WHERE delivery_key LIKE ?", (prefix,))

    def create(self, scope: str, title: str, header: str, body: list, attachments: list, created: int,
               expires: int = 0, sender: str = "", recipients=(), delivery_key=None) -> int:
        with self._lock, self._db:
            self._db.execute("BEGIN")
            if delivery_key and not self._db.execute(
                    "INSERT OR IGNORE INTO mail_deliveries(delivery_key) VALUES(?)", (delivery_key,)).rowcount:
                return 0
            mail_id = self._db.execute(
                "INSERT INTO mails(scope, title, header, body, attachments, created, expires, sender) "
                "VALUES (?,?,?,?,?,?,?,?)", (scope, title, header, json.dumps(body, ensure_ascii=False),
                                             json.dumps(attachments, ensure_ascii=False), created, expires,
                                             sender)).lastrowid
            if delivery_key:
                self._db.execute("UPDATE mail_deliveries SET mail_id=? WHERE delivery_key=?", (mail_id, delivery_key))
            self._db.executemany("INSERT OR IGNORE INTO mailbox(avatar_id, mail_id) VALUES (?,?)",
                                 [(uid, mail_id) for uid in recipients])
        return mail_id

    def deliver(self, avatar_id: int, now: int) -> int:
        with self._lock:
            return self._db.execute(
                "INSERT OR IGNORE INTO mailbox(avatar_id, mail_id) SELECT ?, id FROM mails "
                "WHERE scope='all' AND deleted=0 AND (expires=0 OR expires>?)", (avatar_id, now)).rowcount

    def inbox(self, avatar_id: int, now: int, cursor: int = 0, limit: int = 10 ** 9) -> list[Mail]:
        if not 0 <= cursor < 1 << 63:
            cursor = 0
        with self._lock:
            rows = self._db.execute(
                f"SELECT {_COLS}, b.read_at FROM mailbox b JOIN mails m ON m.id=b.mail_id "
                "WHERE b.avatar_id=? AND b.deleted=0 AND m.deleted=0 AND (m.expires=0 OR m.expires>?) "
                "AND (?=0 OR m.id<=?) ORDER BY m.id DESC LIMIT ?",
                (avatar_id, now, cursor, cursor, limit)).fetchall()
        return [_mail(r, r[10]) for r in rows]

    def entry(self, avatar_id: int, mail_id: int, now: int) -> Mail | None:
        found = self.inbox(avatar_id, now, cursor=mail_id, limit=1)
        return found[0] if found and found[0].id == mail_id else None

    def unread(self, avatar_id: int, now: int) -> int:
        with self._lock:
            return self._db.execute(
                "SELECT COUNT(*) FROM mailbox b JOIN mails m ON m.id=b.mail_id WHERE b.avatar_id=? AND b.read_at=0 "
                "AND b.deleted=0 AND m.deleted=0 AND (m.expires=0 OR m.expires>?)", (avatar_id, now)).fetchone()[0]

    def mark_read(self, avatar_id: int, mail_id: int, now: int) -> bool:
        with self._lock:
            return self._db.execute("UPDATE mailbox SET read_at=? WHERE avatar_id=? AND mail_id=? AND read_at=0",
                                    (now, avatar_id, mail_id)).rowcount == 1

    def clear_read(self, avatar_id: int) -> int:
        with self._lock:
            return self._db.execute("UPDATE mailbox SET deleted=1 WHERE avatar_id=? AND read_at>0 AND deleted=0",
                                    (avatar_id,)).rowcount

    def get(self, mail_id: int) -> Mail | None:
        with self._lock:
            row = self._db.execute(f"SELECT {_COLS} FROM mails m WHERE id=?", (mail_id,)).fetchone()
        return _mail(row) if row else None

    def all(self, include_deleted: bool = False) -> list[Mail]:
        with self._lock:
            rows = self._db.execute(f"SELECT {_COLS} FROM mails m ORDER BY id DESC").fetchall()
        return [m for m in map(_mail, rows) if include_deleted or not m.deleted]

    def stats(self, mail_id: int) -> tuple[int, int]:
        with self._lock:
            row = self._db.execute("SELECT COUNT(*), SUM(read_at>0) FROM mailbox WHERE mail_id=?",
                                   (mail_id,)).fetchone()
        return row[0], row[1] or 0

    def delete(self, mail_id: int) -> bool:
        with self._lock:
            return self._db.execute("UPDATE mails SET deleted=1 WHERE id=? AND deleted=0", (mail_id,)).rowcount == 1


def store(game) -> MailStore:
    s = game.__dict__.get("mail_store")
    if s is None:
        s = game.__dict__["mail_store"] = MailStore(game.avatars._db, game.avatars._lock)
    return s


def cfg(game) -> dict:
    return game.seeds.get("mail", {})


def detail(game, mail: Mail):
    d = message(COMMON + "MessageDetail")(id=mail.id, hasRead=bool(mail.read_at), createTime=mail.created)
    d.expiryTime = mail.expires or min(2 ** 31 - 1, game.now() + int(cfg(game).get("display_expiry_days", 90)) * 86400)
    d.content.title = mail.title
    d.content.header = mail.header or mail.title
    for item in mail.body:
        d.content.body.add(**item)
    if mail.attachments:
        d.attachments.CopyFrom(R.reward_list(mail.attachments))
    return d


def _player(game, uid):
    return console.Console(game).player(uid)


def claim(game, uid: int, mail: Mail):
    now = game.now()
    if mail.attachments and uid not in game.online and game.avatars.get(uid) is None:
        raise KeyError(uid)
    if not store(game).mark_read(uid, mail.id, now):
        return None
    if not mail.attachments:
        return R.reward_list()
    p = _player(game, uid)
    granted = R.grant(game, p.entity, mail.attachments)
    p.push_rewards(granted)
    log.info("avatar %d collected mail %d: %d reward(s)", uid, mail.id, len(granted.rewards),
             extra={"avatar_id": uid})
    return granted


def send(game, recipients, title: str, text: str = "", attachments=(), *, expires: int = 0, header: str = "",
         sender: str = "", body: list | None = None, delivery_key=None) -> int:
    now = game.now()
    every = recipients == "all"
    items = body if body is not None else [{"text": {"content": text}}] if text else []
    mail_id = store(game).create("all" if every else "one", title, header or title, items, list(attachments), now,
                                 expires, sender or cfg(game).get("default_sender", "Server"),
                                 () if every else recipients, delivery_key)
    if not mail_id:
        return 0
    targets = list(game.online) if every else [u for u in recipients if u in game.online]
    for uid in targets:
        if every:
            store(game).deliver(uid, now)
        p = _player(game, uid)
        p.notify("onServerNotifyList", message(COMMON + "ServerNotifyList")(
            list=[{"mail": {"type": OFFICIAL, "alterCount": 1}}]).SerializeToString())
    log.info("mail %d (%s) to %s: %r", mail_id, "all" if every else "one", "everyone" if every else recipients, title)
    return mail_id


def register(registry, game) -> None:
    @registry.on_created("Avatar")
    def login(entity) -> None:
        store(game).deliver(entity.data["avatar_id"], game.now())


def register_http(ctx, game) -> None:
    def uid_of(session, context):
        return context.avatar_id(session)

    def unread(sub, session, context):
        uid = uid_of(session, context)
        if uid:
            store(game).deliver(uid, game.now())
        return message(M + "GetUnReadMessageCountResponse")(count=store(game).unread(uid, game.now()) if uid else 0)

    def get_messages(sub, session, context):
        uid, now = uid_of(session, context), game.now()
        resp = message(M + "GetMessagesResponse")()
        if not uid:
            return resp
        store(game).deliver(uid, now)
        limit = min(max(1, sub.count or 12), int(cfg(game).get("page_max", 50)))
        mails = store(game).inbox(uid, now, cursor=sub.cursorId, limit=limit + 1)
        resp.hasMoreData = len(mails) > limit
        for mail in mails[:limit]:
            resp.details.append(detail(game, mail))
        if resp.hasMoreData:
            resp.nextCursorId = mails[limit - 1].id - 1
        return resp

    def read(sub, session, context):
        uid = uid_of(session, context)
        if uid:
            store(game).deliver(uid, game.now())
        resp = message(M + "ReadMessageResponse")(errorCode=SUCCESS)
        mail = store(game).entry(uid, sub.id, game.now()) if uid else None
        try:
            if mail is None:
                resp.errorCode = NOT_EXISTS
            elif claim(game, uid, mail) is None:
                resp.errorCode = DUPLICATED
        except KeyError:
            resp.errorCode = NOT_EXISTS
        return resp

    def take_all(sub, session, context):
        uid = uid_of(session, context)
        resp = message(M + "TakeAllRewardsResponse")()
        if not uid:
            return resp
        store(game).deliver(uid, game.now())
        for mail in store(game).inbox(uid, game.now()):
            if mail.read_at or not mail.attachments:
                continue
            try:
                granted = claim(game, uid, mail)
            except KeyError:
                break
            if granted is not None:
                resp.results.add(id=mail.id).attachments.CopyFrom(granted)
        return resp

    def clear(sub, session, context):
        uid = uid_of(session, context)
        if uid:
            store(game).clear_read(uid)
        return message(M + "ClearMessagesResponse")(isSuccess=True)

    ctx.message.update(getUnReadMessageCount=unread, getMessages=get_messages, readMessage=read,
                       takeAllRewards=take_all, clearMessages=clear)


def parse_attachments(con, tokens: list[str]) -> list[dict]:
    from ..console.builtin import kind_of, resolve
    out, i = [], 0
    while i < len(tokens):
        kind = kind_of(tokens[i])
        i += 1
        item_id = 0
        if kind.needs_id:
            item_id = resolve(con, kind, console.arg(tokens, i, f"{kind.name} id or name"))
            i += 1
        count = 1
        if i < len(tokens) and tokens[i].replace("_", "").replace(",", "").isdigit():
            count = console.integer(tokens[i])
            i += 1
        elif not kind.needs_id:
            raise console.CommandError(f"missing amount for {kind.name}")
        if not kind.stack:
            count = 1
        item = {"type": kind.type, "itemId": item_id, "num": count}
        if kind.type == R.WEAPON_TRY_CARD:
            item.update(num=1, level=1, limit=count * 3600)
        out.append(item)
    return out


def _target(con, text: str):
    if text.lower() in ("all", "everyone", "*"):
        return "all"
    ids = []
    for part in text.split(","):
        if not part.isdigit():
            raise console.CommandError(f"not a user id: {part!r}")
        if con.game.avatars.get(int(part)) is None:
            raise console.CommandError(f"no avatar {part}")
        ids.append(int(part))
    return ids


@console.command("mail", "mail <id[,id...]|all> <title> <text> [kind [item] [count]]... [--expires 7d] [--header H]",
                 "Send mail to players, with items if you want. Use \\n for a new line.")
def mail_cmd(con, args):
    rest, opts = console.options(args, "expires", "header", "from")
    target = _target(con, console.arg(rest, 0, "recipient (avatar id or all)"))
    title = console.arg(rest, 1, "title")
    text = console.arg(rest, 2, "text").replace("\\n", "\n")
    attachments = parse_attachments(con, rest[3:])
    expires = 0
    if "expires" in opts:
        seconds = console.duration(opts["expires"])
        expires = con.game.now() + seconds if seconds else 0
    mail_id = send(con.game, target, title, text, attachments, expires=expires, header=opts.get("header", ""),
                   sender=opts.get("from", ""))
    who = "everyone" if target == "all" else ", ".join(map(str, target))
    return (f"mail {mail_id} sent to {who}" + (f" with {len(attachments)} attachment(s)" if attachments else "")
            + (f", expires {console.when(expires)}" if expires else ""))


def _row(con, m: Mail) -> str:
    held, read = store(con.game).stats(m.id)
    flags = "deleted " if m.deleted else ("expired " if m.expires and m.expires <= con.game.now() else "")
    return (f"{m.id:>5}  {flags}{m.scope:<3} {console.when(m.created)}  expires {console.when(m.expires):<20} "
            f"{len(m.attachments)} att.  {read}/{held} read  {m.title}")


@console.command("mails", "mails [mail id] [--all]", "List sent mail, or show one.")
def mails_cmd(con, args):
    rest, opts = console.options(args, flags=("all",))
    if rest:
        m = store(con.game).get(console.integer(rest[0], "mail id"))
        if m is None:
            raise console.CommandError(f"no mail {rest[0]}")
        text = " / ".join(i.get("text", {}).get("content", "") for i in m.body)
        return [_row(con, m), f"header: {m.header}", f"text: {text}", f"attachments: {m.attachments}"]
    rows = store(con.game).all(include_deleted=bool(opts.get("all")))
    return [_row(con, m) for m in rows] + [f"{len(rows)} mail(s)"]


@console.command("unmail", "unmail <mail id>",
                 "Delete a sent mail from every mailbox. Rewards already collected stay.")
def unmail_cmd(con, args):
    mail_id = console.integer(console.arg(args, 0, "mail id"), "mail id")
    if not store(con.game).delete(mail_id):
        raise console.CommandError(f"no mail {mail_id} (or already deleted)")
    return f"deleted mail {mail_id}"


@console.command("inbox", "inbox <id>", "Show a player's mailbox.")
def inbox_cmd(con, args):
    uid = console.avatar_id(args)
    now = con.game.now()
    store(con.game).deliver(uid, now)
    rows = store(con.game).inbox(uid, now)
    return [f"{m.id:>5}  {'read  ' if m.read_at else 'UNREAD'} {console.when(m.created)}  "
            f"{len(m.attachments)} att.  {m.title}" for m in rows] + [f"{len(rows)} mail(s)"]


def _info(con, player):
    now = con.game.now()
    s = store(con.game)
    s.deliver(player.uid, now)
    return f"mail: {len(s.inbox(player.uid, now))} in mailbox, {s.unread(player.uid, now)} unread"


console.INFO_LINES.append(_info)
