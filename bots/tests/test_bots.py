import math
import random
import struct
import unittest

import _path  # noqa: F401

from cnrbots import bots as botlib
from cnrbots import serverplugin
from cnrserver.photon import maps
from cnrserver.photon.codes import Ev, P
from cnrserver.photon.customtypes import Quaternion, Vector3
from cnrserver.photon.envelope import Envelope
from cnrserver.photon.matchbattle import COUNTDOWN, IN_GAME, NEXT_ROUND, MatchBattlePlugin, MatchHub
from cnrserver.photon.protocol16 import Byte, Protocol16, Short
from cnrserver.photon.rooms import Room

COP, ROBBER = botlib.COP, botlib.ROBBER
HAVE_MAP = maps.load("21") is not None


class RecordingPeer:
    def __init__(self, user_id):
        self.user_id = user_id
        self.envelope = Envelope(Protocol16())
        self.data = {}
        self.events = []

    def send_raw(self, data, reliable=True, channel=0):
        self.events.append(self.envelope.decode(data).body)

    def of(self, code):
        return [e for e in self.events if e.code == code]

    def rpcs(self, method=None):
        out = []
        for e in self.of(botlib.EV_RPC):
            d = e.params[P.DATA]
            name = botlib.RPC_NAMES.get(d[5])
            args = list(d.get(4) or [])
            if name == "CustomRPC":
                name, args = args[0], args[1:]
            if method is None or name == method:
                out.append((e.params[P.ACTOR_NR], d[0], name, args))
        return out


def make_room(*humans):
    room = Room("42", props={"map": "21"}, publish_user_id=True)
    peers = []
    for uid, name in humans:
        peer = RecordingPeer(uid)
        room.add_actor(peer, {Byte(255): name}, uid)
        peers.append(peer)
    return room, peers


def manager(room, **cfg):
    clock = [0.0]
    weapon = botlib.Weapon(3, "AK47", 5, 23.0, 77.0)
    m = botlib.BotManager(room, {"enabled": True, "experience": "memory", **cfg}, rng=random.Random(5), clock=lambda: clock[0],
                          catalog=lambda wid: weapon)
    return m, clock


def serialize_values(event):
    return event.params[P.DATA][Short(10)]


class Wire(unittest.TestCase):
    def test_damage_event_args_tags(self):
        buf = botlib.encode_damage(7, 23, "AK47", 7, 1, True, 77.0)
        self.assertEqual(buf[:6], bytes([0x08, 7, 0x10, 23, 0x1a, 4]))
        self.assertIn(bytes([0x3d]) + struct.pack("<f", 77.0), buf)
        self.assertEqual(botlib.decode_damage(buf), {"attacker": 7, "damage": 23, "weapon": "AK47",
                                                     "weapon_type": 7, "headshot": True, "weapon_level": 1,
                                                     "arp": 77.0, "ignore_armor": False, "weakness": 0.0})

    def test_death_event_args(self):
        buf = botlib.encode_death(3, 1, False, [(1, 80, False), (2, 30, True)], "MP5KA5", 6)
        d = botlib.decode_death(buf)
        self.assertEqual((d["dead"], d["killer"], d["headshot"]), (3, 1, False))
        self.assertEqual(d["hurts"], [{"id": 1, "hurt": 80, "assist": False}, {"id": 2, "hurt": 30, "assist": True}])
        self.assertTrue(buf.endswith(bytes([0x50]) + botlib.pb_varint(-1)))

    def test_weapon_sync_data(self):
        self.assertEqual(botlib.encode_weapons([(3, 1)]), bytes([0x0a, 6, 0x08, 3, 0x10, 1, 0x18, 1]))


class Spawn(unittest.TestCase):
    def setUp(self):
        self.room, (self.human,) = make_room(("100001", "Me"))
        self.bots, self.clock = manager(self.room)
        self.bots.load_map("21")

    def test_join_instantiate_and_serialize(self):
        bot = self.bots.add(ROBBER)
        self.assertTrue(bot.actor.virtual)
        self.assertEqual(self.room.master_client_id, 1)
        join = self.human.of(Ev.JOIN)[-1]
        self.assertEqual(join.params[P.ACTOR_NR], bot.nr)
        props = join.params[P.PLAYER_PROPERTIES]
        self.assertEqual(props[255], bot.name)
        self.assertEqual(props[253], str(bot.avatar_id))
        self.assertEqual((props["x"], props["a"], props["9"]), (ROBBER, bot.level, 100))
        self.bots.respawn_all()
        inst = self.human.of(botlib.EV_INSTANTIATE)[-1]
        self.assertEqual(inst.params[P.ACTOR_NR], bot.nr)
        ev = inst.params[P.DATA]
        self.assertEqual((ev[0], ev[7]), ("NewPlayer", bot.nr * 1000 + 1))
        skin, uv, weapons, icon_type, icon, armor = ev[5]
        self.assertEqual((skin[:5], uv, icon_type, icon, armor), ("Skin_", None, 0, 1, b""))
        self.assertEqual(weapons, botlib.encode_weapons([(3, 1)]))
        self.assertEqual([e.code for e in self.room.cached_events_for_join()], [botlib.EV_INSTANTIATE])
        view, compressed, nulls, pos, rot, pitch, hp, status, team = serialize_values(
            self.human.of(botlib.EV_SERIALIZE)[-1])
        self.assertEqual((view, compressed, nulls, hp, status, team), (bot.view_id, False, None, 100, 1, ROBBER))
        self.assertIsInstance(pos, Vector3)
        self.assertIsInstance(rot, Quaternion)
        if HAVE_MAP:
            spots = {(x, y - 0.5 + maps.SKIN, z) for x, y, z in self.bots.map.points(maps.TEAM_B_BIRTH)}
            self.assertIn((pos.x, round(pos.y, 4), pos.z), {(x, round(y, 4), z) for x, y, z in spots})

    def test_master_client_is_never_a_bot(self):
        bot = self.bots.add(COP)
        other = RecordingPeer("100002")
        late = self.room.add_actor(other, {}, "100002")
        self.assertEqual(self.room.remove_actor(1), late.nr)
        self.assertNotEqual(self.room.master_client_id, bot.nr)

    def test_remove_all_sends_leave(self):
        bot = self.bots.add(COP)
        self.bots.remove_all()
        self.assertNotIn(bot.nr, self.room.actors)
        self.assertEqual(self.human.of(Ev.LEAVE)[-1].params[P.ACTOR_NR], bot.nr)


class Combat(unittest.TestCase):
    def setUp(self):
        self.room, (self.human,) = make_room(("100001", "Me"))
        self.bots, self.clock = manager(self.room, difficulties={"normal": {
            "accuracy": 1.0, "reaction_seconds": 0.0, "headshot_chance": 0.0, "shots_per_second": 10.0}})
        self.bots.load_map("21")
        self.kills = []
        self.bots.on_kill = lambda killer, victim, hs, hurts: self.kills.append((killer, victim, hs, hurts))

    def human_at(self, pos, team=COP, status=1):
        data = {Byte(0): 0, Byte(1): Short(0), Short(10): [1001, False, None, Vector3(*pos),
                                                           Quaternion(), 0.0, Byte(100), Byte(status), Byte(team)]}
        self.bots.on_event(self.room.actors[1], botlib.EV_SERIALIZE, data, {})

    def test_bot_shoots_a_visible_human(self):
        bot = self.bots.add(ROBBER)
        self.bots.respawn_all()
        self.bots.set_active(True)
        x, y, z = bot.pos
        self.human_at((x - 3, y, z))
        for i in range(5):
            self.clock[0] += 0.15
            self.bots.tick()
        fire = self.human.rpcs("FireStatusSync")
        self.assertEqual(fire[0][1:], (bot.view_id, "FireStatusSync", [2]))
        hits = self.human.rpcs("PlayerDamageStrOnline")
        self.assertTrue(hits)
        sender, view, _, (payload,) = hits[0]
        self.assertEqual((sender, view), (bot.nr, botlib.SCENE_VIEW_ID))
        dmg = botlib.decode_damage(payload)
        self.assertEqual((dmg["attacker"], dmg["damage"], dmg["weapon"]), (bot.nr, 23, "AK47_1"))

    def test_friendly_and_dead_humans_are_ignored(self):
        bot = self.bots.add(COP)
        self.bots.respawn_all()
        self.bots.set_active(True)
        self.human_at(bot.pos, team=COP)
        self.clock[0] += 0.15
        self.bots.tick()
        self.human_at(bot.pos, team=ROBBER, status=3)
        self.clock[0] += 0.15
        self.bots.tick()
        self.assertFalse(self.human.rpcs("PlayerDamageStrOnline"))

    def test_human_kills_bot(self):
        bot = self.bots.add(ROBBER)
        self.bots.respawn_all()
        self.bots.set_active(True)
        self.human_at((0, 0, 0))
        hit = ["PlayerDamageStrOnline", botlib.encode_damage(1, 60, "MP5KA5", 6, 1, False, 43.0)]
        rpc = {Byte(0): 1, Byte(2): 0, Byte(5): Byte(3), Byte(4): hit}
        for _ in range(2):
            self.bots.on_event(self.room.actors[1], botlib.EV_RPC, rpc, {P.ACTOR_LIST: [bot.nr]})
        self.assertFalse(bot.alive)
        killer, victim, headshot, hurts = self.kills[0]
        self.assertEqual((killer, victim, hurts), (1, bot, {1: 120}))
        sender, view, name, (payload,) = self.human.rpcs("AddOneKill")[0]
        death = botlib.decode_death(payload)
        self.assertEqual((sender, view, death["dead"], death["killer"]), (bot.nr, 1, bot.nr, 1))
        self.assertEqual(self.room.actors[bot.nr].props["f"], 1)
        self.assertEqual(serialize_values(self.human.of(botlib.EV_SERIALIZE)[-1])[7], botlib.DEAD)

    def test_bot_credited_for_human_kill(self):
        bot = self.bots.add(ROBBER)
        death = botlib.encode_death(1, bot.nr, True, [], "AK47", 7)
        rpc = {Byte(0): 1, Byte(2): 0, Byte(5): Byte(3), Byte(4): ["AddOneKill", death]}
        self.bots.on_event(self.room.actors[1], botlib.EV_RPC, rpc, {})
        self.assertEqual((bot.kills, self.room.actors[bot.nr].props["e"]), (1, 1))

    def test_armor_request_answered(self):
        bot = self.bots.add(ROBBER)
        rpc = {Byte(0): bot.view_id, Byte(2): 0, Byte(5): Byte(0), Byte(4): [True, b""]}
        self.bots.on_event(self.room.actors[1], botlib.EV_RPC, rpc, {P.ACTOR_LIST: [bot.nr]})
        sender, view, name, (shown, data) = self.human.rpcs("ArmorDataSync")[0]
        self.assertEqual((view, name, shown), (bot.view_id, "ArmorDataSync", False))
        from cnrbots import botloadout
        self.assertEqual(botloadout.split_bytes(bytes(data)), [b"\x00"])

    def test_bots_fight_each_other(self):
        self.bots.map = None
        a, b = self.bots.add(COP), self.bots.add(ROBBER)
        self.bots.respawn_all()
        self.bots.set_active(True)
        b.pos = (a.pos[0] + 4, a.pos[1], a.pos[2])
        for _ in range(60):
            self.clock[0] += 0.15
            self.bots.tick()
            if self.kills:
                break
        self.assertTrue(self.kills)
        killer, victim, _, _ = self.kills[0]
        self.assertNotEqual(killer.team, victim.team)
        self.assertTrue(self.human.rpcs("AddOneKill"))

    @unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
    def test_bots_walk_on_the_map_without_entering_walls(self):
        bot = self.bots.add(ROBBER)
        self.bots.respawn_all()
        self.bots.set_active(True)
        start, farthest = bot.pos, 0.0
        for _ in range(100):
            self.clock[0] += 0.15
            self.bots.tick()
            x, y, z = bot.pos
            self.assertTrue(self.bots.map.body_free(x, y, z))
            farthest = max(farthest, abs(x - start[0]) + abs(z - start[2]))
        self.assertGreater(farthest, 5)


class Brain(unittest.TestCase):
    def setUp(self):
        self.room, (self.human,) = make_room(("100001", "Me"))
        self.bots, self.clock = manager(self.room, difficulties={"normal": {
            "accuracy": 1.0, "reaction_seconds": 0.0, "aim_seconds": 0.0, "shots_per_second": 10.0,
            "burst": [100, 100], "magazine": 3, "reload_seconds": 1.0, "turn_degrees_per_second": 3600.0}})
        self.bots.on_kill = lambda *a: None

    def run_ticks(self, n):
        for _ in range(n):
            self.clock[0] += 0.15
            self.bots.tick()

    def human_at(self, pos, team=COP):
        data = {Short(10): [1001, False, None, Vector3(*pos), Quaternion(), 0.0, Byte(100), Byte(1), Byte(team)]}
        self.bots.on_event(self.room.actors[1], botlib.EV_SERIALIZE, data, {})

    def test_magazine_runs_dry_and_reloads(self):
        bot = self.bots.add(ROBBER)
        self.bots.respawn_all()
        self.bots.set_active(True)
        x, y, z = bot.pos
        self.human_at((x, y, z + 10))
        self.run_ticks(20)
        hits = self.human.rpcs("PlayerDamageStrOnline")
        status = [args[0] for _, _, _, args in self.human.rpcs("FireStatusSync")]
        self.assertGreaterEqual(status.count(botlib.FIRE_RELOAD), 2)
        self.assertTrue(2 <= len(hits) <= 12, len(hits))

    def test_melee_bot_closes_in_before_hitting(self):
        bot = self.bots.add(ROBBER)
        bot.weapon = botlib.Weapon(9, "Knife", 1, 40.0, 0.0)
        self.bots.respawn_all()
        self.bots.set_active(True)
        x, y, z = bot.pos
        self.human_at((x, y, z + 12))
        self.run_ticks(2)
        self.assertFalse(self.human.rpcs("PlayerDamageStrOnline"))
        self.run_ticks(30)
        self.assertLess(math.dist(bot.pos, (x, y, z + 12)), 2.6)
        self.assertTrue(self.human.rpcs("PlayerDamageStrOnline"))

    @unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
    def test_route_reaches_the_enemy_spawn(self):
        from cnrbots import botnav
        vmap = maps.load("21")
        nav = botnav.Navigator(vmap)
        (ax, ay, az), (bx, by, bz) = vmap.points(maps.TEAM_A_BIRTH)[0], vmap.points(maps.TEAM_B_BIRTH)[0]
        start, goal = nav.walker.spawn(ax, ay, az), nav.walker.spawn(bx, by, bz)
        path = nav.path(start, goal)
        self.assertTrue(path)
        self.assertLess(math.dist(path[-1][::2], goal[::2]), 1.5)
        prev = start
        for p in path:
            self.assertTrue(nav.walker.straight(prev, p), (prev, p))
            prev = p

    @unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
    def test_bots_find_each_other_across_the_map(self):
        self.bots.load_map("21")
        self.bots.skill.update(accuracy=0.5, magazine=30, burst=[3, 6])
        self.bots.add(COP)
        self.bots.add(ROBBER)
        kills = []
        self.bots.on_kill = lambda k, v, hs, h: kills.append(v)
        self.bots.respawn_all()
        self.bots.set_active(True)
        for _ in range(1200):
            self.run_ticks(1)
            if kills:
                break
        self.assertTrue(kills)


class Placement(unittest.TestCase):
    def test_standing_height_matches_a_player(self):
        room, _ = make_room(("100001", "Me"))
        bots, _ = manager(room)
        bots.load_map("21")
        if not bots.map:
            self.skipTest("map.zip not extracted (scripts/extract_8_2_0.py)")
        bot = bots.add(COP)
        for x, y, z in bots.map.points(maps.TEAM_A_BIRTH):
            bot.pos = bots.walker.spawn(x, y, z)
            bots.serialize(bot)
            sent = serialize_values(room.actors[1].peer.of(botlib.EV_SERIALIZE)[-1])[3]
            self.assertEqual((sent.x, sent.z), (x, z))
            self.assertAlmostEqual(sent.y, y - 0.5 + maps.SKIN, places=5)

    def test_partial_blocks(self):
        from cnrserver.photon import blockshapes
        chunk = bytearray(18 * 18 * 16 * 4)

        def put(x, y, z, block, direction=0):
            o = ((y * 18 + x + 1) * 18 + z + 1) * 4
            chunk[o:o + 4] = bytes([block & 0xFF, block >> 8, 17, direction])

        for x in range(4):
            put(x, 0, 0, 0x1709)
        put(1, 1, 0, 0x2c, 7)
        put(2, 1, 0, 0xab)
        put(3, 1, 0, 0x6)
        vmap = maps.VoxelMap({"0_0_0": bytes(chunk)})
        self.assertEqual(blockshapes.span(0x2c, 3), blockshapes.UPPER_HALF)
        self.assertEqual(vmap.ground(0, 0, 0.5), 0.5)
        self.assertEqual(vmap.ground(1, 0, 0.5), 1.0)
        self.assertEqual(vmap.ground(2, 0, 0.5), 0.5625)
        self.assertEqual(vmap.ground(3, 0, 0.5), 0.5)
        self.assertTrue(vmap.body_free(0, 0.5, 0))
        self.assertFalse(vmap.body_free(0.2, 0.5, 0))

    def _run(self, name, ticks=800):
        room, (human,) = make_room(("100001", "Me"))
        bots, clock = manager(room, brain_wait=True)
        bots.damage_bot = lambda *args, **kwargs: None
        bots.load_map(name)
        if not bots.map:
            self.skipTest("map.zip not extracted (scripts/extract_8_2_0.py)")
        for team in (COP, COP, COP, ROBBER, ROBBER, ROBBER):
            bots.add(team)
        bots.respawn_all()
        bots.set_active(True)
        tracks = {b.nr: [] for b in bots.bots.values()}
        for _ in range(ticks):
            clock[0] += 0.15
            bots.tick()
            for b in bots.bots.values():
                tracks[b.nr].append(b.pos)
        return bots.map, tracks

    def check_tracks(self, name):
        vmap, tracks = self._run(name)
        moved = 0
        for nr, track in tracks.items():
            for a, b in zip(track, track[1:]):
                moved += math.dist(a[::2], b[::2]) > 0
                self.assertTrue(vmap.body_free(*b), (name, nr, b))
                n = max(1, int(math.dist(a, b) / 0.05))
                for i in range(1, n):
                    t = i / n
                    p = tuple(a[k] + (b[k] - a[k]) * t for k in range(3))
                    self.assertTrue(vmap.body_free(*p), (name, nr, a, b, p))
                g = vmap.ground(b[0], b[2], b[1], 0.0, 0.0)
                support = max((vmap.ground(b[0] + ox, b[2] + oz, b[1], 0.0, 0.0) or -99)
                              for ox, oz in ((0, 0), (.38, 0), (-.38, 0), (0, .38), (0, -.38)))
                if support != b[1]:
                    self.assertTrue(g is None or g < b[1], (name, nr, b, g))
        self.assertGreater(moved, 1000)

    @unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
    def test_no_overlap_on_map_1(self):
        self.check_tracks("1")

    @unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
    def test_no_overlap_on_map_21(self):
        self.check_tracks("21")


def house_map():
    chunk = bytearray(18 * 18 * 16 * 4)

    def put(x, y, z, block, direction=0):
        o = ((y * 18 + x + 1) * 18 + z + 1) * 4
        chunk[o:o + 4] = bytes([block & 0xFF, block >> 8, 17, direction])

    for x in range(16):
        for z in range(16):
            put(x, 0, z, 0x1709)
    for x in range(5, 12):
        for z in range(3, 10):
            edge = x in (5, 11) or z in (3, 9)
            for y in (1, 2):
                if edge and not (x == 5 and z == 6):
                    put(x, y, z, 0x1709)
            put(x, 3, z, 0x1709)
    put(1, 1, 13, 0x1709)
    put(1, 2, 13, 0x2c, 7)
    put(3, 1, 13, 0x1709)
    put(3, 2, 13, 0x1709)
    put(1, 1, 1, 0x8001)
    return maps.VoxelMap({"0_0_0": bytes(chunk)})


class Tactics(unittest.TestCase):
    def test_doorway_room_and_jumps(self):
        from cnrbots import botnav
        vmap = house_map()
        nav = botnav.Navigator(vmap)
        info = nav.info
        inside = info.index[nav.key(8, 0.5, 6)]
        door = info.index[nav.key(5, 0.5, 6)]
        self.assertTrue(info.roofed[inside])
        self.assertGreaterEqual(info.building[inside], 0)
        self.assertEqual(info.building[door], info.building[inside])
        self.assertTrue(info.choke[door])
        path = nav.path((1.0, 0.5, 1.0), (8.0, 0.5, 6.0))
        self.assertLess(math.dist(path[-1][::2], (8, 6)), 0.01)
        self.assertIn(nav.key(5, 0.5, 6), nav.last_nodes)
        self.assertIn(nav.key(1, 2.0, 13), info.index)
        self.assertNotIn(nav.key(3, 2.5, 13), info.index)
        self.assertNotIn(nav.key(8, 3.5, 6), info.index)

    def test_sweep_is_exact(self):
        vmap = house_map()
        self.assertTrue(vmap.body_free(3.9, 0.5, 3.3) and vmap.body_free(4.7, 0.5, 1.9))
        self.assertFalse(vmap.sweep_free(3.9, 3.3, 4.7, 1.9, 0.5))
        self.assertTrue(vmap.sweep_free(4.0, 4.0, 4.0, 1.0, 0.5))

    def test_bots_walk_into_the_room(self):
        room, _ = make_room(("100001", "Me"))
        bots, clock = manager(room, view_distance=0.0, roam={"building_chance": 1.0})
        bots.map = house_map()
        from cnrbots import botnav
        bots.nav = botnav.for_map(bots.map)
        bots.walker = bots.nav.walker
        bot = bots.add(COP)
        bots.respawn_all()
        bots.set_active(True)
        for _ in range(400):
            clock[0] += 0.15
            bots.tick()
        self.assertGreater(bot.roamed["roam_roofed"], 20)
        self.assertTrue(bot.roamed["buildings"])

    def roam(self, name, minutes):
        room, _ = make_room(("100001", "Me"))
        bots, clock = manager(room, brain="legacy", view_distance=0.0)
        bots.load_map(name)
        if not bots.map:
            self.skipTest("map.zip not extracted (scripts/extract_8_2_0.py)")
        for team in (COP, COP, COP, ROBBER, ROBBER, ROBBER):
            bots.add(team)
        bots.respawn_all()
        bots.set_active(True)
        for _ in range(int(minutes * 60 / 0.15)):
            clock[0] += 0.15
            bots.tick()
        info = bots.nav.info
        roam = sum(b.roamed["roam"] for b in bots.bots.values())
        inside = sum(b.roamed["roam_roofed"] for b in bots.bots.values()) / roam
        seen = set().union(*(b.roamed["buildings"] for b in bots.bots.values()))
        share = sum(info.roofed) / len(info.cells)
        return inside, share, len(seen), len(info.buildings)

    @unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
    def test_roaming_visits_interiors_on_map_1(self):
        inside, share, seen, total = self.roam("1", 5)
        self.assertGreater(inside, 0.0)
        self.assertGreaterEqual(seen, 3, (inside, share, seen, total))

    @unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
    def test_roaming_visits_interiors_on_map_21(self):
        inside, share, seen, total = self.roam("21", 5)
        self.assertGreater(inside, share * 1.2, (inside, share, seen, total))
        self.assertGreaterEqual(seen, 6, (inside, share, seen, total))

    @unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
    def test_reloading_bot_takes_cover(self):
        room, _ = make_room(("100001", "Me"))
        bots, clock = manager(room, brain="legacy", difficulties={"normal": {"tactics": 1.0, "accuracy": 0.0}})
        bots.load_map("21")
        info = bots.nav.info
        a, b = bots.add(COP), bots.add(ROBBER)
        bots.respawn_all()
        bots.set_active(True)
        for i in range(len(info.cells)):
            p = info.pos(i)
            if info.cover[i] >= 3 or info.roofed[i]:
                continue
            spots = [info.pos(j) for j in info.near(p, 4.0) if info.cover[j] >= 2]
            far = [info.pos(j) for j in info.near(p, 14.0) if 9 < math.dist(info.pos(j)[::2], p[::2]) and
                   bots.line_of_sight(p, info.pos(j)) and abs(info.pos(j)[1] - p[1]) < 0.1]
            if spots and far and bots._find_cover(type("B", (), {"pos": p})(), far[0], 4.0):
                a.pos, b.pos = p, far[0]
                break
        else:
            self.skipTest("no open spot with cover nearby")
        a.ammo = 0
        clock[0] += 0.15
        bots.tick()
        a.seen_at[b.nr] = -10.0
        a.yaw = math.atan2(b.pos[0] - a.pos[0], b.pos[2] - a.pos[2])
        for _ in range(4):
            clock[0] += 0.15
            bots.tick()
            if a.cover:
                break
        self.assertIsNotNone(a.cover)
        self.assertFalse(bots.line_of_sight(b.pos, a.cover[0]))

    def test_team_call_out(self):
        room, _ = make_room(("100001", "Me"))
        bots, clock = manager(room)
        a, b, c = bots.add(COP), bots.add(COP), bots.add(ROBBER)
        bots.respawn_all()
        a.pos, b.pos = (0.0, 0.0, 0.0), (10.0, 0.0, 0.0)
        bots._call_out(a, (5.0, 0.0, 20.0), 1.0)
        self.assertEqual(b.memory, ((5.0, 0.0, 20.0), 1.0))
        self.assertIsNone(c.memory)

    def test_flank_point_is_off_the_straight_line(self):
        room, _ = make_room(("100001", "Me"))
        bots, clock = manager(room)
        bots.load_map("21")
        if not bots.map:
            self.skipTest("map.zip not extracted (scripts/extract_8_2_0.py)")
        info = bots.nav.info
        bot = bots.add(COP)
        bot.pos = info.pos(0)
        spot = max((info.pos(i) for i in range(0, len(info.cells), 50)), key=lambda p: math.dist(p, bot.pos))
        offs = []
        for _ in range(10):
            v = bots._flank_point(bot, spot)
            if v:
                dx, dz = spot[0] - bot.pos[0], spot[2] - bot.pos[2]
                offs.append(abs((v[0] - bot.pos[0]) * dz - (v[2] - bot.pos[2]) * dx) / math.hypot(dx, dz))
        self.assertTrue(offs)
        self.assertGreater(sum(offs) / len(offs), 3.0)

    def test_difficulty_mix(self):
        room, _ = make_room(("100001", "Me"))
        diffs = {"easy": {"accuracy": 0.1}, "normal": {}, "hard": {"accuracy": 0.9}}
        bots, _ = manager(room, difficulty="random", mix={"easy": 1, "hard": 3}, difficulties=diffs)
        tiers = [bots.pick_difficulty() for _ in range(400)]
        self.assertEqual(set(tiers), {"easy", "hard"})
        self.assertGreater(tiers.count("hard"), tiers.count("easy") * 2)
        bot = bots.add(COP)
        self.assertEqual(bot.skill["accuracy"], diffs[bot.tier]["accuracy"])
        fixed, _ = manager(room, difficulty="hard", difficulties=diffs)
        self.assertEqual({fixed.pick_difficulty() for _ in range(20)}, {"hard"})


class Tiers(unittest.TestCase):
    def make(self, **cfg):
        from cnrbots import botloadout
        room, (human,) = make_room(("100001", "Me"))
        bots, clock = manager(room, tiers=True, **cfg)
        return room, human, bots, clock, botloadout

    def test_elite_bot_shows_its_tier(self):
        room, human, bots, clock, bl = self.make(difficulty="elite")
        bot = bots.add(ROBBER)
        lo = bot.loadout
        self.assertEqual(bot.tier, "elite")
        props = room.actors[bot.nr].props
        self.assertTrue(70 <= props["a"] <= 100)
        self.assertEqual(props["z"], bl.armor_value(lo))
        self.assertEqual(lo.weapons[int(props["d"])].id, bot.weapon.id)
        self.assertIn(bot.weapon.type, (5, 7))
        bots.respawn_all()
        data = human.of(botlib.EV_INSTANTIATE)[-1].params[P.DATA][Byte(5)]
        self.assertEqual(list(data), bl.instantiate_data(lo))
        st = bl.stats(lo, bot.windex)
        self.assertEqual(bot.skill["magazine"], st.clip)
        self.assertAlmostEqual(bot.skill["shots_per_second"], 1 / st.shot_interval)

    def test_weapon_switching(self):
        room, human, bots, clock, bl = self.make(difficulty="elite")
        bot = bots.add(ROBBER)
        bots.respawn_all()
        ws = bot.loadout.weapons
        melee = [i for i, w in enumerate(ws) if w.type == 1]
        self.assertTrue(melee and len(ws) >= 3)
        bots._pick_weapon(bot, 1.5, 10.0)
        self.assertEqual(bot.windex, melee[0])
        self.assertEqual(room.actors[bot.nr].props["d"], melee[0])
        self.assertEqual(bot.weapon.id, ws[melee[0]].id)
        bots._pick_weapon(bot, 25.0, 10.5)
        self.assertIn(ws[bot.windex].type, (5, 7))
        self.assertGreater(bot.switch_until, 10.5)
        bot.ammo = 0
        before = bot.windex
        bots._pick_weapon(bot, 25.0, 20.0)
        self.assertNotEqual(bot.windex, before)
        self.assertEqual(bot.mags[before], 0)

    def _ranged_kit(self, bots, bot, bl):
        import dataclasses
        lo = bot.loadout
        rifle = next(w for w in lo.weapons if w.type == bl.RIFLE)
        melee = next(w for w in lo.weapons if w.type == bl.MELEE)
        base = {k: v for k, v in rifle.card_values.items() if k not in (bl.SHORT, bl.LONG)}
        close = dataclasses.replace(rifle, role="close", card_values={**base, bl.SHORT: 320})
        far = dataclasses.replace(rifle, role="long", card_values={**base, bl.LONG: 320})
        indoor = dataclasses.replace(close, role="indoor")
        lo.weapons = [close, far, indoor, melee]
        bot.wstats = [bl.stats(lo, w) for w in lo.weapons]
        bot.mags = {i: st.clip for i, st in enumerate(bot.wstats)}
        bot.stats = None
        bots._wield(bot, 0, announce=False)
        return bot.wstats[0].near_distance

    def test_switches_by_range_and_roof(self):
        room, human, bots, clock, bl = self.make(difficulty="elite")
        bot = bots.add(ROBBER)
        bots.respawn_all()
        near = self._ranged_kit(bots, bot, bl)
        bots._indoors = lambda pos: False
        bots._pick_weapon(bot, near + 8, 10.0)
        self.assertEqual(bot.loadout.weapons[bot.windex].role, "long")
        self.assertEqual(room.actors[bot.nr].props["d"], 1)
        bots._pick_weapon(bot, near / 2, 20.0)
        self.assertEqual(bot.loadout.weapons[bot.windex].role, "close")
        bots._pick_weapon(bot, near / 2, 20.5)
        bots._indoors = lambda pos: True
        bots._pick_weapon(bot, near / 2, 21.0)
        self.assertEqual(bot.loadout.weapons[bot.windex].role, "close")
        bots._pick_weapon(bot, near / 2, 30.0)
        self.assertEqual(bot.loadout.weapons[bot.windex].role, "indoor")

    def test_switch_takes_time_and_stats_follow_the_weapon(self):
        room, human, bots, clock, bl = self.make(difficulty="elite")
        bot = bots.add(ROBBER)
        bots.respawn_all()
        near = self._ranged_kit(bots, bot, bl)
        self.assertEqual(bot.stats.near_range, 0.32)
        bots._indoors = lambda pos: False
        bots._pick_weapon(bot, near + 8, 10.0)
        self.assertEqual((bot.windex, bot.stats.near_range, bot.stats.long_range), (1, 0.0, 0.32))
        self.assertEqual(bot.switch_until, 10.0 + bots.cfg.get("switch_seconds", 0.5))
        far = bl.stats(bot.loadout, 1)
        self.assertEqual((bot.weapon.power, bot.skill["magazine"]), (float(far.power), far.clip))
        bots._pick_weapon(bot, 1.5, 20.0)
        melee = bl.stats(bot.loadout, 3)
        self.assertEqual((bot.weapon.type, bot.weapon.power), (bl.MELEE, float(melee.power)))
        self.assertGreater(melee.move_speed, far.move_speed)

    def test_more_enemies_favour_bigger_magazines(self):
        room, human, bots, clock, bl = self.make(difficulty="elite")
        bot = bots.add(ROBBER)
        bots.respawn_all()
        self._ranged_kit(bots, bot, bl)
        one = bots._weapon_score(bot, 1, 10.0, False, 1)
        four = bots._weapon_score(bot, 1, 10.0, False, 4)
        self.assertGreater(four, one)

    def test_elite_armor_reply_is_the_model(self):
        room, human, bots, clock, bl = self.make(difficulty="elite")
        bot = bots.add(ROBBER)
        rpc = {Byte(0): bot.view_id, Byte(2): 0, Byte(5): Byte(0), Byte(4): [True, None]}
        bots.on_event(room.actors[1], botlib.EV_RPC, rpc, {P.ACTOR_LIST: [bot.nr]})
        sender, view, name, (shown, data) = human.rpcs("ArmorDataSync")[0]
        self.assertEqual((view, shown), (bot.view_id, False))
        self.assertEqual(bytes(data), bl.armor_model_data(bot.loadout))

    @staticmethod
    def _client_run_speed(bl, lo, w):
        arm = bl.armor_table(lo)
        pts = w.points.get("move", 0) + w.card_values.get(bl.MOVE, 0) + arm.get(w.type, {}).get(bl.MOVE, 0) \
            + arm.get(0, {}).get(bl.MOVE, 0)
        return 60 * 0.1 * min(1.5, max(0.0, 0.2 * 0.0254 * pts))

    def test_run_speed_is_the_clients(self):
        room, human, bots, clock, bl = self.make(difficulty="elite")
        bot = bots.add(ROBBER)
        for i, w in enumerate(bot.loadout.weapons):
            self.assertAlmostEqual(bots._run_speed(bot, i), self._client_run_speed(bl, bot.loadout, w), places=6)
        self.assertAlmostEqual(bl.run_speed(215 * 0.0254), 6.5532, places=4)
        self.assertEqual(bl.run_speed(400 * 0.0254), 9.0)
        bots.map, bots.nav, bots.walker = None, None, None
        bots.respawn_all()
        bots.set_active(True)
        start, speed = bot.pos, bots._run_speed(bot)
        for i in range(1, 11):
            clock[0] = 0.15 * i
            bots._step(bot, (start[0] + 100, start[1], start[2]), 0.15)
            bot.stepped = False
        self.assertAlmostEqual(bot.pos[0] - start[0], 10 * 0.15 * speed, places=6)

    @unittest.skipUnless(HAVE_MAP, "needs map 21 from config.zip")
    def test_travels_at_full_speed_with_the_fastest_weapon(self):
        room, human, bots, clock, bl = self.make(difficulty="elite", brain="legacy")
        bots.load_map("21")
        bot = bots.add(COP)
        bots.respawn_all()
        bots.set_active(True)
        dt, got, want = 0.15, 0.0, 0.0
        for i in range(1, 1500):
            before = bot.pos
            clock[0] = dt * i
            bots.tick(clock[0])
            if bot.status != botlib.WALK or bot.target is not None:
                continue
            w = bot.loadout.weapons[bot.windex]
            self.assertEqual(bot.windex, bots._fastest(bot))
            self.assertEqual(w.type, bl.MELEE)
            limit = self._client_run_speed(bl, bot.loadout, w) * dt
            moved = math.dist(before[::2], bot.pos[::2])
            self.assertLessEqual(moved, limit + 1e-6)
            got, want = got + moved, want + limit
        self.assertGreater(want, 100)
        self.assertGreater(got / want, 0.95)

    def test_hunting_is_travel_and_contact_draws_a_gun(self):
        room, human, bots, clock, bl = self.make(difficulty="elite")
        bot = bots.add(ROBBER)
        bots.respawn_all()
        bots._wield(bot, bots._main_gun(bot), announce=False)
        bot.memory = ((bot.pos[0] + 30, bot.pos[1], bot.pos[2]), 10.0)
        bots.set_active(True)
        clock[0] = 10.0
        bots._think(bot, 10.0, 0.15)
        self.assertEqual(bot.windex, bots._fastest(bot))
        self.assertEqual(bot.loadout.weapons[bot.windex].type, bl.MELEE)
        bots._pick_weapon(bot, 20.0, 10.3)
        self.assertIn(bot.loadout.weapons[bot.windex].type, (bl.RIFLE, bl.SMG))

    def test_melee_runner_out_of_combat(self):
        room, human, bots, clock, bl = self.make(difficulty="elite")
        bot = bots.add(ROBBER)
        bots.respawn_all()
        gun_speed = bots._run_speed(bot)
        bots._pick_weapon(bot, None, 10.0)
        self.assertEqual(bot.loadout.weapons[bot.windex].type, 1)
        self.assertGreater(bots._run_speed(bot), gun_speed)
        self.assertIn(bl.MOVE, bot.loadout.weapons[bot.windex].card_values)
        room2, _, easy, _, _ = self.make(difficulty="easy")
        e = easy.add(ROBBER)
        easy.respawn_all()
        easy._pick_weapon(e, None, 10.0)
        self.assertNotEqual(e.loadout.weapons[e.windex].type, 1)

    def test_looks_at_open_ways_not_walls(self):
        room, human, bots, clock, bl = self.make(difficulty="elite")
        bot = bots.add(ROBBER)
        bots.respawn_all()
        depth = dict(bots._open_headings(bot))
        seen = set()
        for i in range(40):
            bots._look_around(bot, i * 3.5, 0.15)
            seen.add(bot.look_yaw)
            if max(depth.values()) >= 6.0:
                self.assertGreaterEqual(depth[bot.look_yaw], 6.0)
        self.assertGreater(len(seen), 1)
        bot.look_until = 0.0
        bots._look_around(bot, 200.0, 0.15)
        picked = bot.look_yaw
        for k in range(1, 8):
            bots._look_around(bot, 200.0 + k * 0.15, 0.15)
            self.assertEqual(bot.look_yaw, picked)

    def test_random_mix(self):
        room, human, bots, clock, bl = self.make(difficulty="random", mix={"easy": 1, "elite": 1})
        tiers = {bots.add(COP).tier for _ in range(8)}
        self.assertTrue(tiers <= {"easy", "elite"} and tiers)
        levels = {b.tier: b.level for b in bots.bots.values()}
        if "easy" in levels:
            self.assertLessEqual(levels["easy"], 15)

    def test_damage_comes_from_the_weapon(self):
        room, human, bots, clock, bl = self.make(difficulty="elite",
                                                 difficulties={"normal": {"accuracy": 1.0}})
        bot = bots.add(ROBBER)
        bot.skill.update(accuracy=1.0, headshot_chance=0.0, reaction_seconds=0.0)
        bots.respawn_all()
        bots.set_active(True)
        bot.pos = (10.0, 0.0, 10.0)
        bots.humans[1] = botlib.Human(1, (10.0, 0.0, 15.0), team=COP)
        bot.aim_since = -10.0
        for i in range(20):
            bots._shoot(bot, 1, bots.humans[1], 5.0, i * 1.0)
        sent = human.rpcs("PlayerDamageStrOnline")
        self.assertTrue(sent)
        dmg = botlib.decode_damage(bytes(sent[-1][3][0]))
        w = bot.loadout.weapons[bot.windex]
        st = bl.stats(bot.loadout, w)
        self.assertEqual(dmg["weapon_level"], w.level)
        self.assertAlmostEqual(dmg["arp"], st.arp, places=3)
        base = int(st.power * (1 - 0.0788 * 5.0 * st.valid_range))
        self.assertGreaterEqual(dmg["damage"], base)

    def test_armour_reduces_damage_taken(self):
        room, human, bots, clock, bl = self.make(difficulty="elite")
        bot = bots.add(ROBBER)
        bots.respawn_all()
        bots.set_active(True)
        bots.damage_bot(bot, 1, {"damage": 50, "arp": 0.0, "weapon_type": 5})
        lost = bot.max_hp - bot.hp
        self.assertLess(lost, 50)
        self.assertEqual(lost, bl.incoming(bot.loadout, 50, 0.0, 5).damage)


class Plugin(unittest.TestCase):
    def setUp(self):
        self.now = [0.0]
        self.hub = MatchHub()
        bots = serverplugin.BotsPlugin({"enabled": True, "matchbattle": {"team_size": 3},
                                        "difficulties": {"normal": {"accuracy": 0.0}}, "experience": "memory"})
        self.hub.set_roster("42", {100001: COP})
        self.hub.rules.update(start_delay=0, target_wins=1)
        self.room, _ = make_room()
        self.peer = RecordingPeer("100001")
        actor = self.room.add_actor(self.peer, {Byte(255): "Me"}, "100001")
        self.plugin = MatchBattlePlugin(self.room, hub=self.hub, clock=lambda: self.now[0])
        self.plugin.attach([bots.room_extension])
        self.ext = self.plugin.extensions[0]
        self.room.plugin = self.plugin
        self.plugin.on_create(actor, {})
        self.plugin.after_join(actor)

    def test_teams_filled_and_bots_eliminated(self):
        p = self.plugin
        teams = sorted(s.team for s in p.stats.values())
        self.assertEqual(teams, [COP] * 3 + [ROBBER] * 3)
        self.assertEqual(len(self.room.actors), 6)
        self.assertEqual(len(self.peer.of(Ev.JOIN)), 5)
        p.tick()
        self.assertEqual(p.state, COUNTDOWN)
        self.assertEqual(len(self.peer.of(botlib.EV_INSTANTIATE)), 5)
        self.assertFalse(self.ext.manager.active)
        p.tick(p.deadline)
        self.assertEqual(p.state, IN_GAME)
        self.assertTrue(self.ext.manager.active)
        robbers = [b for b in self.ext.manager.bots.values() if b.team == ROBBER]
        for b in robbers:
            hit = ["PlayerDamageStrOnline", botlib.encode_damage(1, 200, "AK47", 7)]
            p.on_raise_event(self.room.actors[1], botlib.EV_RPC, {Byte(0): 1, Byte(5): Byte(3), Byte(4): hit},
                             {P.ACTOR_LIST: [b.nr]})
        self.assertEqual(p.state, NEXT_ROUND)
        self.assertEqual(p.wins[COP], 1)
        self.assertEqual(p.stats[100001].kill, 3)
        res = p.result()
        bots = {a: r for a, r in res["players"].items() if r.get("virtual")}
        self.assertEqual(len(bots), 5)
        self.assertTrue(all(r["death"] == 1 for r in bots.values() if r["team"] == ROBBER))
        self.assertTrue(all(r["level"] >= 1 and not r["escaped"] for r in bots.values()))
        self.assertFalse(res["players"][100001].get("virtual"))

    def test_bots_wait_for_the_new_round_before_respawning(self):
        p, manager = self.plugin, self.ext.manager
        p.rules["target_wins"] = 2
        p.tick()
        p.tick(p.deadline)
        survivor = next(b for b in manager.bots.values() if b.team == COP)
        survivor.status, survivor.vy, survivor.firing = botlib.WALK, 5.0, True
        for bot in manager.bots.values():
            if bot.team == ROBBER:
                manager.kill(bot, 1, False, "AK47", 5)
        self.assertEqual(p.state, NEXT_ROUND)
        self.assertFalse(survivor.firing)
        positions = {b.nr: b.pos for b in manager.bots.values()}
        self.peer.events.clear()
        actor = self.room.actors[1]
        movement = {Short(10): [1001, False, None, Vector3(1, 2, 3), Quaternion(), 0.0, 100, botlib.WALK, COP]}
        for state in (NEXT_ROUND, COUNTDOWN):
            self.assertEqual(p.state, state)
            for code in (201, 206):
                self.assertFalse(p.on_raise_event(actor, code, movement, {}))
                death = {Short(10): movement[10][:6] + [0, botlib.DEAD, COP]}
                self.assertTrue(p.on_raise_event(actor, code, death, {}))
            manager.tick(p.deadline - 0.1)
            self.assertEqual({b.nr: b.pos for b in manager.bots.values()}, positions)
            for event in self.peer.of(botlib.EV_SERIALIZE):
                values = serialize_values(event)
                self.assertEqual(values[7], botlib.DEAD if values[8] == ROBBER else botlib.IDLE)
            self.peer.events.clear()
            p.tick(p.deadline)
        self.assertEqual(p.state, IN_GAME)
        self.assertTrue(p.on_raise_event(actor, botlib.EV_SERIALIZE, movement, {}))
        self.assertTrue(all(b.alive for b in manager.bots.values()))
        self.assertEqual(len(self.peer.of(botlib.EV_SERIALIZE)), 5)
        self.assertEqual(self.peer.of(Ev.PROPERTIES_CHANGED)[1].params[P.PROPERTIES], {"c3": 2})

    def test_bots_leave_with_the_last_human(self):
        p = self.plugin
        actor = self.room.actors[1]
        self.room.remove_actor(1)
        p.on_leave(actor)
        self.assertFalse(self.room.actors)
        self.assertTrue(p.published)


if __name__ == "__main__":
    unittest.main()
