from __future__ import annotations

import os
from pathlib import Path

from google.protobuf import any_pb2, descriptor_pb2, descriptor_pool, message_factory

ROOT = Path(__file__).resolve().parents[3]
DESCRIPTOR_DIR = Path(os.environ.get("CNR_DESCRIPTORS", ROOT / "protocol" / "descriptors"))

ANY_TYPE_PREFIX = "type.googleapis.com/"

_pool = descriptor_pool.DescriptorPool()
_factory = message_factory.MessageFactory(_pool)
_classes: dict[str, type] = {}


def _load() -> None:
    wkt = descriptor_pb2.FileDescriptorProto()
    any_pb2.DESCRIPTOR.CopyToProto(wkt)
    _pool.Add(wkt)
    files = sorted(DESCRIPTOR_DIR.glob("*.pb"))
    if not files:
        raise FileNotFoundError(f"no descriptors in {DESCRIPTOR_DIR}")
    for path in files:
        fd = descriptor_pb2.FileDescriptorProto.FromString(path.read_bytes())
        if fd.syntax not in ("proto2", "proto3"):
            fd.syntax = "proto3"
        _pool.Add(fd)


_load()


def message(full_name: str) -> type:
    cls = _classes.get(full_name)
    if cls is None:
        cls = _factory.GetPrototype(_pool.FindMessageTypeByName(full_name))
        _classes[full_name] = cls
    return cls


def enum_value(full_enum_name: str, value_name: str) -> int:
    return _pool.FindEnumTypeByName(full_enum_name).values_by_name[value_name].number


def pack_any(msg) -> object:
    any_cls = message("google.protobuf.Any")
    return any_cls(type_url=ANY_TYPE_PREFIX + msg.DESCRIPTOR.full_name, value=msg.SerializeToString())


def any_type_name(any_msg) -> str:
    url = any_msg.type_url
    return url.rsplit("/", 1)[-1] if "/" in url else ""


def unpack_any(any_msg):
    name = any_type_name(any_msg)
    if not name:
        return None
    try:
        cls = message(name)
    except KeyError:
        return None
    return cls.FromString(any_msg.value)


pool = _pool
