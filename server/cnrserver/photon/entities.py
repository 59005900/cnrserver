from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Any

PLAYER, PROP, MONSTER = 1, 2, 3

FIELDS: dict[int, list[tuple[int, str, str]]] = {
    PLAYER: [(10, "yaw", "f"), (11, "hp", "f"), (12, "status", "i"), (13, "team", "i"), (14, "lives", "i"),
             (16, "totalHp", "f"), (15, "armor", "i"), (18, "damageOutput", "f"), (19, "score", "i"),
             (20, "actorId", "i"), (22, "bag", "b"), (21, "buffs", "b")],
    MONSTER: [(11, "hp", "i"), (22, "armor", "i"), (12, "attack", "i"), (13, "attackFreq", "f"), (14, "speed", "f"),
              (15, "type", "i"), (16, "size", "i"), (17, "attribute", "i"), (18, "state", "i"),
              (19, "totalHp", "i"), (20, "targetID", "i"), (21, "nextPos", "v")],
    PROP: [(11, "propId", "u"), (12, "num", "u"), (13, "extra1", "i"), (14, "extra2", "i")],
}
EXTRA_UPDATES = {PLAYER: [(17, "respawnTime", "i")]}
BASE = [(1, "_s1", "i"), (2, "_s2", "i"), (3, "pos", "v"), (4, "rot", "v")]
SCHEMA = {t: {s: (n, k) for s, n, k in BASE + f + EXTRA_UPDATES.get(t, [])} for t, f in FIELDS.items()}
SERIAL = {t: {n: s for s, (n, _) in sch.items()} for t, sch in SCHEMA.items()}
DEFAULTS = {"i": 0, "u": 0, "f": 0.0, "v": (0.0, 0.0, 0.0), "b": b""}


def varint(n: int) -> bytes:
    n &= (1 << 64) - 1
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


class Reader:
    def __init__(self, data: bytes):
        self.d, self.i = bytes(data), 0

    def eof(self) -> bool:
        return self.i >= len(self.d)

    def varint(self) -> int:
        shift = n = 0
        while True:
            b = self.d[self.i]
            self.i += 1
            n |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                break
        n &= (1 << 64) - 1
        return n - (1 << 64) if n >= 1 << 63 else n

    def int32(self) -> int:
        n = self.varint() & 0xFFFFFFFF
        return n - (1 << 32) if n >= 1 << 31 else n

    def float(self) -> float:
        v = struct.unpack_from("<f", self.d, self.i)[0]
        self.i += 4
        return v

    def value(self, kind: str) -> Any:
        if kind == "i":
            return self.int32()
        if kind == "u":
            return self.varint() & 0xFFFFFFFF
        if kind == "f":
            return self.float()
        if kind == "v":
            return (self.float(), self.float(), self.float())
        n = self.varint()
        self.i += n
        return self.d[self.i - n:self.i]


def write(kind: str, v: Any) -> bytes:
    if kind in "iu":
        return varint(int(v))
    if kind == "f":
        return struct.pack("<f", float(v))
    if kind == "v":
        return struct.pack("<3f", *map(float, v))
    v = bytes(v)
    return varint(len(v)) + v


@dataclass
class Entity:
    id: int
    type: int
    values: dict[str, Any] = field(default_factory=dict)
    dirty: set[int] = field(default_factory=set)

    def __post_init__(self):
        for _, name, kind in BASE[2:] + FIELDS[self.type] + EXTRA_UPDATES.get(self.type, []):
            self.values.setdefault(name, DEFAULTS[kind])

    def __getitem__(self, name):
        return self.values[name]

    def set(self, **changes) -> None:
        for name, v in changes.items():
            if self.values.get(name) != v:
                self.values[name] = v
                self.dirty.add(SERIAL[self.type][name])

    def body(self) -> bytes:
        out = write("v", self["pos"]) + write("v", self["rot"])
        return out + b"".join(write(k, self[n]) for _, n, k in FIELDS[self.type])

    def create_record(self) -> bytes:
        return varint(self.id) + varint(self.type) + self.body()

    def update_record(self, serials=None) -> bytes:
        serials = sorted(self.dirty if serials is None else serials)
        out = varint(self.id) + varint(self.type) + varint(len(serials))
        for s in serials:
            name, kind = SCHEMA[self.type][s]
            out += varint(s) + write(kind, self.values.get(name, DEFAULTS[kind]))
        return out


def parse_own_update(entity: Entity, data: bytes) -> dict[str, Any]:
    r = Reader(data)
    changes = {}
    for _ in range(r.varint()):
        serial = r.varint()
        name, kind = SCHEMA[entity.type][serial]
        changes[name] = r.value(kind)
    return changes


def parse_creates(data: bytes) -> list[Entity]:
    r, out = Reader(data), []
    while not r.eof():
        e = Entity(r.varint(), r.varint())
        e.values["pos"], e.values["rot"] = r.value("v"), r.value("v")
        for _, n, k in FIELDS[e.type]:
            e.values[n] = r.value(k)
        out.append(e)
    return out


def parse_updates(data: bytes) -> list[tuple[int, int, dict[str, Any]]]:
    r, out = Reader(data), []
    while not r.eof():
        eid, etype, changes = r.varint(), r.varint(), {}
        for _ in range(r.varint()):
            name, kind = SCHEMA[etype][r.varint()]
            changes[name] = r.value(kind)
        out.append((eid, etype, changes))
    return out
