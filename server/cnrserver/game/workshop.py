from google.protobuf import json_format

from . import profile
from .custom import EDITABLE

GROUPS = {1: "weapons", 2: "skins", 3: "maps", 5: "userIcons", 6: "guildIcons",
          7: "armors", 8: "suits", 9: "mapPrefabs", 10: "weaponPrefabs"}
# GrowthManagerKit.GetUGCSlotsNum: a VIP client shows these fixed slot counts instead of the stored limit.
VIP_SLOTS = {1: 100, 2: 100, 3: 100, 7: 100, 9: 300, 10: 300}


def avatar(game, uid):
    if game is None:
        return None
    entity = game.online.get(uid)
    return profile.avatar_record(entity) if entity else game.avatars.get(uid)


def capacity(game, rec, kind, group):
    """Slots the client lets this player fill: the stored limit, or the fixed VIP count."""
    entity = game.online.get(rec.avatar_id) if rec is not None else None
    props = entity.props if entity is not None else rec.props if rec is not None else {}
    vip = props.get("subscriptionExpiryTime", 0) > game.now()
    return max(group.limit, VIP_SLOTS.get(kind, 0) if vip else 0)


def ensure(game, data, kind, index, initial=b"", enforce_limit=False, rec=None):
    group = data.ugcItems[kind]
    props = getattr(group, GROUPS[kind]).properties
    if not group.limit:
        group.limit = game.seeds["bonuses"]["ugc"]["default_limit"]
    if index not in props:
        if enforce_limit and len(props) >= capacity(game, rec, kind, group):
            raise OverflowError
        prop = props[index]
        prop.SetInParent()
        if kind == 1:
            prop.extraData.grade = 1
        if initial:
            wanted = type(prop).FromString(initial)
            for field in EDITABLE if kind == 1 else ("type",) if kind == 7 else ():
                setattr(prop, field, getattr(wanted, field))
    group.nextId = max(group.nextId, index + 1)
    return props[index]


def persist(game, rec, data):
    rec.avatar_data["ugcItems"] = {str(k): json_format.MessageToDict(v) for k, v in data.ugcItems.items()}
    game.avatars.save(rec)


def starting_limit(game, kind):
    """Slots a type starts with: 0 (locked) when the client offers an Unlock button for it, else the default."""
    ugc = game.seeds["bonuses"]["ugc"]
    return 0 if str(kind) in ugc.get("unlock_gems", {}) else int(ugc["default_limit"])


def backfill(game, rec):
    """Create every inventory group so the client can apply unlocks without hanging."""
    data = profile.avatar_data_message(rec)
    before = data.SerializeToString(deterministic=True)
    for kind, field in GROUPS.items():
        if kind not in data.ugcItems:
            data.ugcItems[kind].limit = starting_limit(game, kind)
        group = data.ugcItems[kind]
        if group.WhichOneof("Items") is None:
            getattr(group, field).SetInParent()
    if hasattr(game.storage, "list_user_files"):
        for file in game.storage.list_user_files(rec.avatar_id):
            if file.type in GROUPS and 0 < file.index < 0xffffffff:
                ensure(game, data, file.type, file.index)
    if before != data.SerializeToString(deterministic=True):
        persist(game, rec, data)


def remove(game, rec, kind, index):
    if not rec or kind not in GROUPS:
        return
    data = profile.avatar_data_message(rec)
    group = data.ugcItems.get(kind)
    if not group:
        return
    props = getattr(group, GROUPS[kind]).properties
    if index in props:
        del props[index]
    if kind in (1, 2, 7):
        items = getattr(data.equippeds, GROUPS[kind]).equippeds
        for key in list(items) if kind == 7 else reversed(range(len(items))):
            if items[key].id == index and not items[key].isSystem:
                del items[key]
                if not items and kind != 7:
                    owned = data.systemWeapons if kind == 1 else data.systemSkins
                    if owned:
                        items.add(id=min(owned), isSystem=True)
        rec.avatar_data["equippeds"] = json_format.MessageToDict(data.equippeds)
    persist(game, rec, data)
