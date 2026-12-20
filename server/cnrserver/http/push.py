from __future__ import annotations

from .. import proto
from .context import HttpContext, riovox_service

PU = "riovox.protocol.push.client."


def upload_device_token(sub, session, ctx):
    return proto.message(PU + "UploadDeviceTokenResponse")(isSuccess=True)


def register(router, ctx: HttpContext) -> None:
    router.add_envelope("/Process", PU + "SubRequest",
                        riovox_service(ctx, PU + "SubResponse", {"uploadDeviceToken": upload_device_token}), "push")
