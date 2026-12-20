from __future__ import annotations

import logging

from .codes import Err, Op, P
from .peer import Application, ServerPeer
from .protocol16 import OperationRequest, OperationResponse, StringArray

log = logging.getLogger("photon.nameserver")


class NameServerApp(Application):
    role = "nameserver"

    def __init__(self, world):
        self.world = world

    def on_operation(self, peer: ServerPeer, req: OperationRequest, reliable: bool, channel: int) -> None:
        p = req.params
        if req.code in (Op.AUTHENTICATE, Op.AUTHENTICATE_ONCE):
            if not self.world.app_allowed(p.get(P.APPLICATION_ID), p.get(P.APP_VERSION)):
                peer.send_response(OperationResponse(req.code, Err.INVALID_AUTHENTICATION, "unknown app"))
                return
            user = p.get(P.USER_ID) or self.world.new_user_id()
            peer.user_id = user
            transport = peer.transport
            if req.code == Op.AUTHENTICATE_ONCE and p.get(P.EXPECTED_PROTOCOL) is not None:
                transport = "udp" if int(p[P.EXPECTED_PROTOCOL]) == 0 else "tcp"
            params = {P.ADDRESS: self.world.address("master", transport),
                      P.SECRET: self.world.issue_token(user), P.USER_ID: user}
            peer.send_response(OperationResponse(req.code, 0, None, params))
        elif req.code == Op.GET_REGIONS:
            regions = self.world.config.get_path("nameserver.regions", ["eu"])
            addr = self.world.address("master", peer.transport)
            peer.send_response(OperationResponse(req.code, 0, None, {
                P.REGION: StringArray(regions), P.ADDRESS: StringArray([addr] * len(regions))}))
        else:
            peer.send_response(OperationResponse(req.code, Err.INVALID_OPERATION, "not supported on name server"))
