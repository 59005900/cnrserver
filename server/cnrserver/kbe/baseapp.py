from __future__ import annotations

import logging
import secrets

from . import protocol as P
from .accounts import PendingLogins
from .dispatch import Registry, default_registry
from .entity import Entity
from .service import BaseService, KBEContext

log = logging.getLogger("cnrserver.kbe.baseapp")

CLIENT_BUFFER_MAX = 1460 * 4


class BaseApp(BaseService):
    name = "baseapp"
    component_type = P.BASEAPP_TYPE

    def __init__(self, ctx: KBEContext, pending: PendingLogins, registry: Registry | None = None) -> None:
        super().__init__(ctx)
        self.pending = pending
        self.registry = registry or default_registry
        self.entities: dict[int, Entity] = {}
        self.by_account: dict[str, Entity] = {}
        self._next_id = ctx.config.first_entity_id

    def handle_Baseapp_hello(self, ch, body: bytes) -> None:
        self._hello(ch, body)

    def handle_Baseapp_importClientMessages(self, ch, body: bytes) -> None:
        ch.send("Client_onImportClientMessages", self.ctx.baseapp_import)

    def handle_Baseapp_importClientEntityDef(self, ch, body: bytes) -> None:
        ch.send("Client_onImportClientEntityDef", self.ctx.entitydef_payload)

    def handle_Baseapp_onClientActiveTick(self, ch, body: bytes) -> None:
        self._tick(ch, body)

    def handle_Baseapp_reqClose(self, ch, body: bytes) -> None:
        ch.close()

    async def handle_Baseapp_loginBaseapp(self, ch, body: bytes) -> None:
        account, password = P.parse_login_baseapp(body)
        cfg = self.ctx.config
        grant = self.pending.redeem(account, password)
        if cfg.require_loginapp and grant is None:
            log.warning("baseapp %s: loginBaseapp for %r without a loginapp grant", ch.peer, account)
            ch.send("Client_onLoginBaseappFailed", P.build_uint16(self.ctx.error_id("SERVER_ERR_ILLEGAL_LOGIN")))
            return

        old = self.by_account.get(account)
        if old is not None and old.online:
            old_ch = old.data.get("_channel")
            if old_ch is not None:
                old_ch.send("Client_onKicked", P.build_uint16(self.ctx.error_id("SERVER_ERR_ACCOUNT_LOGIN_ANOTHER")))
                old_ch.close()

        entity = old if old is not None else self._create_entity(account)
        if grant is not None:
            entity.data["login_datas"] = grant.datas
        await self._bind(ch, entity, first=old is None)

    def handle_Baseapp_reloginBaseapp(self, ch, body: bytes) -> None:
        account, _password, rnd_uuid, eid = P.parse_relogin_baseapp(body)
        entity = self.entities.get(eid)
        if entity is None or entity.account != account or entity.rnd_uuid != rnd_uuid:
            ch.send("Client_onReloginBaseappFailed",
                    P.build_uint16(self.ctx.error_id("SERVER_ERR_PROXY_DESTROYED")))
            return
        self._attach(ch, entity)
        ch.send("Client_onReloginBaseappSuccessfully", P.build_relogin_successfully(entity.rnd_uuid))

    async def handle_Base_onRemoteMethodCall(self, ch, body: bytes) -> None:
        await self._entity_call(ch, body, cell=False)

    async def handle_Baseapp_onRemoteCallCellMethodFromClient(self, ch, body: bytes) -> None:
        await self._entity_call(ch, body, cell=True)

    def handle_Baseapp_onUpdateDataFromClient(self, ch, body: bytes) -> None:
        pass

    async def _entity_call(self, ch, body: bytes, cell: bool) -> None:
        entity: Entity | None = ch.state.get("entity")
        if entity is None:
            log.warning("baseapp %s: entity call before login", ch.peer)
            return
        decode = entity.typedef.decode_cell_call if cell else entity.typedef.decode_base_call
        eid, method, args = decode(body)
        if eid != entity.id:
            log.warning("baseapp %s: call for entity %d, connection owns %d; ignored", ch.peer, eid, entity.id,
                        extra={"avatar_id": entity.data.get("avatar_id"), "account_id": entity.data.get("account_id")})
            return
        log.info("baseapp %s: %s(%d).%s%r", ch.peer, entity.type_name, eid, method.name, tuple(args),
                 extra={"avatar_id": entity.data.get("avatar_id"), "account_id": entity.data.get("account_id")})
        await self.registry.call(entity, method.name, args)

    def _create_entity(self, account: str) -> Entity:
        typedef = self.ctx.defs[self.ctx.config.proxy_entity_type]
        eid = self._next_id
        self._next_id += 1
        entity = Entity(eid, typedef, account, secrets.randbits(64))
        self.entities[eid] = entity
        self.by_account[account] = entity
        return entity

    def _attach(self, ch, entity: Entity) -> None:
        ch.state["entity"] = entity
        entity.data["_channel"] = ch
        entity.sender = ch.send

    async def _bind(self, ch, entity: Entity, first: bool) -> None:
        if first:
            await self.registry.fire_prepare(entity)
        self._attach(ch, entity)
        props = entity.initial_properties_body()
        proxies = P.build_created_proxies(entity.rnd_uuid, entity.id, entity.type_name)
        if self.ctx.config.props_before_proxies and props is not None:
            if len(props) + 4 > CLIENT_BUFFER_MAX:
                log.warning("baseapp: initial property update is %d bytes; the client buffers it in a "
                            "%d-byte stream and may fail", len(props), CLIENT_BUFFER_MAX)
            ch.send("Client_onUpdatePropertys", props)
            props = None
        ch.send("Client_onCreatedProxies", proxies)
        if props is not None:
            ch.send("Client_onUpdatePropertys", props)
        await self.registry.fire_created(entity)

    def on_disconnect(self, ch) -> None:
        entity: Entity | None = ch.state.get("entity")
        if entity is not None and entity.data.get("_channel") is ch:
            entity.sender = None
            entity.data.pop("_channel", None)
