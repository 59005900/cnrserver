import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import _path  # noqa: F401

for suite in ("game", "http", "photon", "kbe"):
    p = str(_path.SERVER_DIR / "tests" / suite)
    if p not in sys.path:
        sys.path.insert(0, p)

import test_matches as tm  # noqa: E402
from test_flow import RoomClientMixin  # noqa: E402

from cnrbots import bots as botlib  # noqa: E402
from cnrbots.serverplugin import BattleNowBots  # noqa: E402
from cnrserver import app, console  # noqa: E402
from cnrserver.photon.codes import Ev, Op, P  # noqa: E402
from cnrserver.photon.matchbattle import COP, COUNTDOWN, FINISHED, IN_GAME, NEXT_ROUND, ROBBER  # noqa: E402
from cnrserver.photon.protocol16 import Byte  # noqa: E402

PLUGIN = "cnrbots.serverplugin"


class BattleNow(RoomClientMixin, unittest.IsolatedAsyncioTestCase):
    transport = "tcp"
    callback = tm.Matches.callback
    login = tm.Matches.login
    social = tm.Matches.social
    asyncTearDown = tm.Matches.asyncTearDown

    async def asyncSetUp(self):
        raw = app.load_config()
        raw["plugins"] = {"path": [str(_path.BOTS_DIR)], "modules": [PLUGIN]}
        raw["console"] = {"enabled": False}
        raw["server"]["storage"] = ":memory:"
        raw.setdefault("game", {})["home_event"] = "sakura_festival_2019"
        raw["kbe"].update(bind_host="127.0.0.1", loginapp_port=0, baseapp_port=0)
        raw["http"].update(bind_host="127.0.0.1", ports=[0], strict_tokens=True)
        raw["photon"] = {"listen_host": "127.0.0.1", "roles": {
            role: {"tcp": 0, "udp": None} for role in ("nameserver", "master", "gameserver")}}
        seeds = app.load_seeds()
        seeds["match"]["matchmaking"].update(gather_seconds=0.1, max_players=2)
        seeds["match"]["battle"].update(tick_seconds=60, target_wins=1, start_delay=0)
        with patch.object(app, "load_seeds", return_value=seeds):
            self.running = await app.start(raw)
        self.running.plugins[PLUGIN].settings.update(experience="memory")
        self.server = self.running.photon
        self.http_port = self.running.http.bound_ports[0]
        self.clients, self.lobby = [], []

    async def test_plugin_loaded(self):
        self.assertIn(PLUGIN, self.running.plugins)
        self.assertEqual(len(self.server.world.room_extensions), 1)

    async def run_console(self, *argv):
        con = console.Console(None, live=True, running=self.running)
        return await console.execute(con, list(argv))

    async def test_console_requires_plugin_on_current_server(self):
        from types import SimpleNamespace
        con = console.Console(None, live=True, running=SimpleNamespace(plugins={}))
        ok, out = await console.execute(con, ["bots", "fill", "off"])
        self.assertFalse(ok)
        self.assertIn("plugin is not loaded", out)

    async def test_console_bots_in_a_battle_room(self):
        bots = self.running.plugins[PLUGIN]
        bots.settings.update(enabled=False, tick_seconds=60)
        ok, out = await self.run_console("bots", "fill")
        self.assertTrue(ok, out)
        self.assertIn("off", out)
        peer, response = await self.enter_room("100777", "Arena 1", "Me", extra_props={"map": "21"})
        room = self.server.world.rooms["Arena 1"]
        self.assertEqual(len(room.actors), 1)
        ok, out = await self.run_console("bots", "add", "Arena 1", "2", "hard", "robber")
        self.assertTrue(ok, out)
        ext = bots.live("Arena 1")
        self.assertEqual(sorted(b.team for b in ext.bots.values()), [ROBBER, ROBBER])
        self.assertEqual({b.tier for b in ext.bots.values()}, {"hard"})
        self.assertEqual(len(room.actors), 3)
        self.assertTrue(all(room.plugin.stats[b.avatar_id].virtual for b in ext.bots.values()))
        ok, out = await self.run_console("bots", "list")
        self.assertTrue(ok, out)
        self.assertIn("'Arena 1' MatchBattle", out)
        self.assertIn("2 bot(s)", out)
        for count in ("0", "-1"):
            ok, out = await self.run_console("bots", "remove", "Arena 1", count)
            self.assertFalse(ok, out)
            self.assertEqual(len(room.actors), 3)
        ok, out = await self.run_console("bots", "remove", "Arena 1", "1")
        self.assertEqual((ok, out), (True, "removed 1 bot(s) from 'Arena 1'"))
        self.assertEqual(len(room.actors), 2)
        ok, out = await self.run_console("bots", "difficulty", "pro")
        self.assertTrue(ok, out)
        self.assertEqual(bots.settings["difficulty"], "pro")
        ok, out = await self.run_console("bots", "add", "Arena 1", "nonsense")
        self.assertFalse(ok)
        ok, out = await self.run_console("bots", "add", "No such room")
        self.assertFalse(ok)
        ok, out = await self.run_console("bots", "remove", "Arena 1", "all")
        self.assertTrue(ok, out)
        self.assertEqual(len(room.actors), 1)
        room.plugin.on_close()
        self.assertNotIn("Arena 1", bots.rooms)

    async def test_console_network_bots_in_a_custom_room(self):
        bots = self.running.plugins[PLUGIN]
        peer, response = await self.enter_room("100778", "Custom 1", "Me", extra_props={"map": "21"},
                                               plugin="CustomTeam")
        room = self.server.world.rooms["Custom 1"]
        ok, out = await self.run_console("bots", "add", "Custom 1", "1", "normal")
        self.assertTrue(ok, out)
        me = response.params[P.ACTOR_NR]
        while (await asyncio.wait_for(peer.next_event(Ev.JOIN), 30)).params[P.ACTOR_NR] == me:
            pass
        self.assertEqual(len(room.actors), 2)
        self.assertIn("Custom 1", bots.network)
        ok, out = await self.run_console("bots", "remove", "Custom 1")
        self.assertTrue(ok, out)
        for _ in range(50):
            if len(room.actors) == 1:
                break
            await asyncio.sleep(0.1)
        self.assertEqual(len(room.actors), 1)
        self.assertNotIn("Custom 1", bots.network)

    async def test_console_leaves_pve_alone(self):
        for mode in ("Abyss", "SurvivalGame"):
            await self.enter_room("100779", mode, "Me", extra_props={"map": "21"}, plugin=mode)
            ok, out = await self.run_console("bots", "add", mode)
            self.assertFalse(ok, out)
            self.assertIn("custom relay room", out)
            self.assertNotIn(mode, self.running.plugins[PLUGIN].network)

    async def test_solo_match_against_bots(self):
        hub = self.server.world.match_hub
        self.running.plugins[PLUGIN].settings.update(
            enabled=True, tick_seconds=60, fill_after_seconds=0, matchbattle={"team_size": 4},
            difficulty="normal", difficulties={"normal": {"accuracy": 0.0}})
        c, eid, avatar, token, props = await self.login("bots")
        c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqMatch", 1, 1))
        await self.callback(c, "onReqMatchResult")
        _, _, game_id = await self.callback(c, "onMatchResult")
        peer, response = await self.enter_room(str(avatar), str(game_id), "bots", extra_props={"map": "21"})
        me = response.params[P.ACTOR_NR]
        joins = []
        while len(joins) < 7:
            ev = await peer.next_event(Ev.JOIN)
            if ev.params[P.ACTOR_NR] != me:
                joins.append(ev)
        names = {ev.params[P.ACTOR_NR]: ev.params[P.PLAYER_PROPERTIES][255] for ev in joins}
        plugin = self.server.world.rooms[str(game_id)].plugin
        ext = next(e for e in plugin.extensions if isinstance(e, BattleNowBots))
        mine = plugin.stats[avatar].team
        enemy = ROBBER if mine == COP else COP
        teams = [ev.params[P.PLAYER_PROPERTIES]["x"] for ev in joins]
        self.assertEqual((teams.count(mine), teams.count(enemy)), (3, 4))
        self.assertEqual(plugin.room.master_client_id, me)
        plugin.tick()
        self.assertEqual(plugin.state, COUNTDOWN)
        spawned = set()
        while len(spawned) < 7:
            ev = await peer.next_event(botlib.EV_INSTANTIATE)
            self.assertEqual(ev.params[P.DATA][0], "NewPlayer")
            spawned.add(ev.params[P.ACTOR_NR])
        self.assertEqual(spawned, set(names))
        plugin.tick(plugin.deadline)
        self.assertEqual(plugin.state, IN_GAME)

        enemies = [b for b in ext.manager.bots.values() if b.team == enemy]
        for bot in enemies:
            hit = botlib.encode_damage(me, 250, "AK47", 7, 1, True, 77.0)
            peer.send_op(Op.RAISE_EVENT, {P.CODE: Byte(botlib.EV_RPC), P.ACTOR_LIST: [bot.nr], P.DATA: {
                Byte(0): 1, Byte(2): 0, Byte(5): Byte(botlib.RPC_CUSTOM), Byte(4): ["PlayerDamageStrOnline", hit]}})
            while True:
                ev = await peer.next_event(botlib.EV_RPC)
                args = ev.params[P.DATA][4]
                if ev.params[P.ACTOR_NR] == bot.nr and args[0] == "AddOneKill":
                    break
            death = botlib.decode_death(args[1])
            self.assertEqual((death["dead"], death["killer"], death["headshot"]), (bot.nr, me, True))
        self.assertEqual(plugin.state, NEXT_ROUND)
        plugin.tick(plugin.deadline)
        plugin.tick(plugin.deadline)
        self.assertEqual(plugin.state, FINISHED)

        _, changes = c.decode_property_update(await c.expect("Client_onUpdatePropertys"))
        cb = await self.callback(c, "onMatchBattleResult")
        self.assertEqual(cb[:2], (200, game_id))
        self.assertGreater(cb[2], 0)
        self.assertEqual(changes["coins"], props["coins"] + cb[2])
        result = (await self.social(token, getBattleResult={"battleId": game_id})).getBattleResult.result
        self.assertEqual(dict(result.scores), {mine: 1, enemy: 0})
        self.assertEqual(result.playerStatistics[avatar].record.kill, 4)
        bot_ids = {b.avatar_id for b in ext.manager.bots.values()}
        self.assertEqual(set(result.playerStatistics) - {avatar}, bot_ids)
        game = hub.listeners[0].__self__.game
        for b in enemies:
            self.assertEqual(result.playerStatistics[b.avatar_id].record.death, 1)
            self.assertIsNone(game.avatars.get(b.avatar_id))
        ranks = await self.social(token, getAvatarsBattleLevel={"avatarIds": [avatar, enemies[0].avatar_id]})
        self.assertEqual(ranks.getAvatarsBattleLevel.avatarsBattleLevel[avatar].win, 1)
        self.assertEqual(ranks.getAvatarsBattleLevel.avatarsBattleLevel[enemies[0].avatar_id].level, 1)


if __name__ == "__main__":
    unittest.main()
