from __future__ import annotations

import json
import sqlite3
import threading
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path
from typing import Any

_SCHEMA = """
CREATE TABLE IF NOT EXISTS avatars (
    avatar_id   INTEGER PRIMARY KEY,
    account_id  INTEGER NOT NULL,
    props       TEXT    NOT NULL,
    avatar_data TEXT    NOT NULL,
    extra       TEXT    NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS friend_messages (
    id INTEGER PRIMARY KEY,
    sender INTEGER NOT NULL,
    recipient INTEGER NOT NULL,
    body TEXT NOT NULL,
    stamp INTEGER NOT NULL,
    seen INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS friend_chat ON friend_messages(recipient, sender, id);
CREATE TABLE IF NOT EXISTS counters (
    name  TEXT PRIMARY KEY,
    value INTEGER NOT NULL
);
"""


@dataclass
class AvatarRecord:
    avatar_id: int
    account_id: int
    props: dict[str, Any]
    avatar_data: dict[str, Any]
    extra: dict[str, Any] = field(default_factory=dict)


class AvatarStore:
    def __init__(self, path: str | Path = ":memory:") -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(_SCHEMA)

    def get(self, avatar_id: int) -> AvatarRecord | None:
        with self._lock:
            row = self._db.execute("SELECT avatar_id, account_id, props, avatar_data, extra FROM avatars"
                                   " WHERE avatar_id=?", (avatar_id,)).fetchone()
        if row is None:
            return None
        return self._record(row)

    @staticmethod
    def _record(row) -> AvatarRecord:
        return AvatarRecord(row[0], row[1], json.loads(row[2]), json.loads(row[3]), json.loads(row[4]))

    def save(self, rec: AvatarRecord) -> None:
        self.save_many(rec)

    def save_many(self, *records: AvatarRecord) -> None:
        rows = [(rec.avatar_id, rec.account_id, json.dumps(rec.props, ensure_ascii=False),
                 json.dumps(rec.avatar_data, ensure_ascii=False), json.dumps(rec.extra, ensure_ascii=False))
                for rec in records]
        with self._lock, self._db:
            if len(rows) > 1:
                self._db.execute("BEGIN")
            self._db.executemany(
                "INSERT OR REPLACE INTO avatars(avatar_id, account_id, props, avatar_data, extra) VALUES (?,?,?,?,?)",
                rows)

    def battle_participants(self) -> list[AvatarRecord]:
        with self._lock:
            rows = self._db.execute("""
                SELECT avatar_id, account_id, props, avatar_data, extra FROM avatars
                WHERE json_type(extra, '$.battle_level') IS NOT NULL
                   OR json_type(extra, '$.battle_seasons') IS NOT NULL
            """).fetchall()
        return [self._record(row) for row in rows]

    def abyss_ranking(self) -> list[AvatarRecord]:
        with self._lock:
            rows = self._db.execute("""
                SELECT avatar_id, account_id, props, avatar_data, extra FROM avatars
                WHERE json_extract(extra, '$.abyss_best.level') > 0
                ORDER BY json_extract(extra, '$.abyss_best.level') DESC,
                         json_extract(extra, '$.abyss_best.lastTime'),
                         json_extract(extra, '$.abyss_best.createTime'), avatar_id
            """).fetchall()
        return [self._record(row) for row in rows]

    def guilds(self) -> list[AvatarRecord]:
        with self._lock:
            rows = self._db.execute("SELECT avatar_id, account_id, props, avatar_data, extra FROM avatars"
                                    " WHERE json_type(extra, '$.guild')='object'").fetchall()
        return [self._record(row) for row in rows]

    def next_id(self, name: str) -> int:
        with self._lock:
            self._db.execute("INSERT INTO counters(name, value) VALUES(?, 0) ON CONFLICT(name) DO NOTHING", (name,))
            self._db.execute("UPDATE counters SET value = value + 1 WHERE name=?", (name,))
            return self._db.execute("SELECT value FROM counters WHERE name=?", (name,)).fetchone()[0]

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM avatars").fetchone()[0]

    def recommendations(self, excluded, count):
        with self._lock:
            rows = self._db.execute("SELECT avatar_id FROM avatars ORDER BY avatar_id")
            return list(islice((r[0] for r in rows if r[0] not in excluded), count))

    def add_message(self, sender, recipient, text, stamp):
        with self._lock:
            return self._db.execute("INSERT INTO friend_messages(sender,recipient,body,stamp) VALUES(?,?,?,?)",
                                    (sender, recipient, text, stamp)).lastrowid

    def messages(self, uid, other, before, count):
        with self._lock:
            return self._db.execute(
                "SELECT id,sender,recipient,body,stamp,seen FROM friend_messages WHERE id < ? AND "
                "((sender=? AND recipient=?) OR (sender=? AND recipient=?)) ORDER BY id DESC LIMIT ?",
                (before, uid, other, other, uid, count)).fetchall()

    def unread(self, uid):
        with self._lock:
            return dict(self._db.execute("SELECT sender,COUNT(*) FROM friend_messages "
                                         "WHERE recipient=? AND seen=0 GROUP BY sender", (uid,)))

    def mark_read(self, uid, sender, through):
        with self._lock:
            self._db.execute("UPDATE friend_messages SET seen=1 WHERE recipient=? AND sender=? AND id<=?",
                             (uid, sender, through))

    def close(self) -> None:
        self._db.close()
