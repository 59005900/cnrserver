from __future__ import annotations

from .context import HttpContext, riovox_service

S = "riovox.protocol.social.client."

PATHS = {
    "/friend/process": "Friend",
    "/public/process": "Public",
    "/guild/process": "Guild",
}

HANDLERS: dict[str, dict] = {"Friend": {}, "Public": {}, "Guild": {}}


def register(router, ctx: HttpContext) -> None:
    services = {"Public": ctx.social_public, "Guild": ctx.social_guild, "Friend": ctx.social_friend}
    for path, kind in PATHS.items():
        handlers = services[kind]
        handlers.update(HANDLERS[kind])
        router.add("POST", path, riovox_service(ctx, f"{S}{kind}SubResponse", handlers), "social" + path)
