from __future__ import annotations

import asyncio
import inspect
import logging
from typing import Any

from ..core.logring import peer_ip
from .messages import FrameDecoder, MessageTable, encode_message
from .stream import StreamError

log = logging.getLogger("cnrserver.kbe.channel")


class Channel(asyncio.Protocol):
    def __init__(self, service: Any, recv_table: MessageTable, send_table: MessageTable, connections=None) -> None:
        self.connections = connections
        self.service = service
        self.decoder = FrameDecoder(recv_table)
        self.send_table = send_table
        self.transport: asyncio.Transport | None = None
        self.peer = "?"
        self.ip = None
        self.state: dict[str, Any] = {}
        self._queue: asyncio.Queue | None = None
        self._worker: asyncio.Task | None = None

    def _extra(self) -> dict:
        entity = self.state.get("entity")
        data = getattr(entity, "data", None) or {}
        ids = {key: data[key] for key in ("account_id", "avatar_id") if isinstance(data.get(key), int)}
        return dict(ids, peer_ip=self.ip)

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = transport  # type: ignore[assignment]
        if self.connections is not None:
            self.connections.add(transport)
        peer = transport.get_extra_info("peername")
        self.ip = peer[0] if peer else None
        self.peer = f"{peer[0]}:{peer[1]}" if peer else "?"
        self._queue = asyncio.Queue()
        self._worker = asyncio.get_running_loop().create_task(self._run())
        log.info("%s: connected %s", self.service.name, self.peer)
        hook = getattr(self.service, "on_connect", None)
        if hook:
            hook(self)

    def data_received(self, data: bytes) -> None:
        try:
            frames = self.decoder.feed(data)
        except StreamError as exc:
            log.error("%s %s: framing error, closing: %s", self.service.name, self.peer, exc, extra=self._extra())
            self.close()
            return
        for frame in frames:
            self._queue.put_nowait(frame)

    def connection_lost(self, exc: Exception | None) -> None:
        if self.connections is not None:
            self.connections.discard(self.transport)
        log.info("%s: disconnected %s", self.service.name, self.peer, extra=self._extra())
        if self._queue is not None:
            self._queue.put_nowait(None)
        hook = getattr(self.service, "on_disconnect", None)
        if hook:
            with peer_ip(self.ip):
                hook(self)
        self.transport = None

    async def _run(self) -> None:
        while True:
            frame = await self._queue.get()
            if frame is None:
                return
            msg, body = frame
            handler = getattr(self.service, f"handle_{msg.name}", None)
            if handler is None:
                log.warning("%s %s: unhandled %s (%d bytes)", self.service.name, self.peer, msg.name, len(body),
                            extra=self._extra())
                continue
            log.debug("%s %s: <- %s (%d bytes)", self.service.name, self.peer, msg.name, len(body), extra=self._extra())
            try:
                with peer_ip(self.ip):
                    result = handler(self, body)
                    if inspect.isawaitable(result):
                        await result
            except Exception:
                log.exception("%s %s: error in %s", self.service.name, self.peer, msg.name, extra=self._extra())

    def send(self, name: str, body: bytes = b"") -> None:
        if self.transport is None:
            log.debug("%s %s: drop %s, not connected", self.service.name, self.peer, name)
            return
        msg = self.send_table[name]
        log.debug("%s %s: -> %s (%d bytes)", self.service.name, self.peer, name, len(body), extra=self._extra())
        self.transport.write(encode_message(msg, body))

    def close(self) -> None:
        if self.transport is not None:
            self.transport.close()
