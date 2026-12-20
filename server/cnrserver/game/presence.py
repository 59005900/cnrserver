from __future__ import annotations

import logging

from google.protobuf import json_format

from ..proto import message

log = logging.getLogger("cnrserver.game.presence")

AVATAR_STATE = "riovox.protocol.common.client.AvatarState"


def register(registry, game) -> None:
    @registry.req("Avatar", "updateAvatarStateNew")
    def update_state(entity, state: bytes) -> None:
        msg = message(AVATAR_STATE).FromString(state)
        entity.data["state"] = msg
        log.info("avatar %s state: %s", entity.data.get("avatar_id"),
                 json_format.MessageToDict(msg, preserving_proto_field_name=True) or "{}",
                 extra={"avatar_id": entity.data.get("avatar_id")})
