from __future__ import annotations

import asyncio
import logging

from ..core.connections import Connections
from .config import Config, load_config
from .enet import serve_udp
from .envelope import Envelope
from .gameserver import GameServerApp
from .master import MasterApp
from .nameserver import NameServerApp
from .tcp import serve_tcp
from .world import World

log = logging.getLogger("photon")

APPS = {"nameserver": NameServerApp, "master": MasterApp, "gameserver": GameServerApp}


class PhotonServer:
    def __init__(self, config: Config | None = None, world: World | None = None):
        self.config = config or load_config()
        self.world = world or World(self.config)
        self.envelope = Envelope(self.world.codec)
        self.apps = {role: cls(self.world) for role, cls in APPS.items()}
        self.connections = Connections()
        self.servers: list = []
        self.ports: dict = {}

    async def start(self) -> None:
        self.connections.closing = False
        host = self.config["listen_host"]
        tcp_cfg, udp_cfg = self.config["tcp"], self.config["udp"]
        for role, rcfg in self.config["roles"].items():
            if not rcfg.get("enabled", True) or role not in self.apps:
                continue
            app = self.apps[role]
            if rcfg.get("tcp") is not None:
                srv = await serve_tcp(host, rcfg["tcp"], app, self.envelope,
                                      tcp_cfg["max_frame_bytes"], tcp_cfg["idle_timeout_s"], self.connections)
                self.servers.append(srv)
                self.ports[(role, "tcp")] = srv.sockets[0].getsockname()[1]
            if rcfg.get("udp") is not None:
                tr, _ = await serve_udp(host, rcfg["udp"], app, self.envelope, mtu=udp_cfg["mtu"],
                                        disconnect_timeout=udp_cfg["disconnect_timeout_s"],
                                        max_resends=udp_cfg["max_resends"], tick=udp_cfg["tick_s"])
                self.servers.append(tr)
                self.ports[(role, "udp")] = tr.get_extra_info("sockname")[1]
        for (role, transport), port in self.ports.items():
            self.config["roles"][role][transport] = port
        self.world.start()

    async def stop(self) -> None:
        self.world.stop()
        await self.connections.close(self.servers)


async def run(config: Config) -> None:
    server = PhotonServer(config)
    await server.start()
    log.info("photon server running: %s", {f"{r}/{t}": p for (r, t), p in server.ports.items()})
    try:
        await asyncio.Event().wait()
    finally:
        await server.stop()
