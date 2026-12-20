from __future__ import annotations

from .arsenal import NOT_EXIST, OK, PARAM_ERROR
from .catalog import Edit, Reject, charge, load

RENAMES = 4
MAX_NAME_BYTES = 48
MAX_INTRO_BYTES = 512


def register(registry, game):
    cat = load(game)

    @registry.req("Avatar", "reqModifyAvatarNickName")
    def rename(e, name, use_card):
        card = 1 if use_card else 0
        name = (name or "").strip()
        try:
            if not name or len(name.encode()) > MAX_NAME_BYTES:
                raise Reject(PARAM_ERROR)
            with Edit(game, e) as data:
                done = data.records.get(RENAMES, 0)
                if use_card:
                    if data.props.nickNameCard < 1:
                        raise Reject(NOT_EXIST)
                    data.props.nickNameCard -= 1
                elif done:
                    charge(e, 2, cat.const.modifyNameGemCost or 30)
                data.records[RENAMES] = done + 1
                e.set(name=name)
        except Reject as r:
            return e.client.onModifyAvatarNickNameResult(r.code, name, card)
        e.client.onModifyAvatarNickNameResult(OK, name, card)

    @registry.req("Avatar", "reqModifyIntroduction")
    def introduction(e, text):
        text = text or ""
        if len(text.encode()) <= MAX_INTRO_BYTES:
            e.set(introduction=text)
            from . import profile
            profile.save(game, e)
