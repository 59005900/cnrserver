from __future__ import annotations

import asyncio

import _path  # noqa: F401

from cnrserver.kbe import protocol as P
from cnrserver.kbe.datatypes import decode_defs
from cnrserver.kbe.entitydef import parse_payload
from cnrserver.kbe.messages import FrameDecoder, Message, MessageTable, encode_message
from cnrserver.kbe.stream import Reader, Writer

CLIENT_VERSION = "1.0.0"
CLIENT_SCRIPT_VERSION = "0.1.0"

_READERS = {
    "UINT8": "uint8", "UINT16": "uint16", "UINT32": "uint32", "UINT64": "uint64",
    "INT8": "int8", "INT16": "int16", "INT32": "int32", "INT64": "int64",
    "FLOAT": "float", "DOUBLE": "double",
}
_BLOBS = {"BLOB", "PYTHON", "MAILBOX", "PY_DICT", "PY_TUPLE", "PY_LIST"}


class ClientTypes:
    def __init__(self, defs: dict[int, dict]) -> None:
        self.defs = defs
        self.by_alias = {d["alias"]: uid for uid, d in defs.items()}

    def decode(self, uid: int, r: Reader):
        d = self.defs[uid]
        name = d["name"]
        if name in _READERS:
            return r.read(_READERS[name])
        if name == "STRING":
            return r.string()
        if name == "UNICODE":
            return r.blob().decode("utf-8")
        if name in _BLOBS:
            return r.blob()
        if name.startswith("VECTOR"):
            return tuple(r.float() for _ in range(int(name[-1])))
        if name == "ARRAY":
            return [self.decode(d["of"], r) for _ in range(r.uint32())]
        if name == "FIXED_DICT":
            return {k: self.decode(kuid, r) for k, kuid in d["keys"]}
        raise KeyError(name)

    def encode(self, uid: int, w: Writer, v) -> None:
        d = self.defs[uid]
        name = d["name"]
        if name in _READERS:
            w.write(_READERS[name], v)
        elif name == "STRING":
            w.string(v)
        elif name == "UNICODE":
            w.blob(v.encode("utf-8"))
        elif name in _BLOBS:
            w.blob(v)
        elif name == "ARRAY":
            w.uint32(len(v))
            for item in v:
                self.encode(d["of"], w, item)
        else:
            raise KeyError(name)


class FakeClient:
    def __init__(self) -> None:
        self.messages: dict[str, Message] = {
            "Loginapp_importClientMessages": Message(5, "Loginapp_importClientMessages", 0, 0),
            "Loginapp_hello": Message(4, "Loginapp_hello", -1, -1),
            "Baseapp_importClientMessages": Message(207, "Baseapp_importClientMessages", 0, 0),
            "Baseapp_importClientEntityDef": Message(208, "Baseapp_importClientEntityDef", 0, 0),
            "Baseapp_hello": Message(200, "Baseapp_hello", -1, -1),
        }
        self.client_table = MessageTable("client")
        for mid, name in ((521, "Client_onHelloCB"), (522, "Client_onScriptVersionNotMatch"),
                          (523, "Client_onVersionNotMatch"), (518, "Client_onImportClientMessages")):
            self.client_table.add(Message(mid, name, -1, -1))
        self.decoder = FrameDecoder(self.client_table)
        self.reader: asyncio.StreamReader | None = None
        self.writer: asyncio.StreamWriter | None = None
        self.inbox: list[tuple[str, bytes]] = []
        self.entitydef: dict | None = None
        self.types: ClientTypes | None = None
        self.sent: list[bytes] = []
        self.arrivals: list[str] = []

    async def connect(self, host: str, port: int) -> None:
        if self.writer is not None:
            self.writer.close()
        self.reader, self.writer = await asyncio.open_connection(host, port)
        self.decoder = FrameDecoder(self.client_table)

    def send(self, name: str, body: bytes = b"") -> None:
        data = encode_message(self.messages[name], body)
        self.sent.append(data)
        self.writer.write(data)

    async def expect(self, name: str, timeout: float = 5.0) -> bytes:
        while True:
            for i, (n, body) in enumerate(self.inbox):
                if n == name:
                    del self.inbox[i]
                    return body
            data = await asyncio.wait_for(self.reader.read(65536), timeout)
            if not data:
                raise ConnectionError(f"closed while waiting for {name}; inbox={[n for n, _ in self.inbox]}")
            for msg, body in self.decoder.feed(data):
                self.inbox.append((msg.name, body))
                self.arrivals.append(msg.name)
                if msg.name == "Client_onImportClientMessages":
                    self._import_messages(body)

    def _import_messages(self, body: bytes) -> None:
        for m in P.parse_import_client_messages(body):
            msg = Message(m["id"], m["name"], m["length"], m["args_type"])
            self.messages[m["name"]] = msg
            if "Client_" in m["name"] and m["name"] not in self.client_table:
                self.client_table.add(msg)

    def import_entitydef(self, body: bytes) -> None:
        self.entitydef = parse_payload(body)
        self.types = ClientTypes(decode_defs(Reader(body)))

    def module(self, name: str) -> dict:
        return self.entitydef["entities"][name]

    def decode_remote_call(self, body: bytes) -> tuple[int, str, list]:
        r = Reader(body)
        eid = r.int32()
        methods = self.module(self.entity_type)["client_methods"]
        use_alias = bool(methods) and methods[-1]["alias"] != -1
        mid = r.uint8() if use_alias else r.uint16()
        m = next(m for m in methods if (m["alias"] if use_alias else m["utype"]) == mid)
        args = [self.types.decode(a, r) for a in m["args"]]
        assert r.eof()
        return eid, m["name"], args

    def decode_property_update(self, body: bytes) -> tuple[int, dict]:
        r = Reader(body)
        eid = r.int32()
        props = self.module(self.entity_type)["properties"]
        use_alias = bool(props) and props[-1]["alias"] != -1
        idprops = {}
        for p in props:
            idprops[p["alias"] if p["alias"] != -1 else p["utype"]] = p
        out = {}
        while not r.eof():
            pid = r.uint8() if use_alias else r.uint16()
            p = idprops[pid]
            out[p["name"]] = self.types.decode(p["type"], r)
        return eid, out

    def base_call_body(self, eid: int, method: str, *args) -> bytes:
        m = next(m for m in self.module(self.entity_type)["base_methods"] if m["name"] == method)
        w = Writer().int32(eid).uint16(m["utype"])
        for uid, v in zip(m["args"], args, strict=True):
            self.types.encode(uid, w, v)
        return w.getvalue()

    entity_type = "Avatar"

    def close(self) -> None:
        if self.writer is not None:
            self.writer.close()
