from __future__ import annotations

import inspect
import logging
from collections import defaultdict
from typing import Any, Awaitable, Callable

log = logging.getLogger("cnrserver.kbe.dispatch")

Handler = Callable[..., Any | Awaitable[Any]]


class Registry:
    def __init__(self) -> None:
        self.methods: dict[tuple[str, str], Handler] = {}
        self.created: dict[str, list[Handler]] = defaultdict(list)
        self.prepare: dict[str, list[Handler]] = defaultdict(list)
        self.destroyed: dict[str, list[Handler]] = defaultdict(list)
        self.fallback: Handler | None = None

    def req(self, entity_type: str, method: str | None = None) -> Callable[[Handler], Handler]:
        def deco(fn: Handler) -> Handler:
            key = (entity_type, method or fn.__name__)
            if key in self.methods:
                raise ValueError(f"handler for {key[0]}.{key[1]} already registered "
                                 f"({self.methods[key].__module__})")
            self.methods[key] = fn
            return fn

        return deco

    def on_created(self, entity_type: str) -> Callable[[Handler], Handler]:
        def deco(fn: Handler) -> Handler:
            self.created[entity_type].append(fn)
            return fn
        return deco

    def on_prepare(self, entity_type: str) -> Callable[[Handler], Handler]:
        """Runs before the first property update, so loaded values replace the defaults without a client update."""
        def deco(fn: Handler) -> Handler:
            self.prepare[entity_type].append(fn)
            return fn
        return deco

    def on_destroyed(self, entity_type: str) -> Callable[[Handler], Handler]:
        def deco(fn: Handler) -> Handler:
            self.destroyed[entity_type].append(fn)
            return fn
        return deco

    def replace(self, entity_type: str, method: str, fn: Handler) -> None:
        self.methods[(entity_type, method)] = fn

    async def call(self, entity, method: str, args: list[Any]) -> Any:
        fn = self.methods.get((entity.type_name, method))
        if fn is None:
            if self.fallback is not None:
                return await _maybe_await(self.fallback(entity, method, args))
            data = getattr(entity, "data", None) or {}
            log.warning("no handler for %s.%s%r", entity.type_name, method, tuple(args),
                        extra={"avatar_id": data.get("avatar_id"), "account_id": data.get("account_id")})
            return None
        return await _maybe_await(fn(entity, *args))

    async def fire_prepare(self, entity) -> None:
        for fn in self.prepare.get(entity.type_name, ()):
            await _maybe_await(fn(entity))

    async def fire_created(self, entity) -> None:
        for fn in self.created.get(entity.type_name, ()):
            await _maybe_await(fn(entity))

    async def fire_destroyed(self, entity) -> None:
        for fn in self.destroyed.get(entity.type_name, ()):
            await _maybe_await(fn(entity))


async def _maybe_await(value):
    if inspect.isawaitable(value):
        return await value
    return value


default_registry = Registry()


def avatar_req(method: str | None = None) -> Callable[[Handler], Handler]:
    return default_registry.req("Avatar", method)


def avatar_created(fn: Handler) -> Handler:
    return default_registry.on_created("Avatar")(fn)


def avatar_destroyed(fn: Handler) -> Handler:
    return default_registry.on_destroyed("Avatar")(fn)
