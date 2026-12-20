"""Limited offers: the seed list from seeds/store.toml, or the list saved from the console or web admin."""
from __future__ import annotations

from copy import deepcopy

from . import catalog, rewards as R

SECTION = "limited_offers"  # game_settings section holding an edited offer list
SOLD = "limited_sold"  # game_settings section with the server-wide sales count of each offer
HIGHEST = "limited_highest"  # game_settings section with the highest offer number ever saved
CURRENCIES = {1: "coins", 2: "gems"}
FIELDS = ("propsType", "originalPrice", "currentPrice", "totalCount", "perPlayer")
LIMIT = 2147483647


def overrides(game) -> dict:
    if not hasattr(game, "overrides"):
        game.overrides = game.storage.game_settings()
    return game.overrides


def current(game) -> list[dict]:
    saved = overrides(game).get(SECTION)
    return deepcopy(saved if saved is not None else game.seeds.get("store", {}).get("limited", []))


def edited(game) -> bool:
    return SECTION in overrides(game)


def find(game, index: int) -> dict | None:
    return next((o for o in current(game) if int(o["itemIndex"]) == index), None)


def sales(game) -> dict:
    return game.storage.game_settings().get(SOLD, {})


def sold(game, index: int) -> int:
    return sales(game).get(str(index), 0)


def record_sale(game, index: int) -> None:
    counts = sales(game)
    counts[str(index)] = counts.get(str(index), 0) + 1
    game.storage.save_settings(SOLD, counts)


def reset_sales(game, index: int) -> None:
    counts = sales(game)
    counts.pop(str(index), None)
    game.storage.save_settings(SOLD, counts or None)


def next_index(game) -> int:
    """A number no offer has used, so old purchases and sales never count towards a new offer."""
    used = [int(o["itemIndex"]) for o in current(game)] + [int(o["itemIndex"]) for o in
                                                          game.seeds.get("store", {}).get("limited", [])]
    used += [int(i) for i in sales(game)] + [game.storage.game_settings().get(HIGHEST, {}).get("index", 0)]
    return max(used, default=0) + 1


def check(game, offer: dict) -> dict:
    """Validate one offer and return it in seed form; raises ValueError with a message for the user."""
    out = {"itemIndex": int(offer["itemIndex"]), "marketId": int(offer.get("marketId", 1))}
    for key in FIELDS:
        value = int(offer.get(key, 1 if key == "perPlayer" else 0))
        if not 0 <= value <= LIMIT:
            raise ValueError(f"{key} must be between 0 and {LIMIT}.")
        out[key] = value
    if out["propsType"] not in CURRENCIES:
        raise ValueError("Choose coins or gems as the currency.")
    if out["currentPrice"] > out["originalPrice"]:
        raise ValueError("The sale price cannot be above the original price; the client shows the difference as a discount.")
    if out["originalPrice"] < 1 or out["totalCount"] < 1 or out["perPlayer"] < 1:
        raise ValueError("Original price, stock and purchases per player must be at least 1.")
    reward = offer["reward"]
    kind, item_id, num = int(reward.get("type", 0)), int(reward.get("itemId", 0)), int(reward.get("num", 1))
    if not 1 <= num <= LIMIT:
        raise ValueError("The reward amount must be at least 1.")
    out["reward"] = {"type": kind, "num": num}
    if item_id:
        out["reward"]["itemId"] = item_id
    table = TABLES.get(kind)
    if table and item_id not in getattr(catalog.load(game), table):
        raise ValueError(f"Item {item_id} is not in the client tables.")
    if not kind:
        raise ValueError("Choose a reward.")
    return out


def save(game, offers: list[dict] | None) -> None:
    """Store an edited list, or None to go back to seeds/store.toml."""
    if offers is not None:
        offers = [check(game, o) for o in offers]
        indices = [o["itemIndex"] for o in offers]
        if len(set(indices)) != len(indices):
            raise ValueError("Two offers share an item index.")
        highest = max(indices + [next_index(game) - 1], default=0)
        game.storage.save_settings(HIGHEST, {"index": highest})
    game.storage.save_settings(SECTION, offers)
    if offers is None:
        overrides(game).pop(SECTION, None)
    else:
        overrides(game)[SECTION] = offers


def message(game, offer: dict, bought: int) -> dict:
    """The LimitedPurchase message for one offer, for a player who has bought it `bought` times."""
    index = int(offer["itemIndex"])
    msg = {k: int(offer[k]) for k in ("marketId", "itemIndex", "totalCount", "propsType", "originalPrice",
                                       "currentPrice") if k in offer}
    reward = dict(offer["reward"])
    if int(reward.get("type", 0)) == R.WEAPON and not reward.get("level"):
        # The panel looks the weapon up by name and level, so send the lowest level the store sells.
        weapon = catalog.load(game).weapons.get(int(reward.get("itemId", 0)))
        reward["level"] = min(weapon.lvInfos) if weapon and weapon.lvInfos else 1
    msg.update(reward=reward, hasSoldCount=sold(game, index), decreaser={},
               hasPurchased=bought >= int(offer.get("perPlayer", 1)))
    return msg


TABLES = {R.WEAPON: "weapons", R.ARMOR: "armors", R.SKIN: "skins", R.WEAPON_SKIN: "weapon_skins",
          R.TEXTURE_PKG: "texture_pkgs", R.WEAPON_MOULD: "moulds", R.WEAPON_EFFECT: "weapon_effects",
          R.WEAPON_INLAY_CARD: "weapon_cards", R.ARMOR_INLAY_CARD: "armor_cards"}
