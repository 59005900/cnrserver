from __future__ import annotations

import copy
import hashlib
import logging
import secrets

from google.protobuf import json_format

from ..kbe.accounts import read_login_token
from ..proto import message
from .names import random_parts
from .store import AvatarRecord

log = logging.getLogger("cnrserver.game.profile")

AVATAR_DATA = "riovox.protocol.common.client.AvatarData"
LOGIN_EXTRA = "riovox.protocol.common.client.LoginExtraData"


def avatar_record(entity) -> AvatarRecord:
    return entity.data["avatar"]


def avatar_data_message(rec: AvatarRecord):
    return json_format.ParseDict(rec.avatar_data, message(AVATAR_DATA)())


def save(game, entity) -> None:
    rec = avatar_record(entity)
    rec.props = {k: entity.props.get(k, v) for k, v in rec.props.items()}
    game.avatars.save(rec)


def new_avatar(game, avatar_id: int, account_id: int) -> AvatarRecord:
    seed = game.seeds.get("new_player", {})
    props = copy.deepcopy(seed.get("properties", {}))
    if isinstance(props.get("name"), str):
        adjective, first_name = random_parts()
        props["name"] = props["name"].format(avatar_id=avatar_id, short_id=avatar_id % 100000,
                                             adjective=adjective, name=first_name)
    props["secret"] = secrets.token_hex(8)
    data = copy.deepcopy(seed.get("avatar_data", {}))
    json_format.ParseDict(data, message(AVATAR_DATA)())
    rec = AvatarRecord(avatar_id, account_id, props, data)
    game.avatars.save(rec)
    log.info("created avatar %d for account %d (%s)", avatar_id, account_id, props.get("name"),
             extra={"avatar_id": avatar_id, "account_id": account_id})
    return rec


def _fill_missing(target: dict, defaults: dict) -> bool:
    changed = False
    for key, value in defaults.items():
        if key not in target:
            target[key] = copy.deepcopy(value)
            changed = True
        elif isinstance(value, dict) and isinstance(target[key], dict) and value:
            changed |= _fill_missing(target[key], value)
    return changed


def repair(game, rec: AvatarRecord) -> None:
    seed = game.seeds.get("new_player", {})
    changed = _fill_missing(rec.props, {k: v for k, v in seed.get("properties", {}).items() if k != "name"})
    defaults = seed.get("avatar_data", {})
    changed |= _fill_missing(rec.avatar_data, defaults)
    for entry in rec.avatar_data.get("systemArmors", {}).values():
        if not entry and game.seeds.get("armor"):
            from .armor import new_armor_data
            entry.update(json_format.MessageToDict(new_armor_data(game)))
            changed = True
    if rec.avatar_data.get("records", {}).get("3") != 1:
        for skin in defaults.get("systemSkins", []):
            if skin in (48, 49) and skin not in rec.avatar_data["systemSkins"]:
                rec.avatar_data["systemSkins"].append(skin)
                changed = True
    equipped = rec.avatar_data.get("equippeds", {})
    pack = defaults.get("equippeds", {}).get("texturePkgId")
    if pack and not equipped.get("texturePkgId"):
        equipped["texturePkgId"] = pack
        changed = True
    if pack and equipped.get("texturePkgId") == pack and pack not in rec.avatar_data.get("texturePkgs", []):
        rec.avatar_data.setdefault("texturePkgs", []).append(pack)
        changed = True
    if expire_trials(game, rec):
        changed = True
    if changed:
        game.avatars.save(rec)
        log.info("avatar %d: refreshed saved profile", rec.avatar_id, extra={"avatar_id": rec.avatar_id})


def expire_trials(game, rec: AvatarRecord) -> bool:
    data = rec.avatar_data
    cards = data.get("props", {}).get("weaponTryCards", {})
    now = game.now()
    expired = {key for key, card in cards.items() if int(card["expire"]) <= now}
    if not expired:
        return False
    for key in expired:
        del cards[key]
    expired.difference_update(data.get("systemWeapons", {}))
    slots = data.get("equippeds", {}).get("weapons", {}).get("equippeds", [])
    slots[:] = [s for s in slots if not s.get("isSystem") or str(s["id"]) not in expired]
    if not slots and data.get("systemWeapons"):
        slots.append({"id": int(next(iter(data["systemWeapons"]))), "isSystem": True})
    return True


def tutorial_reward(game, entity) -> bytes:
    rec = avatar_record(entity)
    cfg = game.seeds["new_player"]["tutorial"]
    duration = int(cfg["try_card_seconds"])
    rewards = message("riovox.protocol.common.client.RewardList")()
    if "3" not in rec.avatar_data.get("systemWeapons", {}):
        cards = rec.avatar_data.setdefault("props", {}).setdefault("weaponTryCards", {})
        if "3" not in cards:
            cards["3"] = {"level": 1, "expire": str(game.now() + duration)}
            rewards.rewards.add(type=6, num=1, itemId=3, level=1, limit=duration)
    entity.set(exp=entity.props.get("exp", 0) + int(cfg["exp"]))
    return rewards.SerializeToString()


CUSTOM_ACTIONS = {0: "RookieGuideFinished", 1: "WatchAdsForGem", 2: "WatchAdsForDoubleRewardCard", 3: "FollowTw",
                  4: "FollowFb", 5: "FaceBookShare", 6: "EveryPlayShare", 7: "Lv10Finished",
                  8: "HideNseekItemSelected", 9: "CustomGemCost", 10: "CustomCoinCost"}
FOLLOWS, HIDE_N_SEEK_ITEM = (3, 4), 8


def register(registry, game) -> None:
    def follow(entity, action, extra):
        """Settings > Follow pays its reward once per network; the client keeps the followed state on the device."""
        from . import rewards
        rec = avatar_record(entity)
        claimed = rec.extra.setdefault("follow_rewards", [])
        reward = game.seeds.get("bonuses", {}).get("follow", {}).get("reward", [])
        if CUSTOM_ACTIONS[action] in claimed or not reward:
            return entity.client.onCustomActionResultNew(201, action, extra, b"")
        claimed.append(CUSTOM_ACTIONS[action])
        granted = rewards.grant(game, entity, reward)
        log.info("%s claimed the %s reward", entity.id, CUSTOM_ACTIONS[action])
        entity.client.onCustomActionResultNew(200, action, extra, granted.SerializeToString())

    @registry.req("Avatar", "notifyCustomActionNew")
    def custom_action(entity, action: int, extra: int, reason: str) -> None:
        if action in (9, 10):
            balance = "gems" if action == 9 else "coins"
            available = entity.props.get(balance, 0)
            if not 0 <= extra <= available:
                return entity.client.onCustomActionResultNew(201, action, extra, b"")
            if extra:
                entity.set(**{balance: available - extra})
                save(game, entity)
            return entity.client.onCustomActionResultNew(200, action, extra, b"")
        if action in FOLLOWS:
            return follow(entity, action, extra)
        if action == HIDE_N_SEEK_ITEM:
            return entity.client.onCustomActionResultNew(200, action, extra, b"")
        if action != 0:
            # Every request opens a waiting screen that only the reply closes, so refuse what the server does not offer.
            log.info("refused custom action %d (%s) from %s", action, CUSTOM_ACTIONS.get(action, "unknown"), entity.id)
            return entity.client.onCustomActionResultNew(201, action, extra, b"")
        if extra not in (1, 2):
            entity.client.onCustomActionResultNew(201, action, extra, b"")
            return
        records = avatar_record(entity).avatar_data.setdefault("records", {})
        reward = b""
        if extra == 2 and not records.get("3"):
            reward = tutorial_reward(game, entity)
        if records.get("3") != 1:
            records["3"] = extra
            save(game, entity)
        entity.client.onCustomActionResultNew(200, action, records["3"], reward)

    @registry.on_prepare("Avatar")
    def load(entity) -> None:
        token = read_login_token(entity.data.get("login_datas", b""))
        session = game.storage.resolve_session(token)
        if session is not None:
            account_id = session.account_id
        else:
            account_id = 900000000 + int(hashlib.sha1(entity.account.encode()).hexdigest()[:7], 16)
            log.warning("avatar for %s has no HTTP session (token %r); using id %d", entity.account, token, account_id,
                        extra={"account_id": account_id, "avatar_id": account_id})
        avatar_id = account_id
        rec = game.avatars.get(avatar_id)
        if rec is None:
            rec = new_avatar(game, avatar_id, account_id)
        else:
            repair(game, rec)
        from .workshop import backfill
        backfill(game, rec)
        entity.data.update(avatar=rec, avatar_id=avatar_id, account_id=rec.account_id, token=token)

        props = {k: v for k, v in rec.props.items() if k in entity.typedef.props_by_name}
        # Send counters before reward callbacks activate.
        entity.pre_proxy_properties = (
            "level", "exp", "coins", "gems", "giftBoxes", "guildCoin", "iconId",
            "subscriptionExpiryTime", "subscriptionLevel", "modelID",
        )
        entity.set(**props)

    @registry.on_created("Avatar")
    def login(entity) -> None:
        if "avatar" not in entity.data:
            load(entity)
        rec, avatar_id, token = entity.data["avatar"], entity.data["avatar_id"], entity.data.get("token", "")
        if token:
            game.storage.bind_avatar(token, avatar_id, rec.props.get("secret", ""))

        data = avatar_data_message(rec).SerializeToString()
        from .treasure import previews
        extra = message(LOGIN_EXTRA)(token=token, slotItems=previews(game, rec)).SerializeToString()
        now = game.now()
        entity.client.onConnectInitSuccessNew(avatar_id, now, data, extra)
        log.info("avatar %d (%s) logged in: entity %d, AvatarData %d bytes, now=%d",
                 avatar_id, rec.props.get("name"), entity.id, len(data), now,
                 extra={"avatar_id": avatar_id, "account_id": rec.account_id})
