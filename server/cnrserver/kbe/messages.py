from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from .stream import StreamError, Writer

DATA_DIR = Path(__file__).with_name("data")
DEFAULT_TABLE = DATA_DIR / "messages_v1_0_0.json"

VARIABLE = -1
EXT_LENGTH_MARK = 0xFFFF

CLIENT_FIXED = {
    "Loginapp_importClientMessages": 5,
    "Loginapp_hello": 4,
    "Baseapp_importClientMessages": 207,
    "Baseapp_importClientEntityDef": 208,
    "Baseapp_hello": 200,
    "Client_onHelloCB": 521,
    "Client_onScriptVersionNotMatch": 522,
    "Client_onVersionNotMatch": 523,
    "Client_onImportClientMessages": 518,
}

MESSAGE_ARG_TYPE_IDS = {
    "STRING": 1, "STD::STRING": 1,
    "UINT8": 2, "BOOL": 2, "DATATYPE": 2, "CHAR": 2, "DETAIL_TYPE": 2, "MAIL_TYPE": 2,
    "UINT16": 3, "UNSIGNED SHORT": 3, "SERVER_ERROR_CODE": 3, "ENTITY_TYPE": 3,
    "ENTITY_PROPERTY_UID": 3, "ENTITY_METHOD_UID": 3, "ENTITY_SCRIPT_UID": 3, "DATATYPE_UID": 3,
    "UINT32": 4, "UINT": 4, "UNSIGNED INT": 4, "ARRAYSIZE": 4, "SPACE_ID": 4, "GAME_TIME": 4,
    "TIMER_ID": 4,
    "UINT64": 5, "DBID": 5, "COMPONENT_ID": 5,
    "INT8": 6, "COMPONENT_ORDER": 6,
    "INT16": 7, "SHORT": 7,
    "INT32": 8, "INT": 8, "ENTITY_ID": 8, "CALLBACK_ID": 8, "COMPONENT_TYPE": 8,
    "INT64": 9,
    "PYTHON": 10, "PY_DICT": 10, "PY_TUPLE": 10, "PY_LIST": 10, "MAILBOX": 10,
    "BLOB": 11, "UNICODE": 12, "FLOAT": 13, "DOUBLE": 14,
    "VECTOR2": 15, "VECTOR3": 16, "VECTOR4": 17, "FIXED_DICT": 18, "ARRAY": 19,
}


def arg_type_id(cpp_type: str) -> int:
    return MESSAGE_ARG_TYPE_IDS[cpp_type.upper()]


@dataclass(frozen=True)
class Message:
    id: int
    name: str
    length: int = VARIABLE
    args_type: int = VARIABLE
    args: tuple[str, ...] = ()

    @property
    def variable(self) -> bool:
        return self.length == VARIABLE

    @property
    def arg_type_ids(self) -> list[int]:
        return [arg_type_id(a) for a in self.args]


@dataclass
class MessageTable:
    component: str
    by_id: dict[int, Message] = field(default_factory=dict)
    by_name: dict[str, Message] = field(default_factory=dict)

    def add(self, msg: Message) -> None:
        if msg.id in self.by_id:
            raise ValueError(f"{self.component}: duplicate message id {msg.id}")
        if msg.name in self.by_name:
            raise ValueError(f"{self.component}: duplicate message name {msg.name}")
        self.by_id[msg.id] = msg
        self.by_name[msg.name] = msg

    def __getitem__(self, name: str) -> Message:
        return self.by_name[name]

    def __contains__(self, name: str) -> bool:
        return name in self.by_name

    def __iter__(self) -> Iterator[Message]:
        return iter(sorted(self.by_id.values(), key=lambda m: m.id))

    def __len__(self) -> int:
        return len(self.by_id)


@dataclass
class Protocol:
    loginapp: MessageTable
    baseapp: MessageTable
    client: MessageTable

    @classmethod
    def load(cls, path: str | Path = DEFAULT_TABLE) -> "Protocol":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        tables = {}
        for comp in ("loginapp", "baseapp", "client"):
            table = MessageTable(comp)
            for m in raw[comp]:
                table.add(Message(int(m["id"]), m["name"], int(m["length"]), int(m.get("args_type", -1)),
                                  tuple(m.get("args", ()))))
            tables[comp] = table
        proto = cls(**tables)
        proto.check_client_fixed()
        return proto

    def check_client_fixed(self) -> None:
        for name, mid in CLIENT_FIXED.items():
            comp = name.split("_", 1)[0].lower()
            table = getattr(self, comp)
            if name not in table:
                raise ValueError(f"message table lacks {name}")
            if table[name].id != mid:
                raise ValueError(f"{name} must have id {mid} (client hard-codes it), table has {table[name].id}")


def encode_message(msg: Message, body: bytes = b"") -> bytes:
    w = Writer().uint16(msg.id)
    if msg.variable:
        if len(body) < EXT_LENGTH_MARK:
            w.uint16(len(body))
        else:
            w.uint16(EXT_LENGTH_MARK).uint32(len(body))
    elif len(body) != msg.length:
        raise StreamError(f"{msg.name} is fixed-length {msg.length}, body has {len(body)} bytes")
    return w.write_raw(body).getvalue()


class FrameDecoder:
    def __init__(self, table: MessageTable) -> None:
        self.table = table
        self._buf = bytearray()

    def feed(self, data: bytes) -> list[tuple[Message, bytes]]:
        self._buf += data
        out: list[tuple[Message, bytes]] = []
        while True:
            item = self._next()
            if item is None:
                return out
            out.append(item)

    def _next(self) -> tuple[Message, bytes] | None:
        buf = self._buf
        if len(buf) < 2:
            return None
        msgid = int.from_bytes(buf[0:2], "little")
        msg = self.table.by_id.get(msgid)
        if msg is None:
            raise StreamError(f"{self.table.component}: unknown message id {msgid}")
        pos = 2
        if msg.variable:
            if len(buf) < 4:
                return None
            length = int.from_bytes(buf[2:4], "little")
            pos = 4
            if length == EXT_LENGTH_MARK:
                if len(buf) < 8:
                    return None
                length = int.from_bytes(buf[4:8], "little")
                pos = 8
        else:
            length = msg.length
        if len(buf) < pos + length:
            return None
        body = bytes(buf[pos:pos + length])
        del buf[:pos + length]
        return msg, body
