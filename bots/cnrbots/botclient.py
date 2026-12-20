"""Connect bots to a running Photon server as regular clients."""
from __future__ import annotations

import argparse
import asyncio
import logging
import math
import signal
import sys
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from cnrserver.photon.client import PhotonClient
from cnrserver.photon.codes import Caching, Ev, Op, P
from cnrserver.photon.protocol16 import Byte, EventData, Short

from . import botloadout
from . import bots as botlib

log = logging.getLogger("cnrbots.botclient")
APP_ID = "48afcb98-1b5d-402b-8b7d-6390326ee4b7"
APP_VERSION = "v8.2.0_MB_1.78"
SEED = Path(__file__).resolve().parents[1] / "seeds" / "bots.toml"
TEAM_PROP = "x"


@dataclass
class RemoteActor:
    nr: int
    props: dict = field(default_factory=dict)
    user_id: str = ""
    virtual: bool = False
    client: PhotonClient | None = None


class RemoteRoom:
    def __init__(self, name: str):
        self.name = name
        self.props: dict = {}
        self.actors: dict[int, RemoteActor] = {}
        self.cache: list = []
        self.pending: list[RemoteActor] = []
        self.max_players = 12

    def add_actor(self, peer, props: dict, user_id: str) -> RemoteActor:
        actor = self.pending.pop(0)
        actor.props.update(props)
        actor.client.send_op(Op.SET_PROPERTIES, {P.ACTOR_NR: actor.nr, P.PROPERTIES: props, P.BROADCAST: True})
        return actor

    def add_virtual_actor(self, props: dict, user_id: str, peer=None) -> RemoteActor:
        return self.add_actor(peer, props, user_id)

    def remove_actor(self, nr: int):
        actor = self.actors.pop(nr, None)
        if actor is not None and actor.client is not None:
            asyncio.ensure_future(actor.client.close())
        return None

    def join_event(self, actor):
        return None

    def leave_event(self, nr, new_master, inactive=False):
        return None

    def set_actor_props(self, nr: int, changes: dict, expected):
        actor = self.actors.get(nr)
        if actor is None:
            return False, {}
        actor.props.update(changes)
        if actor.client is not None:
            actor.client.send_op(Op.SET_PROPERTIES, {P.ACTOR_NR: nr, P.PROPERTIES: changes, P.BROADCAST: True})
        return True, changes

    def send(self, actors, ev: EventData | None, reliable: bool = True, channel: int = 0) -> None:
        if ev is None or ev.code in (Ev.JOIN, Ev.LEAVE, Ev.PROPERTIES_CHANGED):
            return
        sender = self.actors.get(int(ev.params.get(P.ACTOR_NR, 0)))
        targets = [a.nr for a in actors if not a.virtual]
        if sender is None or sender.client is None or not targets:
            return
        sender.client.send_op(Op.RAISE_EVENT, {P.CODE: Byte(ev.code), P.DATA: ev.params.get(P.DATA),
                                               P.ACTOR_LIST: targets}, reliable)


class RemoteBots(botlib.BotManager):
    def load_map(self, name):
        if self.cfg.get("duel"):
            east = str(name) == "1"
            self.cfg.update(half_match=east, arena=botlib.DEATH_PLATFORM_EAST if east else None,
                            brain_wait=east)
            if east:
                log.info("Death Platform duel: eastern half only after leaving spawn")
        super().load_map(name)

    def on_event(self, actor, code, data, params):
        if self.cfg.get("duel"):
            if code != botlib.EV_RPC or not isinstance(data, dict):
                return
            if data.get(5) == botlib.RPC_CUSTOM or (5 not in data and data.get(3) == "CustomRPC"):
                view = int(data.get(0) or 0)
                if 0 < view < botlib.MAX_VIEW_IDS:
                    self.scene_view = view
            if data.get(5) != botlib.RPC_ARMOR_DATA_SYNC and not (5 not in data and data.get(3) == "ArmorDataSync"):
                return
        super().on_event(actor, code, data, params)

    def _apply_hit(self, bot, key, who, distance, headshot):
        if self.cfg.get("duel") and not isinstance(who, botlib.Bot):
            return
        super()._apply_hit(bot, key, who, distance, headshot)

    def instantiate(self, bot: botlib.Bot) -> None:
        data = botloadout.instantiate_data(bot.loadout) if bot.loadout else \
            [bot.skin, None, botlib.encode_weapons([(bot.weapon.id, 1)]), 0, 1, b""]
        ev = {Byte(0): "NewPlayer", Byte(5): data, Byte(6): botlib.server_time(), Byte(7): bot.view_id}
        bot.actor.client.send_op(Op.RAISE_EVENT, {P.CODE: Byte(botlib.EV_INSTANTIATE), P.DATA: ev,
                                                  P.CACHE: Byte(Caching.ADD_TO_ROOM_CACHE)})
        bot.instantiated = True

    def respawn_all(self):
        super().respawn_all()
        for bot in self.bots.values():
            self.protect_spawn(bot)

    def round_event(self, code, data, deaths):
        if not isinstance(data, dict):
            return
        if code == botlib.EV_RPC and (data.get(5) == 7 or data.get(3) == "GameOver"):
            self.set_active(False)
            deaths.clear()
            self.humans.clear()
            log.info("GameOver: waiting for the next NewPlayer")
        elif code == botlib.EV_INSTANTIATE and data.get(0) == "NewPlayer" and not self.active:
            self.humans.clear()
            deaths.clear()
            for bot in self.bots.values():
                bot.kills = bot.deaths = 0
                self._set_props(bot, {"e": Short(0), "f": Short(0)})
            self.respawn_all()
            self.set_active(True)
            log.info("New game: reset bots to team spawns")


async def join(server: str, room: str, user_id: str, nick: str) -> tuple[PhotonClient, dict]:
    host, port = server.rsplit(":", 1)
    m = PhotonClient("tcp")
    await m.connect(host, int(port), APP_ID)
    r = await m.request(Op.AUTHENTICATE, {P.APP_VERSION: APP_VERSION, P.APPLICATION_ID: APP_ID, P.USER_ID: user_id})
    if r.return_code:
        raise RuntimeError(f"master auth failed: {r.return_code} {r.debug_message}")
    token = r.params[P.SECRET]
    r = await m.request(Op.JOIN_GAME, {P.ROOM_NAME: room})
    await m.close()
    if r.return_code:
        raise RuntimeError(f"cannot join {room!r}: {r.return_code} {r.debug_message}")
    gh, gp = r.params[P.ADDRESS].rsplit(":", 1)
    g = PhotonClient("tcp")
    await g.connect(host if gh in ("0.0.0.0", "10.0.2.2") else gh, int(gp), APP_ID)
    r = await g.request(Op.AUTHENTICATE, {P.APP_VERSION: APP_VERSION, P.APPLICATION_ID: APP_ID, P.SECRET: token})
    if r.return_code:
        raise RuntimeError(f"game server auth failed: {r.return_code}")
    r = await g.request(Op.JOIN_GAME, {P.ROOM_NAME: room, P.PLAYER_PROPERTIES: {Byte(255): nick}})
    if r.return_code:
        raise RuntimeError(f"game server join failed: {r.return_code} {r.debug_message}")
    return g, r.params


def load_cfg(difficulty: str | None, mix: str | None = None) -> dict:
    cfg = tomllib.loads(SEED.read_text(encoding="utf-8")) if SEED.exists() else {}
    if difficulty and "=" in difficulty:
        difficulty, mix = "random", difficulty
    if mix:
        cfg["mix"] = botloadout.parse_mix(mix)
        difficulty = difficulty or "random"
    if difficulty:
        cfg["difficulty"] = difficulty
    if difficulty in ("elite", "pro", "random") or mix:
        cfg["tiers"] = True
    return cfg


async def run(args) -> None:
    joined: list = []
    try:
        await _run(args, joined)
    finally:
        await leave_all([c for c in joined if not c.closed])


async def _run(args, joined: list) -> None:
    sniff_dir = getattr(args, "sniff_armor", None)
    rroom = RemoteRoom(args.room)
    cfg = load_cfg(args.difficulty, args.mix)
    cfg.update(getattr(args, "cfg", None) or {})
    if args.duel:
        cfg["duel"] = True
        args.mates = args.enemies = 1
    if args.tiers:
        cfg["tiers"] = True
    if getattr(args, "gear", None):
        cfg["gear"], cfg["tiers"] = args.gear, True
    mgr = RemoteBots(rroom, cfg)
    total = args.enemies + args.mates
    primary: RemoteActor | None = None
    for i in range(total):
        uid = str(mgr.new_id())
        client, params = await join(args.server, args.room, uid, "Bot")
        joined.append(client)
        nr = int(params[P.ACTOR_NR])
        rroom.props = dict(params.get(P.GAME_PROPERTIES) or rroom.props)
        for anr, props in (params.get(P.PLAYER_PROPERTIES) or {}).items():
            if int(anr) not in rroom.actors:
                rroom.actors[int(anr)] = RemoteActor(int(anr), dict(props))
        actor = rroom.actors.setdefault(nr, RemoteActor(nr))
        actor.virtual, actor.client, actor.user_id = True, client, uid
        rroom.pending.append(actor)
        primary = primary or actor
    client_t, server_t = await primary.client.tcp_ping()
    offset = server_t - botlib.server_time()
    local = botlib.server_time
    botlib.server_time = lambda: ((local() + offset + 2**31) % 2**32) - 2**31

    mgr.load_map(str(rroom.props.get("map") or ""))
    humans = [a for a in rroom.actors.values() if not a.virtual]
    mine = int(humans[0].props.get(TEAM_PROP) or botlib.COP) if humans and not args.duel else botlib.COP
    enemy = botlib.ROBBER if mine == botlib.COP else botlib.COP
    log.info("room %r map %s mode %s: humans %s, duel=%s", args.room, rroom.props.get("map"),
             rroom.props.get("mode"), [a.nr for a in humans], args.duel)
    for _ in range(args.mates):
        mgr.add(mine)
    for _ in range(args.enemies):
        mgr.add(enemy)
    deaths: dict[int, float] = {}
    mgr.on_kill = lambda killer, victim, hs, hurts: deaths.__setitem__(victim.nr, time.monotonic())
    mgr.respawn_all()
    mgr.set_active(True)

    def handle(actor: RemoteActor, ev: EventData) -> None:
        sender_nr = int(ev.params.get(P.ACTOR_NR) or 0)
        if ev.code == Ev.JOIN:
            if sender_nr not in rroom.actors:
                rroom.actors[sender_nr] = RemoteActor(sender_nr, dict(ev.params.get(P.PLAYER_PROPERTIES) or {}))
                log.info("actor %s joined", sender_nr)
            return
        if ev.code == Ev.LEAVE:
            gone = rroom.actors.get(sender_nr)
            if gone is not None and not gone.virtual:
                rroom.actors.pop(sender_nr, None)
                mgr.on_leave(gone)
                log.info("actor %s left", sender_nr)
            return
        if ev.code == Ev.PROPERTIES_CHANGED:
            target = rroom.actors.get(int(ev.params.get(P.TARGET_ACTOR_NR) or 0))
            if target is not None and not target.virtual:
                target.props.update(ev.params.get(P.PROPERTIES) or {})
            return
        sender = rroom.actors.get(sender_nr)
        if sender is None or sender.virtual:
            return
        data = ev.params.get(P.DATA)
        if actor is primary:
            mgr.round_event(ev.code, data, deaths)
        if not mgr.active:
            return
        if sniff_dir and ev.code == botlib.EV_RPC and isinstance(data, dict) \
                and data.get(5) == botlib.RPC_ARMOR_DATA_SYNC and isinstance(data.get(4), list) \
                and data[4][:1] == [False]:
            save_armor_reply(sniff_dir, sender_nr, data[4][1] if len(data[4]) > 1 else None)
            return
        damage = (ev.code == botlib.EV_RPC and isinstance(data, dict) and isinstance(data.get(4), list)
                  and data[4] and data[4][0] == "PlayerDamageStrOnline")
        armor_request = (ev.code == botlib.EV_RPC and isinstance(data, dict) and data.get(5) == botlib.RPC_ARMOR_DATA_SYNC
                         and isinstance(data.get(4), list) and data[4][:1] == [True])
        if damage or armor_request or actor is primary:
            mgr.on_event(sender, ev.code, data, {P.ACTOR_LIST: [actor.nr]})

    async def reader(actor: RemoteActor) -> None:
        while not actor.client.closed:
            try:
                ev = await asyncio.wait_for(actor.client.events.get(), 1.0)
            except asyncio.TimeoutError:
                continue
            try:
                handle(actor, ev)
            except Exception:
                log.exception("event %s from %s", ev.code, ev.params.get(P.ACTOR_NR))

    readers = [asyncio.ensure_future(reader(b.actor)) for b in mgr.bots.values()]
    if sniff_dir:
        for h in humans:
            view = h.nr * botlib.MAX_VIEW_IDS + 1
            primary.client.send_op(Op.RAISE_EVENT, {P.CODE: Byte(botlib.EV_RPC), P.ACTOR_LIST: [h.nr], P.DATA: {
                Byte(0): view, Byte(2): botlib.server_time(), Byte(5): Byte(botlib.RPC_ARMOR_DATA_SYNC),
                Byte(4): [True, None]}})
            log.info("sniff: asked actor %s (view %s) for its armour models", h.nr, view)
    log.info("%d bots in room %r; Ctrl+C to remove them", len(mgr.bots), args.room)
    try:
        tick = float(mgr.cfg["tick_seconds"])
        next_trace = 0.0
        connected = all if args.duel else any
        while connected(not b.actor.client.closed for b in mgr.bots.values()):
            mgr.tick()
            now = time.monotonic()
            if getattr(args, "trace", False) and now >= next_trace:
                next_trace = now + 1.0
                trace(mgr)
            for nr, t in list(deaths.items()):
                if now - t >= args.respawn and nr in mgr.bots:
                    del deaths[nr]
                    mgr.respawn(mgr.bots[nr])
            await asyncio.sleep(tick)
    finally:
        for r in readers:
            r.cancel()
        if mgr.brain.exp is not None:
            mgr.brain.exp.save()
        await leave_all([b.actor.client for b in mgr.bots.values()])


async def leave_all(clients) -> None:
    clients = [c for c in clients if c is not None and not c.closed]
    if not clients:
        return
    for c in clients:
        if c is not None and not c.closed:
            try:
                c.send_op(Op.LEAVE, {})
            except Exception:
                pass
    await asyncio.sleep(0.2)
    for c in clients:
        if c is not None:
            try:
                await c.close()
            except Exception:
                pass
    log.info("left the room (%d connections closed)", len(clients))


def save_armor_reply(folder: str, actor_nr: int, blob) -> None:
    from .botloadout import split_bytes, voxel_count
    blob = bytes(blob or b"")
    path = Path(folder)
    path.mkdir(parents=True, exist_ok=True)
    out = path / f"armor_reply_actor{actor_nr}_{int(time.time())}.bin"
    out.write_bytes(blob)
    try:
        parts = split_bytes(blob)
        header = list(parts[0]) if parts else []
        log.info("sniff: actor %s armour reply %d bytes -> %s: header %s, parts %s", actor_nr, len(blob), out,
                 header, [(len(p), voxel_count(p)) for p in parts[1:]])
    except Exception as exc:
        log.info("sniff: actor %s armour reply %d bytes -> %s (not a MergeBytes container: %s)", actor_nr,
                 len(blob), out, exc)


_traced: dict = {}


def trace(mgr) -> None:
    fmt = lambda p: "(%.1f,%.2f,%.1f)" % tuple(p) if p else "-"
    now = mgr.clock()
    for b in mgr.bots.values():
        last = _traced.get(b.nr)
        _traced[b.nr] = (b.pos, now)
        speed = math.dist(last[0][::2], b.pos[::2]) / (now - last[1]) if last and now > last[1] else 0.0
        views = []
        for h in mgr.humans.values():
            if h.pos:
                shown, head = mgr.exposure(b.pos, h.pos)
                views.append("h%d@%s team=%s status=%s in_room=%s d=%.1f seen=%.2f head=%s" % (
                    h.nr, fmt(h.pos), h.team, h.status, h.nr in mgr.room.actors, math.dist(b.pos, h.pos), shown, head))
        log.info("trace %s team=%s %s hp=%d status=%s vy=%.2f yaw=%.0f speed=%.2f/%.2f target=%s firing=%s weapon=%s "
                 "ammo=%d %s | %s", b.name, b.team, fmt(b.pos), b.hp, b.status, b.vy, math.degrees(b.yaw), speed,
                 mgr._run_speed(b), b.target, b.firing, b.weapon.name, b.ammo, mgr.brain.describe(b),
                 "; ".join(views) or "no humans")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--room", required=True, help="room name, e.g. 'Room 794' (see --list)")
    ap.add_argument("--server", default="127.0.0.1:4530", help="Photon master host:port (TCP)")
    ap.add_argument("--enemies", type=int, default=3)
    ap.add_argument("--duel", action="store_true", help="one bot per team, ignoring all human players")
    ap.add_argument("--mates", type=int, default=0)
    ap.add_argument("--difficulty", help="random, easy, normal, hard, elite or pro (each bot gets that tier's level, "
                                         "weapons, cards and armour from seeds/bot_tiers.toml; random draws a "
                                         "tier per bot; pro plays elite's loadout like a top player; every tier thinks with cnrbots/botbrain.py)")
    ap.add_argument("--mix", help="tier weights for random, e.g. easy=2,hard=1 (default: default_mix in "
                                  "bot_tiers.toml)")
    ap.add_argument("--gear", help="give every bot this tier's weapons and armour (its brain stays --difficulty's), "
                                   "e.g. --difficulty pro --gear hard for a fair fight against a player's gear")
    ap.add_argument("--tiers", action="store_true", help="tier loadouts even if bots.toml has tiers = false")
    ap.add_argument("--trace", action="store_true", help="log each bot's position, state and view of every human "
                                                        "once a second")
    ap.add_argument("--sniff-armor", metavar="DIR", help="ask every human for its armour models (ArmorDataSync(true), "
                                                         "exactly as a remote client does) and save the replies here")
    ap.add_argument("--respawn", type=float, default=5.0, help="seconds before a dead bot respawns")
    ap.add_argument("--log", metavar="FILE", help="also write the log here (e.g. logs/botclient-<room>-<time>.log)")
    args = ap.parse_args()
    handlers = [logging.StreamHandler()]
    if args.log:
        Path(args.log).parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(args.log, encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s", handlers=handlers)

    def stop(signum, frame):
        raise KeyboardInterrupt
    for name in ("SIGTERM", "SIGBREAK"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        pass
    except Exception:
        log.exception("botclient stopped")
        sys.exit(1)


if __name__ == "__main__":
    main()
