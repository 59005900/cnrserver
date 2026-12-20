from __future__ import annotations

import re
from dataclasses import dataclass, field

from .stream import Reader, StreamError, Writer


class DataType:
    name: str = ""

    def __init__(self) -> None:
        self.uid = 0
        self.alias = ""

    def encode(self, w: Writer, value) -> None:  # pragma: no cover
        raise NotImplementedError

    def decode(self, r: Reader):  # pragma: no cover
        raise NotImplementedError

    def default(self):
        return None

    def spec(self) -> str:
        return self.name

    def __repr__(self) -> str:
        return f"<{type(self).__name__} {self.spec()} uid={self.uid} alias={self.alias!r}>"


class IntType(DataType):
    def __init__(self, name: str, kind: str) -> None:
        super().__init__()
        self.name = name
        self.kind = kind

    def encode(self, w: Writer, value) -> None:
        w.write(self.kind, int(value))

    def decode(self, r: Reader):
        return r.read(self.kind)

    def default(self):
        return 0


class FloatType(DataType):
    def __init__(self, name: str, kind: str) -> None:
        super().__init__()
        self.name = name
        self.kind = kind

    def encode(self, w: Writer, value) -> None:
        w.write(self.kind, float(value))

    def decode(self, r: Reader):
        return r.read(self.kind)

    def default(self):
        return 0.0


class StringType(DataType):
    name = "STRING"

    def encode(self, w: Writer, value) -> None:
        w.string(value)

    def decode(self, r: Reader):
        return r.string()

    def default(self):
        return ""


class UnicodeType(DataType):
    name = "UNICODE"

    def encode(self, w: Writer, value) -> None:
        w.blob(str(value).encode("utf-8"))

    def decode(self, r: Reader):
        return r.blob().decode("utf-8", "replace")

    def default(self):
        return ""


class BlobType(DataType):
    def __init__(self, name: str) -> None:
        super().__init__()
        self.name = name

    def encode(self, w: Writer, value) -> None:
        w.blob(value if value is not None else b"")

    def decode(self, r: Reader):
        return r.blob()

    def default(self):
        return b""


class VectorType(DataType):
    def __init__(self, n: int) -> None:
        super().__init__()
        self.n = n
        self.name = f"VECTOR{n}"

    def encode(self, w: Writer, value) -> None:
        values = tuple(value)
        if len(values) != self.n:
            raise StreamError(f"{self.name} needs {self.n} components, got {len(values)}")
        for v in values:
            w.float(float(v))

    def decode(self, r: Reader):
        return tuple(r.float() for _ in range(self.n))

    def default(self):
        return (0.0,) * self.n


class ArrayType(DataType):
    name = "ARRAY"

    def __init__(self, item: DataType) -> None:
        super().__init__()
        self.item = item

    def encode(self, w: Writer, value) -> None:
        items = list(value or ())
        w.uint32(len(items))
        for v in items:
            self.item.encode(w, v)

    def decode(self, r: Reader):
        return [self.item.decode(r) for _ in range(r.uint32())]

    def default(self):
        return []

    def spec(self) -> str:
        return f"ARRAY<{self.item.alias or self.item.spec()}>"


class FixedDictType(DataType):
    name = "FIXED_DICT"

    def __init__(self, keys: list[tuple[str, DataType]], implemented_by: str = "") -> None:
        super().__init__()
        if len(keys) > 255:
            raise ValueError("FIXED_DICT supports at most 255 keys (uint8 count)")
        self.keys = list(keys)
        self.implemented_by = implemented_by

    def encode(self, w: Writer, value) -> None:
        value = value or {}
        for key, t in self.keys:
            t.encode(w, value[key] if key in value else t.default())

    def decode(self, r: Reader):
        return {key: t.decode(r) for key, t in self.keys}

    def default(self):
        return {key: t.default() for key, t in self.keys}

    def spec(self) -> str:
        inner = ",".join(f"{k}:{t.alias or t.spec()}" for k, t in self.keys)
        return f"FIXED_DICT{{{inner}}}"


def _builtin_types() -> list[tuple[str, DataType]]:
    return [
        ("UINT8", IntType("UINT8", "uint8")),
        ("UINT16", IntType("UINT16", "uint16")),
        ("UINT64", IntType("UINT64", "uint64")),
        ("UINT32", IntType("UINT32", "uint32")),
        ("INT8", IntType("INT8", "int8")),
        ("INT16", IntType("INT16", "int16")),
        ("INT32", IntType("INT32", "int32")),
        ("INT64", IntType("INT64", "int64")),
        ("STRING", StringType()),
        ("UNICODE", UnicodeType()),
        ("FLOAT", FloatType("FLOAT", "float")),
        ("DOUBLE", FloatType("DOUBLE", "double")),
        ("PYTHON", BlobType("PYTHON")),
        ("PY_DICT", BlobType("PY_DICT")),
        ("PY_TUPLE", BlobType("PY_TUPLE")),
        ("PY_LIST", BlobType("PY_LIST")),
        ("MAILBOX", BlobType("MAILBOX")),
        ("BLOB", BlobType("BLOB")),
        ("VECTOR2", VectorType(2)),
        ("VECTOR3", VectorType(3)),
        ("VECTOR4", VectorType(4)),
    ]


BUILTIN_NAMES = tuple(name for name, _ in _builtin_types())

_ARRAY_RE = re.compile(r"^ARRAY\s*<\s*(.+)\s*>$", re.IGNORECASE)


@dataclass
class TypeRegistry:
    by_uid: dict[int, DataType] = field(default_factory=dict)
    by_alias: dict[str, DataType] = field(default_factory=dict)
    _anon: dict[str, DataType] = field(default_factory=dict)
    _next_uid: int = 1

    def __post_init__(self) -> None:
        if not self.by_uid:
            for name, t in _builtin_types():
                t.alias = name
                self._add(t)
                self.by_alias[name] = t

    def _add(self, t: DataType) -> DataType:
        t.uid = self._next_uid
        self._next_uid += 1
        self.by_uid[t.uid] = t
        return t

    def define_alias(self, alias: str, spec) -> DataType:
        if alias in self.by_alias:
            raise ValueError(f"type alias {alias!r} already defined")
        base = self.resolve(spec)
        if isinstance(base, ArrayType):
            t: DataType = ArrayType(base.item)
        elif isinstance(base, FixedDictType):
            t = FixedDictType(base.keys, base.implemented_by)
        else:
            t = _clone_base(base)
        t.alias = alias
        self._add(t)
        self.by_alias[alias] = t
        return t

    def resolve(self, spec) -> DataType:
        if isinstance(spec, DataType):
            return spec
        if isinstance(spec, str):
            s = spec.strip()
            if s in self.by_alias:
                return self.by_alias[s]
            if s.upper() in self.by_alias and s.upper() in BUILTIN_NAMES:
                return self.by_alias[s.upper()]
            m = _ARRAY_RE.match(s)
            if m:
                return self._anonymous(ArrayType(self.resolve(m.group(1))))
            raise KeyError(f"unknown KBE data type {spec!r}")
        if isinstance(spec, dict):
            kind = str(spec.get("type", "")).upper()
            if kind == "ARRAY":
                return self._anonymous(ArrayType(self.resolve(spec["of"])))
            if kind == "FIXED_DICT":
                raw_keys = spec.get("keys", [])
                pairs = raw_keys.items() if isinstance(raw_keys, dict) else raw_keys
                keys = [(str(k), self.resolve(v)) for k, v in pairs]
                return self._anonymous(FixedDictType(keys, spec.get("implementedBy", "")))
            if kind:
                return self.resolve(kind)
        raise KeyError(f"bad KBE data type spec {spec!r}")

    def _anonymous(self, t: DataType) -> DataType:
        key = t.spec()
        if key in self._anon:
            return self._anon[key]
        self._add(t)
        self._anon[key] = t
        return t

    def __iter__(self):
        return iter(self.by_uid.values())

    def encode_defs(self, w: Writer) -> None:
        w.uint16(len(self.by_uid))
        for t in self.by_uid.values():
            w.uint16(t.uid).string(t.name).string(t.alias)
            if isinstance(t, FixedDictType):
                w.uint8(len(t.keys)).string(t.implemented_by)
                for key, kt in t.keys:
                    w.string(key).uint16(kt.uid)
            elif isinstance(t, ArrayType):
                w.uint16(t.item.uid)


def _clone_base(base: DataType) -> DataType:
    if isinstance(base, IntType):
        return IntType(base.name, base.kind)
    if isinstance(base, FloatType):
        return FloatType(base.name, base.kind)
    if isinstance(base, VectorType):
        return VectorType(base.n)
    if isinstance(base, BlobType):
        return BlobType(base.name)
    return type(base)()


def decode_defs(r: Reader) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for _ in range(r.uint16()):
        uid = r.uint16()
        name = r.string()
        alias = r.string() or f"Null_{uid}"
        entry: dict = {"name": name, "alias": alias}
        if name == "FIXED_DICT":
            n = r.uint8()
            entry["implementedBy"] = r.string()
            entry["keys"] = [(r.string(), r.uint16()) for _ in range(n)]
        elif name == "ARRAY":
            entry["of"] = r.uint16()
        out[uid] = entry
    return out
