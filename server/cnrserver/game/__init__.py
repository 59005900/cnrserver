from __future__ import annotations

from . import arsenal, armor, custom, enchant, naming, store_items
from . import bonuses, chat, event_easter2019, event_spring2019, event_xmas2017, event_xmas2018, tasks
from . import events, legion, loadout, matchmaking, modes_abyss, modes_single, presence, profile, progression, shop, treasure, unhandled
from . import mail, maintenance, season

FEATURES = [profile, events, event_spring2019, legion, progression, treasure, presence, loadout, shop, matchmaking, modes_abyss, modes_single,
            arsenal, enchant, armor, store_items, naming, custom, tasks, event_easter2019, event_xmas2018,
            event_xmas2017, chat, bonuses, mail, season, maintenance, unhandled]


def register_all(registry, game, features=FEATURES) -> None:
    for mod in features:
        mod.register(registry, game)
