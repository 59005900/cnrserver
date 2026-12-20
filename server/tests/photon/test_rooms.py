import unittest

import _path  # noqa: F401

from cnrserver.photon.codes import Caching, GameProp, Receivers
from cnrserver.photon.envelope import Envelope
from cnrserver.photon.protocol16 import Byte
from cnrserver.photon.rooms import Room


class FakePeer:
    envelope = Envelope()

    def __init__(self):
        self.sent = []

    def send_raw(self, data, reliable=True, channel=0):
        self.sent.append(self.envelope.decode(data).body)


class RoomTests(unittest.TestCase):
    def setUp(self):
        self.room = Room("r", props={Byte(GameProp.MAX_PLAYERS): Byte(2)})
        self.a = self.room.add_actor(FakePeer(), {Byte(255): "alice"}, "u1")
        self.b = self.room.add_actor(FakePeer(), {Byte(255): "bob"}, "u2")

    def test_actor_numbers_and_master(self):
        self.assertEqual((self.a.nr, self.b.nr), (1, 2))
        self.assertEqual(self.room.master_client_id, 1)
        self.assertTrue(self.room.is_full())
        self.assertEqual(self.room.remove_actor(1), 2)
        self.assertEqual(self.room.master_client_id, 2)

    def test_receivers(self):
        r = self.room
        self.assertEqual([x.nr for x in r.select_receivers(1)], [2])
        self.assertEqual([x.nr for x in r.select_receivers(1, Receivers.ALL)], [1, 2])
        self.assertEqual([x.nr for x in r.select_receivers(2, Receivers.MASTER_CLIENT)], [1])
        self.assertEqual([x.nr for x in r.select_receivers(1, Receivers.OTHERS, targets=[1])], [1])
        self.b.groups.add(5)
        self.assertEqual([x.nr for x in r.select_receivers(1, Receivers.ALL, group=5)], [2])

    def test_room_cache_filters(self):
        r = self.room
        r.apply_caching(Caching.ADD_TO_ROOM_CACHE, 202, 1, {Byte(7): 1001}, b"x", None)
        r.apply_caching(Caching.ADD_TO_ROOM_CACHE, 202, 1, {Byte(7): 1002}, b"y", None)
        r.apply_caching(Caching.ADD_TO_ROOM_CACHE, 200, 2, {Byte(0): 1001}, b"z", None)
        r.apply_caching(Caching.ADD_TO_ROOM_CACHE_GLOBAL, 50, 2, None, None, None)
        self.assertFalse(r.apply_caching(Caching.REMOVE_FROM_ROOM_CACHE, 202, 1, {Byte(7): 1001}, None, [1]))
        self.assertEqual([e.data for e in r.cache if e.code == 202], [{Byte(7): 1002}])
        r.remove_cached(0, [1], None)
        self.assertEqual([e.code for e in r.cache], [200, 50])
        r.remove_actor(2)
        self.assertEqual([e.code for e in r.cache], [50])

    def test_actor_cache_merge(self):
        from cnrserver.photon.protocol16 import Protocol16
        r, c = self.room, Protocol16()
        r.apply_caching(Caching.REPLACE_CACHE, 9, 1, {"a": 1}, c.encode({"a": 1}), None)
        r.apply_caching(Caching.MERGE_CACHE, 9, 1, {"b": 2}, c.encode({"b": 2}), None, c)
        e = r.actor_cache[(1, 9)]
        self.assertEqual(e.data, {"a": 1, "b": 2})
        self.assertEqual(c.decode(e.raw), {"a": 1, "b": 2})
        self.assertFalse(r.apply_caching(Caching.REMOVE_CACHE, 9, 1, None, None, None))
        self.assertEqual(r.actor_cache, {})

    def test_properties(self):
        r = self.room
        ok, applied = r.set_room_props({"map": "21", Byte(GameProp.IS_OPEN): False}, None)
        self.assertTrue(ok and not r.is_open)
        ok, _ = r.set_room_props({"map": None}, None)
        self.assertNotIn("map", r.props)
        ok, _ = r.set_room_props({Byte(248): 2}, {Byte(248): 2})
        self.assertFalse(ok)
        ok, _ = r.set_room_props({Byte(248): 2}, {Byte(248): 1})
        self.assertTrue(ok)
        self.assertEqual(r.master_client_id, 2)
        ok, _ = r.set_room_props({Byte(248): 9}, None)
        self.assertFalse(ok)
        ok, applied = r.set_actor_props(1, {"x": 1}, None)
        self.assertEqual(self.a.props["x"], 1)

    def test_lobby_props(self):
        r = self.room
        r.set_room_props({"C0": 9, Byte(GameProp.PROPS_LISTED_IN_LOBBY): ["C0"]}, None)
        lp = r.lobby_props()
        self.assertEqual(lp[GameProp.PLAYER_COUNT], 2)
        self.assertIsInstance(lp[GameProp.PLAYER_COUNT], Byte)
        self.assertEqual(lp["C0"], 9)


if __name__ == "__main__":
    unittest.main()
