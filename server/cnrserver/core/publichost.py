"""Resolve public_host to IPv4 because the client rewrites Photon hostnames."""
from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
from typing import Callable

log = logging.getLogger(__name__)
REFRESH_SECONDS = 60


def is_ip(host: str) -> bool:
    try:
        ipaddress.IPv4Address(host)
        return True
    except ValueError:
        return False


def is_loopback(host: str) -> bool:
    return host == "localhost" or (is_ip(host) and ipaddress.IPv4Address(host).is_loopback)


def lookup(host: str) -> str:
    """The first IPv4 address of `host`; raises OSError if it has none."""
    if is_ip(host):
        return host
    infos = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
    if not infos:
        raise OSError(f"{host} has no IPv4 address")
    return infos[0][4][0]


class PublicHost:
    def __init__(self, name: str):
        self.name = name
        self.dynamic = not is_ip(name)
        try:
            self.ip = lookup(name)
        except OSError as exc:
            raise ValueError(f"public_host {name!r} could not be looked up: {exc}. "
                             "Use the server's IPv4 address or a DNS name that resolves to one.") from exc
        if self.dynamic:
            log.info("public_host %s resolves to %s", name, self.ip)
        self.listeners: list[Callable[[str], None]] = []
        self.failing = False

    def describe(self) -> str:
        return f"{self.name} ({self.ip})" if self.dynamic else self.ip

    async def refresh(self) -> None:
        loop = asyncio.get_running_loop()
        try:
            infos = await loop.getaddrinfo(self.name, None, family=socket.AF_INET, type=socket.SOCK_STREAM)
            ip = infos[0][4][0]
        except (OSError, IndexError) as exc:
            if not self.failing:
                log.warning("public_host %s could not be looked up (%s); still advertising %s", self.name, exc, self.ip)
            self.failing = True
            return
        self.failing = False
        if ip != self.ip:
            log.info("public_host %s changed from %s to %s", self.name, self.ip, ip)
            self.ip = ip
            for listener in self.listeners:
                listener(ip)

    def start(self, loop: asyncio.AbstractEventLoop) -> Callable[[], None]:
        """Keep a DNS name current; returns a closer. Does nothing for a numeric address."""
        if not self.dynamic:
            return lambda: None

        async def run():
            while True:
                await asyncio.sleep(REFRESH_SECONDS)
                await self.refresh()

        task = loop.create_task(run())
        return task.cancel
