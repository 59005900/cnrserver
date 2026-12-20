from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass

log = logging.getLogger("cnrserver.bans")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS bans (
    account_id INTEGER PRIMARY KEY,
    reason     TEXT    NOT NULL DEFAULT '',
    created    INTEGER NOT NULL,
    expires    INTEGER NOT NULL DEFAULT 0,      -- unix seconds; 0 = permanent
    by         TEXT    NOT NULL DEFAULT ''
);
"""
PERMANENT_STATUS_TIME = 4102444800
ACCOUNT_LOCK = 5
KICK_ERROR = "SERVER_ERR_ACCOUNT_LOGIN_ANOTHER"


@dataclass
class Ban:
    account_id: int
    reason: str
    created: int
    expires: int
    by: str = ""

    def active(self, now: int) -> bool:
        return not self.expires or self.expires > now


class BanStore:
    def __init__(self, db, lock: threading.Lock | None = None, now=lambda: int(time.time())) -> None:
        self._db, self._lock, self.now = db, lock or threading.Lock(), now
        with self._lock:
            self._db.executescript(_SCHEMA)

    def ban(self, account_id: int, reason: str = "", seconds: int | None = None, by: str = "console") -> Ban:
        now = self.now()
        b = Ban(account_id, reason, now, now + seconds if seconds else 0, by)
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO bans(account_id, reason, created, expires, by) VALUES (?,?,?,?,?)",
                             (b.account_id, b.reason, b.created, b.expires, b.by))
        log.info("banned account %d until %s: %s", account_id, b.expires or "forever", reason,
                 extra={"account_id": account_id})
        return b

    def unban(self, account_id: int) -> bool:
        with self._lock:
            return self._db.execute("DELETE FROM bans WHERE account_id=?", (account_id,)).rowcount > 0

    def get(self, account_id: int) -> Ban | None:
        with self._lock:
            row = self._db.execute("SELECT account_id, reason, created, expires, by FROM bans WHERE account_id=?",
                                   (account_id,)).fetchone()
        return Ban(*tuple(row)) if row else None

    def active(self, account_id: int) -> Ban | None:
        b = self.get(account_id)
        return b if b is not None and b.active(self.now()) else None

    def all(self, include_expired: bool = False) -> list[Ban]:
        with self._lock:
            rows = self._db.execute("SELECT account_id, reason, created, expires, by FROM bans ORDER BY created").fetchall()
        bans = [Ban(*tuple(r)) for r in rows]
        return bans if include_expired else [b for b in bans if b.active(self.now())]


def of(storage) -> BanStore | None:
    if storage is None:
        return None
    store = getattr(storage, "bans", None)
    if store is None and hasattr(storage, "_db"):
        store = BanStore(storage._db, getattr(storage, "_lock", None))
        storage.bans = store
    return store


def refuse_http_login(ctx, rec, res) -> bool:
    store = of(ctx.storage)
    ban = store.active(rec.id) if store else None
    if ban is None:
        return False
    from ..http.account import account_message
    res.code = ACCOUNT_LOCK
    res.account.CopyFrom(account_message(rec))
    res.account.status = 1
    res.account.statusTime = ban.expires or PERMANENT_STATUS_TIME
    log.info("login refused: account %d is banned until %s", rec.id, ban.expires or "forever",
             extra={"account_id": rec.id})
    return True


class BanGuard:
    def __init__(self, inner, storage, error_code: int) -> None:
        self.inner, self.storage, self.error_code = inner, storage, error_code

    async def authenticate(self, req):
        from ..kbe.accounts import AuthResult, read_login_token
        session = self.storage.resolve_session(read_login_token(req.datas))
        store = of(self.storage)
        if session is not None and store is not None and store.active(session.account_id):
            log.info("kbe login refused: account %d is banned", session.account_id,
                     extra={"account_id": session.account_id})
            return AuthResult(False, error_code=self.error_code)
        return await self.inner.authenticate(req)


def guard(auth, storage, error_code: int) -> BanGuard:
    return BanGuard(auth, storage, error_code)


from .. import console  # noqa: E402


def _store(con) -> BanStore:
    store = of(con.storage)
    if store is None:
        raise console.CommandError("this storage has no ban support")
    return store


def _describe(b: Ban) -> str:
    until = "permanent" if not b.expires else f"until {console.when(b.expires)}"
    return f"{b.account_id:>9}  {until:<26} since {console.when(b.created)}  {b.reason}"


@console.command("ban", "ban <id> [duration] [reason...]",
                 "Ban a player for a while or for good. They get kicked if they're online.")
def ban_cmd(con, args):
    uid = console.avatar_id(args)
    if con.game is not None and con.game.avatars.get(uid) is None and \
            (con.storage is None or con.storage.get_account(uid) is None):
        raise console.CommandError(f"no account or user profile for ID {uid}")
    rest = args[1:]
    seconds = None
    if rest and console.is_duration(rest[0]):
        seconds = console.duration(rest.pop(0))
    b = _store(con).ban(uid, " ".join(rest), seconds)
    kicked = con.live and con.kick(uid, KICK_ERROR)
    return f"banned {_describe(b).strip()}" + (" (kicked)" if kicked else "")


@console.command("unban", "unban <id>", "Lift a ban.")
def unban_cmd(con, args):
    uid = console.avatar_id(args)
    return f"unbanned {uid}" if _store(con).unban(uid) else f"{uid} was not banned"


@console.command("bans", "bans [--all]", "List bans. Add --all to include expired ones.")
def bans_cmd(con, args):
    _, opts = console.options(args, flags=("all",))
    rows = _store(con).all(include_expired=bool(opts.get("all")))
    return [_describe(b) for b in rows] + [f"{len(rows)} ban(s)"]


def _info(con, player):
    store = of(con.storage)
    b = store.get(player.uid) if store else None
    if b is None:
        return None
    return ("BANNED " if b.active(store.now()) else "ban expired: ") + _describe(b).strip()


console.INFO_LINES.append(_info)
