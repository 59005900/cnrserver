from __future__ import annotations

import asyncio
import logging
import math
import struct
import time
import zlib
from dataclasses import dataclass, field

from .envelope import Envelope
from .peer import Application, Connection, PeerSession, server_time

log = logging.getLogger("photon.udp")

CT_ACK = 1
CT_CONNECT = 2
CT_VERIFYCONNECT = 3
CT_DISCONNECT = 4
CT_PING = 5
CT_SENDRELIABLE = 6
CT_SENDUNRELIABLE = 7
CT_SENDFRAGMENT = 8
CT_EG_SERVERTIME = 12

FLAG_RELIABLE = 1
FLAG_UNSEQUENCED = 2
CRC_FLAG = 0xCC
HEADER_LEN = 12
CONTROL_CHANNEL = 0xFF
RESERVED_DEFAULT = 4
DISCONNECT_USER_LIMIT = 1
DISCONNECT_LOGIC = 3


def photon_crc(data: bytes) -> int:
    return zlib.crc32(data) ^ 0xFFFFFFFF


@dataclass
class Command:
    type: int
    channel: int = 0
    flags: int = 0
    reserved: int = RESERVED_DEFAULT
    reliable_seq: int = 0
    payload: bytes = b""
    unreliable_seq: int = 0
    ack_seq: int = 0
    ack_sent_time: int = 0
    start_seq: int = 0
    fragment_count: int = 0
    fragment_number: int = 0
    total_length: int = 0
    fragment_offset: int = 0

    @property
    def reliable(self) -> bool:
        return bool(self.flags & FLAG_RELIABLE)

    def encode(self) -> bytes:
        if self.type == CT_ACK:
            body = struct.pack(">ii", self.ack_seq, self.ack_sent_time)
        elif self.type == CT_SENDUNRELIABLE:
            body = struct.pack(">i", self.unreliable_seq) + self.payload
        elif self.type == CT_SENDFRAGMENT:
            body = struct.pack(">5i", self.start_seq, self.fragment_count, self.fragment_number,
                               self.total_length, self.fragment_offset) + self.payload
        else:
            body = self.payload
        return struct.pack(">BBBBii", self.type, self.channel, self.flags, self.reserved,
                           12 + len(body), self.reliable_seq) + body


@dataclass
class Packet:
    peer_id: int
    crc: bool
    sent_time: int
    challenge: int
    commands: list = field(default_factory=list)


def parse_packet(data: bytes) -> Packet:
    if len(data) < HEADER_LEN:
        raise ValueError("short datagram")
    peer_id, flag, count, sent_time, challenge = struct.unpack_from(">hBBii", data, 0)
    off = HEADER_LEN
    crc = flag == CRC_FLAG
    if crc:
        if len(data) < HEADER_LEN + 4:
            raise ValueError("short crc datagram")
        (got,) = struct.unpack_from(">I", data, off)
        zeroed = bytearray(data)
        zeroed[off:off + 4] = b"\0\0\0\0"
        if photon_crc(bytes(zeroed)) != got:
            raise ValueError("crc mismatch")
        off += 4
    pkt = Packet(peer_id, crc, sent_time, challenge)
    for _ in range(count):
        if off + 12 > len(data):
            raise ValueError("truncated command header")
        ctype, ch, flags, reserved, length, rseq = struct.unpack_from(">BBBBii", data, off)
        if length < 12 or off + length > len(data):
            raise ValueError(f"bad command length {length}")
        body = data[off + 12:off + length]
        off += length
        c = Command(ctype, ch, flags, reserved, rseq)
        if ctype == CT_ACK:
            if len(body) < 8:
                raise ValueError("short ack")
            c.ack_seq, c.ack_sent_time = struct.unpack_from(">ii", body, 0)
        elif ctype == CT_SENDUNRELIABLE:
            if len(body) < 4:
                raise ValueError("short unreliable")
            (c.unreliable_seq,) = struct.unpack_from(">i", body, 0)
            c.payload = bytes(body[4:])
        elif ctype == CT_SENDFRAGMENT:
            if len(body) < 20:
                raise ValueError("short fragment")
            (c.start_seq, c.fragment_count, c.fragment_number, c.total_length,
             c.fragment_offset) = struct.unpack_from(">5i", body, 0)
            c.payload = bytes(body[20:])
        else:
            c.payload = bytes(body)
        pkt.commands.append(c)
    return pkt


def build_datagram(peer_id: int, sent_time: int, challenge: int, commands: list[bytes], crc: bool) -> bytes:
    head = struct.pack(">hBBii", peer_id, CRC_FLAG if crc else 0, len(commands), sent_time, challenge)
    data = bytearray(head)
    if crc:
        data += b"\0\0\0\0"
    for c in commands:
        data += c
    if crc:
        struct.pack_into(">I", data, HEADER_LEN, photon_crc(bytes(data)))
    return bytes(data)


@dataclass
class _Channel:
    in_reliable: int = 0
    pending: dict = field(default_factory=dict)
    out_reliable: int = 0
    out_unreliable: int = 0
    fragments: dict = field(default_factory=dict)


@dataclass
class _Sent:
    data: bytes
    first: float
    last: float
    count: int = 1


class ReliableChannelState:
    def __init__(self, mtu: int = 1200, crc: bool = False):
        self.mtu = mtu
        self.crc = crc
        self.channels: dict[int, _Channel] = {}
        self.sent: dict[tuple, _Sent] = {}
        self.outq: list[bytes] = []
        self.srtt = 0.1
        self.rttvar = 0.05

    def ch(self, n: int) -> _Channel:
        c = self.channels.get(n)
        if c is None:
            c = self.channels[n] = _Channel()
        return c

    def overhead(self) -> int:
        return HEADER_LEN + (4 if self.crc else 0)

    def queue_reliable(self, ctype: int, channel: int, payload: bytes = b"", reserved: int = RESERVED_DEFAULT) -> None:
        c = self.ch(channel)
        c.out_reliable += 1
        cmd = Command(ctype, channel, FLAG_RELIABLE, reserved, c.out_reliable, payload).encode()
        now = time.monotonic()
        self.sent[(channel, c.out_reliable)] = _Sent(cmd, now, now)
        self.outq.append(cmd)

    def queue_message(self, data: bytes, reliable: bool, channel: int) -> None:
        c = self.ch(channel)
        room = self.mtu - self.overhead()
        if not reliable and len(data) + 16 <= room:
            c.out_unreliable += 1
            self.outq.append(Command(CT_SENDUNRELIABLE, channel, 0, RESERVED_DEFAULT, c.out_reliable,
                                     data, unreliable_seq=c.out_unreliable).encode())
            return
        if len(data) + 12 <= room:
            self.queue_reliable(CT_SENDRELIABLE, channel, data)
            return
        chunk = room - 32
        count = math.ceil(len(data) / chunk)
        start = c.out_reliable + 1
        now = time.monotonic()
        for i in range(count):
            c.out_reliable += 1
            part = data[i * chunk:(i + 1) * chunk]
            cmd = Command(CT_SENDFRAGMENT, channel, FLAG_RELIABLE, RESERVED_DEFAULT, c.out_reliable, part,
                          start_seq=start, fragment_count=count, fragment_number=i,
                          total_length=len(data), fragment_offset=i * chunk).encode()
            self.sent[(channel, c.out_reliable)] = _Sent(cmd, now, now)
            self.outq.append(cmd)

    def queue_ack(self, cmd: Command, sent_time: int) -> None:
        self.outq.append(Command(CT_ACK, cmd.channel, 0, RESERVED_DEFAULT, 0,
                                 ack_seq=cmd.reliable_seq, ack_sent_time=sent_time).encode())

    def on_ack(self, cmd: Command) -> None:
        s = self.sent.pop((cmd.channel, cmd.ack_seq), None)
        if s is not None and s.count == 1:
            sample = max(0.0, time.monotonic() - s.first)
            self.rttvar = 0.75 * self.rttvar + 0.25 * abs(self.srtt - sample)
            self.srtt = 0.875 * self.srtt + 0.125 * sample

    def rto(self, count: int) -> float:
        return min(3.0, max(0.1, self.srtt + 4 * self.rttvar) * (2 ** (count - 1)))

    def receive_reliable(self, cmd: Command) -> list[Command]:
        c = self.ch(cmd.channel)
        if cmd.reliable_seq <= c.in_reliable or cmd.reliable_seq in c.pending:
            return []
        c.pending[cmd.reliable_seq] = cmd
        out = []
        while c.in_reliable + 1 in c.pending:
            c.in_reliable += 1
            out.append(c.pending.pop(c.in_reliable))
        return out

    def assemble(self, cmd: Command) -> bytes | None:
        c = self.ch(cmd.channel)
        entry = c.fragments.get(cmd.start_seq)
        if entry is None:
            if cmd.total_length < 0 or cmd.total_length > 16 * 1024 * 1024:
                raise ValueError("fragment total length out of range")
            entry = c.fragments[cmd.start_seq] = [bytearray(cmd.total_length), 0]
        buf = entry[0]
        end = cmd.fragment_offset + len(cmd.payload)
        if cmd.fragment_offset < 0 or end > len(buf):
            raise ValueError("fragment outside buffer")
        buf[cmd.fragment_offset:end] = cmd.payload
        entry[1] += 1
        if entry[1] >= cmd.fragment_count:
            del c.fragments[cmd.start_seq]
            return bytes(buf)
        return None

    def due_resends(self, now: float) -> tuple[list[bytes], int]:
        out, worst = [], 0
        for s in self.sent.values():
            if now - s.last >= self.rto(s.count):
                s.count += 1
                s.last = now
                out.append(s.data)
            worst = max(worst, s.count)
        return out, worst

    def take_datagrams(self) -> list[list[bytes]]:
        groups, cur, size = [], [], self.overhead()
        for c in self.outq:
            if cur and (size + len(c) > self.mtu or len(cur) == 255):
                groups.append(cur)
                cur, size = [], self.overhead()
            cur.append(c)
            size += len(c)
        if cur:
            groups.append(cur)
        self.outq = []
        return groups


class EnetSession(Connection):
    transport = "udp"

    def __init__(self, server: "UdpServer", addr: tuple, peer_id: int, challenge: int, crc: bool):
        self.server = server
        self.remote = addr
        self.peer_id = peer_id
        self.challenge = challenge
        self.state = ReliableChannelState(server.mtu, crc)
        self.session = PeerSession(self, server.app, server.envelope)
        self.last_recv = time.monotonic()
        self.verified = False
        self.closed = False
        self._flush_scheduled = False

    def send_message(self, data: bytes, reliable: bool = True, channel: int = 0) -> None:
        if self.closed:
            return
        self.state.queue_message(data, reliable, channel)
        self._schedule_flush()

    def close(self, reason: str = "") -> None:
        if self.closed:
            return
        self.state.queue_reliable(CT_DISCONNECT, CONTROL_CHANNEL, reserved=DISCONNECT_LOGIC)
        self.flush()
        self._drop()

    def _drop(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.server.sessions.pop(self.remote, None)
        self.session.on_closed()

    def handle(self, pkt: Packet) -> None:
        self.last_recv = time.monotonic()
        for cmd in pkt.commands:
            if cmd.type == CT_ACK:
                self.state.on_ack(cmd)
                continue
            if cmd.type == CT_DISCONNECT:
                log.debug("%s: client disconnect", self.remote)
                self._drop()
                return
            if cmd.reliable:
                self.state.queue_ack(cmd, pkt.sent_time)
                for c in self.state.receive_reliable(cmd):
                    self._execute(c)
                    if self.closed:
                        return
            else:
                self._execute(cmd)
                if self.closed:
                    return
        self.flush()

    def _execute(self, cmd: Command) -> None:
        if cmd.type == CT_CONNECT:
            if not self.verified:
                self.verified = True
                if len(cmd.payload) >= 4:
                    (mtu,) = struct.unpack_from(">h", cmd.payload, 2)
                    if 500 <= mtu <= 1500:
                        self.state.mtu = min(mtu, self.server.mtu)
                payload = struct.pack(">h", self.peer_id) + bytes(30)
                self.state.queue_reliable(CT_VERIFYCONNECT, CONTROL_CHANNEL, payload)
        elif cmd.type in (CT_SENDRELIABLE, CT_SENDUNRELIABLE):
            self.session.on_message(cmd.payload, cmd.type == CT_SENDRELIABLE, cmd.channel)
        elif cmd.type == CT_SENDFRAGMENT:
            data = self.state.assemble(cmd)
            if data is not None:
                self.session.on_message(data, True, cmd.channel)

    def _schedule_flush(self) -> None:
        if not self._flush_scheduled:
            self._flush_scheduled = True
            asyncio.get_running_loop().call_soon(self.flush)

    def flush(self) -> None:
        self._flush_scheduled = False
        for group in self.state.take_datagrams():
            self.server.sendto(build_datagram(self.peer_id, server_time(), self.challenge, group,
                                              self.state.crc), self.remote)

    def tick(self, now: float) -> None:
        if now - self.last_recv > self.server.disconnect_timeout:
            log.info("%s: timed out", self.remote)
            self._drop()
            return
        resend, worst = self.state.due_resends(now)
        if worst > self.server.max_resends:
            log.info("%s: too many resends", self.remote)
            self._drop()
            return
        if resend:
            self.state.outq[:0] = resend
            self.flush()


class UdpServer(asyncio.DatagramProtocol):
    def __init__(self, app: Application, envelope: Envelope, mtu: int = 1200,
                 disconnect_timeout: float = 10.0, max_resends: int = 10, tick: float = 0.05):
        self.app = app
        self.envelope = envelope
        self.mtu = mtu
        self.disconnect_timeout = disconnect_timeout
        self.max_resends = max_resends
        self.tick_interval = tick
        self.sessions: dict[tuple, EnetSession] = {}
        self.t: asyncio.DatagramTransport | None = None
        self._next_peer_id = 1
        self._ticker: asyncio.Task | None = None

    def connection_made(self, transport) -> None:
        self.t = transport
        self._ticker = asyncio.get_running_loop().create_task(self._tick_loop())

    def connection_lost(self, exc) -> None:
        if self._ticker:
            self._ticker.cancel()
        for s in list(self.sessions.values()):
            s._drop()

    def sendto(self, data: bytes, addr: tuple) -> None:
        if self.t is not None:
            self.t.sendto(data, addr)

    def datagram_received(self, data: bytes, addr: tuple) -> None:
        try:
            pkt = parse_packet(data)
        except ValueError as e:
            log.debug("%s: bad datagram: %s", addr, e)
            return
        s = self.sessions.get(addr)
        if s is None:
            if not any(c.type == CT_CONNECT for c in pkt.commands):
                return
            s = EnetSession(self, addr, self._alloc_peer_id(), pkt.challenge, pkt.crc)
            self.sessions[addr] = s
            log.debug("%s: new udp session peer_id=%s", addr, s.peer_id)
        elif pkt.challenge != s.challenge:
            if any(c.type == CT_CONNECT for c in pkt.commands):
                s._drop()
                self.datagram_received(data, addr)
            return
        s.handle(pkt)

    def _alloc_peer_id(self) -> int:
        pid = self._next_peer_id
        self._next_peer_id = self._next_peer_id % 32000 + 1
        return pid

    async def _tick_loop(self) -> None:
        while True:
            await asyncio.sleep(self.tick_interval)
            now = time.monotonic()
            for s in list(self.sessions.values()):
                s.tick(now)


async def serve_udp(host: str, port: int, app: Application, envelope: Envelope, **kw) -> tuple:
    loop = asyncio.get_running_loop()
    transport, proto = await loop.create_datagram_endpoint(
        lambda: UdpServer(app, envelope, **kw), local_addr=(host, port))
    log.info("%s listening on udp %s:%s", app.role, host, port)
    return transport, proto
