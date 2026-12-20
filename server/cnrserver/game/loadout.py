from google.protobuf import json_format

from . import profile

WEAPON, SKIN = 4, 5
SUCCESS, NOT_OWNED = 200, -9


def _owns(data, category, item_id, system):
    if not item_id or system not in (0, 1):
        return False
    if system:
        if category == "weapons":
            return item_id in data.systemWeapons or item_id in data.props.weaponTryCards
        return item_id in data.systemSkins
    return any(group.WhichOneof("Items") == category and item_id in getattr(group, category).properties
               for group in data.ugcItems.values())


def register(registry, game):
    def update(entity, category, item_id, system, equip):
        rec = profile.avatar_record(entity)
        if profile.expire_trials(game, rec):
            profile.save(game, entity)
        data = profile.avatar_data_message(rec)
        equipped = getattr(data.equippeds, category)
        items = equipped.equippeds
        before = equipped.SerializeToString()
        if _owns(data, category, item_id, system):
            index = next((i for i, item in enumerate(items)
                          if item.id == item_id and item.isSystem == system), None)
            if category == "skins":
                del items[:]
                items.add(id=item_id, isSystem=bool(system))
            elif equip == 1 and index is None and len(items) < data.equippeds.weaponLimitNum:
                items.add(id=item_id, isSystem=bool(system))
            elif equip == 0 and index is not None and len(items) > 1:
                del items[index]
        payload = equipped.SerializeToString()
        if payload != before:
            rec.avatar_data.setdefault("equippeds", {})[category] = json_format.MessageToDict(equipped)
            profile.save(game, entity)
        entity.client.onEquippedListChanged(WEAPON if category == "weapons" else SKIN, payload)

    @registry.req("Avatar", "reqEquippedWeapon")
    def weapon(entity, item_id, equip, system):
        update(entity, "weapons", item_id, system, equip)

    @registry.req("Avatar", "reqEquippedSkin")
    def skin(entity, item_id, system):
        update(entity, "skins", item_id, system, 1)

    @registry.req("Avatar", "reqEquippedTexturePkg")
    def texture(entity, pack_id):
        rec = profile.avatar_record(entity)
        if not pack_id or pack_id not in rec.avatar_data.get("texturePkgs", []):
            entity.client.onEquippedTexturePkgResult(NOT_OWNED, pack_id)
            return
        rec.avatar_data.setdefault("equippeds", {})["texturePkgId"] = pack_id
        profile.save(game, entity)
        entity.client.onEquippedTexturePkgResult(SUCCESS, pack_id)
