from __future__ import annotations

from dataclasses import dataclass

from .protocol16 import (EventData, OperationRequest, OperationResponse, Protocol16,
                         ProtocolError, Reader)

MAGIC = 0xF3
MSG_INIT = 0
MSG_INIT_RESPONSE = 1
MSG_OPERATION = 2
MSG_OPERATION_RESPONSE = 3
MSG_EVENT = 4
MSG_INTERNAL_OPERATION_REQUEST = 6
MSG_INTERNAL_OPERATION_RESPONSE = 7
MSG_MESSAGE = 8
MSG_RAW_MESSAGE = 9

INIT_RESPONSE = bytes([MAGIC, MSG_INIT_RESPONSE, 0])


@dataclass
class InitRequest:
    raw: bytes
    app_id: str
    version_bytes: bytes
    ipv6: bool
    custom: bytes

    @classmethod
    def parse(cls, data: bytes) -> "InitRequest":
        if len(data) < 41 or data[0] != MAGIC or (data[1] & 0x7F) != MSG_INIT:
            raise ProtocolError("not an Init message")
        app = data[9:41].split(b"\x00", 1)[0].decode("ascii", errors="replace")
        return cls(bytes(data), app, bytes(data[2:9]), bool(data[5] & 0x80), bytes(data[41:]))


@dataclass
class Message:
    type: int
    body: object


class Envelope:
    def __init__(self, codec: Protocol16 | None = None):
        self.codec = codec or Protocol16()

    def decode(self, data: bytes) -> Message:
        if len(data) < 2 or data[0] != MAGIC:
            raise ProtocolError(f"bad magic {data[:1].hex()}")
        mtype = data[1]
        if mtype & 0x80:
            raise ProtocolError("encrypted message without a negotiated key")
        if mtype == MSG_INIT:
            return Message(mtype, InitRequest.parse(data))
        if mtype == MSG_INIT_RESPONSE:
            return Message(mtype, None)
        r = Reader(data, 2)
        if mtype in (MSG_OPERATION, MSG_INTERNAL_OPERATION_REQUEST):
            return Message(mtype, self.codec.read_operation_request(r))
        if mtype in (MSG_OPERATION_RESPONSE, MSG_INTERNAL_OPERATION_RESPONSE):
            return Message(mtype, self.codec.read_operation_response(r))
        if mtype == MSG_EVENT:
            return Message(mtype, self.codec.read_event(r))
        raise ProtocolError(f"unsupported message type {mtype}")

    def encode_request(self, req: OperationRequest, internal: bool = False) -> bytes:
        out = bytearray([MAGIC, MSG_INTERNAL_OPERATION_REQUEST if internal else MSG_OPERATION])
        self.codec.write_operation_request(out, req)
        return bytes(out)

    def encode_response(self, resp: OperationResponse, internal: bool = False) -> bytes:
        out = bytearray([MAGIC, MSG_INTERNAL_OPERATION_RESPONSE if internal else MSG_OPERATION_RESPONSE])
        self.codec.write_operation_response(out, resp)
        return bytes(out)

    def encode_event(self, ev: EventData) -> bytes:
        out = bytearray([MAGIC, MSG_EVENT])
        self.codec.write_event(out, ev)
        return bytes(out)


def build_init(app_id: str = "LoadBalancing", version: bytes = bytes([1, 6, 1, 4, 1, 1, 0])) -> bytes:
    b = bytearray(41)
    b[0] = MAGIC
    b[1] = MSG_INIT
    b[2:9] = version[:7].ljust(7, b"\x00")
    app = app_id.encode("ascii")[:32]
    b[9:9 + len(app)] = app
    return bytes(b)
