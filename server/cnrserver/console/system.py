from __future__ import annotations

import logging
import time

from . import CommandError, Console, command
from ..core import bans, logring
from ..versions import DEFAULT_VERSION

LEVELS = {"debug": logging.DEBUG, "info": logging.INFO, "warning": logging.WARNING, "warn": logging.WARNING,
          "error": logging.ERROR, "off": logging.CRITICAL + 10, "default": logging.NOTSET, "reset": logging.NOTSET}


def uptime(seconds: float) -> str:
    seconds = int(seconds)
    d, rest = divmod(seconds, 86400)
    h, rest = divmod(rest, 3600)
    m, s = divmod(rest, 60)
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m}m"
    return f"{m}m {s}s"


def status_info(con: Console) -> dict:
    game, running = con.game, con.running
    lobby, in_rooms = con.lobby_online(), con.room_players()
    info: dict = {"version": game.config.get("version", DEFAULT_VERSION), "state": "running" if con.live else "offline", "online": len(lobby | set(in_rooms)),
                  "in_lobby": len(lobby), "in_memory": len(game.online)}
    count = getattr(game.avatars, "count", None)
    if count is not None:
        info["registered"] = count()
    store = bans.of(con.storage)
    if store is not None:
        info["bans"] = len(store.all())
    if running is not None:
        info["uptime"] = time.time() - getattr(running, "started", time.time())
        info["public_host"] = getattr(running, "public_host", "")
        info["ports"] = dict(getattr(running, "ports", {}))
        http_cfg = getattr(getattr(running, "http_ctx", None), "config", None)
        if http_cfg is not None:
            info["group_state"] = http_cfg.group_state
            info["bulletin"] = http_cfg.bulletin
    photon = con.photon
    if photon is not None:
        rooms = list(photon.world.rooms.values())
        actors = [a for r in rooms for a in r.actors.values()]
        info["rooms"] = len(rooms)
        info["in_rooms"] = sum(1 for a in actors if not a.virtual)
        info["bots"] = sum(1 for a in actors if a.virtual)
    ring = logring.RING
    if ring is not None:
        info["errors"] = ring.errors
        info["warnings"] = ring.counts["WARNING"]
    return info


def status_line(con: Console) -> str:
    i = status_info(con)
    parts = [i["state"].upper()]
    if "uptime" in i:
        parts.append(f"up {uptime(i['uptime'])}")
    parts.append(f"{i['online']} online")
    if "rooms" in i:
        parts.append(f"{i['rooms']} rooms")
    if "errors" in i:
        parts.append(f"{i['errors']} err")
    return " | ".join(parts)


@command("status", "status", "Show uptime, players, rooms, ports and errors.")
def status(con: Console, args):
    i = status_info(con)
    out = [status_line(con)]
    if "registered" in i:
        out.append(f"players     {i['online']} online ({i['in_lobby']} in the lobby), {i['in_memory']} in memory, "
                   f"{i['registered']} registered")
    if "rooms" in i:
        out.append(f"matches     {i['rooms']} rooms, {i['in_rooms']} players, {i['bots']} bots")
    if "bans" in i:
        out.append(f"bans        {i['bans']} active")
    if "group_state" in i:
        out.append(f"group       {i['group_state']}")
    if i.get("bulletin"):
        out.append(f"bulletin    {i['bulletin']}")
    if "errors" in i:
        out.append(f"log         {i['errors']} errors, {i['warnings']} warnings since start")
    if i.get("ports"):
        out.append(f"advertised  {i.get('public_host', '')}")
        out += [f"  {name:<18} {port}" for name, port in i["ports"].items()]
    return out


def _logger_name(text: str) -> str:
    if text in ("root", "all"):
        return ""
    return text if text.split(".")[0] in ("cnrserver", "cnrbots") else f"cnrserver.{text}"


@command("log", "log [logger] [debug|info|warning|error|off|default]",
         "Show or change how much the server logs.")
def log_cmd(con: Console, args):
    names = {v: k for k, v in LEVELS.items() if k not in ("warn", "reset")}
    if len(args) > 2:
        raise CommandError("usage: log [logger] [level]")
    if args and args[-1].lower() in LEVELS:
        level = LEVELS[args[-1].lower()]
        name = _logger_name(args[0]) if len(args) == 2 else ""
        if not name and level == logging.NOTSET:
            level = logging.INFO
        logging.getLogger(name).setLevel(level)
        return f"{name or 'root'}: {names.get(level, level)}"
    if len(args) == 2:
        raise CommandError(f"unknown level {args[1]!r}; one of: {', '.join(names.values())}")
    if args:
        name = _logger_name(args[0])
        lg = logging.getLogger(name)
        return f"{name or 'root'}: {names.get(lg.level, lg.level)} (effective {names.get(lg.getEffectiveLevel())})"
    root = logging.getLogger()
    rows = [f"root: {names.get(root.level, root.level)}"]
    for name, lg in sorted(logging.Logger.manager.loggerDict.items()):
        if isinstance(lg, logging.Logger) and lg.level != logging.NOTSET:
            rows.append(f"{name}: {names.get(lg.level, lg.level)}")
    return rows


def _front_config(con: Console):
    cfg = getattr(getattr(getattr(con, "running", None), "http_ctx", None), "config", None)
    if cfg is None:
        raise CommandError("group state needs the running unified server")
    return cfg


@command("groupstate", "groupstate [normal|maintain]",
         "Put the server into maintenance or take it out. New players can't join, but players already in stay. This resets when the server restarts.",
         live_only=True)
def groupstate(con: Console, args):
    cfg = _front_config(con)
    if not args:
        return f"group state: {cfg.group_state}"
    if len(args) > 1:
        raise CommandError("usage: groupstate [normal|maintain]")
    states = {"normal": "Normal", "maintain": "Maintain"}
    value = states.get(args[0].lower())
    if value is None:
        raise CommandError(f"unknown group state {args[0]!r}; one of: normal, maintain")
    cfg.group_state = value
    return f"group state: {value}"


@command("bulletin", "bulletin [text...|clear]",
         "Set the message players see during maintenance. This resets when the server restarts.",
         live_only=True)
def bulletin_cmd(con: Console, args):
    cfg = _front_config(con)
    note = "" if cfg.group_state == "Maintain" else " (shown only during maintenance; see 'groupstate maintain')"
    if not args:
        return (f"bulletin: {cfg.bulletin}" if cfg.bulletin else "(no bulletin)") + note
    if args == ["clear"]:
        cfg.bulletin = ""
        return "bulletin cleared"
    cfg.bulletin = " ".join(args)
    return f"bulletin: {cfg.bulletin}{note}"


@command("maintenance", "maintenance [<minutes until start> <downtime minutes> | cancel]",
         "Warn players that maintenance is coming. The game warns them 10, 5 and 1 minutes before it starts.",
         live_only=True)
def maintenance_cmd(con: Console, args):
    from ..game import maintenance
    game = con.game
    if not args:
        plan = maintenance.pending(game)
        if not plan:
            return "no maintenance warning scheduled"
        left = (plan["startTime"] - game.now() + 59) // 60
        return f"maintenance starts in {left} min, downtime {plan['durationMins']} min"
    if args == ["cancel"]:
        return f"maintenance warning cancelled for {maintenance.cancel(game)} online player(s)"
    if len(args) != 2 or not all(a.isdecimal() and 0 < int(a) <= 10080 for a in args):
        raise CommandError("usage: maintenance <minutes until start> <downtime minutes> (1 to 10080 each)")
    start, downtime = map(int, args)
    sent = maintenance.schedule(game, game.now() + start * 60, downtime)
    shown = [m for m in maintenance.WARNINGS if m <= start]
    when = ", ".join(f"{m} min" for m in shown) + " before the start" if shown else "never (start it at least 1 minute ahead)"
    return (f"maintenance warning sent to {sent} online player(s): starts in {start} min, downtime {downtime} min; "
            f"the game shows it {when}. This only warns; use 'groupstate maintain' or 'stop' when it is time.")


@command("stop", "stop", "Shut the server down cleanly.",
         aliases=("shutdown",), live_only=True)
def stop(con: Console, args):
    request = getattr(con.running, "request_stop", None)
    if request is None:
        raise CommandError("this server cannot be stopped from the console")
    request()
    return "stopping the server"
