from __future__ import annotations

import logging

from .. import proto
from .context import HttpContext, riovox_service

log = logging.getLogger("cnrserver.http.data")
D = "riovox.protocol.data.client."


def switch(sub, session, ctx: HttpContext):
    res = proto.message(D + "SwitchResponse")()
    for name, state in ctx.config.data.get("switches", {}).items():
        res.states[name] = bool(state)
    return res


def punch(sub, session, ctx: HttpContext):
    for pkg in sub.packages:
        log.debug("punch %s %s", pkg.name, {k: v.WhichOneof("Item") and getattr(v, v.WhichOneof("Item"))
                                             for k, v in pkg.items.items()})
    return proto.message(D + "PunchResponse")(isSuccess=True)


def register(router, ctx: HttpContext) -> None:
    router.add_envelope("/Process", D + "SubRequest",
                        riovox_service(ctx, D + "SubResponse", {"switch": switch, "punch": punch}), "data")
