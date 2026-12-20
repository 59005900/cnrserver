from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from ..core.connections import Connections
from .accounts import Authenticator, PendingLogins
from .baseapp import BaseApp
from .channel import Channel
from .config import KBEConfig
from .dispatch import Registry
from .loginapp import LoginApp
from .service import KBEContext

log = logging.getLogger("cnrserver.kbe")


@dataclass
class KBEServer:
    ctx: KBEContext
    loginapp: LoginApp
    baseapp: BaseApp
    servers: list[asyncio.base_events.Server]

    connections: Connections

    async def close(self) -> None:
        await self.connections.close(self.servers)


async def start(config: KBEConfig | None = None, *, registry: Registry | None = None,
                auth: Authenticator | None = None, ctx: KBEContext | None = None) -> KBEServer:
    config = config or KBEConfig()
    ctx = ctx or KBEContext(config)
    pending = PendingLogins(ttl=config.pending_login_ttl)
    loginapp = LoginApp(ctx, pending, auth)
    baseapp = BaseApp(ctx, pending, registry)
    loop = asyncio.get_running_loop()
    connections = Connections()
    proto = ctx.proto
    s2 = await loop.create_server(lambda: Channel(baseapp, proto.baseapp, proto.client, connections),
                                  config.bind_host, config.baseapp_port)
    if config.baseapp_port == 0:
        config.baseapp_port = s2.sockets[0].getsockname()[1]
    s1 = await loop.create_server(lambda: Channel(loginapp, proto.loginapp, proto.client, connections),
                                  config.bind_host, config.loginapp_port)
    if config.loginapp_port == 0:
        config.loginapp_port = s1.sockets[0].getsockname()[1]
    for s, what in ((s1, "loginapp"), (s2, "baseapp")):
        for sock in s.sockets:
            log.info("%s listening on %s", what, sock.getsockname()[:2])
    return KBEServer(ctx, loginapp, baseapp, [s1, s2], connections)
