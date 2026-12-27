from __future__ import annotations

from importlib import import_module

FEATURES = (
    "profile", "events", "event_spring2019", "legion", "progression", "treasure",
    "presence", "loadout", "shop", "matchmaking", "modes_abyss", "modes_single",
    "arsenal", "enchant", "armor", "store_items", "naming", "custom",
    "tasks", "event_easter2019", "event_xmas2018", "event_xmas2017", "chat", "bonuses",
    "mail", "season", "maintenance", "unhandled",
)


def register_all(registry, game, features=FEATURES) -> None:
    for feature in features:
        mod = import_module(f".{feature}", __name__) if isinstance(feature, str) else feature
        mod.register(registry, game)
