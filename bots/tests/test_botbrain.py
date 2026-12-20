import math
import random
import tempfile
import unittest
from pathlib import Path

import numpy as np

import _path  # noqa: F401

from cnrbots import botbrain, botfight, botloadout, botnav
from cnrbots import bots as botlib
from cnrbots import bottactics as bt
from cnrserver.photon import maps
from cnrserver.photon.rooms import Room

LEDGE = (72.3, 7.0, 75.9)
CORRIDOR_START = (70.0, 4.5, 23.0)
DUEL_BOUNDS = (62.0, 13.0, 78.0, 80.0)

COP, ROBBER = botlib.COP, botlib.ROBBER
HAVE_MAP = maps.load("21") is not None and maps.load("1") is not None


def manager(map_name="21", seed=5, **cfg):
    clock = [0.0]
    room = Room("42", props={"map": map_name}, publish_user_id=True)
    m = botlib.BotManager(room, {"enabled": True, "tiers": True, "difficulty": "pro", "brain_wait": True,
                                 "experience": False, **cfg},
                          rng=random.Random(seed), clock=lambda: clock[0],
                          catalog=lambda wid: botlib.Weapon(3, "AK47", 5, 23.0, 77.0))
    return m, clock


def run(m, clock, seconds, dt=0.15):
    end = clock[0] + seconds
    while clock[0] < end:
        clock[0] += dt
        m.tick(clock[0])


class Tier(unittest.TestCase):
    def test_pro_inherits_elite(self):
        cfg = botloadout.load_config()
        pro, elite = cfg["tiers"]["pro"], cfg["tiers"]["elite"]
        self.assertNotIn("base", pro)
        self.assertEqual(pro["weapons"], elite["weapons"])
        self.assertEqual(pro["armor"], elite["armor"])
        self.assertTrue(pro["skill"]["pro"])
        self.assertNotIn("pro", elite["skill"])
        self.assertLessEqual(pro["skill"]["reaction_seconds"], elite["skill"]["reaction_seconds"])

    def test_bad_base_is_rejected(self):
        import os
        with tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False) as f:
            f.write('[tiers.a]\nbase = "b"\n[tiers.b]\nbase = "a"\n')
        try:
            with self.assertRaises(ValueError):
                botloadout.load_config(f.name)
        finally:
            os.unlink(f.name)

    def test_pro_bot_gets_the_elite_loadout_and_pro_skill(self):
        m, _ = manager()
        bot = m.add(COP)
        self.assertEqual(bot.tier, "pro")
        self.assertTrue(bot.skill["pro"])
        self.assertTrue(70 <= bot.loadout.level <= 100)

    def test_gear_of_another_tier(self):
        m, _ = manager(gear="easy")
        bot = m.add(COP)
        self.assertEqual(bot.tier, "pro")
        self.assertTrue(bot.skill["pro"])
        self.assertLess(bot.loadout.level, 70)


class BrainConfig(unittest.TestCase):
    def test_every_tier_is_a_weaker_setting_of_the_same_brain(self):
        cfg = botbrain.load_config()
        for k in ("attack", "risk", "lambda", "push", "info"):
            self.assertIn(k, cfg["weights"])
        order = ["easy", "normal", "hard", "elite", "pro"]
        tiers = [cfg["tiers"][t] for t in order]
        for key in ("decision_seconds", "decision_noise", "sight_miss", "aim_error_degrees", "lead_latency"):
            vals = [t[key] for t in tiers]
            self.assertEqual(vals, sorted(vals, reverse=True), key)
        for key in ("risk_scale", "hearing"):
            vals = [t[key] for t in tiers]
            self.assertEqual(vals, sorted(vals), key)


class Spread(unittest.TestCase):
    def test_rifle_first_shot_burst_and_move(self):
        e = 1.0
        self.assertAlmostEqual(bt.error_degrees(e, 5, 0, 0.0), 0.10)
        self.assertAlmostEqual(bt.error_degrees(e, 5, 0, 1.0), 0.70)
        self.assertAlmostEqual(bt.error_degrees(e, 5, 1, 0.0), 0.10 + 0.5)
        grow = [bt.error_degrees(e, 5, n, 0.0) for n in range(6)]
        self.assertEqual(grow, sorted(grow))
        self.assertAlmostEqual(bt.recovery_seconds(2.0), 0.46)

    def test_cone_hit(self):
        self.assertAlmostEqual(bt.cone_hit(0.01, 0.0, 10.0, bt.BODY_RADIUS), 1.0)
        near, far = (bt.cone_hit(1.0, 0.25, d, bt.HEAD_RADIUS) for d in (10.0, 40.0))
        self.assertGreater(near, far)
        self.assertGreater(bt.cone_hit(1.0, 0.25, 30.0, bt.BODY_RADIUS), bt.cone_hit(1.0, 0.25, 30.0, bt.HEAD_RADIUS))

    def test_aims_for_the_head_when_it_pays(self):
        value, head, body = botfight.expected(0.1, 0.1, 20.0, 1.0, True, 5)
        self.assertGreater(head, 0.5)
        value, head, body = botfight.expected(0.1, 0.1, 20.0, 1.0, False, 5)
        self.assertEqual(head, 0.0)
        self.assertGreater(body, 0.5)


@unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
class MapModel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nav = botnav.for_map(maps.load("1"))
        cls.m = botbrain.model_for(cls.nav)

    def test_regions_cover_every_cell_and_links_are_walkable(self):
        m = self.m
        self.assertEqual(len(m.reg_of), len(self.nav.info.cells))
        self.assertLess(m.R, len(self.nav.info.cells) / 2)
        self.assertTrue(np.all(m.dist[m.src, m.dst] < 3 * m.G))

    def test_the_ledge_head_glitch_is_one_sided(self):
        m = self.m
        ledge = m.region(LEDGE)
        for z in (34, 40, 50):
            lane = m.region((70.0, 4.5, float(z)))
            self.assertGreater(m.S[lane, ledge], 0)
            self.assertGreater(m.W[ledge, lane], 3 * m.W[lane, ledge])

    def test_visibility_cache_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            m = self.m
            m._save(Path(d), m.W * 0 + 0.5)
            self.assertTrue(np.allclose(m._load(Path(d)), 0.5))
            self.assertIsNone(m._load(Path(d) / "missing"))


@unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
class Belief(unittest.TestCase):
    def setUp(self):
        self.mgr, self.clock = manager("21")
        self.mgr.load_map("21")
        self.a = self.mgr.add(COP)
        self.b = self.mgr.add(ROBBER)
        self.mgr.respawn_all()
        self.model = self.mgr.brain.model
        self.belief = self.mgr.brain.beliefs[COP]
        self.belief.track([self.b.nr])

    def test_spreads_at_run_speed_along_links(self):
        m, bel = self.model, self.belief
        start = m.region(self.b.pos)
        bel.p[self.b.nr][:] = 0.0
        bel.p[self.b.nr][start] = 1.0
        for _ in range(10):
            bel.step(0.1, None, {}, 0.0)
        v = bel.p[self.b.nr]
        far = m.dist[start] > botbrain.RUN * 1.0 + 4 * m.G
        self.assertLess(float(v[far].sum()), 0.02)
        self.assertLess(float(v[start]), 0.5)
        self.assertAlmostEqual(float(v.sum()), 1.0, places=4)

    def test_seeing_clears_and_a_sighting_pins(self):
        m, bel = self.model, self.belief
        k = self.b.nr
        seen = np.zeros(m.R, bool)
        seen[np.argsort(bel.p[k])[-5:]] = True
        before = float(bel.p[k][seen].sum())
        bel.step(0.15, seen, {}, 0.0)
        self.assertLess(float(bel.p[k][seen].sum()), 0.2 * before)
        bel.step(0.15, None, {k: 7}, 0.0)
        self.assertEqual(float(bel.p[k][7]), 1.0)

    def test_gunfire_is_heard_within_the_clients_audio_range(self):
        mgr, m, bel = self.mgr, self.model, self.belief
        k = self.b.nr
        self.a.alive, self.a.pos = True, self.model.pos[0].tolist()
        near = None
        for r in np.argsort(m.dist[0]):
            if 20 < m.dist[0, r] < 28:
                near = r
                break
        far = int(np.argmax(m.dist[0]))
        before = bel.p[k].copy()
        mgr._noise(ROBBER, k, tuple(m.pos[far]), 1.0)
        self.assertTrue(np.allclose(bel.p[k], before))
        mgr._noise(ROBBER, k, tuple(m.pos[near]), 1.0)
        self.assertGreater(float(bel.p[k][m.near(int(near), 4.0)].sum()), 0.5)

    def test_hit_points_the_belief_at_the_shooter(self):
        mgr, m, bel = self.mgr, self.model, self.belief
        mgr.set_active(True)
        shooter = (float(m.pos[50][0]), float(m.pos[50][1]), float(m.pos[50][2]))
        self.b.pos = shooter
        mgr.damage_bot(self.a, self.b.nr, {"damage": 1, "weapon_type": 5})
        self.assertGreater(float(bel.p[self.b.nr][m.near(50, 4.0)].sum()), 0.5)
        self.assertIn(self.b.nr, bel.aim)

    def test_kill_feed_sends_the_victim_back_to_its_spawn(self):
        mgr, m, bel = self.mgr, self.model, self.belief
        mgr.set_active(True)
        bel.p[self.b.nr][:] = 0.0
        bel.p[self.b.nr][3] = 1.0
        self.a.brain["goal"], self.a.brain["next"] = 3, 99.0
        mgr.kill(self.b, self.a.nr, True, "AK47", 5)
        self.assertTrue(np.allclose(bel.p[self.b.nr], bel.base))
        self.assertEqual(self.a.brain["next"], 0.0)

    def test_threat_follows_the_belief(self):
        m, bel = self.model, self.belief
        k = self.b.nr
        bel.p[k][:] = 0.0
        src = int(np.argmax((m.W > 0).sum(1)))
        bel.p[k][src] = 1.0
        T = bel.threat(0.0, 0.0)
        seen = np.flatnonzero(m.W[src] > 0.5)
        hidden = np.flatnonzero(m.S[src] == 0)
        self.assertGreater(float(T[seen].min()), 0.4)
        self.assertEqual(float(T[hidden].max()), 0.0)


@unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
class Experience(unittest.TestCase):
    def test_same_round_death_changes_route_cost_without_losing_sightings(self):
        m, _ = manager("1", experience="memory")
        m.load_map("1")
        bot = m.add(ROBBER)
        m.respawn_all()
        bot.brain_on = True
        brain = m.brain
        model, belief = brain.model, brain.beliefs[ROBBER]
        r = model.region(bot.pos)
        cell = model.info.cells[int(np.flatnonzero(model.reg_of == r)[0])]
        self.assertNotIn(cell, brain.avoid(bot))
        belief.track([777])
        original = belief.p[777].copy()
        brain.died(bot, LEDGE, True)
        np.testing.assert_array_equal(original, belief.p[777])
        self.assertGreater(belief.base[model.region(LEDGE)], 0.2)
        brain.update(1.0, 0.15)
        first = brain.avoid(bot)[cell]
        self.assertGreater(first, 0)
        brain.died(bot, LEDGE, True)
        brain.update(1.15, 0.15)
        self.assertGreater(brain.avoid(bot)[cell], first)
        self.assertLess(float(brain.exp.risk.max()), 0.8)

    def test_deaths_teach_the_map_and_decay(self):
        nav = botnav.for_map(maps.load("1"))
        model = botbrain.model_for(nav)
        with tempfile.TemporaryDirectory() as d:
            exp = botbrain.Experience(model, True, half_life_days=1.0, cache_dir=Path(d))
            self.assertIsNone(exp.prior())
            ledge = model.region(LEDGE)
            exp.add("died", ledge)
            for _ in range(4):
                exp.add("killer", ledge)
            prior = exp.prior()
            self.assertEqual(int(np.argmax(prior)), ledge)
            exp.save()
            exp.stamp -= 86400.0
            again = botbrain.Experience(model, True, half_life_days=1.0, cache_dir=Path(d))
            self.assertAlmostEqual(float(exp.risk[ledge]), float(again.risk[ledge]), places=4)
            self.assertAlmostEqual(float(again.a["killer"][ledge]), 4.0, places=3)
            again.stamp -= 86400.0
            again._decay()
            self.assertAlmostEqual(float(again.a["killer"][ledge]), 2.0, places=2)

    def test_only_humans_teach(self):
        m, clock = manager("21", experience="memory")
        m.load_map("21")
        a, b = m.add(COP), m.add(ROBBER)
        m.respawn_all()
        m.set_active(True)
        m.kill(a, b.nr, True, "AK47", 5)
        self.assertEqual(float(m.brain.exp.a["killer"].sum()), 0.0)


@unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
class Decisions(unittest.TestCase):
    def test_repeated_reversals_commit_to_a_new_route(self):
        m, _ = manager("1", arena=list(DUEL_BOUNDS))
        m.load_map("1")
        bot = m.add(ROBBER)
        m.respawn_all()
        belief = m.brain.beliefs[ROBBER]
        belief.track([777])
        for i in range(11):
            bot.pos = (70.0 + i % 2, 4.5, 23.0)
            m.brain._check_progress(bot, 1 + i * 0.15, belief, [])
        self.assertGreater(bot.brain["commit_until"], 2.5)
        model = m.brain.model
        goal = bot.brain["commit_goal"]
        self.assertGreater(model.dist[model.region(bot.pos), goal], 5)
        self.assertTrue(m.brain.mask[goal])
        bot.firing = True
        m.brain._check_progress(bot, 2.6, belief, [])
        self.assertNotIn("commit_until", bot.brain)

    def test_back_wall_contact_is_in_range_and_visible(self):
        m, _ = manager("1")
        m.load_map("1")
        bot = m.add(ROBBER)
        m.respawn_all()
        a, b = (72., 7., 17.), (72., 7., 76.)
        self.assertTrue(m.exposure(a, b)[1])
        self.assertGreaterEqual(m._ranges(bot)[1], math.dist(a,b))
        model = m.brain.model
        self.assertGreater(model.W[model.region(a),model.region(b)], 0)
        self.assertFalse(m.exposure((72., 5.5, 15.), b)[0])

    def test_respawn_shield_and_killer_camera(self):
        from cnrbots.botclient import RemoteBots
        m, clock = manager("1")
        m.load_map("1")
        bot, enemy = m.add(ROBBER), m.add(COP)
        m.respawn_all()
        m.set_active(True)
        m.kill(bot, enemy.nr, False, "AK47", 5)
        enemy.pos = LEDGE
        clock[0] = 4.95
        m.tick()
        self.assertEqual(bot.camera[2], LEDGE)
        enemy.pos = CORRIDOR_START
        clock[0] = 5.1
        m.tick()
        self.assertEqual(bot.camera[2], LEDGE)
        RemoteBots.respawn(m, bot)
        self.assertIsNone(bot.camera)
        self.assertTrue(bot.actor.props["c"])
        self.assertEqual(int(m.brain.beliefs[ROBBER].p[enemy.nr].argmax()),
                         m.brain.model.region(LEDGE))
        m.damage_bot(bot, enemy.nr, {"damage": 10000})
        self.assertEqual(bot.hp, bot.max_hp)
        clock[0] += 2.01
        m.tick()
        self.assertFalse(bot.actor.props["c"])
        m.damage_bot(bot, enemy.nr, {"damage": 10000})
        self.assertFalse(bot.alive)

    def test_human_shield_uses_photon_property(self):
        m, clock = manager()
        actor = m.room.add_actor(_Peer("100001"), {"c": True}, "100001")
        human = botlib.Human(actor.nr)
        self.assertTrue(m.protected(human, clock[0]))
        actor.props["c"] = False
        self.assertFalse(m.protected(human, clock[0]))

    def test_round_transition_resets_once_and_cancels_pending_respawn(self):
        from cnrbots.botclient import RemoteBots
        m, _ = manager("1")
        m.load_map("1")
        bot = m.add(ROBBER)
        m.respawn_all()
        m.set_active(True)
        deaths = {bot.nr: 1.0}
        bot.pos, bot.pitch, bot.alive = LEDGE, 28.0, False
        bot.kills = 4
        RemoteBots.round_event(m, botlib.EV_RPC, {5: 7}, deaths)
        self.assertFalse(m.active)
        self.assertFalse(deaths)
        RemoteBots.round_event(m, botlib.EV_INSTANTIATE, {0: "NewPlayer"}, deaths)
        self.assertTrue(m.active and bot.alive)
        self.assertEqual((bot.pitch, bot.kills), (0, 0))
        self.assertTrue(any(math.dist(bot.pos, p) < 3 for p in m.spawn_points(bot.team)))
        bot.pos = LEDGE
        RemoteBots.round_event(m, botlib.EV_INSTANTIATE, {0: "NewPlayer"}, deaths)
        self.assertEqual(bot.pos, LEDGE)

    def test_respawn_faces_opposing_side_even_with_a_backwards_route(self):
        from cnrbots.botclient import RemoteBots
        m, _ = manager("1")
        m.load_map("1")
        for team in (COP, ROBBER):
            bot = m.add(team)
            bot.yaw, bot.pitch = 1.7, 24.0
            RemoteBots.respawn(m, bot)
            self.assertEqual(bot.pitch, 0.0)
            self.assertEqual(bot.yaw, m._threat_heading(bot, 0))
            yaw = bot.yaw
            bot.status = botlib.WALK
            x, y, z = bot.pos
            bot.path = [(x - 5 * math.sin(yaw), y, z - 5 * math.cos(yaw))]
            m._look(bot, 0.15)
            self.assertEqual(bot.yaw, yaw)

    def test_legacy_ai_until_the_map_model_is_ready(self):
        m, clock = manager("21", brain="legacy")
        m.load_map("21")
        bot = m.add(COP)
        m.respawn_all()
        self.assertFalse(m.uses_brain(bot))
        m2, _ = manager("21")
        m2.load_map("21")
        bot2 = m2.add(COP)
        m2.respawn_all()
        self.assertTrue(m2.uses_brain(bot2))

    def test_gun_out_when_contact_is_likely(self):
        m, clock = manager("1")
        m.load_map("1")
        bot, enemy = m.add(ROBBER), m.add(COP)
        m.respawn_all()
        enemy.brain_kind = "legacy"
        m.set_active(True)
        run(m, clock, 0.3)
        self.assertEqual(bot.loadout.weapons[bot.windex].type, botloadout.MELEE)
        m.brain.heard(ROBBER, enemy.nr, (bot.pos[0], bot.pos[1], bot.pos[2] + 20.0), 2.0, 1.0)
        run(m, clock, 1.5)
        self.assertNotEqual(bot.loadout.weapons[bot.windex].type, botloadout.MELEE)

    def test_routes_go_round_the_threat(self):
        m, clock = manager("1")
        m.load_map("1")
        bot = m.add(ROBBER)
        m.respawn_all()
        model, bel = m.brain.model, m.brain.beliefs[ROBBER]
        bel.track([777])
        bel.p[777][:] = 0.0
        bel.p[777][model.region(LEDGE)] = 1.0
        bel.threat(0.0, 0.0)
        bot.brain_on = True
        start, goal = (70.0, 4.5, 24.0), (74.0, 5.5, 79.0)
        risky = m.nav.path(start, goal) and list(m.nav.last_nodes)
        safe = m.nav.path(start, goal, m.brain.avoid(bot)) and list(m.nav.last_nodes)
        info = m.nav.info
        exposure = lambda nodes: sum(float(bel.T[model.reg_of[info.index[n]]]) for n in nodes)
        self.assertLess(exposure(safe), 0.5 * exposure(risky))


@unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
class Duel(unittest.TestCase):
    def test_spawn_pressure_allows_defence(self):
        m, _ = manager("1", half_match=True, arena=list(botlib.DEATH_PLATFORM_EAST))
        m.load_map("1")
        bot = m.add(ROBBER)
        m.respawn_all()
        brain = m.brain
        belief = brain.beliefs[ROBBER]
        r = brain.model.region(m.spawn_points(ROBBER)[0])
        pressure = brain._camp_pressure
        self.assertEqual(pressure(bot, r, 0, belief, []), 0)
        self.assertGreater(pressure(bot, r, 8, belief, []), 0)
        self.assertEqual(pressure(bot, r, 9, belief, [(0, 777, brain.model.pos[r], None)]), 0)
        self.assertEqual(pressure(bot, r, 10, belief, []), 0)
        belief.track([777])
        belief.p[777][:] = 0
        belief.p[777][r] = 1
        self.assertEqual(pressure(bot, r, 20, belief, []), 0)

@unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
class LookAndJump(unittest.TestCase):
    def setUp(self):
        self.m, self.clock = manager("21")
        self.m.load_map("21")
        self.bot = self.m.add(COP)
        self.m.respawn_all()

    def tick(self, n=1, dt=0.15):
        for _ in range(n):
            self.clock[0] += dt
            self.m.tick(self.clock[0])

    def test_jump_is_a_real_arc_shown_with_action_status(self):
        m, bot = self.m, self.bot
        self.tick(3)
        y0 = bot.pos[1]
        props = []
        m._set_props = lambda b, p: props.append(dict(p))
        self.assertTrue(m._jump(bot))
        self.assertFalse(m._jump(bot))
        top = y0
        for _ in range(12):
            self.tick()
            top = max(top, bot.pos[1])
        h = float(m.cfg["jump_height"])
        self.assertAlmostEqual(bot.pos[1], y0, places=6)
        self.assertGreater(top, y0 + 0.6 * h)
        self.assertLessEqual(top, y0 + h + 1e-6)
        self.assertEqual(props, [{botlib.ACTION_PROP: botlib.Short(botlib.JUMP)},
                                 {botlib.ACTION_PROP: botlib.Short(botlib.STAND)}])

    def test_gun_levels_out_after_a_fight(self):
        m, bot = self.m, self.bot
        bot.pitch = -38.0
        m.set_active(True)
        self.tick(12)
        self.assertTrue(bot.target is None)
        self.assertLessEqual(abs(bot.pitch), 30.0)
        bot.status, bot.gaze, bot.path = botlib.IDLE, None, []
        for _ in range(4):
            m._look(bot, 0.15)
        self.assertEqual(bot.pitch, 0.0)

    def test_pre_aims_the_expected_spot(self):
        m, bot = self.m, self.bot
        spot = (bot.pos[0] + 10.0, bot.pos[1], bot.pos[2])
        for _ in range(10):
            bot.gaze = spot
            m._look(bot, 0.15)
        want = math.atan2(spot[0] - bot.pos[0], spot[2] - bot.pos[2])
        self.assertLess(abs(botlib._angle(want - bot.yaw)), 0.02)
        self.assertAlmostEqual(bot.pitch, m._pitch_to(bot, spot), places=3)
        self.assertGreater(bot.pitch, 0.0)


class _Peer:
    def __init__(self, uid):
        from cnrserver.photon.envelope import Envelope
        from cnrserver.photon.protocol16 import Protocol16
        self.user_id, self.data, self.envelope = uid, {}, Envelope(Protocol16())

    def send_raw(self, *a, **k):
        pass


@unittest.skipUnless(HAVE_MAP, "map.zip not extracted (scripts/extract_8_2_0.py)")
class NeverFrozen(unittest.TestCase):
    def duel(self, map_name, seed, seconds=12.0):
        room = Room("42", props={"map": map_name}, publish_user_id=True)
        clock = [0.0]
        m = botlib.BotManager(room, {"enabled": True, "tiers": True, "difficulty": "pro", "brain_wait": True,
                                     "experience": False}, rng=random.Random(seed),
                              clock=lambda: clock[0], catalog=lambda wid: botlib.Weapon(3, "AK47", 5, 23.0, 77.0))
        m.load_map(map_name)
        bot = m.add(COP)
        m.respawn_all()
        m.set_active(True)
        human = room.add_actor(_Peer("100001"), {}, "100001")
        info, rng = m.nav.info, random.Random(seed)
        cells = [j for j in info.near(bot.pos, 25.0) if math.dist(info.pos(j), bot.pos) > 12.0]
        rng.shuffle(cells)
        spot = next(info.pos(j) for j in cells if m.exposure(bot.pos, info.pos(j), first=True)[0] > 0)
        h = m.humans.setdefault(human.nr, botlib.Human(human.nr))
        h.pos, h.team, h.status, h.hp = spot, ROBBER, botlib.IDLE, 100
        longest, still_from, last, t, fought = 0.0, 0.0, bot.pos, 0.0, 0
        while t < seconds:
            t += 0.15
            clock[0] = t
            if int(t / 0.5) != int((t - 0.15) / 0.5) and m.exposure(spot, bot.pos, first=True)[0] > 0:
                m.damage_bot(bot, human.nr, {"damage": 1, "weapon_type": 5})
            bot.hp = max(bot.hp, 50)
            m.tick(t)
            fought += bot.target is not None
            if math.dist(bot.pos, last) > 0.05:
                last, still_from = bot.pos, t
            elif bot.target is not None or t - bot.hit_at < 2.0:
                longest = max(longest, t - still_from)
            else:
                still_from = t
        return longest, fought

    def test_pro_keeps_moving_under_fire(self):
        for map_name in ("21", "1"):
            for seed in (1, 2, 5):
                longest, fought = self.duel(map_name, seed)
                self.assertGreater(fought, 5, (map_name, seed))
                self.assertLessEqual(longest, 0.75, (map_name, seed))

    def test_hit_in_cover_leaves_it(self):
        m, clock = manager("21")
        m.load_map("21")
        a, b = m.add(COP), m.add(ROBBER)
        m.respawn_all()
        m.set_active(True)
        a.cover = (a.pos, 99.0)
        a.brain["goal"] = 5
        m.damage_bot(a, b.nr, {"damage": 1, "weapon_type": 5})
        self.assertIsNone(a.cover)
        self.assertNotIn("goal", a.brain)
        self.assertEqual(a.bad_cover[0], a.pos)

    def test_stuck_bot_escapes(self):
        m, clock = manager("21")
        m.load_map("21")
        bot = m.add(COP)
        m.respawn_all()
        m.set_active(True)
        bot.blocked_since = 0.0
        bot.still_pos, bot.still_since = bot.pos, 0.0
        clock[0] = 1.5
        m._watchdog(bot, 1.5)
        self.assertIsNotNone(bot.escape)


if __name__ == "__main__":
    unittest.main()
