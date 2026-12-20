from __future__ import annotations

import itertools
import logging
import time
from abc import ABC, abstractmethod
from typing import Any

from . import codes
from .envelope import (INIT_RESPONSE, MSG_INIT, MSG_INTERNAL_OPERATION_REQUEST, MSG_OPERATION,
                       MSG_OPERATION_RESPONSE, MSG_EVENT,
                       Envelope, InitRequest)
from .payload import PayloadCipher
from .protocol16 import EventData, OperationRequest, OperationResponse, ProtocolError

log = logging.getLogger("photon.peer")
_t0 = time.monotonic()
_ids = itertools.count(1)


def server_time() -> int:
    ms = int((time.monotonic() - _t0) * 1000) & 0xFFFFFFFF
    return ms - 0x100000000 if ms >= 0x80000000 else ms


class Connection(ABC):
    transport: str = "?"
    remote: tuple = ("?", 0)

    @abstractmethod
    def send_message(self, data: bytes, reliable: bool = True, channel: int = 0) -> None:
        pass

    @abstractmethod
    def close(self, reason: str = "") -> None:
        pass


class Application(ABC):
    role = "app"

    def on_connect(self, peer: "ServerPeer") -> None:
        pass

    @abstractmethod
    def on_operation(self, peer: "ServerPeer", req: OperationRequest, reliable: bool, channel: int) -> None:
        ...

    def on_disconnect(self, peer: "ServerPeer") -> None:
        pass


class ServerPeer:
    def __init__(self, conn: Connection, envelope: Envelope):
        self.id = next(_ids)
        self.conn = conn
        self.envelope = envelope
        self.init: InitRequest | None = None
        self.connected = True
        self.cipher: PayloadCipher | None = None
        self.user_id: str | None = None
        self.nick_name: str | None = None
        self.authenticated = False
        self.data: dict[str, Any] = {}

    @property
    def transport(self) -> str:
        return self.conn.transport

    def send_response(self, resp: OperationResponse, channel: int = 0) -> None:
        log.debug("-> %s resp op=%s rc=%s %s", self, resp.code, resp.return_code,
                  list(resp.params) if resp.code in (codes.Op.AUTHENTICATE, codes.Op.AUTHENTICATE_ONCE) else resp.params)
        self.send_raw(self.envelope.encode_response(resp), True, channel)

    def send_event(self, ev: EventData, reliable: bool = True, channel: int = 0) -> None:
        log.debug("-> %s event %s %s", self, ev.code, ev.params)
        self.send_raw(self.envelope.encode_event(ev), reliable, channel)

    def send_raw(self, data: bytes, reliable: bool = True, channel: int = 0) -> None:
        if self.connected:
            if self.cipher and data[1] in (MSG_OPERATION_RESPONSE, MSG_EVENT):
                data = self.cipher.encrypt(data)
            self.conn.send_message(data, reliable, channel)

    def disconnect(self, reason: str = "") -> None:
        if self.connected:
            self.conn.close(reason)

    def __repr__(self) -> str:
        return f"<peer {self.id} {self.transport} {self.conn.remote[0]}:{self.conn.remote[1]} user={self.user_id}>"


class PeerSession:
    def __init__(self, conn: Connection, app: Application, envelope: Envelope):
        self.app = app
        self.envelope = envelope
        self.peer = ServerPeer(conn, envelope)
        self.closed = False

    def on_message(self, data: bytes, reliable: bool = True, channel: int = 0) -> None:
        try:
            if self.peer.cipher and len(data) >= 2 and data[1] & 0x80:
                data = self.peer.cipher.decrypt(data)
            msg = self.envelope.decode(data)
        except ProtocolError as e:
            log.warning("%s: undecodable message (%s)", self.peer, e)
            return
        if msg.type == MSG_INIT:
            if self.peer.init is None:
                self.peer.init = msg.body
                log.info("%s connected to %s (app %s)", self.peer, self.app.role, msg.body.app_id)
                self.peer.send_raw(INIT_RESPONSE, True, 0)
                self.app.on_connect(self.peer)
            return
        if self.peer.init is None:
            log.warning("%s: message before Init ignored", self.peer)
            return
        if msg.type == MSG_INTERNAL_OPERATION_REQUEST:
            self._internal(msg.body, channel)
            return
        if msg.type != MSG_OPERATION:
            log.debug("%s: ignoring message type %s", self.peer, msg.type)
            return
        req: OperationRequest = msg.body
        log.debug("<- %s op %s %s", self.peer, req.code,
                  list(req.params) if req.code in (codes.Op.AUTHENTICATE, codes.Op.AUTHENTICATE_ONCE) else req.params)
        try:
            self.app.on_operation(self.peer, req, reliable, channel)
        except Exception:
            log.exception("%s: op %s failed", self.peer, req.code)
            self.peer.send_response(OperationResponse(req.code, codes.Err.INTERNAL_SERVER_ERROR,
                                                      "internal server error"), channel)

    def _internal(self, req: OperationRequest, channel: int = 0) -> None:
        if req.code == codes.INTERNAL_OP_INIT_ENCRYPTION:
            try:
                public, cipher = PayloadCipher.accept(req.params.get(1))
            except ProtocolError:
                response = OperationResponse(req.code, codes.Err.INVALID_OPERATION, "invalid public key")
            else:
                self.peer.cipher = cipher
                response = OperationResponse(req.code, params={1: public})
                log.info("%s: negotiated Photon payload encryption", self.peer)
            self.peer.send_raw(self.envelope.encode_response(response, internal=True), True, channel)
        elif req.code == codes.INTERNAL_OP_PING:
            params = {1: req.params.get(1, 0), 2: server_time()}
            self.peer.send_raw(self.envelope.encode_response(
                OperationResponse(codes.INTERNAL_OP_PING, 0, None, params), internal=True), True, channel)
        else:
            log.debug("%s: unsupported internal op %s", self.peer, req.code)

    def on_closed(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.peer.connected = False
        if self.peer.init is not None:
            try:
                self.app.on_disconnect(self.peer)
            except Exception:
                log.exception("%s: on_disconnect failed", self.peer)
        log.info("%s disconnected from %s", self.peer, self.app.role)
