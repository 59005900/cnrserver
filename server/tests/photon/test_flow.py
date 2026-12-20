import asyncio
import unittest

import _path  # noqa: F401

from cnrserver.photon.client import PhotonClient
from cnrserver.photon.codes import Caching, Err, Ev, GameProp, Op, P, PunEv, Receivers
from cnrserver.photon.config import load_config
from cnrserver.photon.protocol16 import Byte, StringArray
from cnrserver.photon.server import PhotonServer

APP_ID = "48afcb98-1b5d-402b-8b7d-6390326ee4b7"
APP_VERSION = "v8.2.0_MB_1.78"


def test_config():
    roles = {r: {"enabled": True, "tcp": 0, "udp": 0} for r in ("nameserver", "master", "gameserver")}
    return load_config(overrides={"listen_host": "127.0.0.1", "public_host": "127.0.0.1", "roles": roles,
                                  "lobby": {"game_list_update_interval_ms": 30, "app_stats_interval_ms": 60000}})


class RoomClientMixin:
    def port(self, role):
        return self.server.ports[(role, self.transport)]

    async def connect(self, role="master", addr=None):
        c = PhotonClient(self.transport)
        if addr:
            host, port = addr.rsplit(":", 1)
        else:
            host, port = "127.0.0.1", self.port(role)
        await c.connect(host, int(port), APP_ID)
        self.clients.append(c)
        return c

    async def master_login(self, user):
        m = await self.connect("master")
        r = await m.request(Op.AUTHENTICATE, {P.APP_VERSION: APP_VERSION, P.APPLICATION_ID: APP_ID,
                                             P.USER_ID: user, P.LOBBY_STATS: True})
        self.assertEqual(r.return_code, 0)
        self.assertIn(P.SECRET, r.params)
        return m, r.params[P.SECRET]

    async def enter_room(self, user, name, nick, visible=False, extra_props=None, plugin="MatchBattle"):
        m, token = await self.master_login(user)
        r = await m.request(Op.JOIN_LOBBY)
        self.assertEqual(r.return_code, 0)
        await m.next_event(Ev.GAME_LIST)
        room_props = {Byte(GameProp.MAX_PLAYERS): Byte(12), Byte(GameProp.IS_OPEN): True,
                      Byte(GameProp.IS_VISIBLE): visible, Byte(GameProp.PROPS_LISTED_IN_LOBBY): StringArray(["21"]),
                      Byte(GameProp.CLEANUP_CACHE_ON_LEAVE): True, "21": 9}
        room_props.update(extra_props or {})
        join = {P.ROOM_NAME: name, P.JOIN_MODE: Byte(1), P.GAME_PROPERTIES: room_props,
                P.CLEANUP_CACHE_ON_LEAVE: True, P.BROADCAST: True, P.PLUGINS: StringArray([plugin]),
                P.PUBLISH_USER_ID: True}
        r = await m.request(Op.JOIN_GAME, join)
        self.assertEqual(r.return_code, 0, r.debug_message)
        addr = r.params[P.ADDRESS]
        self.assertEqual(addr, f"127.0.0.1:{self.port('gameserver')}")
        await m.close()
        g = await self.connect(addr=addr)
        r = await g.request(Op.AUTHENTICATE, {P.APP_VERSION: APP_VERSION, P.APPLICATION_ID: APP_ID, P.SECRET: token})
        self.assertEqual(r.return_code, 0)
        join[P.PLAYER_PROPERTIES] = {Byte(255): nick}
        r = await g.request(Op.JOIN_GAME, join)
        self.assertEqual(r.return_code, 0, r.debug_message)
        return g, r


class Flow(RoomClientMixin, unittest.IsolatedAsyncioTestCase):
    transport = "tcp"

    async def asyncSetUp(self):
        self.server = PhotonServer(test_config())
        await self.server.start()
        self.clients = []

    async def asyncTearDown(self):
        for c in self.clients:
            await c.close()
        await self.server.stop()

    async def test_match_battle_flow(self):
        room = "123456789012"
        a, ra = await self.enter_room("1001", room, "alice")
        self.assertEqual(ra.params[P.ACTOR_NR], 1)
        self.assertEqual(ra.params[P.GAME_PROPERTIES][GameProp.MASTER_CLIENT_ID], 1)
        self.assertEqual(ra.params[P.GAME_PROPERTIES]["21"], 9)
        ev = await a.next_event(Ev.JOIN)
        self.assertEqual((ev.params[P.ACTOR_NR], list(ev.params[P.ACTOR_LIST])), (1, [1]))

        inst = {Byte(0): "Player", Byte(7): 1001, Byte(1): 3.5}
        a.send_op(Op.RAISE_EVENT, {P.CODE: Byte(PunEv.INSTANTIATION), P.DATA: inst,
                                   P.CACHE: Byte(Caching.ADD_TO_ROOM_CACHE)})
        a.send_op(Op.RAISE_EVENT, {P.CODE: Byte(PunEv.RPC), P.DATA: {Byte(0): 5, Byte(3): "OnAwakeRPC"},
                                   P.CACHE: Byte(Caching.ADD_TO_ROOM_CACHE)})
        a.send_op(Op.RAISE_EVENT, {P.CODE: Byte(PunEv.RPC), P.DATA: {Byte(0): 5},
                                   P.CACHE: Byte(Caching.REMOVE_FROM_ROOM_CACHE)})

        m, _ = await self.master_login("1002")
        r = await m.request(Op.JOIN_RANDOM_GAME, {})
        self.assertEqual(r.return_code, Err.NO_RANDOM_MATCH_FOUND)
        await m.close()

        b, rb = await self.enter_room("1002", room, "bob")
        self.assertEqual(rb.params[P.ACTOR_NR], 2)
        others = rb.params[P.PLAYER_PROPERTIES]
        self.assertEqual(others[1][255], "alice")
        self.assertEqual(others[1][253], "1001")
        ev = await b.next_event(Ev.JOIN)
        self.assertEqual(list(ev.params[P.ACTOR_LIST]), [1, 2])
        cached = await b.next_event()
        self.assertEqual((cached.code, cached.params[P.ACTOR_NR], cached.params[P.DATA]),
                         (PunEv.INSTANTIATION, 1, inst))
        ev = await a.next_event(Ev.JOIN)
        self.assertEqual(ev.params[P.ACTOR_NR], 2)
        self.assertEqual(ev.params[P.PLAYER_PROPERTIES][255], "bob")

        b.send_op(Op.RAISE_EVENT, {P.CODE: Byte(PunEv.RPC), P.DATA: {Byte(0): 2001, Byte(5): Byte(3)},
                                   P.RECEIVER_GROUP: Byte(Receivers.ALL)})
        for c in (a, b):
            ev = await c.next_event(PunEv.RPC)
            self.assertEqual(ev.params[P.ACTOR_NR], 2)
            self.assertEqual(ev.params[P.DATA][5], 3)

        a.send_op(Op.RAISE_EVENT, {P.CODE: Byte(PunEv.SEND_SERIALIZE), P.DATA: [1, 2.0]}, reliable=False, channel=1)
        ev = await b.next_event(PunEv.SEND_SERIALIZE)
        self.assertEqual(ev.params[P.DATA], [1, 2.0])
        b.send_op(Op.RAISE_EVENT, {P.CODE: Byte(9), P.ACTOR_LIST: [1]})
        ev = await a.next_event(9)
        self.assertEqual(ev.params[P.ACTOR_NR], 2)

        r = await a.request(Op.SET_PROPERTIES, {P.PROPERTIES: {"a0": Byte(2)}, P.BROADCAST: True})
        self.assertEqual(r.return_code, 0)
        ev = await b.next_event(Ev.PROPERTIES_CHANGED)
        self.assertEqual((ev.params[P.TARGET_ACTOR_NR], ev.params[P.PROPERTIES]), (0, {"a0": 2}))
        r = await b.request(Op.SET_PROPERTIES, {P.PROPERTIES: {"x": Byte(1)}, P.ACTOR_NR: 2, P.BROADCAST: True})
        ev = await a.next_event(Ev.PROPERTIES_CHANGED)
        self.assertEqual(ev.params[P.TARGET_ACTOR_NR], 2)
        self.assertEqual(a.drain_events(), [])
        self.assertEqual(b.drain_events(), [])

        r = await a.request(Op.LEAVE)
        self.assertEqual(r.return_code, 0)
        ev = await b.next_event(Ev.LEAVE)
        self.assertEqual((ev.params[P.ACTOR_NR], ev.params[P.MASTER_CLIENT_ID]), (1, 2))
        self.assertEqual(self.server.world.rooms[room].cache, [])

        await b.close()
        for _ in range(100):
            if room not in self.server.world.rooms:
                break
            await asyncio.sleep(0.02)
        self.assertNotIn(room, self.server.world.rooms)

    async def test_lobby_and_random_match(self):
        watcher, _ = await self.master_login("2000")
        await watcher.request(Op.JOIN_LOBBY)
        await watcher.next_event(Ev.GAME_LIST)
        await self.enter_room("2001", "visible-room", "carol", visible=True)
        upd = await watcher.next_event(Ev.GAME_LIST_UPDATE)
        info = upd.params[P.GAME_LIST]["visible-room"]
        self.assertEqual((info[GameProp.PLAYER_COUNT], info[GameProp.MAX_PLAYERS], info["21"]), (1, 12, 9))
        r = await watcher.request(Op.JOIN_RANDOM_GAME, {P.GAME_PROPERTIES: {"21": 9}})
        self.assertEqual((r.return_code, r.params[P.ROOM_NAME]), (0, "visible-room"))
        r = await watcher.request(Op.JOIN_RANDOM_GAME, {P.GAME_PROPERTIES: {"21": 8}})
        self.assertEqual(r.return_code, Err.NO_RANDOM_MATCH_FOUND)
        r = await watcher.request(Op.FIND_FRIENDS, {1: StringArray(["2001", "nobody"])})
        self.assertEqual(list(r.params[1]), [True, False])
        self.assertEqual(list(r.params[2]), ["visible-room", ""])

    async def test_nameserver(self):
        ns = await self.connect("nameserver")
        r = await ns.request(Op.GET_REGIONS, {P.APPLICATION_ID: APP_ID})
        self.assertIn("eu", list(r.params[P.REGION]))
        r = await ns.request(Op.AUTHENTICATE, {P.APPLICATION_ID: APP_ID, P.APP_VERSION: APP_VERSION, P.REGION: "eu"})
        self.assertEqual(r.params[P.ADDRESS], f"127.0.0.1:{self.port('master')}")

    async def test_errors(self):
        g = await self.connect("gameserver")
        await g.request(Op.AUTHENTICATE, {})
        r = await g.request(Op.JOIN_GAME, {P.ROOM_NAME: "missing"})
        self.assertEqual(r.return_code, Err.GAME_DOES_NOT_EXIST)
        r = await g.request(Op.RAISE_EVENT, {P.CODE: Byte(1)})
        self.assertEqual(r.return_code, Err.OPERATION_NOT_ALLOWED_IN_CURRENT_STATE)
        m = await self.connect("master")
        r = await m.request(Op.JOIN_LOBBY)
        self.assertEqual(r.return_code, Err.OPERATION_NOT_ALLOWED_IN_CURRENT_STATE)


class FlowUdp(Flow):
    transport = "udp"

    async def test_fragmentation(self):
        a, _ = await self.enter_room("3001", "big", "a")
        b, _ = await self.enter_room("3002", "big", "b")
        await a.next_event(Ev.JOIN)
        await a.next_event(Ev.JOIN)
        blob = bytes(range(256)) * 40
        a.send_op(Op.RAISE_EVENT, {P.CODE: Byte(PunEv.RPC), P.DATA: blob})
        ev = await b.next_event(PunEv.RPC)
        self.assertEqual(ev.params[P.DATA], blob)


class TcpPing(unittest.IsolatedAsyncioTestCase):
    async def test_ping(self):
        server = PhotonServer(test_config())
        await server.start()
        try:
            c = PhotonClient("tcp")
            await c.connect("127.0.0.1", server.ports[("master", "tcp")])
            server_time, echoed = await c.tcp_ping()
            self.assertGreaterEqual(echoed, 0)
            await c.close()
        finally:
            await server.stop()


if __name__ == "__main__":
    unittest.main()
