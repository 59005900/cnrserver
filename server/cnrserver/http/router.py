from __future__ import annotations

import inspect
from typing import Awaitable, Callable

from .. import proto
from .server import Request, Response

Handler = Callable[[Request], "Response | Awaitable[Response]"]

RIOVOX_WEB_REQUEST = "riovox.protocol.componentset.client.RiovoxWebRequest"


class Router:
    def __init__(self) -> None:
        self._exact: dict[tuple[str, str], tuple[str, Handler]] = {}
        self._prefix: list[tuple[str, str, str, Handler]] = []
        self._envelope: dict[str, dict[str, tuple[str, Handler]]] = {}

    def add(self, method: str, path: str, handler: Handler, name: str = "") -> None:
        self._exact[(method.upper(), path.lower())] = (name or path, handler)

    def add_prefix(self, method: str, prefix: str, handler: Handler, name: str = "") -> None:
        self._prefix.append((method.upper(), prefix.lower(), name or prefix, handler))
        self._prefix.sort(key=lambda r: -len(r[1]))

    def add_envelope(self, path: str, any_type: str, handler: Handler, name: str = "") -> None:
        self._envelope.setdefault(path.lower(), {})[any_type] = (name or any_type, handler)

    def routes(self) -> list[str]:
        out = [f"{m} {p}" for (m, p) in self._exact]
        out += [f"{m} {p}*" for (m, p, _, _) in self._prefix]
        out += [f"POST {p} <{t}>" for p, types in self._envelope.items() for t in types]
        return sorted(out)

    def _match(self, req: Request) -> tuple[str, Handler] | None:
        path = req.path.lower()
        if req.method == "POST" and path in self._envelope:
            try:
                env = proto.message(RIOVOX_WEB_REQUEST).FromString(req.body)
                hit = self._envelope[path].get(proto.any_type_name(env.request))
            except Exception:
                hit = None
            if hit:
                req.state["envelope"] = env
                return hit
        hit = self._exact.get((req.method, path))
        if hit:
            return hit
        for method, prefix, name, handler in self._prefix:
            if req.method == method and path.startswith(prefix):
                return name, handler
        return None

    async def dispatch(self, req: Request) -> Response:
        hit = self._match(req)
        if hit is None:
            known = any(p == req.path.lower() for (_, p) in self._exact)
            return Response.text(405 if known else 404, f"no route for {req.method} {req.path}")
        name, handler = hit
        req.state["route"] = name
        result = handler(req)
        if inspect.isawaitable(result):
            result = await result
        return result
