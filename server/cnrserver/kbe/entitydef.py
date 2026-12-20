from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .datatypes import DataType, TypeRegistry
from .stream import Reader, StreamError, Writer

ED_FLAGS = {
    "UNKOWN": 0, "CELL_PUBLIC": 1, "CELL_PRIVATE": 2, "ALL_CLIENTS": 4, "CELL_PUBLIC_AND_OWN": 8,
    "OWN_CLIENT": 16, "BASE_AND_CLIENT": 32, "BASE": 64, "OTHER_CLIENTS": 128,
}

BUILTIN_PROPERTIES = (
    ("position", 40000, ED_FLAGS["ALL_CLIENTS"], 0, "VECTOR3"),
    ("direction", 40001, ED_FLAGS["ALL_CLIENTS"], 1, "VECTOR3"),
    ("spaceID", 40002, ED_FLAGS["CELL_PRIVATE"], 2, "UINT32"),
)
FIRST_PROPERTY_ALIAS = 3


@dataclass
class PropertyDef:
    name: str
    type: DataType
    utype: int
    flags: int = ED_FLAGS["BASE_AND_CLIENT"]
    default: str = ""
    alias: int = -1

    @property
    def wire_id(self) -> int:
        return self.alias if self.alias != -1 else self.utype


@dataclass
class MethodDef:
    name: str
    args: list[DataType]
    utype: int
    alias: int = -1
    arg_names: list[str] = field(default_factory=list)

    def encode_args(self, w: Writer, values: Iterable[Any]) -> None:
        values = list(values)
        if len(values) != len(self.args):
            raise StreamError(f"{self.name} takes {len(self.args)} args, got {len(values)}")
        for t, v in zip(self.args, values):
            t.encode(w, v)

    def decode_args(self, r: Reader) -> list[Any]:
        return [t.decode(r) for t in self.args]


@dataclass
class EntityTypeDef:
    name: str
    utype: int
    properties: list[PropertyDef] = field(default_factory=list)
    client_methods: list[MethodDef] = field(default_factory=list)
    base_methods: list[MethodDef] = field(default_factory=list)
    cell_methods: list[MethodDef] = field(default_factory=list)
    builtin_properties: list[PropertyDef] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._index()

    def _index(self) -> None:
        self.props_by_name = {p.name: p for p in self.builtin_properties + self.properties}
        self.client_by_name = {m.name: m for m in self.client_methods}
        self.base_by_utype = {m.utype: m for m in self.base_methods}
        self.base_by_name = {m.name: m for m in self.base_methods}
        self.cell_by_utype = {m.utype: m for m in self.cell_methods}
        self.cell_by_name = {m.name: m for m in self.cell_methods}

    @property
    def use_property_alias(self) -> bool:
        allp = self.builtin_properties + self.properties
        return bool(allp) and allp[-1].alias != -1

    @property
    def use_method_alias(self) -> bool:
        return bool(self.client_methods) and self.client_methods[-1].alias != -1

    def encode(self, w: Writer) -> None:
        props = self.builtin_properties + self.properties
        w.string(self.name).uint16(self.utype)
        w.uint16(len(props)).uint16(len(self.client_methods))
        w.uint16(len(self.base_methods)).uint16(len(self.cell_methods))
        for p in props:
            w.uint16(p.utype).uint32(p.flags).int16(p.alias).string(p.name).string(p.default).uint16(p.type.uid)
        for group in (self.client_methods, self.base_methods, self.cell_methods):
            for m in group:
                if len(m.args) > 255:
                    raise ValueError(f"{self.name}.{m.name}: more than 255 args")
                w.uint16(m.utype).int16(m.alias).string(m.name).uint8(len(m.args))
                for t in m.args:
                    w.uint16(t.uid)

    def encode_client_call(self, entity_id: int, method: str, args: Iterable[Any]) -> bytes:
        m = self.client_by_name.get(method)
        if m is None:
            raise KeyError(f"{self.name} has no client method {method!r}")
        w = Writer().int32(entity_id)
        if self.use_method_alias:
            w.uint8(m.alias)
        else:
            w.uint16(m.utype)
        m.encode_args(w, args)
        return w.getvalue()

    def encode_property_update(self, entity_id: int, values: dict[str, Any]) -> bytes:
        w = Writer().int32(entity_id)
        alias = self.use_property_alias
        for name, value in values.items():
            p = self.props_by_name.get(name)
            if p is None:
                raise KeyError(f"{self.name} has no property {name!r}")
            if alias:
                w.uint8(p.wire_id)
            else:
                w.uint16(p.wire_id)
            p.type.encode(w, value)
        return w.getvalue()

    def decode_base_call(self, body: bytes) -> tuple[int, MethodDef, list[Any]]:
        return self._decode_call(body, self.base_by_utype, "base")

    def decode_cell_call(self, body: bytes) -> tuple[int, MethodDef, list[Any]]:
        return self._decode_call(body, self.cell_by_utype, "cell")

    def _decode_call(self, body: bytes, table: dict[int, MethodDef], kind: str):
        r = Reader(body)
        eid = r.int32()
        utype = r.uint16()
        m = table.get(utype)
        if m is None:
            raise KeyError(f"{self.name}: unknown {kind} method utype {utype}")
        args = m.decode_args(r)
        if not r.eof():
            raise StreamError(f"{self.name}.{m.name}: {r.remaining()} trailing bytes")
        return eid, m, args


class EntityDefs:
    def __init__(self) -> None:
        self.types = TypeRegistry()
        self.entities: dict[str, EntityTypeDef] = {}
        self._payload: bytes | None = None

    @classmethod
    def from_files(cls, paths: Iterable[str | Path]) -> "EntityDefs":
        defs = cls()
        for path in paths:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            defs.add(convert_protocol_def(data) if "methods" in data else data)
        return defs

    @classmethod
    def from_dict(cls, data: dict) -> "EntityDefs":
        defs = cls()
        defs.add(data)
        return defs

    def add(self, data: dict) -> None:
        self._payload = None
        for alias, spec in (data.get("types") or {}).items():
            self.types.define_alias(alias, spec)
        for ent in data.get("entities") or []:
            self._add_entity(ent)

    def _add_entity(self, ent: dict) -> None:
        name = ent["name"]
        if name in self.entities:
            raise ValueError(f"entity {name!r} defined twice")
        utype = ent.get("utype") or (max((e.utype for e in self.entities.values()), default=0) + 1)
        use_alias = bool(ent.get("alias", False))

        props_raw = ent.get("properties") or []
        prop_utypes = _number([p.get("utype") for p in props_raw], start=FIRST_PROPERTY_ALIAS)
        props = []
        for i, (p, u) in enumerate(zip(props_raw, prop_utypes)):
            flags = p.get("flags", "BASE_AND_CLIENT")
            flags = ED_FLAGS[flags.upper().removeprefix("ED_FLAG_")] if isinstance(flags, str) else int(flags)
            props.append(PropertyDef(p["name"], self.types.resolve(p["type"]), u, flags, str(p.get("default", "")),
                                     FIRST_PROPERTY_ALIAS + i if use_alias else -1))
        if use_alias and len(props) + FIRST_PROPERTY_ALIAS > 255:
            raise ValueError(f"{name}: too many properties for alias ids")

        def methods(key: str, aliasable: bool) -> list[MethodDef]:
            raw = ent.get(key) or []
            utypes = _number([m.get("utype") for m in raw])
            if aliasable and use_alias and len(raw) > 255:
                raise ValueError(f"{name}: too many {key} for alias ids")
            out = []
            for i, (m, u) in enumerate(zip(raw, utypes)):
                args, arg_names = [], []
                for a in m.get("args") or []:
                    if isinstance(a, dict) and "name" in a:
                        arg_names.append(a["name"])
                        args.append(self.types.resolve(a["type"]))
                    else:
                        arg_names.append("")
                        args.append(self.types.resolve(a))
                out.append(MethodDef(m["name"], args, u, i if (aliasable and use_alias) else -1, arg_names))
            return out

        builtins = [PropertyDef(n, self.types.resolve(t), u, f, "", a) for n, u, f, a, t in BUILTIN_PROPERTIES]
        self.entities[name] = EntityTypeDef(
            name, int(utype), props, methods("client_methods", True), methods("base_methods", False),
            methods("cell_methods", False), builtins)

    def __getitem__(self, name: str) -> EntityTypeDef:
        return self.entities[name]

    def payload(self) -> bytes:
        if self._payload is None:
            w = Writer()
            self.types.encode_defs(w)
            for ent in self.entities.values():
                ent.encode(w)
            self._payload = w.getvalue()
        return self._payload

    def digest(self) -> str:
        return hashlib.md5(self.payload()).hexdigest()


def convert_protocol_def(data: dict) -> dict:
    def args(m: dict) -> list[dict]:
        return [{"name": a["name"], "type": a["kbe_type"]} for a in m.get("args", [])]

    methods = data.get("methods", [])
    return {
        "types": {k: {kk: vv for kk, vv in v.items() if kk in ("type", "of", "keys", "implementedBy")}
                  for k, v in (data.get("types") or {}).items()},
        "entities": [{
            "name": data["entity"],
            "utype": data.get("utype", 1),
            "properties": [{"name": p["name"], "type": p["kbe_type"], "flags": p.get("flags", "BASE_AND_CLIENT"),
                            "default": p.get("default", "")} for p in data.get("properties", [])],
            "client_methods": [{"name": m["name"], "args": args(m)} for m in methods
                               if m["direction"] == "base->client"],
            "base_methods": [{"name": m["name"], "args": args(m)} for m in methods
                             if m["direction"] == "client->base"],
            "cell_methods": [{"name": m["name"], "args": args(m)} for m in methods
                             if m["direction"] == "client->cell"],
        }],
    }


def _number(explicit: list[int | None], start: int = 1) -> list[int]:
    used = {int(u) for u in explicit if u is not None}
    if len(used) != sum(1 for u in explicit if u is not None):
        raise ValueError(f"duplicate utype in {explicit}")
    nxt = max(max(used, default=0) + 1, start)
    out = []
    for u in explicit:
        if u is None:
            out.append(nxt)
            nxt += 1
        else:
            out.append(int(u))
    return out


def parse_payload(body: bytes) -> dict:
    from .datatypes import decode_defs

    r = Reader(body)
    types = decode_defs(r)
    modules = {}
    while not r.eof():
        name = r.string()
        mod = {"utype": r.uint16(), "properties": [], "client_methods": [], "base_methods": [], "cell_methods": []}
        nprop, nclient, nbase, ncell = r.uint16(), r.uint16(), r.uint16(), r.uint16()
        for _ in range(nprop):
            mod["properties"].append({"utype": r.uint16(), "flags": r.uint32(), "alias": r.int16(),
                                      "name": r.string(), "default": r.string(), "type": r.uint16()})
        for key, n in (("client_methods", nclient), ("base_methods", nbase), ("cell_methods", ncell)):
            for _ in range(n):
                utype, alias, mname = r.uint16(), r.int16(), r.string()
                args = [r.uint16() for _ in range(r.uint8())]
                mod[key].append({"utype": utype, "alias": alias, "name": mname, "args": args})
        modules[name] = mod
    return {"types": types, "entities": modules}
