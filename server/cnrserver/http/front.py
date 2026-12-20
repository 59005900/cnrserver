from __future__ import annotations

import json
import logging

from .. import proto
from .context import HttpContext, proto_response

log = logging.getLogger("cnrserver.http.front")

P = "riovox.protocol."


def build_start_check(ctx: HttpContext, req) -> object:
    cfg = ctx.config
    front = cfg.front
    res = proto.message(P + "front.client.StartCheckRes")()
    required = front.get("required_game_version", "")
    code_name = "GameVersion_Old" if required and req.gameVersion != required else front.get("code", "Success")
    res.code = proto.enum_value(P + "common.enum.StateCode", code_name)
    group = res.serverGroup.add()
    group.state = proto.enum_value(P + "common.enum.ServerGroupState", cfg.group_state)
    group.groupId = str(front.get("group_id", "1"))
    group.name = front.get("group_name", "cnrserver")
    group.bulletin = cfg.bulletin
    for key, entry in cfg.servers.items():
        url = group.servers[key]
        url.protocol = entry.protocol_value
        url.address = entry.address
        url.port = entry.port
    res.platformConfig = json.dumps(front.get("platform_config", {"state": 0}))
    agreement = front.get("agreement", {})
    if agreement.get("enabled") and agreement.get("version", "") != req.lastAgreementVersion:
        a = res.agreement
        a.version = agreement.get("version", "")
        a.title = agreement.get("title", "")
        a.content = agreement.get("content", "")
        a.privacyUrl = agreement.get("privacy_url", "")
        a.useAgreementUrl = agreement.get("use_agreement_url", "")
    return res


def register(router, ctx: HttpContext) -> None:
    req_cls = proto.message(P + "front.client.StartCheckReq")

    def start_check(req):
        msg = req_cls.FromString(req.body)
        log.info("startCheck platform=%s version=%s country=%s", msg.platform, msg.gameVersion, msg.countryCode)
        return proto_response(build_start_check(ctx, msg))

    router.add("POST", "/startCheck", start_check, "front.startCheck")
