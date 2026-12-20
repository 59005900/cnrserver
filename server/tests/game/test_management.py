import re
import unittest
from unittest.mock import Mock

from _helpers import created, entity, make_game, message, register
import test_webadmin
from cnrserver import console
from cnrserver.game import contest, event_easter2019, event_xmas2018, events, mail, offers, season, settings
from cnrserver.http import shares, ugc
from cnrserver.http.context import HttpContext, answer_oneof


class ManagementTest(unittest.IsolatedAsyncioTestCase):
    setUp = test_webadmin.PanelTest.setUp
    req = test_webadmin.PanelTest.req
    signed_in = test_webadmin.PanelTest.signed_in

    def send(self, op, **fields):
        req = message(ugc.U + "SubRequest")()
        target = getattr(req, op)
        target.CopyFrom(type(target)(**fields))
        result, _ = answer_oneof(req, message(ugc.U + "SubResponse"), {**ugc.HANDLERS, **shares.SHARES},
                                 11, HttpContext(None, self.storage, game=self.game))
        return getattr(result, op)

    async def command(self, *args):
        ok, result = await console.execute(self.con, list(args))
        self.assertTrue(ok, result)
        return result

    async def config(self, cookie, section):
        page = (await self.req("GET", "/config", cookie=cookie)).body.decode()
        block = page.split(f'action="/config/{section}">')[1].split("</form>")[0]
        return {key: value for field, key, value in re.findall(r'(<input [^>]*name="([^"]+)" value="([^"]+)"[^>]*>)', block)
                if 'type="checkbox"' not in field or " checked" in field}

    async def test_browser_and_account_removal(self):
        cookie, csrf = await self.signed_in()
        png = shares.PNG + b"preview"
        content = message(shares.COMMON + "UGCWeaponFile")(preview=png).SerializeToString()
        self.send("addUserFile", type=1, content=content)
        self.send("addUserFile", type=3, content=b"map")
        path = "/workshop/11/1/1"
        self.assertEqual((await self.req("GET", path + "/preview")).status, 303)
        self.assertEqual((await self.req("GET", path + "/preview", cookie=cookie)).body, png)
        sid = self.send("addOrUpdateShareFile", type=1, index=1, name="<Gun>", detail="Test").shareId
        for url in ("/workshop", "/player/11", "/player/11/workshop"):
            page = (await self.req("GET", url, cookie=cookie)).body.decode()
            self.assertIn("&lt;Gun&gt;", page)
            self.assertIn("Map slot 1", page)
        page = (await self.req("GET", "/workshop?state=draft", cookie=cookie)).body.decode()
        self.assertNotIn("&lt;Gun&gt;", page)
        self.send("rateShareFile", shareId=sid, score=4)
        self.storage.workshop.query("INSERT INTO workshop_downloads VALUES(?,?,?)", sid, 12, 1700000000)
        page = (await self.req("GET", path, cookie=cookie)).body.decode()
        for text in ("Rated by", "Downloaded by", "2023-11-14 22:13", "4 star: 1", "Rating 4.0 (1)"):
            self.assertIn(text, page)
        self.assertIn("4.0 (1)", (await self.req("GET", "/workshop", cookie=cookie)).body.decode())
        page = (await self.req("GET", path, cookie=cookie)).body.decode()
        token = re.search('name="version" value="([^"]+)"', page)[1]
        form = dict(action="edit", name="New", detail="Changed", version=token)
        self.assertEqual((await self.req("POST", path, form, cookie)).status, 403)
        form["csrf"] = csrf
        self.assertEqual((await self.req("POST", path, form, cookie)).status, 303)
        info = self.send("getShareFile", shareIds=[sid]).files[0]
        self.assertEqual((info.name, info.detail, info.version), ("New", "Changed", 2))
        await self.req("POST", path, dict(form, action="delete"), cookie)
        self.assertTrue(self.storage.get_user_file(11, 1, 1))
        self.assertIn("New", await self.command("workshop", "list", "11"))
        await self.command("workshop", "edit", str(sid), "Revised", "Description")
        self.assertIn("Revised", await self.command("workshop", "info", str(sid)))
        await self.command("workshop", "unpublish", str(sid))
        self.assertFalse(self.send("getShareFile", shareIds=[sid]).files)
        self.assertTrue(self.storage.get_user_file(11, 1, 1))
        self.assertFalse((await console.execute(self.con, ["workshop", "delete", "11", "1", "1"]))[0])
        await self.command("workshop", "delete", "11", "1", "1", "--confirm")
        self.assertIsNone(self.storage.get_user_file(11, 1, 1))
        self.assertTrue(self.storage.get_user_file(11, 3, 1))

    async def test_bot_report_is_silently_discarded(self):
        from cnrserver.core import BOT_ID_BASE
        target = BOT_ID_BASE + 1
        report = self.send("complaint", targetId=target, type=4, description="Bot")
        self.assertTrue(report.isSuccess)
        self.assertEqual(report.complaintId, 0)
        self.assertIn("No matching", await self.command("reports"))
        self.game.online[target + 1] = entity(self.game, target + 1)
        self.assertTrue(self.send("complaint", targetId=target + 1, type=4).complaintId)

    async def test_report_reason_identifies_the_target(self):
        from cnrserver.game import reports
        self.assertEqual([reports.target_kind(r) for r in (0, 1, 3, 4, 7)],
                         ["unknown", "share", "share", "player", "player"])
        self.send("complaint", targetId=11, type=2, description="Share 11")
        self.send("complaint", targetId=11, type=5, description="Player 11")
        self.assertEqual(reports.player_count(self.game, 11), 1)
        lines = await self.command("reports", "11")
        self.assertIn("share 11", lines)
        self.assertIn("player 11", lines)

    async def test_config_event_notes(self):
        cookie, _ = await self.signed_in()
        page = (await self.req("GET", "/config", cookie=cookie)).body.decode()
        self.assertIn('class="dim">Only one event', page)
        self.assertIn('class="dim">These events require a client patch or mod', page)
        self.assertIn("players should sign in to the game again. All dates are in UTC.", page)

    async def test_profile_report_count_and_severity(self):
        cookie, _ = await self.signed_in()
        for count, severity in enumerate(("none", "low", "low", "medium", "medium", "high")):
            if count:
                report = self.send("complaint", targetId=11, type=5, description=f"Report {count}")
                if count == 1:
                    await self.command("reports", "resolve", str(report.complaintId))
            page = (await self.req("GET", "/player/11", cookie=cookie)).body.decode()
            self.assertIn(f'online</span><a class="button reports-{severity}" href="/reports?target=11&amp;state=all"', page)
            self.assertEqual(page.count(f"Reports received ({count})"), 1)

    async def test_reports_outside_contest(self):
        self.game.seeds["contest"]["enabled"] = False
        cookie, csrf = await self.signed_in()
        self.game.online[12] = entity(self.game, 12)
        report = self.send("complaint", targetId=12, type=5, description="<bad>")
        self.assertTrue(report.isSuccess)
        self.assertEqual(self.send("complaint", targetId=12, type=5, description="<bad>").complaintId, report.complaintId)
        page = (await self.req("GET", "/reports?target=12", cookie=cookie)).body.decode()
        self.assertIn("&lt;bad&gt;", page)
        self.assertIn('href="/player/12"', page)
        self.assertIn("Abusive language", await self.command("reports", "by", "11"))
        self.assertIn("No matching", await self.command("reports", "11"))
        await self.req("POST", f"/reports/{report.complaintId}", dict(csrf=csrf, action="resolve"), cookie)
        self.assertIn("No matching", await self.command("reports"))
        self.assertIn("resolved", await self.command("reports", "12", "resolved"))
        await self.command("reports", "reopen", str(report.complaintId))
        self.assertIn("<bad>", await self.command("reports", "12"))

    async def test_old_reports_keep_their_ids(self):
        from cnrserver.core.workshop import WorkshopStore
        db = self.storage.workshop
        db.query("CREATE TABLE contest_reports(id,contest,share,reporter,reason,description)")
        db.query("INSERT INTO contest_reports VALUES(57,1,7,11,2,'Old report')")
        WorkshopStore(db.db, db.lock)
        WorkshopStore(db.db, db.lock)
        result = await self.command("reports", "7")
        self.assertIn("#57", result)
        self.assertEqual(result.count("Old report"), 1)
        self.assertIn("Old report", await self.command("contest", "reports"))
        await self.command("reports", "resolve", "57")
        self.assertNotIn("Old report", await self.command("contest", "reports"))

    async def test_contest_schedule_guards(self):
        settings.load(self.game)
        self.send("addUserFile", type=3, content=b"map")
        sid = self.send("addOrUpdateShareFile", type=3, index=1, name="Island", detail="Beach").shareId
        self.assertEqual(self.send("joinElection", type=3, index=1).errorCode, 0)
        info = contest.schedule(self.game)
        self.game.now.t = info.secondPickTime
        self.assertEqual(self.send("likeElectionItem", shareId=sid).errorCode, 0)
        for arg in ("id=2", "finalists=3", "second_pick_time=2023-12-01T00:00:00"):
            ok, _ = await console.execute(self.con, ["schedule", "contest", arg])
            self.assertFalse(ok)
        self.assertEqual(self.storage.game_settings(), {})
        self.game.now.t = info.closeTime + 1
        contest.settle(self.game)
        ok, _ = await console.execute(self.con, ["schedule", "contest", "close_time=2030-01-01T00:00:00"])
        self.assertFalse(ok)
        self.assertEqual(len(mail.store(self.game).inbox(11, self.game.now())), 1)

    async def test_switch_home_event_after_registration(self):
        settings.load(self.game)
        reg = register(self.game, events, event_xmas2018, event_easter2019)
        cookie, csrf = await self.signed_in()
        form = await self.config(cookie, "events")
        form["home_event"] = "xmas_2018"
        await self.req("POST", "/config/events", form, cookie)
        self.assertEqual(events.home_event(self.game), "xmas_2018")
        e = entity(self.game, 12)
        created(reg, e)
        self.assertTrue(e.client.onSyncXmas2018Specials.call_args.args[1])
        self.assertFalse(e.client.onSyncEaster2019Specials.call_args.args[1])
        restored = make_game(self)
        restored.storage = self.storage
        settings.load(restored)
        self.assertEqual(events.home_event(restored), "xmas_2018")
        await self.command("events", "home", "sakura_festival_2019")
        created(reg, e)
        self.assertTrue(e.client.onSyncSakuraFestival2019.call_args.args[1])
        self.assertFalse(e.client.onSyncXmas2018Specials.call_args.args[1])
        await self.command("events", "reset")
        self.assertEqual(events.home_event(self.game), "easter_2019")

    async def test_schedules(self):
        settings.load(self.game)
        loop = Mock()
        stop = contest.start_timer(self.game, loop)
        cookie, csrf = await self.signed_in()
        form = await self.config(cookie, "contest")
        previous = contest.schedule(self.game)
        await self.req("POST", "/config/contest", dict(form, second_pick_time=form["first_pick_time"]), cookie)
        self.assertEqual(contest.schedule(self.game), previous)
        await self.req("POST", "/config/contest", dict(form, minimum_level="8", close_time="2030-01-01T00:00"), cookie)
        self.assertEqual(self.game.seeds["contest"]["minimum_level"], 8)
        self.assertEqual(contest.schedule(self.game).closeTime, 1893456000)
        loop.call_later.return_value.cancel.assert_called()
        self.assertEqual(len(mail.store(self.game).inbox(11, self.game.now())), 1)
        await self.command("schedule", "contest", "enabled=off")
        self.assertIsNone(contest.active(self.game))
        self.assertFalse(mail.store(self.game).inbox(11, self.game.now()))
        stop()
        form = await self.config(cookie, "season")
        form.pop("day3")
        form["open_second"] = "12:00"
        await self.req("POST", "/config/season", form, cookie)
        weekly = season.config(self.game).weeklyOpenTime
        self.assertNotIn(3, weekly)
        self.assertEqual(weekly[1] >> 32, 43200)
        await self.command("schedule", "season", "weekdays=2,4", "open_second=09:00")
        self.assertEqual(set(season.config(self.game).weeklyOpenTime), {2, 4})
        ok, _ = await console.execute(self.con, ["schedule", "season", "close_second=08:00"])
        self.assertFalse(ok)
        self.assertEqual(self.game.seeds["season"]["close_second"], 86399)


class OfferAdmin(ManagementTest):
    async def test_console_edits_limited_offers(self):
        self.assertIn("#1 weapon 25 FRF2: 2500 coins (was 5000), sold 0/1000, 1 per player",
                      await self.command("offers"))
        out = await self.command("offers", "add", "armor", "1", "price=300", "original=600", "currency=gems", "stock=5")
        self.assertIn("#2 armor 1", out)
        self.assertIn("300 gems (was 600), sold 0/5", out)
        await self.command("offers", "set", "1", "price=1000")
        await self.command("offers", "remove", "2")
        out = await self.command("offers")
        self.assertIn("1000 coins (was 5000)", out)
        self.assertNotIn("#2", out)
        ok, err = await console.execute(self.con, ["offers", "set", "1", "price=9000"])
        self.assertFalse(ok)
        self.assertIn("cannot be above", err)
        # A removed offer's number is never reused, so its old purchases cannot block a new offer.
        self.assertIn("#3 weapon", await self.command("offers", "add", "weapon", "AK47", "price=10"))
        await self.command("offers", "reset")
        self.assertEqual(len(offers.current(self.game)), 1)

    async def test_panel_edits_limited_offers(self):
        cookie, csrf = await self.signed_in()
        self.assertIn("Edit offers", (await self.req("GET", "/config", cookie=cookie)).body.decode())
        page = (await self.req("GET", "/config/offers", cookie=cookie)).body.decode()
        rev = re.search(r'name="revision" value="([^"]+)"', page).group(1)
        self.assertIn('data-value="4:25"', page)
        form = {"csrf": csrf, "revision": rev,
                "index_0": "1", "item_0": "4:25", "propsType_0": "2", "originalPrice_0": "100", "currentPrice_0": "80",
                "totalCount_0": "50", "perPlayer_0": "2",
                "index_1": "new", "item_1": "16:1", "propsType_1": "1", "originalPrice_1": "500", "currentPrice_1": "250",
                "totalCount_1": "10", "perPlayer_1": "1"}
        resp = await self.req("POST", "/config/offers", form, cookie=cookie)
        self.assertEqual(resp.headers["Location"], "/config/offers")
        saved = offers.current(self.game)
        self.assertEqual([(o["itemIndex"], o["propsType"], o["currentPrice"], o["reward"]["type"]) for o in saved],
                         [(1, 2, 80, 4), (2, 1, 250, 16)])
        page = (await self.req("GET", "/config/offers", cookie=cookie)).body.decode()
        self.assertIn("Offers saved", page)
        rev = re.search(r'name="revision" value="([^"]+)"', page).group(1)
        await self.req("POST", "/config/offers", {**form, "revision": rev, "remove_1": "1", "index_1": "2",
                                                  "currentPrice_0": "200"}, cookie=cookie)
        self.assertIn("cannot be above", (await self.req("GET", "/config/offers", cookie=cookie)).body.decode())
        self.assertEqual(len(offers.current(self.game)), 2)
