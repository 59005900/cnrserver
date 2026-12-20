from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .messages import DATA_DIR, Message
from .stream import Reader, Writer

LOGINAPP_TYPE = 2
BASEAPP_TYPE = 6

CLIENT_TYPES = {1: "MOBILE", 2: "WIN", 3: "LINUX", 4: "MAC", 5: "BROWSER", 6: "BOTS", 7: "MINI"}


@dataclass
class Hello:
    version: str
    script_version: str
    encrypted_key: bytes


def parse_hello(body: bytes) -> Hello:
    r = Reader(body)
    return Hello(r.string(), r.string(), r.blob())


def build_hello(version: str, script_version: str, key: bytes = b"") -> bytes:
    return Writer().string(version).string(script_version).blob(key).getvalue()


def build_hello_cb(version: str, script_version: str, protocol_md5: str, entitydef_md5: str,
                   component_type: int) -> bytes:
    return (Writer().string(version).string(script_version).string(protocol_md5)
            .string(entitydef_md5).int32(component_type).getvalue())


def parse_hello_cb(body: bytes) -> dict:
    r = Reader(body)
    return {"version": r.string(), "script_version": r.string(), "protocol_md5": r.string(),
            "entitydef_md5": r.string(), "ctype": r.int32()}


def build_version_not_match(server_version: str) -> bytes:
    return Writer().string(server_version).getvalue()


def build_import_client_messages(*groups: Iterable[Message]) -> bytes:
    msgs = [m for g in groups for m in g]
    w = Writer().uint16(len(msgs))
    for m in msgs:
        ids = m.arg_type_ids
        w.uint16(m.id).int16(m.length).string(m.name).int8(m.args_type).uint8(len(ids))
        for i in ids:
            w.uint8(i)
    return w.getvalue()


def parse_import_client_messages(body: bytes) -> list[dict]:
    r = Reader(body)
    out = []
    for _ in range(r.uint16()):
        mid, length, name, args_type = r.uint16(), r.int16(), r.string(), r.int8()
        out.append({"id": mid, "length": length, "name": name, "args_type": args_type,
                    "args": [r.uint8() for _ in range(r.uint8())]})
    return out


def load_server_errors(path: str | Path = DATA_DIR / "server_errors_v1_0_0.json") -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))["errors"]


def build_server_errors_descr(errors: Iterable[dict]) -> bytes:
    errors = list(errors)
    w = Writer().uint16(len(errors))
    for e in errors:
        w.uint16(int(e["id"])).blob(e["name"].encode("utf-8")).blob(e.get("descr", "").encode("utf-8"))
    return w.getvalue()


def protocol_digest(*payloads: bytes) -> str:
    h = hashlib.md5()
    for p in payloads:
        h.update(p)
    return h.hexdigest()


@dataclass
class LoginRequest:
    client_type: int
    datas: bytes
    account: str
    password: str


def parse_login(body: bytes) -> LoginRequest:
    r = Reader(body)
    return LoginRequest(r.int8(), r.blob(), r.string(), r.string())


def build_login(req: LoginRequest) -> bytes:
    return (Writer().int8(req.client_type).blob(req.datas).string(req.account)
            .string(req.password).getvalue())


def build_login_successfully(account: str, baseapp_host: str, baseapp_port: int, datas: bytes = b"") -> bytes:
    return Writer().string(account).string(baseapp_host).uint16(baseapp_port).blob(datas).getvalue()


def parse_login_successfully(body: bytes) -> dict:
    r = Reader(body)
    return {"account": r.string(), "host": r.string(), "port": r.uint16(), "datas": r.blob()}


def build_login_failed(code: int, datas: bytes = b"") -> bytes:
    return Writer().uint16(code).blob(datas).getvalue()


def parse_login_baseapp(body: bytes) -> tuple[str, str]:
    r = Reader(body)
    return r.string(), r.string()


def build_login_baseapp(account: str, password: str) -> bytes:
    return Writer().string(account).string(password).getvalue()


def parse_relogin_baseapp(body: bytes) -> tuple[str, str, int, int]:
    r = Reader(body)
    return r.string(), r.string(), r.uint64(), r.int32()


def build_created_proxies(rnd_uuid: int, entity_id: int, entity_type: str) -> bytes:
    return Writer().uint64(rnd_uuid).int32(entity_id).string(entity_type).getvalue()


def build_relogin_successfully(rnd_uuid: int) -> bytes:
    return Writer().uint64(rnd_uuid).getvalue()


def build_uint16(code: int) -> bytes:
    return Writer().uint16(code).getvalue()
