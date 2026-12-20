from __future__ import annotations

from .. import proto
from .context import HttpContext, TokenInvalid, proto_response, tag_request

V = "voxpay_web_proto."


def register(router, ctx: HttpContext) -> None:
    req_cls = proto.message(V + "WebRequest")
    resp_cls = proto.message(V + "WebResponse")
    order_error = proto.enum_value(V + "WebResponse.ErrorCode", "PLATFORM_INVALID")

    def handle(req):
        msg = req_cls.FromString(req.body)
        try:
            session = ctx.session(msg.token)
        except TokenInvalid:
            session = None
        if session is not None:
            tag_request(req, session.account_id, ctx.avatar_id(session))
        which = msg.WhichOneof("SubRequest")
        resp = resp_cls()
        # Reject purchases but acknowledge status checks so the client stops retrying.
        if which == "generateOrder":
            resp.errorCode = order_error
        elif which == "getIapCount" and ctx.config.pay.get("treat_as_purchaser", True):
            # Mark the first purchase complete to hide ads and the Hero Rifle offer.
            resp.getIapCount.count = 1
            resp.getIapCount.hasFirstRecharged = True
        elif which in resp_cls.DESCRIPTOR.fields_by_name:
            getattr(resp, which).SetInParent()
        else:
            resp.errorCode = 3
        req.state["route"] += f":{which}"
        return proto_response(resp)

    for path in ("/ProcessPayment", "/GetIAPCount", "/UploadIAPAvatar"):
        router.add("POST", path, handle, "pay" + path)
