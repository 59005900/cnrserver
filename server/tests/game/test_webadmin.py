import asyncio
import json
import logging
import re
import unittest
from urllib.parse import urlencode

from _helpers import entity, make_game

from cnrserver import console
from cnrserver.core import logring
from cnrserver.core.logring import LogRing
from cnrserver.core.storage import SQLiteStorage
from cnrserver.game import profile
from cnrserver.http.server import Request
from cnrserver.webadmin.panel import DEFAULTS, Panel, find_players

console.load_commands()
TOKEN = "test-token-0123456789abcdef"


class PanelTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.game = make_game(self)
        self.storage = SQLiteStorage(":memory:")
        self.addCleanup(self.storage.close)
        self.game.storage = self.storage
        self.con = console.Console(self.game, self.storage, live=True)
        bad = entity(self.game, 11, name="<script>alert(1)</script>", level=7, coins=100)
        profile.save(self.game, bad)
        self.game.online[11] = bad
        self.panel = Panel(self.con, {**DEFAULTS, "port": 20021}, TOKEN)
        self.host = "127.0.0.1:20021"

    async def req(self, method, path, form=None, cookie="", **headers):
        query = {}
        if "?" in path:
            path, qs = path.split("?", 1)
            query = {k: [v] for k, v in (p.split("=", 1) for p in qs.split("&"))}
        h = {"host": self.host, **{k.replace("_", "-"): v for k, v in headers.items()}}
        if cookie:
            h["cookie"] = cookie
        body = urlencode(form or {}).encode()
        return await self.panel.dispatch(Request(method, path, query, h, body, "127.0.0.1:5"))

    async def signed_in(self):
        resp = await self.req("POST", "/login", {"token": TOKEN})
        self.assertEqual(resp.status, 303)
        cookie = resp.headers["Set-Cookie"].split(";")[0]
        page = (await self.req("GET", "/", cookie=cookie)).body.decode()
        csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        return cookie, csrf

    async def test_sign_in_with_token_or_one_time_link(self):
        self.assertEqual((await self.req("GET", "/")).headers["Location"], "/login")
        self.assertEqual((await self.req("GET", "/api/status")).status, 401)
        self.panel.failures = -100
        self.assertEqual((await self.req("POST", "/login", {"token": "wrong"})).status, 403)
        cookie, _ = await self.signed_in()
        self.assertIn("HttpOnly", (await self.req("POST", "/login", {"token": TOKEN})).headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", (await self.req("POST", "/login", {"token": TOKEN})).headers["Set-Cookie"])
        code = self.panel.login_url().split("code=")[1]
        first = await self.req("GET", f"/login?code={code}")
        self.assertEqual(first.status, 303)
        self.assertEqual((await self.req("GET", f"/login?code={code}")).status, 403)
        resp = await self.req("GET", "/", cookie=cookie)
        self.assertEqual(resp.status, 200)
        self.assertEqual(resp.headers["X-Frame-Options"], "DENY")
        csp = resp.headers["Content-Security-Policy"]
        self.assertNotIn("unsafe-", csp)
        self.assertIn("'nonce-", csp)
        self.assertIn('nonce="', (await self.req("GET", "/", cookie=cookie)).body.decode())
        self.assertNotIn("style=", (await self.req("GET", "/mail/new", cookie=cookie)).body.decode().split("</head>")[0])
        self.assertIn("frame-ancestors 'none'", resp.headers["Content-Security-Policy"])

    async def test_refuses_foreign_hosts_and_cross_site_posts(self):
        cookie, csrf = await self.signed_in()
        self.host = "attacker.example:20021"
        self.assertEqual((await self.req("GET", "/", cookie=cookie)).status, 421)
        self.host = "127.0.0.1:20021"
        self.assertEqual((await self.req("POST", "/console", {"line": "status"}, cookie)).status, 403)
        self.assertEqual((await self.req("POST", "/console", {"line": "status", "csrf": csrf}, cookie,
                                         origin="http://attacker.example")).status, 403)
        self.assertEqual((await self.req("POST", "/console", {"line": "status", "csrf": csrf}, cookie,
                                         sec_fetch_site="same-site")).status, 403)
        self.assertEqual((await self.req("POST", "/login", {"token": TOKEN},
                                         origin="http://attacker.example")).status, 403)
        self.assertEqual((await self.req("POST", "/console", {"line": "status", "csrf": csrf}, cookie,
                                         origin="null", sec_fetch_site="same-origin")).status, 303)
        self.assertEqual((await self.req("POST", "/console", {"line": "status", "csrf": csrf}, cookie,
                                         origin="null")).status, 403)
        self.panel.cfg["allowed_hosts"] = ["admin.lan:20021"]
        self.host = "admin.lan:20021"
        self.assertEqual((await self.req("GET", "/", cookie=cookie)).status, 200)
        self.host = "127.0.0.1:20021"
        resp = await self.req("POST", "/logout", {"csrf": csrf}, cookie, origin="http://127.0.0.1:20021",
                              sec_fetch_site="same-origin")
        self.assertEqual(resp.headers["Location"], "/login")

    async def test_friend_messages_are_private_paginated_and_read_only(self):
        cookie, _ = await self.signed_in()
        url = "/player/11/friends"
        thread = url + "/12"
        async def get(path):
            response = await self.req("GET", path, cookie=cookie)
            self.assertEqual(response.status, 200)
            return response.body.decode()

        self.assertIn(url, await get("/player/11"))
        self.assertIn("No friends.", await get(url))
        profile.save(self.game, entity(self.game, 12, name="Finch", level=9))
        profile.avatar_record(self.game.online[11]).extra["friends"] = [12]
        self.assertIn(thread, await get(url))
        self.assertIn("No saved messages.", await get(thread))
        store = self.game.avatars
        store.add_message(11, 12, "first message", 1700000000)
        second = store.add_message(11, 12, "second message", 1700000001)
        for i in range(49):
            store.add_message(12, 11, "<hello>", 1700000002 + i)
        store.add_message(13, 11, "other thread", 1700000060)
        unread = store.unread(11)
        self.assertNotIn("second message", (await self.req("GET", thread)).body.decode())
        page = await get(thread)
        self.assertNotIn("other thread", page)
        self.assertNotIn("first message", page)
        self.assertLess(page.index("second message"), page.index("&lt;hello&gt;"))
        older = f"{thread}?before={second}"
        self.assertIn(older, page)
        self.assertIn("first message", await get(older))
        self.assertEqual(store.unread(11), unread)
        self.assertEqual((await self.req("GET", url + "/13", cookie=cookie)).status, 404)
        self.assertEqual((await self.req("GET", thread + "?before=bad", cookie=cookie)).status, 400)

    async def test_pending_account(self):
        cookie, csrf = await self.signed_in()
        await self.req("POST", "/console", {"csrf": csrf, "line": "createuser UGCMAP secret12 --id 1"}, cookie)
        history = (await self.req("GET", "/console", cookie=cookie)).body.decode()
        self.assertNotIn("secret12", history)
        self.assertIn("created account 1:", history)
        page = (await self.req("GET", "/players?q=UGCMAP", cookie=cookie)).body.decode()
        self.assertIn("<td>UGCMAP</td>", page)
        self.assertIn("Awaiting first login", page)
        self.assertIn('href="/player/1"', page)
        self.assertEqual((await self.req("GET", "/player/1", cookie=cookie)).status, 200)

    async def test_versions_and_ban_table(self):
        from cnrserver import __version__
        from cnrserver.core import bans

        cookie, _ = await self.signed_in()
        store = bans.of(self.storage)
        store.ban(11, "<test>")
        store.ban(12, "past", seconds=-60)
        page = (await self.req("GET", "/bans", cookie=cookie)).body.decode()
        self.assertIn(f"cnrserver v{__version__}", page)
        self.assertLess(page.index("Game Version: <b>8.2.0"), page.index("Public Host address"))
        self.assertIn("<td>Permanent</td><td>&lt;test&gt;</td>", page)
        self.assertIn('<a href="/player/12">12</a></td><td>Expired</td>', page)

    async def test_pages_escape_player_text(self):
        cookie, _ = await self.signed_in()
        for path in ("/", "/players", "/player/11", "/rooms", "/bans", "/mail", "/console", "/log", "/config"):
            resp = await self.req("GET", path, cookie=cookie)
            self.assertEqual(resp.status, 200, path)
            self.assertNotIn("<script>alert", resp.body.decode(), path)
        self.assertIn("&lt;script&gt;", (await self.req("GET", "/player/11", cookie=cookie)).body.decode())
        self.assertEqual((await self.req("GET", "/player/999", cookie=cookie)).status, 404)
        data = json.loads((await self.req("GET", "/api/status", cookie=cookie)).body)
        self.assertEqual(data["online"], [{"id": 11, "name": "<script>alert(1)</script>", "level": 7, "room": "",
                                           "lobby": True}])

    async def test_player_in_a_room_without_lobby_counts_as_online(self):
        from types import SimpleNamespace as NS
        del self.game.online[11]
        actor = NS(virtual=False, user_id="11", name="x")
        bot = NS(virtual=True, user_id="bot", name="bot")
        room = NS(name="Room 794", actors={1: actor, 2: bot}, plugin=None, plugin_names=[], props={"map": "1"},
                  max_players=12, is_open=True, created_at=0.0)
        self.con.running = NS(photon=NS(world=NS(rooms={"Room 794": room})))
        cookie, _ = await self.signed_in()
        data = json.loads((await self.req("GET", "/api/status", cookie=cookie)).body)
        self.assertEqual(data["online"][0]["room"], "Room 794")
        self.assertFalse(data["online"][0]["lobby"])
        self.assertEqual(data["info"]["online"], 1)
        self.assertEqual(data["info"]["in_lobby"], 0)
        self.assertIn("in room Room 794, lobby disconnected", (await console.execute(self.con, ["info", "11"]))[1])
        self.assertIn("room Room 794 (no lobby)", (await console.execute(self.con, ["players", "--online"]))[1])
        page = (await self.req("GET", "/", cookie=cookie)).body.decode()
        self.assertIn("(11) | Room 794 | no lobby", page)

    async def test_actions_run_console_commands(self):
        cookie, csrf = await self.signed_in()
        resp = await self.req("POST", "/player/11", {"csrf": csrf, "action": "give", "kind": "coins", "count": "50"},
                              cookie)
        self.assertEqual(resp.headers["Location"], "/player/11")
        self.assertEqual(self.game.online[11].props["coins"], 150)
        page = (await self.req("GET", "/player/11", cookie=cookie)).body.decode()
        self.assertIn('class="flash ok"', page)
        await self.req("POST", "/console", {"csrf": csrf, "line": "setlevel 11 20"}, cookie)
        self.assertEqual(self.game.online[11].props["level"], 20)
        page = (await self.req("GET", "/console", cookie=cookie)).body.decode()
        self.assertLess(page.index('id="transcript"'), page.index('id="line"'))
        self.assertLess(page.index('id="line"'), page.index(">Commands</h4>"))
        self.assertIn("cnr&gt; setlevel 11 20", page)
        await self.req("POST", "/console", {"csrf": csrf, "line": "nope"}, cookie)
        self.assertIn('class="run err"', (await self.req("GET", "/console", cookie=cookie)).body.decode())
        resp = await self.req("POST", "/logout", {"csrf": csrf}, cookie)
        self.assertEqual((await self.req("GET", "/", cookie=cookie)).status, 303)

    async def test_overview_lists_events(self):
        from _helpers import register
        from cnrserver.game import event_easter2019, event_spring2019, event_xmas2017, event_xmas2018, events
        register(self.game, events, event_easter2019, event_xmas2017, event_xmas2018, event_spring2019)
        cookie, _ = await self.signed_in()
        page = (await self.req("GET", "/", cookie=cookie)).body.decode()
        self.assertIn("<h4 class=\"section\">Events</h4>", page)
        self.assertNotIn("Christmas 2017", page)
        self.assertIn("<td>Season</td><td>Active</td>", page)
        for name in ("Sakura Festival 2019", "Easter Carnival 2019", "Ice Carnival", "Spring Festival 2019"):
            self.assertIn(name, page)

    async def test_account_actions(self):
        cookie, csrf = await self.signed_in()
        guest = self.storage.create_account(0, "device1", "x")
        uid = guest.id
        profile.save(self.game, entity(self.game, uid, name="Guest", level=1))
        page = (await self.req("GET", f"/player/{uid}", cookie=cookie)).body.decode()
        self.assertIn("<td>Account Type</td><td>Guest</td>", page)
        self.assertIn("<td>Username</td><td>N/A</td>", page)
        self.assertIn("Convert to account", page)
        await self.req("POST", f"/player/{uid}", {"csrf": csrf, "action": "bindname", "username": "Player11",
                                              "password": "hunter22"}, cookie)
        self.assertEqual(self.storage.get_account(uid).account_name, "Player11")
        page = (await self.req("GET", f"/player/{uid}", cookie=cookie)).body.decode()
        self.assertIn("<td>Account Type</td><td>Registered</td>", page)
        self.assertIn("<td>Username</td><td>Player11</td>", page)
        self.assertIn("Reset password", page)
        old = self.storage.get_account(uid)
        await self.req("POST", f"/player/{uid}", {"csrf": csrf, "action": "passwd", "password": "newpass1"}, cookie)
        self.assertNotEqual(self.storage.get_account(uid).password, old.password)
        page = (await self.req("GET", "/console", cookie=cookie)).body.decode()
        self.assertNotIn("newpass1", page + (await self.req("GET", f"/player/{uid}", cookie=cookie)).body.decode())

    async def test_player_page_labels(self):
        cookie, _ = await self.signed_in()
        page = (await self.req("GET", "/player/11", cookie=cookie)).body.decode()
        for text in ("Account Type", "Easter Egg", "Candy (Ice Carnival)", "<td>Banned</td><td>No</td>"):
            self.assertIn(text, page)
        self.assertNotIn("<td>Name</td>", page)
        compose = (await self.req("GET", "/mail/new", cookie=cookie)).body.decode()
        self.assertIn('value="coins" data-id="0" data-stack="1"', compose)
        self.assertIn('value="weapon" data-id="1" data-stack="0"', compose)
        self.assertIn('data-wrap="sub"', compose)
        self.assertIn('data-wrap="sup"', compose)
        self.assertNotIn('<p class="dim">', compose)

    async def test_inventory_editor_returns_to_its_tab(self):
        cookie, csrf = await self.signed_in()
        page = (await self.req("GET", "/player/11", cookie=cookie)).body.decode()
        self.assertIn('href="/player/11/inventory"', page)
        self.assertNotIn('name="action"', page)
        resp = await self.req("GET", "/player/11/inventory?kind=weapon&q=&show=all", cookie=cookie)
        self.assertEqual(resp.status, 200)
        page = resp.body.decode()
        self.assertIn("Back to profile", page)
        self.assertIn('name="action" value="set"', page)
        self.assertNotIn("Weapon Parts C", page)
        for tab in ("weaponskin", "weaponskindebris", "card", "debris", "armorcard"):
            self.assertEqual((await self.req("GET", f"/player/11/inventory?kind={tab}", cookie=cookie)).status, 200)
        back = "/player/11/inventory?kind=weapon&q=&show=owned"
        resp = await self.req("POST", "/player/11/inventory", {"csrf": csrf, "action": "take", "kind": "coins",
                                                               "count": "30", "back": back}, cookie)
        self.assertEqual(resp.headers["Location"], back)
        self.assertEqual(self.game.online[11].props["coins"], 70)
        resp = await self.req("POST", "/player/11/inventory", {"csrf": csrf, "action": "set", "kind": "coins",
                                                               "count": "500", "back": back}, cookie)
        self.assertEqual(self.game.online[11].props["coins"], 500)
        await self.req("POST", "/player/11/inventory", {"csrf": csrf, "action": "set", "kind": "cores", "item": "a",
                                                        "count": "7"}, cookie)
        self.assertEqual(self.game.online[11].data["avatar"].avatar_data["props"]["weaponGradeCores"], {"4": 7})
        resp = await self.req("POST", "/player/11/inventory", {"csrf": csrf, "action": "set", "kind": "coins",
                                                               "count": "abc"}, cookie)
        self.assertEqual(self.game.online[11].props["coins"], 500)
        resp = await self.req("POST", "/player/11/inventory", {"csrf": csrf, "action": "give", "kind": "coins",
                                                               "count": "1", "back": "https://evil.example/"}, cookie)
        self.assertEqual(resp.headers["Location"], "/player/11/inventory")

    async def test_mail_compose_view_and_withdraw(self):
        cookie, csrf = await self.signed_in()
        self.assertEqual((await self.req("GET", "/mail/new?to=11", cookie=cookie)).status, 200)
        form = {"csrf": csrf, "to": "11", "title": "Hi <b>", "header": "[FF8800][b]Bonus[/b][-]",
                "text": "[00FF00]green[-] [i]tilt[/i] <script>x</script>", "att_kind_0": "coins", "att_count_0": "5"}
        resp = await self.req("POST", "/mail/new", form, cookie)
        self.assertEqual(resp.status, 303)
        mail_url = resp.headers["Location"]
        self.assertRegex(mail_url, r"^/mail/\d+$")
        page = (await self.req("GET", mail_url, cookie=cookie)).body.decode()
        self.assertIn('<span class="bbc-00ff00">green</span>', page)
        self.assertIn(".bbc-00ff00{color:#00ff00}", page)
        self.assertIn("<i>tilt</i>", page)
        self.assertNotIn("<script>x", page)
        self.assertIn("5 Coin", page)
        self.assertIn("Hi &lt;b&gt;", (await self.req("GET", "/mail", cookie=cookie)).body.decode())
        bad = await self.req("POST", "/mail/new", {**form, "to": "nobody"}, cookie)
        self.assertEqual(bad.status, 200)
        self.assertIn('class="flash err"', bad.body.decode())
        self.assertIn("[i]tilt[/i]", bad.body.decode())
        await self.req("POST", mail_url, {"csrf": csrf, "action": "withdraw"}, cookie)
        self.assertEqual((await self.req("GET", "/mail/99999", cookie=cookie)).status, 404)

    async def test_player_usernames(self):
        cookie, _ = await self.signed_in()
        for uid, kind, login in [(12, 1, "UniqueLogin"), (13, 0, "privateDevice")]:
            self.storage.create_account(kind, login, "secret12", account_id=uid)
            profile.save(self.game, entity(self.game, uid, name="Twins", level=3))
        page = (await self.req("GET", "/players", cookie=cookie)).body.decode()
        self.assertIn("<details open><summary>Online players", page)
        self.assertIn("<details open><summary>Rooms", page)
        self.assertIn("<td>(guest)</td>", page)
        self.assertNotIn("privateDevice", page)
        self.assertEqual([r["id"] for r in find_players(self.con, "uniquelogin")], [12])
        self.assertEqual(len(find_players(self.con, "Twins")), 2)
        for ref in ("Twins", "privateDevice"):
            self.assertFalse((await console.execute(self.con, ["whois", ref]))[0])
            self.assertFalse((await console.execute(self.con, ["passwd", ref, "secret99", "--force"]))[0])
        for ref in ("12", "UniqueLogin"):
            self.assertTrue((await console.execute(self.con, ["whois", ref]))[0])
            self.assertTrue((await console.execute(self.con, ["passwd", ref, "secret99"]))[0])

    async def test_players_sorting(self):
        profile.save(self.game, entity(self.game, 12, name="Beta", level=3))
        profile.save(self.game, entity(self.game, 13, name="aardvark", level=20))
        pending = self.storage.create_account(1, "PendingName", "x")

        def ids(**kwargs):
            return [row["id"] for row in find_players(self.con, **kwargs)]

        self.assertEqual(ids(), [pending.id, 13, 12, 11])
        self.assertEqual(ids(sort="oldest"), [11, 12, 13, pending.id])
        self.assertEqual(ids(sort="name"), [11, 13, 12, pending.id])
        self.assertEqual(ids(sort="level_high"), [13, 11, 12, pending.id])
        self.assertEqual(ids(sort="level_low"), [12, 11, 13, pending.id])
        cookie, _ = await self.signed_in()
        page = (await self.req("GET", "/players?sort=level_high", cookie=cookie)).body.decode()
        self.assertIn('<option value="level_high" selected>', page)
        self.assertIn("Awaiting first login", page)
        self.assertEqual((await self.req("GET", "/players?sort=bogus", cookie=cookie)).status, 200)

    async def test_log_filters_and_profile_activity(self):
        profile.avatar_record(self.game.online[11]).account_id = 42
        old_ring = logring.RING
        ring = LogRing(50)
        logring.RING = ring
        self.addCleanup(setattr, logring, "RING", old_ring)
        lg = logging.getLogger("cnrserver.test.webadmin")
        old_level, old_propagate = lg.level, lg.propagate
        lg.setLevel(logging.DEBUG)
        lg.propagate = False
        lg.addHandler(ring)

        def restore_logger():
            lg.removeHandler(ring)
            lg.setLevel(old_level)
            lg.propagate = old_propagate

        self.addCleanup(restore_logger)
        with logring.peer_ip("192.0.2.11"):
            lg.info("eleven avatar event", extra={"avatar_id": 11})
            lg.info("different user sharing IP", extra={"avatar_id": 99})
        with logring.peer_ip("2001:db8::11"):
            lg.info("second connection", extra={"avatar_id": 11})
        lg.info("account forty-two event", extra={"account_id": 42})
        lg.warning("somebody <else> event", extra={"avatar_id": 99})
        lg.info("bad identifier event", extra={"avatar_id": "11-other", "account_id": True})
        lg.error("<script>alert(9)</script>", extra={"avatar_id": 13, "account_id": 13})
        cookie, _ = await self.signed_in()

        data = json.loads((await self.req("GET", "/api/status", cookie=cookie)).body)
        by_message = {row["message"]: row for row in data["log"]}
        self.assertEqual((by_message["eleven avatar event"]["avatar_id"],
                          by_message["eleven avatar event"]["account_id"]), (11, None))
        self.assertEqual((by_message["account forty-two event"]["avatar_id"],
                          by_message["account forty-two event"]["account_id"]), (None, 42))
        self.assertEqual((by_message["bad identifier event"]["avatar_id"],
                          by_message["bad identifier event"]["account_id"]), (None, None))

        page = (await self.req("GET", "/log", cookie=cookie)).body.decode()
        self.assertNotIn("<script>alert(9)", page)
        self.assertIn("&lt;script&gt;alert(9)&lt;/script&gt;", page)
        self.assertIn('<a href="/player/11">11</a>', page)
        self.assertIn('<a href="/player/42">42</a>', page)
        self.assertNotIn('account <a href="/player/42">', page)
        self.assertIn('name="user"', page)
        self.assertIn('<option value="info" selected>', page)
        self.assertIn('list="log-names"', page)
        self.assertIn("cnrserver.test.webadmin", page)
        filtered = (await self.req("GET", "/log?level=warning&logger=TEST.WEBADMIN&q=ELSE", cookie=cookie)).body.decode()
        self.assertIn("somebody &lt;else&gt; event", filtered)
        self.assertNotIn("eleven avatar event", filtered)
        self.assertNotIn("account forty-two event", filtered)
        self.assertNotIn("alert(9)", filtered)
        by_user = (await self.req("GET", "/log?user=11", cookie=cookie)).body.decode()
        self.assertIn("eleven avatar event", by_user)
        self.assertIn("second connection", by_user)
        self.assertNotIn("account forty-two event", by_user)
        self.assertNotIn("different user sharing IP", by_user)
        self.assertIn('name="user" value="11"', by_user)
        self.assertIn('data-user="11"', by_user)
        by_account = (await self.req("GET", "/log?user=42", cookie=cookie)).body.decode()
        self.assertIn("account forty-two event", by_account)
        self.assertNotIn("eleven avatar event", by_account)
        self.assertNotIn("eleven avatar event", (await self.req("GET", "/log?user=nobody", cookie=cookie)).body.decode())

        profile_page = (await self.req("GET", "/player/11", cookie=cookie)).body.decode()
        self.assertIn('href="/player/11/log"', profile_page)
        activity = (await self.req("GET", "/player/11/log", cookie=cookie)).body.decode()
        self.assertEqual(by_message["eleven avatar event"]["ip"], "192.0.2.11")
        self.assertIsNone(by_message["account forty-two event"]["ip"])
        for view in (page, activity):
            self.assertIn("<th>IP address</th>", view)
            self.assertIn("<td>192.0.2.11</td><td>eleven avatar event</td>", view)
            self.assertIn("<td>2001:db8::11</td><td>second connection</td>", view)
            self.assertIn("<td>-</td><td>account forty-two event</td>", view)
            self.assertNotIn("never matched", view)
        self.assertNotIn("different user sharing IP", activity)
        self.assertIn("account forty-two event", activity)
        self.assertNotIn("somebody &lt;else&gt; event", activity)
        self.assertNotIn("bad identifier event", activity)
        self.assertNotIn('data-users="1"', activity)
        self.assertNotIn('name="user"', activity)
        self.assertIn('data-account="42"', activity)
        self.assertIn('data-avatar="11"', activity)
        search = (await self.req("GET", "/player/11/log?q=FORTY-TWO", cookie=cookie)).body.decode()
        self.assertIn("account forty-two event", search)
        self.assertNotIn("eleven avatar event", search)
        self.assertEqual((await self.req("GET", "/player/999/log", cookie=cookie)).status, 404)

    def test_builtin_item_names(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from cnrserver.webadmin import gamedata

        self.assertNotIn("assets", DEFAULTS)
        entries = {139: SimpleNamespace(nameDisplay="Store_Weapon_AsuraBlade", name="AsuraBlade"),
                   999: SimpleNamespace(nameDisplay="Unknown", name="NewWeapon")}
        with patch.object(gamedata.catalog, "load", return_value=SimpleNamespace(weapons=entries)):
            con = SimpleNamespace(game=self.game)
            self.assertEqual(gamedata.item_name(con, "weapon", 139), "Asura Blade")
            self.assertEqual(gamedata.item_name(con, "weapon", 999), "NewWeapon")
            self.assertEqual(gamedata.item_name(con, "weapon", 1000), "#1000")

    def test_bbcode_is_safe_and_balanced(self):
        from cnrserver.webadmin.gamedata import bbcode_html
        self.assertEqual(bbcode_html("[b]x"), "<b>x</b>")
        self.assertEqual(bbcode_html("<img src=x>"), "&lt;img src=x&gt;")
        self.assertEqual(bbcode_html("[FF0000]r[-]\nn"), '<span class="bbc-ff0000">r</span><br>n')
        self.assertEqual(bbcode_html("[/i]stray"), "stray")
        self.assertEqual(bbcode_html("[sub]x[/sub][sup]y[/sup]"), "<sub>x</sub><sup>y</sup>")

    async def test_binding_descriptions_and_port_labels(self):
        self.con.running = type("R", (), {
            "config": {"account": {"allow_binding": True, "allow_email_binding": False}},
            "ports": {"http": 8080, "kbe loginapp": 20013, "photon gameserver tcp": 4531},
        })()
        cookie, _ = await self.signed_in()
        config = (await self.req("GET", "/config", cookie=cookie)).body.decode()
        self.assertIn("allow_binding</td><td>Enabled. Allows guests", config)
        self.assertNotIn("allow_email_binding", config)
        overview = (await self.req("GET", "/", cookie=cookie)).body.decode()
        for label in ("Metric", "Value", "HTTP", "KBE login server", "Photon game server (TCP)"):
            self.assertIn(f">{label}<", overview)

    async def test_config_page_masks_secrets(self):
        self.con.running = type("R", (), {"config": {"console": {"token": "hunter2", "token_file": "x.token"},
                                                     "http": {"strict_tokens": False}}})()
        cookie, _ = await self.signed_in()
        page = (await self.req("GET", "/config", cookie=cookie)).body.decode()
        self.assertNotIn("hunter2", page)
        self.assertIn("x.token", page)


class LogRingTest(unittest.TestCase):
    def test_query_filters_ids_and_invalid_values(self):
        ring = LogRing(50)
        lg = logging.getLogger("cnrserver.test.logring")
        old_level, old_propagate = lg.level, lg.propagate
        lg.setLevel(logging.DEBUG)
        lg.propagate = False
        lg.addHandler(ring)

        def restore():
            lg.removeHandler(ring)
            lg.setLevel(old_level)
            lg.propagate = old_propagate

        self.addCleanup(restore)
        lg.info("eleven avatar", extra={"avatar_id": 11})
        lg.warning("account only", extra={"account_id": 42})
        lg.error("other avatar", extra={"avatar_id": 12})
        lg.info("bad strings", extra={"avatar_id": "11.0", "account_id": "42.0"})
        lg.info("bad bools", extra={"avatar_id": True, "account_id": False})
        lg.info("bad numbers", extra={"avatar_id": 0, "account_id": -1})

        def messages(**kwargs):
            return [e.message for e in ring.query(**kwargs)]

        self.assertEqual(messages(avatar_id=11), ["eleven avatar"])
        self.assertEqual(messages(avatar_id=12, account_id=42), ["account only", "other avatar"])
        self.assertEqual(messages(level=logging.WARNING), ["account only", "other avatar"])
        self.assertEqual(messages(logger="TEST.LOGRING", text="ELEVEN"), ["eleven avatar"])
        invalid = [e for e in ring.query(level=0) if e.message.startswith("bad ")]
        self.assertEqual(len(invalid), 3)
        self.assertTrue(all(e.avatar_id is None and e.account_id is None for e in invalid))
        self.assertEqual(messages(level=0, limit=0), [])
        self.assertEqual(ring.query(level=logging.WARNING, text="account")[0].message, "account only")
        self.assertIn("cnrserver.test.logring", ring.logger_names())
        entry = ring.query(avatar_id=11)[0]
        self.assertEqual(entry.name, "cnrserver.test.logring")
        self.assertEqual(entry.level, "INFO")
        self.assertEqual(entry.levelno, logging.INFO)

    def test_entry_ids_reject_non_numeric_and_overflow(self):
        ring = LogRing(50)
        lg = logging.getLogger("cnrserver.test.ids")
        old_level, old_propagate = lg.level, lg.propagate
        lg.setLevel(logging.DEBUG)
        lg.propagate = False
        lg.addHandler(ring)

        def restore():
            lg.removeHandler(ring)
            lg.setLevel(old_level)
            lg.propagate = old_propagate

        self.addCleanup(restore)
        for value in ("name", "12345678-1234-1234-1234-123456789012", 2 ** 63, "2" * 30):
            lg.info("id %r", value, extra={"avatar_id": value})
        for value in (-5, 0, True, 1.5, " 11", "+11", "١١", 2 ** 63 - 1, "9223372036854775807"):
            lg.info("id %r", value, extra={"account_id": value})
        rows = ring.query(level=0)
        self.assertTrue(all(e.avatar_id is None for e in rows[:4]))
        self.assertEqual([e.account_id for e in rows[4:]], [None] * 7 + [2 ** 63 - 1, 2 ** 63 - 1])


if __name__ == "__main__":
    unittest.main()
