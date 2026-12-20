from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[3]

SERVER_KEYS = ("ACCOUNT", "KBE", "Photon", "DATA", "MSG", "PUSH", "SOCIAL", "UGC", "S3", "PAY")

PROTOCOLS = {"http": 1, "https": 2, "tcp": 3, "udp": 4}


@dataclass
class ServerEntry:
    protocol: str
    host: str
    port: int
    address_includes_port: bool = False

    @property
    def protocol_value(self) -> int:
        return PROTOCOLS[self.protocol.lower()]

    @property
    def address(self) -> str:
        return f"{self.host}:{self.port}" if self.address_includes_port else self.host


@dataclass
class HttpConfig:
    bind_host: str = "0.0.0.0"
    ports: list[int] = field(default_factory=lambda: [8080])
    storage: str = "server/data/cnr.sqlite"
    strict_tokens: bool = False
    log_requests: bool = True
    servers: dict[str, ServerEntry] = field(default_factory=dict)
    front: dict[str, Any] = field(default_factory=dict)
    group_state: str = "Normal"
    bulletin: str = ""
    account: dict[str, Any] = field(default_factory=dict)
    data: dict[str, Any] = field(default_factory=dict)
    pay: dict[str, Any] = field(default_factory=dict)

    @property
    def storage_path(self) -> str:
        if self.storage == ":memory:":
            return self.storage
        p = Path(self.storage)
        return str(p if p.is_absolute() else ROOT / p)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "HttpConfig":
        http = raw.get("http", {})
        public = {"protocol": "http", "host": "127.0.0.1", "port": 8080, **raw.get("public", {})}
        servers: dict[str, ServerEntry] = {}
        overrides = raw.get("servers", {})
        unknown = set(overrides) - set(SERVER_KEYS)
        if unknown:
            raise ValueError(f"unknown server keys in config: {sorted(unknown)}")
        for key in SERVER_KEYS:
            entry = {**public, "address_includes_port": key == "S3", **overrides.get(key, {})}
            servers[key] = ServerEntry(entry["protocol"], entry["host"], int(entry["port"]),
                                       bool(entry["address_includes_port"]))
            servers[key].protocol_value
        front = dict(raw.get("front", {}))
        # Maintenance is set live with the groupstate and bulletin console commands; old config keys are ignored.
        for old in ("group_state", "bulletin"):
            if front.pop(old, None) is not None:
                log.warning("[front] %s is no longer read; use the %s console command", old, old.replace("_", ""))
        return cls(
            bind_host=http.get("bind_host", "0.0.0.0"),
            ports=[int(p) for p in http.get("ports", [public["port"]])],
            storage=http.get("storage", "server/data/cnr.sqlite"),
            strict_tokens=bool(http.get("strict_tokens", False)),
            log_requests=bool(http.get("log_requests", True)),
            servers=servers,
            front=front,
            account=raw.get("account", {}),
            data=raw.get("data", {}),
            pay=raw.get("pay", {}),
        )
