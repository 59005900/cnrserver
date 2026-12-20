from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Callable

from .. import proto
from ..core.storage import SessionRecord, Storage
from .config import HttpConfig
from .server import Request, Response

log = logging.getLogger("cnrserver.http")


def tag_request(req: Request, account_id=None, avatar_id=None) -> None:
    for key, value in (("account_id", account_id), ("avatar_id", avatar_id)):
        if isinstance(value, int) and not isinstance(value, bool) and 0 < value < 2 ** 63:
            req.state[key] = value

RIOVOX_WEB_REQUEST = "riovox.protocol.componentset.client.RiovoxWebRequest"
RIOVOX_WEB_RESPONSE = "riovox.protocol.componentset.client.RiovoxWebResponse"

SUCCESS, INTERNAL_ERROR, NETWORK_ERROR, PARAMETER_ERROR, SERVER_ERROR, TOKEN_INVALID = range(6)


class TokenInvalid(Exception):
    pass


@dataclass
class HttpContext:
    config: HttpConfig
    storage: Storage
    social_public: dict[str, Callable] = field(default_factory=dict)
    social_guild: dict[str, Callable] = field(default_factory=dict)
    social_friend: dict[str, Callable] = field(default_factory=dict)
    message: dict[str, Callable] = field(default_factory=dict)
    game: object | None = None

    def session(self, token: str) -> SessionRecord:
        s = self.storage.resolve_session(token)
        if s is None:
            if self.config.strict_tokens:
                raise TokenInvalid(token)
            return SessionRecord(token=token, account_id=0)
        return s

    @staticmethod
    def avatar_id(s: SessionRecord) -> int:
        return s.avatar_id or s.account_id


def proto_response(msg) -> Response:
    return Response(200, msg.SerializeToString())


SubHandler = Callable[..., object]


def answer_oneof(request, response_cls, handlers: dict[str, SubHandler], *args):
    resp = response_cls()
    oneofs = request.DESCRIPTOR.oneofs
    which = request.WhichOneof(oneofs[0].name) if oneofs else None
    if which is None or which not in response_cls.DESCRIPTOR.fields_by_name:
        log.warning("unhandled %s (%s)", request.DESCRIPTOR.full_name, which)
        return resp, which
    fn = handlers.get(which)
    sub = fn(getattr(request, which), *args) if fn else None
    target = getattr(resp, which)
    if sub is None:
        target.SetInParent()
    else:
        target.CopyFrom(sub)
    return resp, which


def riovox_service(ctx: HttpContext, response_type: str, handlers: dict[str, SubHandler]):
    resp_cls = proto.message(RIOVOX_WEB_RESPONSE)
    sub_resp_cls = proto.message(response_type)

    def handle(req):
        env = req.state.get("envelope")
        if env is None:
            try:
                env = proto.message(RIOVOX_WEB_REQUEST).FromString(req.body)
            except Exception:
                return proto_response(resp_cls(errorCode=PARAMETER_ERROR))
        try:
            session = ctx.session(env.token)
        except TokenInvalid:
            return proto_response(resp_cls(errorCode=TOKEN_INVALID))
        tag_request(req, session.account_id, ctx.avatar_id(session))
        sub_req = proto.unpack_any(env.request)
        if sub_req is None:
            return proto_response(resp_cls(errorCode=PARAMETER_ERROR))
        sub_resp, which = answer_oneof(sub_req, sub_resp_cls, handlers, session, ctx)
        req.state["route"] = f"{req.state.get('route', '')}:{which}"
        return proto_response(resp_cls(errorCode=SUCCESS, response=proto.pack_any(sub_resp)))

    return handle
