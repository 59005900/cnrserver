from __future__ import annotations

import os
from graphlib import TopologicalSorter
from pathlib import Path

from google.protobuf import any_pb2, descriptor_pb2, descriptor_pool, message_factory

from ..versions import load_version

ANY_TYPE_PREFIX = "type.googleapis.com/"
_directory: Path | None = None
_classes: dict[str, type] = {}


def configure(directory: Path | None = None) -> None:
    global _directory, _pool, _factory
    path = Path(os.environ.get("CNR_DESCRIPTORS") or directory or load_version().descriptors).resolve()
    if _directory is not None:
        if path != _directory:
            raise ValueError(f"Descriptors already loaded from {_directory}. Run another server process for {path}.")
        return
    pool = descriptor_pool.DescriptorPool()
    wkt = descriptor_pb2.FileDescriptorProto()
    any_pb2.DESCRIPTOR.CopyToProto(wkt)
    pool.Add(wkt)
    files = {}
    for file in sorted(path.glob("*.pb")):
        fd = descriptor_pb2.FileDescriptorProto.FromString(file.read_bytes())
        if fd.syntax not in ("proto2", "proto3"):
            fd.syntax = "proto3"
        if fd.name in files:
            raise ValueError(f"Duplicate descriptor {fd.name} in {path}")
        files[fd.name] = fd
    if not files:
        raise FileNotFoundError(f"no descriptors in {path}")
    order = TopologicalSorter({name: fd.dependency for name, fd in files.items()})
    for name in order.static_order():
        if name == wkt.name:
            continue
        if name not in files:
            raise ValueError(f"Missing dependency {name} in {path}")
        pool.Add(files[name])
    _pool = pool
    _factory = message_factory.MessageFactory(pool)
    _directory = path


def __getattr__(name):
    if name in ("pool", "_pool"):
        if _directory is None:
            configure()
        return _pool
    raise AttributeError(name)


def message(full_name: str) -> type:
    if _directory is None:
        configure()
    cls = _classes.get(full_name)
    if cls is None:
        cls = _factory.GetPrototype(_pool.FindMessageTypeByName(full_name))
        _classes[full_name] = cls
    return cls


def enum_value(full_enum_name: str, value_name: str) -> int:
    if _directory is None:
        configure()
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
