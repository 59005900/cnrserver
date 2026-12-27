import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import _path  # noqa: F401

for suite in ("http", "photon", "kbe"):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / suite))

from kbe_client import CLIENT_SCRIPT_VERSION, CLIENT_VERSION, FakeClient
from test_flow import RoomClientMixin
from test_http_services import post
from cnrserver import app, proto
from cnrserver.game import profile
from cnrserver.game.battle import PHOTON, SOCIAL
from cnrserver.http.context import RIOVOX_WEB_REQUEST, RIOVOX_WEB_RESPONSE
from cnrserver.kbe import protocol as kbe
from cnrserver.photon.codes import Ev, Op, P
from cnrserver.photon.matchbattle import COP, ROBBER, COUNTDOWN, IN_GAME, NEXT_ROUND, WAIT_RESULT, FINISHED
from cnrserver.photon.protocol16 import Byte, IntArray

M = proto.message


class Matches(RoomClientMixin, unittest.IsolatedAsyncioTestCase):
    transport = "tcp"

    async def asyncSetUp(self):
        raw = app.load_config()
        raw["console"] = {"enabled": False}
        raw.pop("plugins", None)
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
        self.server = self.running.photon
        self.http_port = self.running.http.bound_ports[0]
        self.clients, self.lobby = [], []

    async def asyncTearDown(self):
        for c in self.clients:
            await c.close()
        for c in self.lobby:
            c.close()
        if self.running is not None:
            await self.running.close()

    def test_existing_lobby_match_app_version_remains_allowed(self):
        self.assertTrue(self.server.world.app_allowed(None, "v8.2.0_MB_1.78"))
        self.assertTrue(self.server.world.app_allowed(None, "CNRFPS_v8.2.0_LobbyMatch_1.78"))

    async def test_public_host_change_reaches_every_advertised_address(self):
        running = self.running
        for listener in running.public.listeners:
            listener("198.51.100.4")
        servers = running.http_ctx.config.servers
        self.assertEqual((servers["KBE"].host, servers["Photon"].host, servers["ACCOUNT"].host),
                         ("198.51.100.4",) * 3)
        self.assertEqual(running.kbe.ctx.config.public_host, "198.51.100.4")
        self.assertEqual(running.photon.world.address("gameserver", "tcp").split(":")[0], "198.51.100.4")

    def test_public_host_name_for_web_services_keeps_game_servers_on_the_ip(self):
        raw = {"server": {"public_host": "203.0.113.7", "storage": ":memory:"},
               "public": {"protocol": "https", "host": "cnr.example.com", "port": 443}}
        cfg = app.http_config(raw, app.KBEConfig(), {"roles": {"master": {"tcp": 4530}}})
        servers = cfg.servers
        self.assertEqual((servers["ACCOUNT"].protocol, servers["ACCOUNT"].host, servers["ACCOUNT"].port),
                         ("https", "cnr.example.com", 443))
        self.assertEqual(servers["S3"].address, "cnr.example.com:443")
        self.assertEqual((servers["KBE"].host, servers["Photon"].host), ("203.0.113.7", "203.0.113.7"))
        self.assertNotIn("servers", raw)

    async def test_shutdown_with_open_clients(self):
        from cnrserver.webadmin.panel import DEFAULTS, Panel
        from cnrserver import console

        running = self.running
        _, _, uid, _, _ = await self.login("shutdown")
        entity = next(e for e in running.kbe.baseapp.entities.values() if e.data.get("avatar_id") == uid)
        entity.props["coins"] = 123456
        panel = await Panel(console.Console(None, None), {**DEFAULTS, "port": 0}, "test-token").start()
        running.plugin_closers.append(panel.close)
        ports = [panel.port, self.http_port, running.kbe.ctx.config.loginapp_port,
                 self.server.ports[("master", "tcp")]]
        clients = []
        for port in ports:
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            self.addCleanup(writer.close)
            clients.append(reader)
            if port == panel.port:
                writer.write(b"GET /login HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n\r\n" % port)
                headers = await reader.readuntil(b"\r\n\r\n")
                size = next(line.split(b":")[1] for line in headers.lower().splitlines()
                            if line.startswith(b"content-length:"))
                await reader.readexactly(int(size))
        self.assertTrue(running.kbe.connections.clients)
        await asyncio.sleep(0.02)
        self.assertTrue(self.server.connections.clients)
        self.assertTrue(panel.http._connections.clients)
        saved = []
        original = profile.save

        def save(game, player):
            original(game, player)
            saved.append(game.avatars.get(uid).props["coins"])

        with patch.object(profile, "save", save):
            await asyncio.wait_for(running.close(), 2)
        self.running = None
        self.assertEqual(saved, [123456])
        for reader in clients:
            self.assertEqual(await asyncio.wait_for(reader.read(), 1), b"")

    async def callback(self, c, expected):
        _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
        self.assertEqual(method, expected)
        return tuple(args)

    async def login(self, name):
        req = M("riovox.protocol.account.client.LoginReq")(accountName=name, password=name, autoCreate=True,
                                                          deviceId=name, platform=2)
        status, body = await post(self.http_port, "/reqLogin", req.SerializeToString())
        self.assertEqual(status, 200)
        login = M("riovox.protocol.account.client.LoginRes").FromString(body)
        token = login.token
        data = M("riovox.protocol.common.client.LoginReq")(token=token, gameVersion="v8.2.0")
        c = FakeClient()
        self.lobby.append(c)
        await c.connect("127.0.0.1", self.running.kbe.ctx.config.loginapp_port)
        hello = kbe.build_hello(CLIENT_VERSION, CLIENT_SCRIPT_VERSION)
        c.send("Loginapp_hello", hello)
        await c.expect("Client_onHelloCB")
        c.send("Loginapp_importClientMessages")
        await c.expect("Client_onImportClientMessages")
        c.send("Loginapp_login", kbe.build_login(kbe.LoginRequest(7, data.SerializeToString(), "Riovox", "Riovox")))
        ok = kbe.parse_login_successfully(await c.expect("Client_onLoginSuccessfully"))
        await c.connect(ok["host"], ok["port"])
        c.send("Baseapp_hello", hello)
        await c.expect("Client_onHelloCB")
        c.send("Baseapp_importClientMessages")
        await c.expect("Client_onImportClientMessages")
        c.send("Baseapp_importClientEntityDef")
        c.import_entitydef(await c.expect("Client_onImportClientEntityDef"))
        c.send("Baseapp_loginBaseapp", kbe.build_login_baseapp(ok["account"], "Riovox"))
        eid, props = c.decode_property_update(await c.expect("Client_onUpdatePropertys"))
        await c.expect("Client_onCreatedProxies")
        text_id, strings = c.decode_property_update(await c.expect("Client_onUpdatePropertys"))
        self.assertEqual(text_id, eid)
        self.assertEqual(set(strings), {"secret", "name", "icon", "introduction"})
        self.assertTrue(props.keys().isdisjoint(strings))
        props.update(strings)
        avatar, *_ = await self.callback(c, "onConnectInitSuccessNew")
        await self.callback(c, "onSyncSakuraFestival2019")
        await self.callback(c, "onSyncSpringFestival2019")
        await self.callback(c, "onEnterGuildResult")
        await self.callback(c, "onServerNotifyList")  # limited offers
        await self.callback(c, "onDailyContent")
        await self.callback(c, "onSyncEaster2019Specials")
        await self.callback(c, "onSyncXmas2018Specials")
        await self.callback(c, "onSyncNewbieGiftPacks")
        await self.callback(c, "onServerNotifyList")
        return c, eid, avatar, token, props

    async def social(self, token, **query):
        req = M(RIOVOX_WEB_REQUEST)(token=token, request=proto.pack_any(M(SOCIAL + "PublicSubRequest")(**query)))
        status, body = await post(self.http_port, "/public/process", req.SerializeToString())
        self.assertEqual(status, 200)
        env = M(RIOVOX_WEB_RESPONSE).FromString(body)
        self.assertEqual(env.errorCode, 0)
        return proto.unpack_any(env.response)

    async def assert_round_banner(self, peer, team, score):
        announcements = []
        while True:
            event = await peer.next_event(Ev.PROPERTIES_CHANGED)
            props = event.params[P.PROPERTIES]
            if props.get("c1") == NEXT_ROUND:
                self.assertFalse({"c4", "c5"} & props.keys())
                break
            if "c4" in props or "c5" in props:
                announcements.append(props)
        key = "c4" if team == COP else "c5"
        self.assertEqual(announcements, [{key: score, "c7": team}])
        self.assertIsInstance(announcements[0]["c7"], Byte)

    async def match(self, count):
        players = [await self.login(f"player-{i}") for i in range(count)]
        for i, (c, eid, *_) in enumerate(players):
            c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqMatch", (1, 3)[i], 1))
            self.assertEqual(await self.callback(c, "onReqMatchResult"), (200, 0))
        assignments = [await self.callback(c, "onMatchResult") for c, *_ in players]
        game_id = assignments[0][2]
        self.assertEqual(assignments, [(200, 11, game_id)] * count)
        room = str(game_id)
        peers = []
        for _, _, avatar, *_ in players:
            peer, response = await self.enter_room(str(avatar), room, str(avatar))
            peers.append(peer)
            roster = M(PHOTON + "MatchBattlePlayerMap").FromString(response.params[P.GAME_PROPERTIES]["c6"])
            self.assertEqual(roster.players[avatar], COP if len(peers) == 1 else ROBBER)
        plugin = self.server.world.rooms[room].plugin
        plugin.tick()
        self.assertEqual(plugin.state, COUNTDOWN)
        plugin.tick(plugin.deadline)
        self.assertEqual(plugin.state, IN_GAME)
        winner = players[0][2]
        if count == 1:
            plugin.tick(plugin.deadline)
        else:
            death = M(PHOTON + "BattleKillRecord")(killerId=winner, KilledId=players[1][2], isHeadShot=True)
            death.damages.add(sourceId=winner, damage=100)
            peers[1].send_op(Op.RAISE_EVENT, {P.CODE: Byte(1), P.DATA: death.SerializeToString()})
        for peer in peers:
            await self.assert_round_banner(peer, COP, 1)
        if count == 2:
            await peers[0].next_event(1)
        self.assertEqual(plugin.state, NEXT_ROUND)
        plugin.tick(plugin.deadline)
        self.assertEqual(plugin.state, WAIT_RESULT)
        plugin.tick(plugin.deadline)
        self.assertEqual(plugin.state, FINISHED)
        self.assertFalse(plugin.room.is_open)
        for i, (c, _, avatar, token, props) in enumerate(players):
            _, changes = c.decode_property_update(await c.expect("Client_onUpdatePropertys"))
            cb = await self.callback(c, "onMatchBattleResult")
            self.assertEqual(cb[:2], (200, game_id))
            self.assertEqual((changes["coins"], changes["exp"]), (props["coins"] + cb[2], props["exp"] + cb[3]))
            summary = (await self.social(token, getBattleResult={"battleId": game_id})).getBattleResult
            self.assertGreater(summary.seasonIndex, 0)
            result = summary.result
            self.assertEqual(dict(result.scores), {COP: 1, ROBBER: 0})
            stats = result.playerStatistics[avatar]
            self.assertEqual(stats.reward.coins, cb[2])
            self.assertEqual(stats.record.kill, int(i == 0 and count == 2))
            self.assertEqual(stats.record.death, i)
            ranks = await self.social(token, getAvatarsBattleLevel={"avatarIds": [avatar]})
            rank = ranks.getAvatarsBattleLevel.avatarsBattleLevel[avatar]
            self.assertEqual((rank.win, rank.lose, rank.score), (1 - i, i, cb[5]))
            page = (await self.social(token, getBattleLevelRankList={"extraId": avatar, "count": 1})).getBattleLevelRankList
            self.assertEqual((page.seasonIndex, page.extraRank, page.nextIndex), (summary.seasonIndex, i + 1, count - 1))
            by_id = (await self.social(token, getAvatarBattleRank={"avatarIds": [avatar]})).getAvatarBattleRank
            self.assertEqual(by_id.rankInfos[0].battleLevel, rank)
            history = await self.social(token, getAvatarLastCompetitionList={"avatarId": avatar, "mode": 9, "count": 5})
            row, = history.getAvatarLastCompetitionList.records
            self.assertEqual((row.kill, row.death, row.isWin), (stats.record.kill, i, i == 0))

    async def test_solo_timeout(self):
        await self.match(1)

    async def test_two_player_round(self):
        await self.match(2)

    async def test_alternating_elimination_banners(self):
        players = [await self.login(name) for name in ("blue", "red")]
        for c, eid, *_ in players:
            c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqMatch", 1, 1))
            await self.callback(c, "onReqMatchResult")
        peers = []
        for c, _, uid, *_ in players:
            _, _, game_id = await self.callback(c, "onMatchResult")
            peer, _ = await self.enter_room(str(uid), str(game_id), str(uid))
            peers.append(peer)
        plugin = self.server.world.rooms[str(game_id)].plugin
        plugin.rules["target_wins"] = 2
        plugin.tick()
        for i, team, score in [(1, ROBBER, 1), (0, COP, 1), (1, ROBBER, 2)]:
            self.assertEqual(plugin.state, COUNTDOWN)
            plugin.tick(plugin.deadline - 0.01)
            self.assertEqual(plugin.room.props["c3"], plugin.round - 1)
            plugin.tick(plugin.deadline)
            self.assertEqual(plugin.state, IN_GAME)
            for peer in peers:
                states = []
                while True:
                    props = (await peer.next_event(Ev.PROPERTIES_CHANGED)).params[P.PROPERTIES]
                    if "c1" in props:
                        states.append(props["c1"])
                    if "c3" in props:
                        self.assertEqual(props, {"c3": plugin.round})
                        break
                self.assertEqual(states, [COUNTDOWN, IN_GAME])
            death = M(PHOTON + "BattleKillRecord")(killerId=players[i][2], KilledId=players[1-i][2])
            peers[1-i].send_op(Op.RAISE_EVENT, {P.CODE: Byte(1), P.DATA: death.SerializeToString()})
            for peer in peers:
                await self.assert_round_banner(peer, team, score)
            plugin.tick(plugin.deadline)
        self.assertEqual(plugin.state, WAIT_RESULT)
        self.assertEqual((plugin.room.props["c4"], plugin.room.props["c5"]), (1, 2))

    async def test_automatic_rounds_and_relogin(self):
        hub = self.server.world.match_hub
        hub.rules.update(tick_seconds=.01, countdown_seconds=.01, round_seconds=.02, next_round_seconds=.01,
                         result_delay=.01, target_wins=2)
        c, eid, avatar, token, props = await self.login("automatic")
        c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqMatch", 2, 1))
        await self.callback(c, "onReqMatchResult")
        _, _, game_id = await self.callback(c, "onMatchResult")
        peer, _ = await self.enter_room(str(avatar), str(game_id), "automatic")
        cb = await self.callback(c, "onMatchBattleResult")
        while True:
            event = await peer.next_event(Ev.PROPERTIES_CHANGED)
            if event.params[P.PROPERTIES].get("c1") == FINISHED:
                break
        result = hub.results[str(game_id)]
        self.assertEqual((result["rounds"], result["scores"][COP]), (2, 2))
        hub.publish(result)
        c.close()
        _, _, same, _, saved = await self.login("automatic")
        self.assertEqual(same, avatar)
        self.assertEqual(saved["coins"], props["coins"] + cb[2])

    async def season_player(self, name):
        c, eid, uid, *_ = await self.login(name)
        c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqMatch", 1, 1))
        self.assertEqual(await self.callback(c, "onReqMatchResult"), (200, 0))
        _, _, game_id = await self.callback(c, "onMatchResult")
        peer, _ = await self.enter_room(str(uid), str(game_id), name)
        plugin = self.server.world.rooms[str(game_id)].plugin
        plugin.tick()
        return c, eid, uid, peer, plugin

    async def test_season_quit_cooldown(self):
        c, eid, uid, peer, plugin = await self.season_player("quitter")
        plugin.tick(plugin.deadline)
        game = self.running.http_ctx.game
        now = game.now()
        with patch.object(game, "now", return_value=now):
            c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "notifyLeaveMatchBattle"))
            c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqMatch", 1, 1))
            self.assertEqual(await self.callback(c, "onReqMatchResult"), (-302, now + 600))
            self.assertEqual(game.avatars.get(uid).extra["next_match_time"], now + 600)
        with patch.object(game, "now", return_value=now + 600):
            c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqMatch", 1, 1))
            self.assertEqual(await self.callback(c, "onReqMatchResult"), (200, 0))

    async def test_season_quit_after_photon_disconnect(self):
        c, eid, uid, peer, plugin = await self.season_player("disconnected")
        game = self.running.http_ctx.game
        now = game.now()
        with patch.object(game, "now", return_value=now):
            await peer.request(Op.LEAVE)
            await self.callback(c, "onMatchBattleResult")
            self.assertNotIn("next_match_time", game.avatars.get(uid).extra)
            c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "notifyLeaveMatchBattle"))
            c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqMatch", 1, 1))
            self.assertEqual(await self.callback(c, "onReqMatchResult"), (-302, now + 600))

    async def test_season_exit_after_deciding_round(self):
        c, eid, uid, peer, plugin = await self.season_player("finished")
        plugin.tick(plugin.deadline)
        plugin.tick(plugin.deadline)
        self.assertTrue(plugin.match_over)
        await peer.request(Op.LEAVE)
        await self.callback(c, "onMatchBattleResult")
        c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "notifyLeaveMatchBattle"))
        c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqMatch", 1, 1))
        self.assertEqual(await self.mode_callback(c, "onReqMatchResult"), (200, 0))

    async def test_cancel(self):
        c, eid, *_ = await self.login("cancel")
        for method, args in [("reqMatch", (1, 0)), ("reqMatch", (1, 0)), ("reqCancelMatch", ())]:
            c.send("Base_onRemoteMethodCall", c.base_call_body(eid, method, *args))
        self.assertEqual(await self.callback(c, "onReqMatchResult"), (200, 0))
        self.assertEqual(await self.callback(c, "onReqMatchResult"), (-301, 0))
        self.assertEqual(await self.callback(c, "onCancelMatchResult"), (200,))
        await asyncio.sleep(.15)
        self.assertFalse(self.server.world.match_hub.rosters)

    async def mode_callback(self, client, method):
        while True:
            _, name, args = client.decode_remote_call(await client.expect("Client_onRemoteMethodCall"))
            if name not in ("onTaskUpdate", "onAchievementUpdate"):
                self.assertEqual(name, method)
                return tuple(args)

    async def test_zombie_buffs_and_respawn(self):
        c, eid, _, _, initial = await self.login("buffs")
        for action, cost, reason, status in [(10, 800, "AbyssBulletBuffer", 200), (9, 0, "AbyssBulletBuffer", 200),
                                             (9, 5, "AbyssRespawn", 200), (9, -1, "AbyssRespawn", 201),
                                             (10, initial["coins"], "AbyssBulletBuffer", 201)]:
            c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "notifyCustomActionNew", action, cost, reason))
            self.assertEqual(await self.callback(c, "onCustomActionResultNew"), (status, action, cost, b""))
        c.close()
        _, _, _, _, saved = await self.login("buffs")
        self.assertEqual(saved["coins"], initial["coins"] - 800)
        self.assertEqual(saved["gems"], initial["gems"] - 5)

    async def test_zombie_supply_pickups(self):
        from cnrserver.photon import entities

        self.server.world.abyss_hub.rules.update(tick_seconds=60, supplies_per_round=0, supply_num=1)
        room = "zombie_supplies"
        peers = []
        for uid in ("7001", "7002"):
            peer, _ = await self.enter_room(uid, room, uid, extra_props={"map": "23", "n": 1}, plugin="Abyss")
            peers.append(peer)
            await peer.request(Op.SET_PROPERTIES, {P.ACTOR_NR: len(peers), P.PROPERTIES: {"5": 1}})
        a, b = peers
        plugin = self.server.world.rooms[room].plugin
        plugin.tick(plugin.clock())
        plugin.tick(plugin.deadline)
        for peer in peers:
            peer.send_op(Op.RAISE_EVENT, {P.CODE: Byte(9)})
            await peer.next_event(4)
        owner = plugin.fighters[1].entity
        b.send_op(Op.RAISE_EVENT, {P.CODE: Byte(10), P.DATA: [plugin.fighters[2].entity.id, 0.0, 0]})
        await b.request(Op.GET_PROPERTIES)
        a.send_op(Op.RAISE_EVENT, {P.CODE: Byte(10), P.DATA: [owner.id, 30.0, 0]})
        await a.request(Op.GET_PROPERTIES)

        for kind in (0, 1):
            with patch.object(plugin.rng, "choice", return_value=kind):
                plugin._spawn_supply(owner["pos"])
            for peer in peers:
                await peer.request(Op.GET_PROPERTIES)
                boxes = [e for ev in peer.drain_events() if ev.code == 1
                         for e in entities.parse_creates(ev.params[P.DATA]) if e.type == entities.PROP]
                box, = boxes
                self.assertEqual((box["propId"], box["num"]), (kind, 1))

            b.send_op(Op.RAISE_EVENT, {P.CODE: Byte(12), P.DATA: box.id})
            await b.request(Op.GET_PROPERTIES)
            self.assertIn(box.id, plugin.entities)
            a.send_op(Op.RAISE_EVENT, {P.CODE: Byte(12), P.DATA: box.id})
            for peer in peers:
                self.assertEqual((await peer.next_event(3)).params[P.DATA], [box.id])
            pickup = await a.next_event(12)
            self.assertEqual(pickup.params[P.ACTOR_NR], 0)
            self.assertIsInstance(pickup.params[P.DATA], IntArray)
            self.assertEqual(pickup.params[P.DATA], [kind, 1])
            self.assertNotIn(box.id, plugin.entities)
            if kind == 0:
                self.assertEqual(owner["hp"], 30.0)
                a.send_op(Op.RAISE_EVENT, {P.CODE: Byte(13), P.DATA: 90.0})
            for peer in peers:
                peer.send_op(Op.RAISE_EVENT, {P.CODE: Byte(12), P.DATA: box.id})
                await peer.request(Op.GET_PROPERTIES)
                self.assertNotIn(12, [ev.code for ev in peer.drain_events()])
            self.assertEqual(owner["hp"], 90.0)

    async def test_zombie_movement_and_final_death(self):
        from cnrserver.photon import abyss, entities
        from cnrserver.photon.protocol16 import TypedArray, T_FLOAT

        _, _, uid, _, _ = await self.login("abyss-movement")
        hub = self.server.world.abyss_hub
        hub.rules.update(tick_seconds=60, wave_size=0, rounds=1, supplies_per_round=0)
        room = str(uid) + "_movement"
        peer, _ = await self.enter_room(str(uid), room, "zombie", extra_props={"map": "23", "n": 1},
                                        plugin="Abyss")
        plugin = self.server.world.rooms[room].plugin
        await peer.request(Op.SET_PROPERTIES, {P.ACTOR_NR: 1, P.PROPERTIES: {"5": 1}})
        plugin.tick(plugin.clock())
        plugin.tick(plugin.deadline)
        peer.send_op(Op.RAISE_EVENT, {P.CODE: Byte(9)})
        player, = entities.parse_creates((await peer.next_event(4)).params[P.DATA])
        plugin.tick(plugin.deadline)
        monster, = plugin._monsters()
        monster.set(pos=player["pos"])
        plugin._ai(0.1)
        self.assertEqual(monster["state"], abyss.ATTACK)
        x, y, z = player["pos"]
        moved = (x + 18.5, y, z + 4)
        peer.send_op(Op.RAISE_EVENT, {P.CODE: Byte(2), P.DATA: TypedArray(T_FLOAT, moved)})
        await peer.request(Op.GET_PROPERTIES)
        fighter = plugin.fighters[1]
        self.assertEqual(fighter.entity["pos"], moved)
        plugin._ai(0.1)
        self.assertEqual((monster["state"], monster["nextPos"]), (abyss.TRACE, moved))

        for remaining in (2, 1, 0):
            for hp in (0.0, -5.0):
                peer.send_op(Op.RAISE_EVENT, {P.CODE: Byte(10), P.DATA: [player.id, hp, 0]})
            await peer.request(Op.GET_PROPERTIES)
            self.assertEqual(fighter.entity["lives"], remaining)
            self.assertEqual(fighter.entity["status"], abyss.WAIT_RESPAWN)
            if remaining:
                peer.send_op(Op.RAISE_EVENT, {P.CODE: Byte(15), P.DATA: [100.0, 0]})
                await peer.request(Op.GET_PROPERTIES)
                self.assertEqual(fighter.entity["status"], abyss.NORMAL)
        plugin.tick(fighter.dead_since + 14.9)
        self.assertEqual(plugin.state, abyss.IN_GAME)
        plugin.tick(fighter.dead_since + 15.1)
        self.assertEqual(plugin.state, abyss.WAIT_RESULT)
        plugin.tick(plugin.deadline)
        self.assertEqual(plugin.state, abyss.FINISH)
        self.assertFalse(hub.results[room]["win"])
        self.assertFalse(hub.results[room]["players"][uid]["left"])

    async def test_zombie_floor_rank_and_loot(self):
        from cnrserver.photon import abyss, entities
        c, eid, uid, token, props = await self.login("zombie")
        hub = self.server.world.abyss_hub
        hub.rules.update(tick_seconds=60, wave_size=0, rounds=1, supplies_per_round=0, drop_chance=0)
        room = str(uid) + "9912"
        peer, response = await self.enter_room(str(uid), room, "zombie", extra_props={"map": "23", "n": 2},
                                               plugin="Abyss")
        self.assertIsInstance(response.params[P.GAME_PROPERTIES]["a0"], Byte)
        plugin = self.server.world.rooms[room].plugin
        result = await peer.request(Op.SET_PROPERTIES, {P.ACTOR_NR: 1, P.PROPERTIES: {"5": 1}})
        self.assertEqual(result.return_code, 0)
        plugin.tick(plugin.clock())
        self.assertEqual(plugin.state, abyss.COUNTDOWN)
        plugin.tick(plugin.deadline)
        peer.send_op(Op.RAISE_EVENT, {P.CODE: Byte(9)})
        player, = entities.parse_creates((await peer.next_event(4)).params[P.DATA])
        self.assertEqual(player["actorId"], 1)
        plugin.tick(plugin.deadline)
        monster, = entities.parse_creates((await peer.next_event(1)).params[P.DATA])
        self.assertEqual(monster.type, entities.MONSTER)
        target = plugin.entities[monster.id]
        target.set(armor=10)
        def attack(player_id, damage):
            peer.send_op(Op.RAISE_EVENT, {P.CODE: Byte(8), P.DATA: IntArray([monster.id, player_id, damage, 1, 4])})

        attack(player.id + 1, 1000)
        attack(player.id, 37)
        await peer.request(Op.GET_PROPERTIES)
        self.assertEqual((target["hp"], target["armor"]), (monster["hp"] - 37, 6))
        self.assertEqual(plugin.fighters[1].damage, 37)
        attack(player.id, monster["hp"])
        attack(player.id, 37)
        await peer.request(Op.GET_PROPERTIES)
        self.assertEqual((plugin.fighters[1].damage, plugin.fighters[1].kills), (monster["hp"], 1))
        plugin.tick(plugin.deadline + 3)
        self.assertEqual(plugin.state, abyss.WAIT_RESULT)
        plugin.tick(plugin.deadline)
        self.assertTrue(hub.results[room]["win"])
        hub.publish(hub.results[room])
        rank = (await self.social(token, getAbyssRankList={"extraId": uid, "count": 10})).getAbyssRankList
        self.assertEqual((rank.extraRank, rank.rankInfos[0].abyssData.level), (1, 2))
        one = (await self.social(token, getAvatarAbyssRank={"avatarIds": [uid]})).getAvatarAbyssRank
        self.assertEqual(one.rankInfos[0].info.id, uid)
        for cost, status in [(0, 200), (0, 201), (3, 200), (6, 200), (9, 201)]:
            c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqAbyssSlot", room, cost))
            cb = await self.mode_callback(c, "onReqAbyssSlot")
            self.assertEqual(cb[:4], (status, room, cost, 1))
            self.assertEqual(bool(cb[4]), status == 200)
        c.close()
        _, _, _, _, saved = await self.login("zombie")
        self.assertEqual(saved["exp"], props["exp"] + 50)

    async def test_story_resume_and_complete(self):
        from cnrserver.game import modes_single as story
        c, eid, uid, _, initial = await self.login("story")
        async def submit(method, callback, *args):
            c.send("Base_onRemoteMethodCall", c.base_call_body(eid, method, *args))
            return await self.mode_callback(c, callback)

        self.assertEqual(await submit("reqLoadSingleGame", "onLoadSingleGameResult", 0, 1), (200, 0, 1))
        async def action(kind, value=0, code=200):
            cb = await submit("notifySingleModeAction", "onSingleModeActionResult", kind, value)
            self.assertEqual(cb, (code, kind, value))
        await action(story.USE_BLOOD, code=201)
        await action(story.PICK_BLOOD)
        await action(story.KILL, 300)
        await action(story.LEVEL_FINISHED)
        c.close()
        c, eid, *_ = await self.login("story")
        self.assertEqual(await submit("reqLoadSingleGame", "onLoadSingleGameResult", 1, 0), (200, 1, 1))
        await action(story.USE_BLOOD)
        for _ in range(3):
            await action(story.LEVEL_FINISHED)
        self.assertEqual(await submit("reqSingleModeCashGiftbox", "onSingleModeCashGiftboxResult"), (200,))
        self.assertEqual(await submit("reqSingleModeCashGiftbox", "onSingleModeCashGiftboxResult"), (201,))
        c.close()
        _, _, _, _, props = await self.login("story")
        self.assertEqual(props["exp"], initial["exp"] + 300)
        self.assertEqual(props["coins"], initial["coins"] + 390 + 500)

    async def test_solo_survival_can_start_and_finish(self):
        from cnrserver.photon import survival as s
        self.server.world.survival_rules.update(tick_seconds=60)
        peer, _ = await self.enter_room("700", "solo", "a", extra_props={"map": "20"}, plugin="SurvivalGame")
        plugin = self.server.world.rooms["solo"].plugin
        for state in (s.COUNTDOWN, s.FLY, s.IN_GAME):
            plugin.tick(plugin.deadline)
            self.assertEqual(plugin.state, state)
        peer.send_op(Op.RAISE_EVENT, {P.CODE: Byte(s.OVER), P.DATA: b""})
        self.assertEqual((await peer.next_event(s.OVER)).params[P.DATA], 1)
        self.assertEqual(plugin.state, s.FINISHED)

    async def test_survival_flight_pick_drop_elimination(self):
        from cnrserver.photon import survival as s
        from cnrserver.photon.protocol16 import IntArray, TypedArray, T_FLOAT
        self.server.world.survival_rules.update(tick_seconds=60)
        a, resp = await self.enter_room("700", "surv", "a", extra_props={"map": "20"}, plugin="SurvivalGame")
        b, _ = await self.enter_room("701", "surv", "b", plugin="SurvivalGame")
        plugin = self.server.world.rooms["surv"].plugin
        line = resp.params[P.GAME_PROPERTIES]["c3"]
        self.assertIsInstance(line, TypedArray)
        self.assertEqual((line.elem_type, len(line)), (T_FLOAT, 4))
        plugin.tick(plugin.deadline)
        self.assertFalse(plugin.room.is_open)
        plugin.tick(plugin.deadline)
        self.assertEqual(plugin.state, s.FLY)
        await a.next_event(s.INIT)
        a.send_op(Op.RAISE_EVENT, {P.CODE: Byte(s.JUMP)})
        await a.request(Op.GET_PROPERTIES)
        self.assertEqual(plugin.plane, {2})
        plugin.tick(plugin.deadline)
        self.assertEqual(plugin.state, s.IN_GAME)
        pkg = M(PHOTON + "SurvivalGoodPkg")()
        pkg.goods[0].id, pkg.goods[0].num = 201, 1
        a.send_op(Op.RAISE_EVENT, {P.CODE: Byte(s.ADD), P.DATA: pkg.SerializeToString()})
        index, data = (await b.next_event(s.ADD)).params[P.DATA]
        self.assertEqual(data, pkg.SerializeToString())
        b.send_op(Op.RAISE_EVENT, {P.CODE: Byte(s.PICK), P.DATA: IntArray([index, 0])})
        item = M(PHOTON + "SurvivalGood").FromString((await b.next_event(s.PICK)).params[P.DATA])
        self.assertEqual(item.id, 201)
        self.assertEqual((await a.next_event(s.REMOVE)).params[P.DATA], [index, 0])
        self.assertNotIn(index, plugin.scene.props)
        plugin.tick(plugin.deadline)
        plugin.tick(plugin.deadline)
        self.assertEqual(plugin.step, 1)
        b.send_op(Op.RAISE_EVENT, {P.CODE: Byte(s.OVER), P.DATA: pkg.SerializeToString()})
        self.assertEqual((await b.next_event(s.OVER)).params[P.DATA], 2)
        self.assertEqual((await a.next_event(s.OVER)).params[P.DATA], 1)
        self.assertEqual(plugin.state, s.FINISHED)
