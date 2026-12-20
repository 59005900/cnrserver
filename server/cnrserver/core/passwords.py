from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from dataclasses import dataclass

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 14, 8, 1
PBKDF2_ITERATIONS = 600_000
_PREFIXES = ("scrypt$", "pbkdf2_sha256$")


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def is_hashed(stored: str) -> bool:
    return stored.startswith(_PREFIXES)


def hash_password(plain: str) -> str:
    salt = secrets.token_bytes(16)
    data = plain.encode("utf-8")
    if hasattr(hashlib, "scrypt"):
        digest = hashlib.scrypt(data, salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
        return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${_b64(salt)}${_b64(digest)}"
    digest = hashlib.pbkdf2_hmac("sha256", data, salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${_b64(salt)}${_b64(digest)}"


def verify(stored: str, plain: str) -> bool:
    data = plain.encode("utf-8")
    try:
        if stored.startswith("scrypt$"):
            _, n, r, p, salt, digest = stored.split("$")
            want = _unb64(digest)
            got = hashlib.scrypt(data, salt=_unb64(salt), n=int(n), r=int(r), p=int(p), dklen=len(want))
            return hmac.compare_digest(got, want)
        if stored.startswith("pbkdf2_sha256$"):
            _, iterations, salt, digest = stored.split("$")
            want = _unb64(digest)
            got = hashlib.pbkdf2_hmac("sha256", data, _unb64(salt), int(iterations), dklen=len(want))
            return hmac.compare_digest(got, want)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(stored.encode("utf-8"), data)


_DUMMY = None


def burn(plain: str) -> None:
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password(secrets.token_hex(8))
    verify(_DUMMY, plain)


@dataclass
class Policy:
    name_min: int = 6
    name_max: int = 18
    name_pattern: str = r"^[A-Za-z0-9]+$"
    password_min: int = 6
    password_max: int = 18
    password_pattern: str = r"^[A-Za-z0-9]+$"

    @classmethod
    def from_config(cls, account: dict) -> "Policy":
        keys = cls.__dataclass_fields__
        return cls(**{k: type(getattr(cls, k))(v) for k, v in account.items() if k in keys})

    def name_ok(self, name: str) -> bool:
        return self.name_min <= len(name) <= self.name_max and re.fullmatch(self.name_pattern, name) is not None

    def password_ok(self, password: str) -> bool:
        return (self.password_min <= len(password) <= self.password_max
                and re.fullmatch(self.password_pattern, password) is not None)
