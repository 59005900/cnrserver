from __future__ import annotations

import logging
import time

from . import hooks, profile, rewards

log = logging.getLogger("cnrserver.game.events")

HOME_SLOT = ("sakura_festival_2019", "easter_2019", "xmas_2018")
DEFAULT_HOME = "easter_2019"


def home_event(game) -> str:
    value = game.config.get("home_event", game.seeds.get("events", {}).get("home_event", DEFAULT_HOME))
    value = str(value or "")
    if value and value not in HOME_SLOT:
        log.warning("home_event %r is not one of %s; no home-slot event runs", value, ", ".join(HOME_SLOT))
        return ""
    return value


def window_text(start: int, end: int) -> str:
    if end >= 4102444800:
        return "always" if start <= 0 else f"from {time.strftime('%Y-%m-%d', time.gmtime(start))}"
    return (f"{time.strftime('%Y-%m-%d', time.gmtime(start))} to {time.strftime('%Y-%m-%d', time.gmtime(end))}"
            if start > 0 else f"until {time.strftime('%Y-%m-%d', time.gmtime(end))}")


def status(enabled: bool, selected: bool, start: int, end: int, now: int) -> tuple[bool, str]:
    if not enabled or not selected:
        return False, "None"
    if now >= end:
        return False, window_text(start, end)
    return start <= now, window_text(start, end)


def home_status(game, name: str, enabled_in_seed: bool, start: int, end: int) -> tuple[bool, str]:
    return status(enabled_in_seed, owns_home(game, name), start, end, game.now())


def owns_home(game, name: str) -> bool:
    return home_event(game) == name


def register(registry, game) -> None:
    sakura = game.seeds.get("events", {}).get("sakura_festival_2019", {})
    def enabled():
        return bool(sakura.get("enabled", True)) and owns_home(game, "sakura_festival_2019")

    start, end = int(sakura.get("start", 0)), int(sakura.get("end", 4102444800))
    offers = sakura.get("offers", {})

    hooks.add(game, "event_status", lambda: ("Sakura Festival 2019",
              *home_status(game, "sakura_festival_2019", bool(sakura.get("enabled", True)), start, end)))

    @registry.req("Avatar", "reqBuySakuraFestival2019Items")
    def buy(entity, index):
        reply = entity.client.onReqBuySakuraFestival2019Items
        if not enabled() or not start <= game.now() < end:
            return reply(-12, index, b"")
        if index == 0 and offers and "buy_all_gems" in sakura:
            price = sakura["buy_all_gems"]
            items = [item for offer in offers.values() for item in offer["items"]]
        elif str(index) in offers:
            offer = offers[str(index)]
            price, items = offer["price_gems"], offer["items"]
        else:
            return reply(201, index, b"")
        rec = profile.avatar_record(entity)
        if any(rewards.owned(rec, item) for item in items):
            return reply(-2, index, b"")
        if entity.props["gems"] < price:
            return reply(-4, index, b"")
        granted = rewards.grant(game, entity, items, save=False)
        entity.set(gems=entity.props["gems"] - price)
        profile.save(game, entity)
        reply(200, index, granted.SerializeToString())

    @registry.on_created("Avatar")
    def push_events(entity) -> None:
        if enabled():
            entity.client.onSyncSakuraFestival2019(start, end, start, end)
            log.info("avatar %s: Sakura Festival 2019 window %d..%d", entity.data.get("avatar_id"), start, end,
                     extra={"avatar_id": entity.data.get("avatar_id")})
        else:
            entity.client.onSyncSakuraFestival2019(0, 0, 0, 0)
