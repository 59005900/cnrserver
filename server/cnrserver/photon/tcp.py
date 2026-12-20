from __future__ import annotations

import asyncio
import logging
import struct
import time

from .envelope import Envelope
from .peer import Application, Connection, PeerSession, server_time

log = logging.getLogger("photon.tcp")

TCP_MSG = 0xFB
TCP_PING = 0xF0


def frame(data: bytes, channel: int = 0, reliable: bool = True) -> bytes:
    return struct.pack(">BiBB", TCP_MSG, len(data) + 7, channel & 0xFF, 1 if reliable else 0) + data


def ping_reply(client_time: int) -> bytes:
    return struct.pack(">Bii", TCP_PING, server_time(), client_time)


class TcpConnection(asyncio.Protocol, Connection):
    transport = "tcp"

    def __init__(self, app: Application, envelope: Envelope, max_frame: int = 1 << 20,
                 idle_timeout: float = 30.0, connections=None):
        self.connections = connections
        self.app = app
        self.envelope = envelope
        self.max_frame = max_frame
        self.idle_timeout = idle_timeout
        self.buf = bytearray()
        self.t: asyncio.Transport | None = None
        self.session: PeerSession | None = None
        self.last_recv = time.monotonic()
        self._idle_handle = None

    def connection_made(self, transport) -> None:
        self.t = transport
        if self.connections is not None:
            self.connections.add(transport)
        peer = transport.get_extra_info("peername") or ("?", 0)
        self.remote = (peer[0], peer[1])
        self.session = PeerSession(self, self.app, self.envelope)
        self._arm_idle()

    def data_received(self, data: bytes) -> None:
        self.last_recv = time.monotonic()
        self.buf += data
        try:
            self._parse()
        except ValueError as e:
            log.warning("%s: framing error: %s", self.remote, e)
            self.close("framing error")

    def connection_lost(self, exc) -> None:
        if self.connections is not None:
            self.connections.discard(self.t)
        if self._idle_handle:
            self._idle_handle.cancel()
        if self.session:
            self.session.on_closed()

    def _parse(self) -> None:
        buf = self.buf
        while buf:
            kind = buf[0]
            if kind == TCP_PING:
                if len(buf) < 5:
                    return
                (client_time,) = struct.unpack_from(">i", buf, 1)
                del buf[:5]
                self._write(ping_reply(client_time))
            elif kind == TCP_MSG:
                if len(buf) < 5:
                    return
                (length,) = struct.unpack_from(">i", buf, 1)
                if length < 9 or length > self.max_frame:
                    raise ValueError(f"bad frame length {length}")
                if len(buf) < length:
                    return
                channel, reliable = buf[5], buf[6]
                payload = bytes(buf[7:length])
                del buf[:length]
                self.session.on_message(payload, bool(reliable), channel)
                if self.t is None or self.t.is_closing():
                    return
            else:
                raise ValueError(f"unexpected leading byte 0x{kind:02x}")

    def _write(self, data: bytes) -> None:
        if self.t is not None and not self.t.is_closing():
            self.t.write(data)

    def _arm_idle(self) -> None:
        if self.idle_timeout <= 0:
            return
        loop = asyncio.get_running_loop()
        self._idle_handle = loop.call_later(self.idle_timeout / 2, self._check_idle)

    def _check_idle(self) -> None:
        if time.monotonic() - self.last_recv > self.idle_timeout:
            log.info("%s: idle timeout", self.remote)
            self.close("timeout")
        else:
            self._arm_idle()

    def send_message(self, data: bytes, reliable: bool = True, channel: int = 0) -> None:
        self._write(frame(data, channel, reliable))

    def close(self, reason: str = "") -> None:
        if self.t is not None and not self.t.is_closing():
            self.t.close()


async def serve_tcp(host: str, port: int, app: Application, envelope: Envelope,
                    max_frame: int = 1 << 20, idle_timeout: float = 30.0, connections=None) -> asyncio.AbstractServer:
    loop = asyncio.get_running_loop()
    server = await loop.create_server(
        lambda: TcpConnection(app, envelope, max_frame, idle_timeout, connections), host, port)
    log.info("%s listening on tcp %s:%s", app.role, host, port)
    return server
