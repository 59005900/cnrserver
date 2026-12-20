from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from . import passwords


@dataclass
class AccountRecord:
    id: int
    idp: int
    account_name: str
    password: str
    country_code: int = 0
    platform: int = 0
    device_id: str = ""
    create_time: int = 0
    last_login_time: int = 0
    status: int = 0
    email: str = ""


@dataclass
class SessionRecord:
    token: str
    account_id: int
    avatar_id: int = 0
    secret: str = ""
    create_time: int = 0


@dataclass
class UserFileRecord:
    avatar_id: int
    type: int
    index: int
    content: bytes
    md5: str
    create_time: int
    update_time: int


class Storage(Protocol):
    def find_account(self, idp: int, account_name: str) -> AccountRecord | None: ...
    def get_account(self, account_id: int) -> AccountRecord | None: ...
    def account_name_exists(self, account_name: str) -> bool: ...
    def create_account(self, idp: int, account_name: str, password: str, *, country_code: int = 0,
                       platform: int = 0, device_id: str = "", account_id: int | None = None) -> AccountRecord: ...
    def update_account(self, account: AccountRecord) -> None: ...
    def set_password(self, account_id: int, password_hash: str) -> None: ...
    def find_account_by_email(self, email: str) -> AccountRecord | None: ...
    def create_session(self, account_id: int) -> SessionRecord: ...
    def resolve_session(self, token: str) -> SessionRecord | None: ...
    def bind_avatar(self, token: str, avatar_id: int, secret: str = "") -> None: ...
    def put_user_file(self, avatar_id: int, type_: int, index: int, content: bytes, md5: str) -> UserFileRecord: ...
    def get_user_file(self, avatar_id: int, type_: int, index: int) -> UserFileRecord | None: ...
    def list_user_files(self, avatar_id: int, type_: int | None = None) -> list[UserFileRecord]: ...
    def delete_user_file(self, avatar_id: int, type_: int, index: int) -> bool: ...
    def close(self) -> None: ...


_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    idp             INTEGER NOT NULL,
    account_name    TEXT    NOT NULL,
    password        TEXT    NOT NULL,
    country_code    INTEGER NOT NULL DEFAULT 0,
    platform        INTEGER NOT NULL DEFAULT 0,
    device_id       TEXT    NOT NULL DEFAULT '',
    create_time     INTEGER NOT NULL,
    last_login_time INTEGER NOT NULL DEFAULT 0,
    status          INTEGER NOT NULL DEFAULT 0,
    email           TEXT    NOT NULL DEFAULT '',
    UNIQUE (idp, account_name)
);
CREATE TABLE IF NOT EXISTS sessions (
    token       TEXT PRIMARY KEY,
    account_id  INTEGER NOT NULL REFERENCES accounts(id),
    avatar_id   INTEGER NOT NULL DEFAULT 0,
    secret      TEXT    NOT NULL DEFAULT '',
    create_time INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS game_settings (section TEXT PRIMARY KEY, settings TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS user_files (
    avatar_id   INTEGER NOT NULL,
    type        INTEGER NOT NULL,
    idx         INTEGER NOT NULL,
    content     BLOB    NOT NULL,
    md5         TEXT    NOT NULL,
    create_time INTEGER NOT NULL,
    update_time INTEGER NOT NULL,
    PRIMARY KEY (avatar_id, type, idx)
);
"""

_FIRST_ACCOUNT_ID = 100000


class SQLiteStorage:
    def __init__(self, path: str | Path = ":memory:") -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(_SCHEMA)
            if self._db.execute("SELECT 1 FROM sqlite_sequence WHERE name='accounts'").fetchone() is None:
                self._db.execute("INSERT INTO sqlite_sequence(name, seq) VALUES('accounts', ?)",
                                 (_FIRST_ACCOUNT_ID - 1,))
            self._db.execute("CREATE TABLE IF NOT EXISTS account_cursor (singleton INTEGER PRIMARY KEY, next_id INTEGER NOT NULL)")
            self._db.execute("INSERT OR IGNORE INTO account_cursor SELECT 1, max(?, seq + 1) "
                             "FROM sqlite_sequence WHERE name='accounts'", (_FIRST_ACCOUNT_ID,))
            self._migrate_accounts(path)
        from .workshop import WorkshopStore
        self.workshop = WorkshopStore(self._db, self._lock)

    def _migrate_accounts(self, path) -> None:
        cols = {r["name"] for r in self._db.execute("PRAGMA table_info(accounts)")}
        plain = [(r["id"], r["password"]) for r in self._db.execute("SELECT id, password FROM accounts")
                 if not passwords.is_hashed(r["password"])]
        if "email" in cols and not plain:
            return
        if str(path) != ":memory:" and self._db.execute("SELECT count(*) FROM accounts").fetchone()[0]:
            backup = Path(path).with_name(f"{Path(path).stem}.pre-accounts-{int(time.time())}.sqlite")
            dst = sqlite3.connect(str(backup))
            self._db.backup(dst)
            dst.close()
        self._db.execute("BEGIN")
        try:
            if "email" not in cols:
                self._db.execute("ALTER TABLE accounts ADD COLUMN email TEXT NOT NULL DEFAULT ''")
            for account_id, value in plain:
                self._db.execute("UPDATE accounts SET password=? WHERE id=?",
                                 (passwords.hash_password(value), account_id))
            self._db.execute("COMMIT")
        except BaseException:
            self._db.execute("ROLLBACK")
            raise

    _ACCOUNT_FIELDS = frozenset(AccountRecord.__dataclass_fields__)

    @classmethod
    def _account(cls, row) -> AccountRecord | None:
        return AccountRecord(**{k: row[k] for k in row.keys() if k in cls._ACCOUNT_FIELDS}) if row else None

    def find_account(self, idp: int, account_name: str) -> AccountRecord | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM accounts WHERE idp=? AND account_name=?",
                                   (idp, account_name)).fetchone()
        return self._account(row)

    def get_account(self, account_id: int) -> AccountRecord | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM accounts WHERE id=?", (account_id,)).fetchone()
        return self._account(row)

    def account_name_exists(self, account_name: str) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM accounts WHERE account_name=? COLLATE NOCASE",
                                    (account_name,)).fetchone() is not None

    def find_account_by_email(self, email: str) -> AccountRecord | None:
        if not email:
            return None
        with self._lock:
            row = self._db.execute("SELECT * FROM accounts WHERE email=? COLLATE NOCASE", (email,)).fetchone()
        return self._account(row)

    def set_password(self, account_id: int, password_hash: str) -> None:
        if not passwords.is_hashed(password_hash):
            password_hash = passwords.hash_password(password_hash)
        with self._lock:
            self._db.execute("UPDATE accounts SET password=? WHERE id=?", (password_hash, account_id))

    def create_account(self, idp: int, account_name: str, password: str, *, country_code: int = 0,
                       platform: int = 0, device_id: str = "", account_id: int | None = None) -> AccountRecord:
        now = int(time.time())
        if not passwords.is_hashed(password):
            password = passwords.hash_password(password)
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                uid = account_id
                if uid is None:
                    uid = self._db.execute("SELECT next_id FROM account_cursor WHERE singleton=1").fetchone()[0]
                if not 1 <= uid <= 2147483647:
                    raise ValueError("account ID must be between 1 and 2147483647")
                while self._db.execute("SELECT 1 FROM accounts WHERE id=?", (uid,)).fetchone():
                    uid += 1
                    if uid > 2147483647:
                        raise ValueError("no available account ID in range")
                self._db.execute(
                    "INSERT INTO accounts(id, idp, account_name, password, country_code, platform, device_id,"
                    " create_time) VALUES (?,?,?,?,?,?,?,?)",
                    (uid, idp, account_name, password, country_code, platform, device_id, now))
                if account_id is None:
                    self._db.execute("UPDATE account_cursor SET next_id=? WHERE singleton=1", (uid + 1,))
                row = self._db.execute("SELECT * FROM accounts WHERE id=?", (uid,)).fetchone()
                self._db.execute("COMMIT")
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
        return self._account(row)

    def player_usernames(self):
        with self._lock:
            return dict(self._db.execute("SELECT id, CASE WHEN idp=1 THEN account_name END FROM accounts"))

    def unlogged_users(self):
        with self._lock:
            return self._db.execute("SELECT id, account_name FROM accounts WHERE idp=1 AND last_login_time=0 "
                                    "ORDER BY create_time DESC, id DESC").fetchall()

    def update_account(self, account: AccountRecord) -> None:
        with self._lock:
            self._db.execute(
                "UPDATE accounts SET idp=?, account_name=?, country_code=?, platform=?,"
                " device_id=?, last_login_time=?, status=?, email=? WHERE id=?",
                (account.idp, account.account_name, account.country_code, account.platform,
                 account.device_id, account.last_login_time, account.status, account.email, account.id))

    def create_session(self, account_id: int) -> SessionRecord:
        token = secrets.token_hex(16)
        now = int(time.time())
        with self._lock:
            self._db.execute("INSERT INTO sessions(token, account_id, create_time) VALUES (?,?,?)",
                             (token, account_id, now))
        return SessionRecord(token, account_id, create_time=now)

    def resolve_session(self, token: str) -> SessionRecord | None:
        if not token:
            return None
        with self._lock:
            row = self._db.execute("SELECT * FROM sessions WHERE token=?", (token,)).fetchone()
        return SessionRecord(**dict(row)) if row else None

    def bind_avatar(self, token: str, avatar_id: int, secret: str = "") -> None:
        with self._lock:
            self._db.execute("UPDATE sessions SET avatar_id=?, secret=? WHERE token=?", (avatar_id, secret, token))

    @staticmethod
    def _file(row) -> UserFileRecord | None:
        if not row:
            return None
        d = dict(row)
        d["index"] = d.pop("idx")
        d["content"] = bytes(d["content"])
        return UserFileRecord(**d)

    def game_settings(self):
        with self._lock:
            return {k: json.loads(v) for k, v in self._db.execute("SELECT section,settings FROM game_settings")}

    def save_settings(self, section, settings):
        with self._lock:
            if settings is None:
                self._db.execute("DELETE FROM game_settings WHERE section=?", (section,))
            else:
                self._db.execute("INSERT OR REPLACE INTO game_settings VALUES(?,?)", (section, json.dumps(settings)))

    def put_user_file(self, avatar_id: int, type_: int, index: int, content: bytes, md5: str) -> UserFileRecord:
        now = int(time.time())
        with self._lock:
            self._db.execute(
                "INSERT INTO user_files(avatar_id, type, idx, content, md5, create_time, update_time)"
                " VALUES (?,?,?,?,?,?,?) ON CONFLICT(avatar_id, type, idx) DO UPDATE SET"
                " content=excluded.content, md5=excluded.md5, update_time=excluded.update_time",
                (avatar_id, type_, index, content, md5, now, now))
            row = self._db.execute("SELECT * FROM user_files WHERE avatar_id=? AND type=? AND idx=?",
                                   (avatar_id, type_, index)).fetchone()
        return self._file(row)

    def get_user_file(self, avatar_id: int, type_: int, index: int) -> UserFileRecord | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM user_files WHERE avatar_id=? AND type=? AND idx=?",
                                   (avatar_id, type_, index)).fetchone()
        return self._file(row)

    def list_user_files(self, avatar_id: int, type_: int | None = None) -> list[UserFileRecord]:
        sql, args = "SELECT * FROM user_files WHERE avatar_id=?", [avatar_id]
        if type_ is not None:
            sql += " AND type=?"
            args.append(type_)
        with self._lock:
            rows = self._db.execute(sql + " ORDER BY type, idx", args).fetchall()
        return [self._file(r) for r in rows]

    def delete_user_file(self, avatar_id: int, type_: int, index: int) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM user_files WHERE avatar_id=? AND type=? AND idx=?",
                                   (avatar_id, type_, index))
        return cur.rowcount > 0

    def close(self) -> None:
        with self._lock:
            self._db.close()


def md5_hex(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()
