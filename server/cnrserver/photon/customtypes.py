from __future__ import annotations

import struct
from dataclasses import dataclass

from .protocol16 import CustomTypeRegistry

CODE_VECTOR2 = ord("W")
CODE_VECTOR3 = ord("V")
CODE_QUATERNION = ord("Q")
CODE_PHOTON_PLAYER = ord("P")


@dataclass(frozen=True)
class Vector2:
    x: float = 0.0
    y: float = 0.0


@dataclass(frozen=True)
class Vector3:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0


@dataclass(frozen=True)
class Quaternion:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    w: float = 1.0


@dataclass(frozen=True)
class PhotonPlayerRef:
    actor_nr: int


def _f(n: int, data: bytes) -> tuple:
    if len(data) != 4 * n:
        raise ValueError(f"expected {4 * n} bytes, got {len(data)}")
    return struct.unpack(f">{n}f", data)


def default_registry() -> CustomTypeRegistry:
    r = CustomTypeRegistry()
    r.register(CODE_VECTOR2, Vector2,
               lambda v: struct.pack(">2f", v.x, v.y),
               lambda b: Vector2(*_f(2, b)))
    r.register(CODE_VECTOR3, Vector3,
               lambda v: struct.pack(">3f", v.x, v.y, v.z),
               lambda b: Vector3(*_f(3, b)))

    def dec_q(b: bytes) -> Quaternion:
        w, x, y, z = _f(4, b)
        return Quaternion(x, y, z, w)

    r.register(CODE_QUATERNION, Quaternion,
               lambda q: struct.pack(">4f", q.w, q.x, q.y, q.z),
               dec_q)

    def dec_p(b: bytes) -> PhotonPlayerRef:
        if len(b) != 4:
            raise ValueError("PhotonPlayer needs 4 bytes")
        return PhotonPlayerRef(struct.unpack(">i", b)[0])

    r.register(CODE_PHOTON_PLAYER, PhotonPlayerRef,
               lambda p: struct.pack(">i", p.actor_nr),
               dec_p)
    return r
