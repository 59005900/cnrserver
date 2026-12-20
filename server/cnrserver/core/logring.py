from __future__ import annotations

import logging
import threading
from collections import Counter, deque
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

_peer_ip = ContextVar("peer_ip", default=None)


@contextmanager
def peer_ip(address):
    token = _peer_ip.set(address)
    try:
        yield
    finally:
        _peer_ip.reset(token)


@dataclass(frozen=True)
class Entry:
    seq: int
    time: float
    level: str
    levelno: int
    name: str
    message: str
    account_id: int | None = None
    avatar_id: int | None = None
    ip: str | None = None


def _player_id(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, str):
        if not (value.isascii() and value.isdigit()):
            return None
        value = int(value)
    if isinstance(value, int) and 0 < value < 2 ** 63:
        return value
    return None


class LogRing(logging.Handler):
    def __init__(self, size: int = 2000) -> None:
        super().__init__(logging.NOTSET)
        self.entries: deque[Entry] = deque(maxlen=size)
        self.counts: Counter = Counter()
        self.seq = 0
        self._guard = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        if record.exc_info:
            message += "\n" + logging.Formatter().formatException(record.exc_info)
        with self._guard:
            self.seq += 1
            self.entries.append(Entry(
                self.seq, record.created, record.levelname, record.levelno, record.name, message,
                account_id=_player_id(getattr(record, "account_id", None)),
                avatar_id=_player_id(getattr(record, "avatar_id", None)),
                ip=getattr(record, "peer_ip", _peer_ip.get())))
            self.counts[record.levelname] += 1

    @property
    def errors(self) -> int:
        return self.counts["ERROR"] + self.counts["CRITICAL"]

    def since(self, seq: int = 0, level: int = logging.NOTSET, limit: int = 500) -> list[Entry]:
        return self.query(seq, level=level, limit=limit)

    def query(self, seq: int = 0, level: int = logging.NOTSET, logger: str = "", text: str = "",
              account_id=None, avatar_id=None, limit: int = 500) -> list[Entry]:
        account_id, avatar_id = _player_id(account_id), _player_id(avatar_id)
        logger, text = str(logger or "").casefold(), str(text or "").casefold()
        with self._guard:
            rows = [e for e in self.entries
                    if e.seq > seq and e.levelno >= level
                    and (not logger or logger in e.name.casefold())
                    and (not text or text in e.message.casefold())
                    and (account_id is None and avatar_id is None
                         or e.avatar_id is not None and e.avatar_id == avatar_id
                         or e.account_id is not None and e.account_id == account_id)]
        if limit is None:
            return rows
        return rows[-limit:] if limit > 0 else []

    def logger_names(self) -> list[str]:
        with self._guard:
            return sorted({e.name for e in self.entries})


RING: LogRing | None = None


def install(size: int = 2000) -> LogRing:
    global RING
    if RING is None:
        RING = LogRing(size)
        logging.getLogger().addHandler(RING)
    return RING
