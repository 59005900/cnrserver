import random
import unittest
from unittest.mock import Mock

import _path  # noqa: F401
from cnrbots import bots
from cnrbots.botclient import RemoteActor, RemoteBots, RemoteRoom, load_cfg
from cnrserver.photon.codes import P
from cnrserver.photon.customtypes import Vector3


class SpectatorDuel(unittest.TestCase):
    def test_remote_duel_enters_east_and_fights(self):
        room = RemoteRoom("test")
        room.actors[1] = RemoteActor(1)
        for nr in (2, 3):
            actor = room.actors[nr] = RemoteActor(nr, virtual=True, client=Mock())
            room.pending.append(actor)
        now = [10.0]
        mgr = RemoteBots(room, dict(load_cfg("pro"), duel=True, experience=False),
                         rng=random.Random(44), clock=lambda: now[0])
        mgr.load_map("1")
        if not mgr.map:
            self.skipTest("Death Platform data unavailable")
        players = [mgr.add(team) for team in (bots.COP, bots.ROBBER)]
        mgr.respawn_all()
        for p in players:
            p.pos = mgr.walker.spawn(*min(mgr.spawn_points(p.team)))
            self.assertLess(p.pos[0], 44)
        mgr.set_active(True)
        for tick in range(400):
            now[0] += 0.15
            mgr.tick(now[0])
            if tick >= 20:
                for p in players:
                    self.assertGreaterEqual(p.pos[0], 44)
            if any(p.kills for p in players):
                break
        self.assertEqual(sum(p.kills for p in players), 1)
        victim, winner = sorted(players, key=lambda p: p.kills)
        events = [call.args[1].get(P.DATA, {}).get(4) for call in victim.actor.client.send_op.call_args_list]
        payload, = [args[1] for args in events if args and args[0] == "AddOneKill"]
        fields = dict(bots.pb_fields(payload))
        weapon = winner.loadout.weapons[winner.windex]
        self.assertEqual(fields[5].decode(), weapon.skin_name or weapon.name + "_1")
        self.assertEqual(fields[7], weapon.level)
        mgr.load_map("21")
        self.assertFalse(mgr.cfg["arena"])

    def test_spectator_is_visible_to_network_only(self):
        room = RemoteRoom("test")
        spectator = room.actors[1] = RemoteActor(1)
        for nr in (2, 3):
            actor = room.actors[nr] = RemoteActor(nr, virtual=True, client=Mock())
            room.pending.append(actor)
        now = [10.0]
        mgr = RemoteBots(room, {"duel": True, "experience": False}, clock=lambda: now[0],
                         catalog=lambda _: None)
        a, b = mgr.add(bots.COP), mgr.add(bots.ROBBER)
        mgr.respawn_all()
        now[0] += 3
        mgr.set_active(True)
        position = {10: [1001, False, None, Vector3(1, 2, 3), None, 0, 100, 1, bots.ROBBER]}
        mgr.on_event(spectator, bots.EV_SERIALIZE, position, {})
        mgr.on_event(spectator, bots.EV_RPC, {5: bots.RPC_FIRE_STATUS_SYNC, 4: [bots.FIRE_FIRE]}, {})
        self.assertFalse(mgr.humans)
        for bot, rival in ((a, b), (b, a)):
            self.assertEqual([nr for nr, *_ in mgr._enemies(bot)], [rival.nr])
        damage = bots.encode_damage(1, 100, "AK47", 5, 1, False, 0)
        mgr.on_event(spectator, bots.EV_RPC, {5: bots.RPC_CUSTOM, 4: ["PlayerDamageStrOnline", damage]},
                     {P.ACTOR_LIST: [a.nr]})
        self.assertEqual(a.hp, a.max_hp)
        send = a.actor.client.send_op
        send.reset_mock()
        mgr._apply_hit(a, 1, bots.Human(1), 2, False)
        send.assert_not_called()
        mgr.on_event(spectator, bots.EV_RPC, {0: a.view_id, 5: bots.RPC_ARMOR_DATA_SYNC, 4: [True]}, {})
        self.assertEqual(send.call_args.args[1][P.ACTOR_LIST], [1])
        mgr._apply_hit(a, b.nr, b, 2, False)
        self.assertLess(b.hp, b.max_hp)
        mgr.cfg["duel"] = False
        mgr.on_event(spectator, bots.EV_SERIALIZE, position, {})
        self.assertIn(1, mgr.humans)
