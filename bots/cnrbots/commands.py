from __future__ import annotations

from cnrserver import console
from cnrserver.photon.matchbattle import COP, ROBBER, STATE_NAMES, MatchBattlePlugin
from cnrserver.photon.plugins import RelayPlugin

from .botloadout import TIERS

TEAMS = {"cop": COP, "cops": COP, "c": COP, "robber": ROBBER, "robbers": ROBBER, "r": ROBBER}
TEAM_NAMES = {COP: "cop", ROBBER: "robber"}

USAGE = "bots list | add <room> [count] [difficulty] [cop|robber] | remove <room> [count|all] | fill [on|off] | " \
        "difficulty [tier|random]"


def _plugin(con):
    running = getattr(con, "running", None)
    plugin = (getattr(running, "plugins", None) or {}).get("cnrbots.serverplugin")
    if plugin is None:
        raise console.CommandError("the bots plugin is not loaded ([plugins] in server/config/cnrserver.toml)")
    return plugin


def _room(con, name: str):
    photon = getattr(con, "photon", None)
    if photon is None:
        raise console.CommandError("needs the running server")
    room = photon.world.rooms.get(name)
    if room is None:
        known = ", ".join(repr(n) for n in photon.world.rooms) or "none"
        raise console.CommandError(f"no room {name!r} (live rooms: {known})")
    return room


def _difficulties(plugin) -> set[str]:
    return {*TIERS, "random", *(plugin.settings.get("difficulties") or {})}


def _difficulty(plugin, text: str) -> str:
    name = text.lower()
    if name not in _difficulties(plugin):
        raise console.CommandError(f"unknown difficulty {text!r} (use {', '.join(sorted(_difficulties(plugin)))})")
    return name


@console.command("bots", USAGE, "Add, remove and manage bots. The bots plugin must be turned on.", live_only=True)
async def bots(con, args):
    sub = (args[0].lower() if args else "list")
    rest = args[1:]
    plugin = _plugin(con)
    if sub in ("list", "ls"):
        return cmd_list(con, plugin)
    if sub == "add":
        return cmd_add(con, plugin, rest)
    if sub in ("remove", "rm", "kick"):
        return await cmd_remove(con, plugin, rest)
    if sub == "fill":
        return cmd_fill(plugin, rest)
    if sub in ("difficulty", "diff", "tier"):
        return cmd_difficulty(plugin, rest)
    raise console.CommandError(f"unknown subcommand {sub!r}; usage: {USAGE}")


def cmd_list(con, plugin) -> list[str]:
    s = plugin.settings
    lines = [f"auto-fill {'on' if plugin.autofill else 'off'}, team size {(s.get('matchbattle') or {}).get('team_size', 4)}"
             f", default difficulty {s.get('difficulty', 'normal')}"]
    photon = getattr(con, "photon", None)
    rooms = photon.world.rooms if photon is not None else {}
    if not rooms:
        return lines + ["no live rooms"]
    for name, room in rooms.items():
        humans = sum(1 for a in room.actors.values() if not a.virtual)
        if isinstance(room.plugin, MatchBattlePlugin):
            ext = plugin.live(name)
            bots = list(ext.bots.values()) if ext else []
            m = room.plugin
            head = (f"{name!r} MatchBattle {STATE_NAMES[m.state]} round {m.round}: {humans} human(s), "
                    f"{len(bots)} bot(s)")
            lines.append(head)
            lines += [f"    actor {b.nr} {b.name} {TEAM_NAMES.get(b.team, b.team)} {b.tier} Lv.{b.level} "
                      f"{'alive' if b.alive else 'dead' if b.instantiated else 'not spawned yet'} hp {round(b.hp)}"
                      for b in bots]
        else:
            nb = plugin.network.get(name)
            kind = getattr(room.plugin, "name", "Relay")
            extra = f" (incl. {nb.count} network bot(s), {nb.difficulty})" if nb else ""
            lines.append(f"{name!r} {kind}: {humans} connected player(s){extra}")
    return lines


def _parse_add(plugin, rest: list) -> tuple[int, str | None, int | None]:
    count, difficulty, team = 1, None, None
    for tok in rest:
        low = tok.lower()
        if low.isdigit():
            count = int(low)
        elif low in TEAMS:
            team = TEAMS[low]
        else:
            difficulty = _difficulty(plugin, low)
    if not 1 <= count <= 12:
        raise console.CommandError("count must be 1..12")
    return count, difficulty, team


def cmd_add(con, plugin, rest: list) -> str:
    name = console.arg(rest, 0, "room name or game id")
    count, difficulty, team = _parse_add(plugin, rest[1:])
    room = _room(con, name)
    difficulty = difficulty or str(plugin.settings.get("difficulty") or "normal")
    if isinstance(room.plugin, MatchBattlePlugin):
        ext = plugin.live(name)
        if ext is None:
            raise console.CommandError(f"room {name!r} was created before the bots plugin loaded")
        added = ext.add(count, difficulty, team)
        if not added:
            raise console.CommandError(f"room {name!r} is full")
        return [f"added {len(added)} bot(s) to {name!r}:"] + [
            f"    actor {b.nr} {b.name} {TEAM_NAMES.get(b.team, b.team)} {b.tier} Lv.{b.level}" for b in added]
    if not isinstance(room.plugin, RelayPlugin):
        raise console.CommandError("PvP bots require a MatchBattle or custom relay room")
    if name in plugin.network:
        raise console.CommandError(f"room {name!r} already has network bots; remove them first")
    master = f"127.0.0.1:{con.photon.ports[('master', 'tcp')]}"
    plugin.start_network(name, count, difficulty, master)
    note = " (team ignored: network bots play against the humans)" if team else ""
    return f"starting {count} network bot(s) ({difficulty}) in {name!r} via {master}{note}; see the server log"


async def cmd_remove(con, plugin, rest: list) -> str:
    name = console.arg(rest, 0, "room name or game id")
    what = rest[1].lower() if len(rest) > 1 else "all"
    count = None if what == "all" else console.integer(what, "count")
    if count is not None and count < 1:
        raise console.CommandError("count must be positive or all")
    room = _room(con, name)
    if isinstance(room.plugin, MatchBattlePlugin):
        ext = plugin.live(name)
        n = ext.remove(count) if ext else 0
        return f"removed {n} bot(s) from {name!r}"
    nb = plugin.network.get(name)
    if nb is None:
        return f"no bots in {name!r}"
    nb.task.cancel()
    try:
        await nb.task
    except BaseException:
        pass
    note = "" if count is None else " (network bots are removed all at once)"
    return f"removed the network bots from {name!r}{note}"


def cmd_fill(plugin, rest: list) -> str:
    if rest:
        word = rest[0].lower()
        if word not in ("on", "off"):
            raise console.CommandError("bots fill on|off")
        plugin.settings["enabled"] = word == "on"
        if word == "on":
            plugin.settings.setdefault("matchbattle", {})["enabled"] = True
    return f"Season Mode auto-fill {'on' if plugin.autofill else 'off'} (rooms that have not filled yet)"


def cmd_difficulty(plugin, rest: list) -> str:
    if rest:
        name = _difficulty(plugin, rest[0])
        plugin.settings["difficulty"] = name
        if name in ("elite", "pro", "random"):
            plugin.settings["tiers"] = True
    return f"default difficulty {plugin.settings.get('difficulty', 'normal')} (bots added from now on)"
