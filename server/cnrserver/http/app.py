from __future__ import annotations

from ..core.storage import SQLiteStorage, Storage
from . import account, data, front, message, pay, push, social, ugc
from .config import HttpConfig
from .context import HttpContext
from .router import Router
from .server import HttpServer

SERVICES = [front, account, data, message, push, social, ugc, pay]


def build(config: HttpConfig, storage: Storage | None = None, services=SERVICES) -> tuple[HttpServer, HttpContext]:
    ctx = HttpContext(config, storage if storage is not None else SQLiteStorage(config.storage_path))
    router = Router()
    for svc in services:
        svc.register(router, ctx)
    server = HttpServer(router, config.bind_host, config.ports, config.log_requests)
    return server, ctx
