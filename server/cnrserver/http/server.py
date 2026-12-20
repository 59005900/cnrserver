from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from ..core.connections import Connections
from ..core.logring import peer_ip

log = logging.getLogger("cnrserver.http")

MAX_BODY = 32 * 1024 * 1024
MAX_HEADER_LINE = 16 * 1024
IDLE_TIMEOUT = 60.0

REASONS = {200: "OK", 303: "See Other", 400: "Bad Request", 401: "Unauthorized", 403: "Forbidden",
           404: "Not Found", 405: "Method Not Allowed", 413: "Payload Too Large", 421: "Misdirected Request",
           500: "Internal Server Error"}


@dataclass
class Request:
    method: str
    path: str
    query: dict[str, list[str]]
    headers: dict[str, str]
    body: bytes
    peer: str = ""
    state: dict[str, Any] = field(default_factory=dict)


@dataclass
class Response:
    status: int = 200
    body: bytes = b""
    content_type: str = "application/octet-stream"
    headers: dict[str, str] = field(default_factory=dict)

    @classmethod
    def text(cls, status: int, text: str) -> "Response":
        return cls(status, text.encode(), "text/plain; charset=utf-8")


class BadRequest(Exception):
    pass


async def _read_line(reader: asyncio.StreamReader) -> bytes:
    line = await reader.readuntil(b"\n")
    if len(line) > MAX_HEADER_LINE:
        raise BadRequest("header line too long")
    return line.rstrip(b"\r\n")


async def read_request(reader: asyncio.StreamReader, peer: str = "", writer=None) -> Request | None:
    try:
        line = await _read_line(reader)
    except asyncio.IncompleteReadError:
        return None
    while line == b"":
        line = await _read_line(reader)
    try:
        method, target, _version = line.decode("latin-1").split(" ", 2)
    except ValueError:
        raise BadRequest(f"bad request line {line[:80]!r}") from None
    headers: dict[str, str] = {}
    while True:
        h = await _read_line(reader)
        if not h:
            break
        name, _, value = h.decode("latin-1").partition(":")
        headers[name.strip().lower()] = value.strip()
    if writer is not None and headers.get("expect", "").lower() == "100-continue":
        writer.write(b"HTTP/1.1 100 Continue\r\n\r\n")
        await writer.drain()
    if "chunked" in headers.get("transfer-encoding", "").lower():
        body = bytearray()
        while True:
            size = int((await _read_line(reader)).split(b";")[0], 16)
            if size == 0:
                while await _read_line(reader):
                    pass
                break
            body += await reader.readexactly(size)
            await _read_line(reader)
            if len(body) > MAX_BODY:
                raise BadRequest("body too large")
        body = bytes(body)
    else:
        length = int(headers.get("content-length", "0") or 0)
        if length > MAX_BODY:
            raise BadRequest("body too large")
        body = await reader.readexactly(length) if length else b""
    parts = urlsplit(target)
    req = Request(method.upper(), unquote(parts.path) or "/", parse_qs(parts.query), headers, body, peer)
    req.state["http_version"] = _version.strip()
    return req


def encode_response(resp: Response, keep_alive: bool) -> bytes:
    head = [f"HTTP/1.1 {resp.status} {REASONS.get(resp.status, 'Status')}",
            f"Content-Type: {resp.content_type}",
            f"Content-Length: {len(resp.body)}",
            f"Connection: {'keep-alive' if keep_alive else 'close'}"]
    head += [f"{k}: {v}" for k, v in resp.headers.items()]
    return ("\r\n".join(head) + "\r\n\r\n").encode("latin-1") + resp.body


class HttpServer:
    def __init__(self, router, host: str = "0.0.0.0", ports: list[int] | None = None,
                 log_requests: bool = True, *, player_traffic: bool = True) -> None:
        self.router = router
        self.host = host
        self.ports = list(ports or [8080])
        self.log_requests = log_requests
        self.player_traffic = player_traffic
        self._connections = Connections()
        self._servers: list[asyncio.base_events.Server] = []

    @property
    def bound_ports(self) -> list[int]:
        return [s.sockets[0].getsockname()[1] for s in self._servers]

    async def start(self) -> None:
        self._connections.closing = False
        for port in self.ports:
            srv = await asyncio.start_server(self._handle, self.host, port)
            self._servers.append(srv)
        log.info("http listening on %s ports %s", self.host, self.bound_ports)

    async def serve_forever(self) -> None:
        await self.start()
        await asyncio.gather(*(s.serve_forever() for s in self._servers))

    async def close(self) -> None:
        await self._connections.close(self._servers)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._connections.add(writer.transport)
        address = writer.get_extra_info("peername")
        peer = "%s:%s" % address[:2]
        try:
            while not self._connections.closing:
                try:
                    req = await asyncio.wait_for(read_request(reader, peer, writer), IDLE_TIMEOUT)
                except BadRequest as e:
                    writer.write(encode_response(Response.text(400, str(e)), False))
                    break
                if req is None:
                    break
                with peer_ip(address[0] if self.player_traffic else None):
                    try:
                        resp = await self.router.dispatch(req)
                    except Exception:
                        log.exception("http %s %s failed", req.method, req.path)
                        resp = Response.text(500, "internal error")
                    if self.log_requests:
                        extra = {k: req.state[k] for k in ("account_id", "avatar_id") if req.state.get(k)}
                        log.info("http %s %s %s -> %d (%d bytes in, %d out)%s", peer, req.method, req.path,
                                 resp.status, len(req.body), len(resp.body),
                                 f" [{req.state['route']}]" if "route" in req.state else "", extra=extra)
                conn = req.headers.get("connection", "").lower()
                keep = conn != "close" and (req.state.get("http_version") != "HTTP/1.0" or conn == "keep-alive")
                writer.write(encode_response(resp, keep))
                await writer.drain()
                if not keep:
                    break
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError,
                ConnectionError, ValueError):
            pass
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except ConnectionError:
                pass
            finally:
                self._connections.discard(writer.transport)
