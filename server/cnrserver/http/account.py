from __future__ import annotations

import asyncio
import logging
import time

from .. import proto
from ..core import bans, passwords
from ..core.storage import AccountRecord
from . import account_admin  # noqa: F401
from .context import HttpContext, proto_response, tag_request

log = logging.getLogger("cnrserver.http.account")

A = "riovox.protocol.account.client."
StateCode = {n: proto.enum_value("riovox.protocol.common.enum.StateCode", n) for n in (
    "Success", "Param_Error", "UserName_Password_Error", "Server_Error", "Account_Lock",
    "UserName_Exist", "Account_NotExist")}
VISITOR, RIOVOX = 0, 1

DEFAULTS = {
    "allow_guest_login": True,
    "visitor_auto_create": True,
    "allow_registration": True,
    "allow_binding": True,
    "allow_password_change": True,
    "disabled_code": "Server_Error",
    "retrieve_password_code": "Server_Error",
}


def setting(ctx: HttpContext, key: str):
    return ctx.config.account.get(key, DEFAULTS[key])


def code(ctx: HttpContext, key: str) -> int:
    return proto.enum_value("riovox.protocol.common.enum.StateCode", setting(ctx, key))


def policy(ctx: HttpContext) -> passwords.Policy:
    return passwords.Policy.from_config(ctx.config.account)


def account_message(rec: AccountRecord):
    msg = proto.message("riovox.protocol.common.client.Account")()
    msg.id = rec.id
    msg.idp = rec.idp
    msg.accountName = rec.account_name
    msg.email = rec.email
    msg.createTime = rec.create_time
    msg.lastLoginTime = rec.last_login_time
    msg.countryCode = rec.country_code
    msg.lastDeviceId = rec.device_id
    msg.platform = rec.platform
    msg.status = rec.status
    return msg


def authenticate(ctx: HttpContext, idp: int, name: str, password: str) -> tuple[AccountRecord | None, int]:
    rec = ctx.storage.find_account(idp, name) if name else None
    if rec is None:
        passwords.burn(password)
        return None, StateCode["Account_NotExist"]
    if not passwords.verify(rec.password, password):
        return None, StateCode["UserName_Password_Error"]
    return rec, 0


def login(ctx: HttpContext, req):
    res = proto.message(A + "LoginRes")()
    if not req.accountName or req.idp not in (VISITOR, RIOVOX):
        res.code = StateCode["Param_Error"]
        return res
    if req.idp == VISITOR and not setting(ctx, "allow_guest_login"):
        res.code = code(ctx, "disabled_code")
        return res
    if (req.idp == VISITOR and req.autoCreate and setting(ctx, "visitor_auto_create")
            and ctx.storage.find_account(VISITOR, req.accountName) is None):
        rec = ctx.storage.create_account(VISITOR, req.accountName, passwords.hash_password(req.password),
                                         country_code=req.countryCode, platform=req.platform,
                                         device_id=req.deviceId)
        log.info("created visitor account %d", rec.id, extra={"account_id": rec.id})
    else:
        rec, err = authenticate(ctx, req.idp, req.accountName, req.password)
        if rec is None:
            res.code = err
            log.info("login refused idp=%d name=%r: code %d", req.idp,
                     req.accountName if req.idp == RIOVOX else "<guest>", err)
            return res
    if rec.status == 1:
        res.code = StateCode["Account_Lock"]
        res.account.CopyFrom(account_message(rec))
        return res
    if bans.refuse_http_login(ctx, rec, res):
        return res
    rec.last_login_time = int(time.time())
    rec.device_id = req.deviceId or rec.device_id
    ctx.storage.update_account(rec)
    session = ctx.storage.create_session(rec.id)
    res.code = StateCode["Success"]
    res.account.CopyFrom(account_message(rec))
    res.token = session.token
    log.info("login account=%d idp=%d", rec.id, rec.idp, extra={"account_id": rec.id})
    return res


def check_credentials(ctx: HttpContext, name: str, password: str) -> int:
    rules = policy(ctx)
    if not rules.name_ok(name) or not rules.password_ok(password):
        return StateCode["Param_Error"]
    if ctx.storage.account_name_exists(name):
        return StateCode["UserName_Exist"]
    return 0


def create_account(ctx: HttpContext, req):
    res = proto.message(A + "CreateAccountRes")()
    if not setting(ctx, "allow_registration"):
        res.code = code(ctx, "disabled_code")
        return res
    err = check_credentials(ctx, req.accountName, req.password)
    if err:
        res.code = err
        return res
    rec = ctx.storage.create_account(RIOVOX, req.accountName, passwords.hash_password(req.password),
                                     country_code=req.countryCode, platform=req.platform)
    log.info("registered account %d (%s)", rec.id, rec.account_name, extra={"account_id": rec.id})
    res.code = StateCode["Success"]
    res.account.CopyFrom(account_message(rec))
    return res


def rebind_account(ctx: HttpContext, req):
    res = proto.message(A + "RebindAccountRes")()
    if not setting(ctx, "allow_binding"):
        res.code = code(ctx, "disabled_code")
        return res
    if req.oldIdp != VISITOR or req.newIdp != RIOVOX:
        res.code = StateCode["Param_Error"]
        return res
    rec, err = authenticate(ctx, req.oldIdp, req.oldAccountName, req.oldPassword)
    if rec is None:
        res.code = err
        return res
    err = check_credentials(ctx, req.newAccountName, req.newPassword)
    if err:
        res.code = err
        return res
    rec.idp, rec.account_name = RIOVOX, req.newAccountName
    ctx.storage.update_account(rec)
    ctx.storage.set_password(rec.id, passwords.hash_password(req.newPassword))
    log.info("bound guest account %d to %r", rec.id, rec.account_name, extra={"account_id": rec.id})
    res.code = StateCode["Success"]
    return res


def reset_password(ctx: HttpContext, req):
    res = proto.message(A + "ResetPasswordRes")()
    if not setting(ctx, "allow_password_change"):
        res.code = code(ctx, "disabled_code")
        return res
    rec, err = authenticate(ctx, req.idp, req.accountName, req.oldPassword)
    if rec is None:
        res.code = err
    elif not policy(ctx).password_ok(req.newPassword):
        res.code = StateCode["Param_Error"]
    else:
        ctx.storage.set_password(rec.id, passwords.hash_password(req.newPassword))
        log.info("password changed for account %d", rec.id, extra={"account_id": rec.id})
        res.code = StateCode["Success"]
    return res


def is_name_exist(ctx: HttpContext, req):
    return proto.message(A + "IsNameExistRes")(code=StateCode["Success"],
                                               isExist=ctx.storage.account_name_exists(req.accountName))


def bind_validate(ctx: HttpContext, req):
    # The client still offers email binding. Reject it without storing the address.
    return proto.message(A + "BindValidateRes")(code=StateCode["Server_Error"])


def retrieve_password(ctx: HttpContext, req):
    # Without email delivery, an operator must reset the password with passwd.
    rec = ctx.storage.find_account_by_email(req.emailOrPhone.strip())
    log.warning("password retrieval requested for account %s, reset it with the console 'passwd' command",
                rec.id if rec else "unknown", extra={"account_id": rec.id} if rec else {})
    return proto.message(A + "RetrievePasswordRes")(code=code(ctx, "retrieve_password_code"))


def account_data(ctx: HttpContext, req):
    # The client expects a download link, but this server has no export page.
    return proto.message(A + "ReqAccountDataRes")(code=3, url="", expire=0)


def success(res_name: str):
    return lambda ctx, req: proto.message(A + res_name)(code=StateCode["Success"])


ROUTES = {
    "/reqLogin": ("LoginReq", login),
    "/reqCreateAccount": ("CreateAccountReq", create_account),
    "/reqRebindAccount": ("RebindAccountReq", rebind_account),
    "/reqResetPassword": ("ResetPasswordReq", reset_password),
    "/isAccountNameExist": ("IsNameExistReq", is_name_exist),
    "/reqAccountData": ("ReqAccountDataReq", account_data),
    "/reqBindVaildate": ("BindValidateReq", bind_validate),
    "/reqRetrievePassword": ("RetrievePasswordReq", retrieve_password),
    "/reqBindIdentityCode": ("BindIdentityCodeReq", success("BindIdentityCodeRes")),
}


def register(router, ctx: HttpContext) -> None:
    for path, (req_name, fn) in ROUTES.items():
        req_cls = proto.message(A + req_name)

        async def handler(req, fn=fn, req_cls=req_cls):
            msg = req_cls.FromString(req.body)
            res = await asyncio.to_thread(fn, ctx, msg)
            account = getattr(res, "account", None)
            if account is not None:
                tag_request(req, account.id)
            return proto_response(res)

        router.add("POST", path, handler, "account" + path)
