from __future__ import annotations

import logging

from . import protocol as P
from .config import KBEConfig
from .entitydef import EntityDefs
from .messages import Protocol

log = logging.getLogger("cnrserver.kbe")


class KBEContext:
    def __init__(self, config: KBEConfig, proto: Protocol | None = None, defs: EntityDefs | None = None,
                 server_errors: list[dict] | None = None) -> None:
        self.config = config
        self.proto = proto or Protocol.load(config.message_table)
        self.defs = defs or EntityDefs.from_files(config.entity_defs)
        if server_errors is None:
            server_errors = P.load_server_errors(config.server_errors) if config.server_errors else P.load_server_errors()
        self.server_errors = server_errors

        self.loginapp_import = P.build_import_client_messages(self.proto.client, self.proto.loginapp)
        self.baseapp_import = P.build_import_client_messages(self.proto.baseapp)
        self.errors_descr = P.build_server_errors_descr(self.server_errors)
        self.entitydef_payload = self.defs.payload()
        self.protocol_md5 = P.protocol_digest(self.loginapp_import, self.baseapp_import, self.errors_descr)
        self.entitydef_md5 = self.defs.digest()

    def error_id(self, name: str) -> int:
        for e in self.server_errors:
            if e["name"] == name:
                return int(e["id"])
        raise KeyError(name)


class BaseService:
    name = "kbe"
    component_type = 0
    prefix = ""

    def __init__(self, ctx: KBEContext) -> None:
        self.ctx = ctx

    def _hello(self, ch, body: bytes) -> bool:
        hello = P.parse_hello(body)
        cfg = self.ctx.config
        server_version = cfg.server_version or hello.version
        server_script = cfg.server_script_version or hello.script_version
        ch.state["client_version"] = (hello.version, hello.script_version)
        log.info("%s %s: hello version=%s script=%s key=%d bytes", self.name, ch.peer, hello.version,
                 hello.script_version, len(hello.encrypted_key))
        if hello.encrypted_key:
            log.warning("%s %s: client asked for an encrypted channel; not supported, staying plain",
                        self.name, ch.peer)
        if cfg.strict_versions and hello.version != server_version:
            ch.send("Client_onVersionNotMatch", P.build_version_not_match(server_version))
            return False
        if cfg.strict_versions and hello.script_version != server_script:
            ch.send("Client_onScriptVersionNotMatch", P.build_version_not_match(server_script))
            return False
        ch.send("Client_onHelloCB", P.build_hello_cb(server_version, server_script, self.ctx.protocol_md5,
                                                     self.ctx.entitydef_md5, self.component_type))
        return True

    def _tick(self, ch, body: bytes) -> None:
        ch.send("Client_onAppActiveTickCB")
