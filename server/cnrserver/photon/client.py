from __future__ import annotations

import asyncio
import random
import struct
import time

from .enet import (CONTROL_CHANNEL, CT_ACK, CT_CONNECT, CT_DISCONNECT, CT_SENDFRAGMENT, CT_SENDRELIABLE,
                   CT_SENDUNRELIABLE, CT_VERIFYCONNECT, ReliableChannelState, build_datagram, parse_packet)
from .envelope import (MSG_EVENT, MSG_INIT_RESPONSE, MSG_INTERNAL_OPERATION_RESPONSE,
                       MSG_OPERATION_RESPONSE, Envelope, build_init)
from .protocol16 import EventData, OperationRequest, OperationResponse, Protocol16
from .tcp import TCP_MSG, TCP_PING, frame


class PhotonClient:
    def __init__(self, transport: str = "tcp", codec: Protocol16 | None = None):
        self.transport = transport
        self.envelope = Envelope(codec or Protocol16())
        self.responses: asyncio.Queue = asyncio.Queue()
        self.events: asyncio.Queue = asyncio.Queue()
        self.internal: asyncio.Queue = asyncio.Queue()
        self.ping_results: asyncio.Queue = asyncio.Queue()
        self._init_done = asyncio.Event()
        self._closed = asyncio.Event()
        self._writer = None
        self._task = None
        self._udp = None

    async def connect(self, host: str, port: int, app_id: str = "48afcb98-1b5d-402b-8b7d-6390326ee4b7",
                      timeout: float = 3.0) -> None:
        init = build_init(app_id)
        if self.transport == "tcp":
            reader, self._writer = await asyncio.open_connection(host, port)
            self._task = asyncio.get_running_loop().create_task(self._tcp_reader(reader))
            self._writer.write(frame(init, 0, True))
        else:
            loop = asyncio.get_running_loop()
            _, self._udp = await loop.create_datagram_endpoint(lambda: _UdpClient(self, init),
                                                               remote_addr=(host, port))
        await asyncio.wait_for(self._init_done.wait(), timeout)

    async def close(self) -> None:
        if self._writer is not None:
            self._writer.close()
            try:
                await self._writer.wait_closed()
            except Exception:
                pass
        if self._udp is not None:
            self._udp.disconnect()
            await asyncio.sleep(0.05)
            self._udp.t.close()
        if self._task:
            self._task.cancel()

    @property
    def closed(self) -> bool:
        return self._closed.is_set()

    async def wait_closed(self, timeout: float = 3.0) -> None:
        await asyncio.wait_for(self._closed.wait(), timeout)

    def send_raw(self, data: bytes, reliable: bool = True, channel: int = 0) -> None:
        if self.transport == "tcp":
            self._writer.write(frame(data, channel, reliable))
        else:
            self._udp.send(data, reliable, channel)

    def send_op(self, code: int, params: dict | None = None, reliable: bool = True, channel: int = 0) -> None:
        self.send_raw(self.envelope.encode_request(OperationRequest(code, params or {})), reliable, channel)

    async def request(self, code: int, params: dict | None = None, timeout: float = 3.0,
                      reliable: bool = True, channel: int = 0) -> OperationResponse:
        self.send_op(code, params, reliable, channel)
        while True:
            resp = await asyncio.wait_for(self.responses.get(), timeout)
            if resp.code == code:
                return resp

    async def next_event(self, code: int | None = None, timeout: float = 3.0) -> EventData:
        while True:
            ev = await asyncio.wait_for(self.events.get(), timeout)
            if code is None or ev.code == code:
                return ev

    def drain_events(self) -> list[EventData]:
        out = []
        while not self.events.empty():
            out.append(self.events.get_nowait())
        return out

    async def tcp_ping(self, timeout: float = 3.0) -> tuple[int, int]:
        t = int(time.monotonic() * 1000) & 0x7FFFFFFF
        self._writer.write(struct.pack(">Bi", TCP_PING, t))
        return await asyncio.wait_for(self.ping_results.get(), timeout)

    def _on_message(self, data: bytes) -> None:
        msg = self.envelope.decode(data)
        if msg.type == MSG_INIT_RESPONSE:
            self._init_done.set()
        elif msg.type == MSG_OPERATION_RESPONSE:
            self.responses.put_nowait(msg.body)
        elif msg.type == MSG_EVENT:
            self.events.put_nowait(msg.body)
        elif msg.type == MSG_INTERNAL_OPERATION_RESPONSE:
            self.internal.put_nowait(msg.body)

    async def _tcp_reader(self, reader: asyncio.StreamReader) -> None:
        try:
            while True:
                head = await reader.readexactly(9)
                if head[0] == TCP_PING:
                    self.ping_results.put_nowait(struct.unpack(">ii", head[1:9]))
                    continue
                if head[0] != TCP_MSG:
                    raise ValueError("bad frame")
                (length,) = struct.unpack(">i", head[1:5])
                rest = await reader.readexactly(length - 9)
                self._on_message(head[7:] + rest)
        except (asyncio.IncompleteReadError, ConnectionError, asyncio.CancelledError):
            pass
        finally:
            self._closed.set()


class _UdpClient(asyncio.DatagramProtocol):
    def __init__(self, client: PhotonClient, init: bytes):
        self.client = client
        self.init = init
        self.state = ReliableChannelState(1200)
        self.challenge = random.randint(1, 0x7FFFFFFF)
        self.peer_id = -1
        self.t = None
        self.tick = None
        self.verified = False

    def connection_made(self, transport) -> None:
        self.t = transport
        payload = bytearray(32)
        struct.pack_into(">h", payload, 2, 1200)
        payload[11] = 2
        self.state.queue_reliable(CT_CONNECT, CONTROL_CHANNEL, bytes(payload))
        self.flush()
        self.tick = asyncio.get_running_loop().create_task(self._tick())

    def connection_lost(self, exc) -> None:
        self.client._closed.set()
        if self.tick:
            self.tick.cancel()

    def send(self, data: bytes, reliable: bool, channel: int) -> None:
        self.state.queue_message(data, reliable, channel)
        self.flush()

    def disconnect(self) -> None:
        if self.t is not None and not self.t.is_closing():
            self.state.outq.append(struct.pack(">BBBBii", CT_DISCONNECT, CONTROL_CHANNEL, 0, 4, 12, 0))
            self.flush()

    def flush(self) -> None:
        for group in self.state.take_datagrams():
            t = int(time.monotonic() * 1000) & 0x7FFFFFFF
            self.t.sendto(build_datagram(self.peer_id, t, self.challenge, group, False))

    def datagram_received(self, data: bytes, addr) -> None:
        pkt = parse_packet(data)
        if pkt.challenge != self.challenge:
            return
        for cmd in pkt.commands:
            if cmd.type == CT_ACK:
                self.state.on_ack(cmd)
                continue
            ready = [cmd]
            if cmd.reliable:
                self.state.queue_ack(cmd, pkt.sent_time)
                ready = self.state.receive_reliable(cmd)
            for c in ready:
                self._execute(c)
        self.flush()

    def _execute(self, cmd) -> None:
        if cmd.type == CT_VERIFYCONNECT and not self.verified:
            self.verified = True
            (self.peer_id,) = struct.unpack_from(">h", cmd.payload, 0)
            self.state.queue_message(self.init, True, 0)
        elif cmd.type in (CT_SENDRELIABLE, CT_SENDUNRELIABLE):
            self.client._on_message(cmd.payload)
        elif cmd.type == CT_SENDFRAGMENT:
            data = self.state.assemble(cmd)
            if data is not None:
                self.client._on_message(data)
        elif cmd.type == CT_DISCONNECT:
            self.client._closed.set()

    async def _tick(self) -> None:
        while True:
            await asyncio.sleep(0.05)
            resend, _ = self.state.due_resends(time.monotonic())
            if resend:
                self.state.outq[:0] = resend
                self.flush()
