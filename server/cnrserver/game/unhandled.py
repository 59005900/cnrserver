from __future__ import annotations

import logging

log = logging.getLogger("cnrserver.game.unhandled")


def register(registry, game) -> None:
    def fallback(entity, method: str, args: list) -> None:
        log.warning("UNHANDLED %s(%s).%s%r", entity.type_name, entity.data.get("avatar_id", entity.id), method,
                    tuple(a if not isinstance(a, (bytes, bytearray)) else f"<{len(a)} bytes>" for a in args),
                    extra={"avatar_id": entity.data.get("avatar_id")})

    registry.fallback = fallback
