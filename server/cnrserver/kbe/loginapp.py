from __future__ import annotations

import logging

from . import protocol as P
from .accounts import AcceptAll, Authenticator, PendingLogins
from .service import BaseService, KBEContext

log = logging.getLogger("cnrserver.kbe.loginapp")


class LoginApp(BaseService):
    name = "loginapp"
    component_type = P.LOGINAPP_TYPE

    def __init__(self, ctx: KBEContext, pending: PendingLogins, auth: Authenticator | None = None) -> None:
        super().__init__(ctx)
        self.pending = pending
        self.auth = auth or AcceptAll()

    def handle_Loginapp_hello(self, ch, body: bytes) -> None:
        self._hello(ch, body)

    def handle_Loginapp_importClientMessages(self, ch, body: bytes) -> None:
        ch.send("Client_onImportClientMessages", self.ctx.loginapp_import)

    def handle_Loginapp_importServerErrorsDescr(self, ch, body: bytes) -> None:
        ch.send("Client_onImportServerErrorsDescr", self.ctx.errors_descr)

    def handle_Loginapp_onClientActiveTick(self, ch, body: bytes) -> None:
        self._tick(ch, body)

    def handle_Loginapp_reqClose(self, ch, body: bytes) -> None:
        ch.close()

    async def handle_Loginapp_login(self, ch, body: bytes) -> None:
        req = P.parse_login(body)
        log.info("loginapp %s: login account=%r client_type=%s datas=%d bytes", ch.peer, req.account,
                 P.CLIENT_TYPES.get(req.client_type, req.client_type), len(req.datas))
        result = await self.auth.authenticate(req)
        if not result.ok:
            ch.send("Client_onLoginFailed", P.build_login_failed(result.error_code, result.datas))
            return
        self.pending.grant(result.account, req.password, req.datas)
        cfg = self.ctx.config
        ch.send("Client_onLoginSuccessfully",
                P.build_login_successfully(result.account, cfg.public_host, cfg.baseapp_port, result.datas))

    def handle_Loginapp_reqCreateAccount(self, ch, body: bytes) -> None:
        ch.send("Client_onCreateAccountResult", P.build_login_failed(0))
