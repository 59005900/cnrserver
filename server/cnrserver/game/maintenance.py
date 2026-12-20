from __future__ import annotations

import logging

from . import chat

log = logging.getLogger(__name__)
WARNINGS = (10, 5, 1)  # minutes before the start at which the client shows its bubble


def pending(game) -> dict | None:
    plan = getattr(game, "maintenance", None)
    return plan if plan and plan["startTime"] > game.now() else None


def _broadcast(game, note) -> int:
    for entity in list(game.online.values()):
        chat.notify(entity, [note])
    return len(game.online)


def schedule(game, start: int, minutes: int) -> int:
    """Warn every online player, and everyone who signs in before `start`; returns the online count."""
    game.maintenance = {"startTime": int(start), "durationMins": int(minutes)}
    log.info("maintenance warning sent: starts at %d for %d minutes", start, minutes)
    return _broadcast(game, {"config": {"serverMaintain": game.maintenance}})


def cancel(game) -> int:
    game.maintenance = None
    return _broadcast(game, {"config": {"removeConfig": {"configKey": "ServerMaintain"}}})


def register(registry, game) -> None:
    game.maintenance = None

    @registry.on_created("Avatar")
    def warn(entity):
        plan = pending(game)
        if plan:
            chat.notify(entity, [{"config": {"serverMaintain": plan}}])
