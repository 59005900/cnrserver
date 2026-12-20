from __future__ import annotations

from .. import proto
from .context import HttpContext, riovox_service

M = "riovox.protocol.message.client."


def get_messages(sub, session, ctx):
    return proto.message(M + "GetMessagesResponse")(hasMoreData=False, nextCursorId=0)


def clear_messages(sub, session, ctx):
    return proto.message(M + "ClearMessagesResponse")(isSuccess=True)


HANDLERS = {
    "getUnReadMessageCount": None,
    "getMessages": get_messages,
    "readMessage": None,
    "takeAllRewards": None,
    "clearMessages": clear_messages,
}


def register(router, ctx: HttpContext) -> None:
    for name, fn in HANDLERS.items():
        if fn is not None:
            ctx.message.setdefault(name, fn)
    router.add_envelope("/Process", M + "SubRequest", riovox_service(ctx, M + "SubResponse", ctx.message), "message")
