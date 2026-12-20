from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from typing import Protocol

from .protocol import LoginRequest


@dataclass
class AuthResult:
    ok: bool
    account: str = ""
    error_code: int = 0
    datas: bytes = b""


class Authenticator(Protocol):
    async def authenticate(self, req: LoginRequest) -> AuthResult: ...


def read_login_token(datas: bytes) -> str:
    pos = 0

    def varint() -> int:
        nonlocal pos
        shift = value = 0
        while True:
            b = datas[pos]
            pos += 1
            value |= (b & 0x7F) << shift
            if b < 0x80:
                return value
            shift += 7

    try:
        while pos < len(datas):
            key = varint()
            field_no, wire = key >> 3, key & 7
            if wire == 0:
                varint()
            elif wire == 2:
                n = varint()
                chunk = datas[pos:pos + n]
                pos += n
                if field_no == 1:
                    return chunk.decode("utf-8", "replace")
            elif wire == 1:
                pos += 8
            elif wire == 5:
                pos += 4
            else:
                return ""
    except IndexError:
        pass
    return ""


class AcceptAll:
    async def authenticate(self, req: LoginRequest) -> AuthResult:
        token = read_login_token(req.datas)
        if token:
            return AuthResult(True, "t" + hashlib.sha1(token.encode("utf-8")).hexdigest()[:24])
        return AuthResult(True, req.account or "guest")


class SessionAuthenticator:
    def __init__(self, storage, strict: bool = True, error_code: int = 0) -> None:
        self.storage = storage
        self.strict = strict
        self.error_code = error_code

    async def authenticate(self, req: LoginRequest) -> AuthResult:
        token = read_login_token(req.datas)
        session = self.storage.resolve_session(token)
        if session is not None:
            return AuthResult(True, f"a{session.account_id}")
        if not self.strict:
            return await AcceptAll().authenticate(req)
        return AuthResult(False, error_code=self.error_code)


@dataclass
class _Pending:
    password: str
    expires: float
    datas: bytes = b""


@dataclass
class PendingLogins:
    ttl: float = 60.0
    _items: dict[str, _Pending] = field(default_factory=dict)

    def grant(self, account: str, password: str, datas: bytes = b"") -> None:
        self._items[account] = _Pending(password, time.monotonic() + self.ttl, datas)

    def redeem(self, account: str, password: str) -> _Pending | None:
        item = self._items.get(account)
        if item is None or item.expires < time.monotonic() or item.password != password:
            return None
        del self._items[account]
        return item
