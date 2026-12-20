import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from _helpers import HAVE_CATALOG, COMMON, created, entity, make_game, register

from cnrserver import console
from cnrserver.console import builtin, startup as console_startup, system, terminal
from cnrserver.core import bans
from cnrserver.core.storage import SessionRecord, SQLiteStorage
from cnrserver.game import mail, profile, rewards as R
from cnrserver.http import account
from cnrserver.http.config import HttpConfig
from cnrserver.http.context import HttpContext, answer_oneof
from cnrserver.kbe import protocol as P
from cnrserver.kbe.accounts import AuthResult
from cnrserver.proto import message

M = "riovox.protocol.message.client."
NOTE = " (shown only during maintenance; see 'groupstate maintain')"
console.load_commands()


def run(con, *argv):
    return console.execute_sync(con, list(argv))


class Base(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self)
        self.storage = SQLiteStorage(":memory:")
        self.addCleanup(self.storage.close)
        self.game.storage = self.storage
        self.con = console.Console(self.game, self.storage, live=True)
        self.online = entity(self.game, 11, coins=100, gems=50)
        profile.save(self.game, self.online)
        self.game.online[11] = self.online
        self.offline = entity(self.game, 22)
        profile.save(self.game, self.offline)


class Registry(Base):
    def test_register_sync_async_and_errors(self):
        @console.command("t_sync", "t_sync <x>", "test")
        def t_sync(con, args):
            return ["a", console.arg(args, 0, "x")]

        @console.command("t_async", "t_async", "test", aliases=("t_a",))
        async def t_async(con, args):
            await asyncio.sleep(0)
            return "done"

        self.addCleanup(lambda: [console.COMMANDS.pop(n) for n in ("t_sync", "t_async")])
        self.assertEqual(run(self.con, "t_sync", "b"), (True, "a\nb"))
        self.assertEqual(run(self.con, "T_A"), (True, "done"))
        ok, out = run(self.con, "t_sync")
        self.assertFalse(ok)
        self.assertIn("missing x", out)
        self.assertFalse(run(self.con, "nope")[0])
        self.assertTrue(run(self.con, "help")[1].count("\n") > 10)

    def test_duration(self):
        self.assertEqual(console.duration("7d"), 7 * 86400)
        self.assertEqual(console.duration("90"), 90)
        self.assertIsNone(console.duration("perm"))
        with self.assertRaises(console.CommandError):
            console.duration("soon")

    def test_live_only_refused_offline(self):
        off = console.Console(self.game, self.storage, live=False)
        self.assertFalse(run(off, "kick", "11")[0])


class GiveTake(Base):
    def test_currency_online_pushes_property(self):
        ok, out = run(self.con, "give", "11", "gems", "500")
        self.assertTrue(ok, out)
        self.assertEqual(self.online.props["gems"], 550)
        self.assertEqual(self.game.avatars.get(11).props["gems"], 550)
        self.assertTrue(run(self.con, "take", "11", "gems", "all")[0])
        self.assertEqual(self.game.avatars.get(11).props["gems"], 0)

    def test_offline_goes_to_database(self):
        self.assertTrue(run(self.con, "give", "22", "coins", "7")[0])
        before = self.game.avatars.get(22).props["coins"]
        self.assertTrue(run(self.con, "take", "22", "coins", "3")[0])
        self.assertEqual(self.game.avatars.get(22).props["coins"], before - 3)
        self.assertFalse(run(self.con, "give", "99", "coins", "1")[0])

    def test_counters_vip_and_errors(self):
        run(self.con, "give", "22", "stones", "40")
        run(self.con, "take", "22", "stones", "15")
        self.assertEqual(self.game.avatars.get(22).avatar_data["props"]["weaponGradeStones"], 25)
        run(self.con, "give", "22", "cores", "a", "10")
        self.assertEqual(self.game.avatars.get(22).avatar_data["props"]["weaponGradeCores"]["4"], 10)
        run(self.con, "take", "22", "core", "A", "all")
        self.assertNotIn("4", self.game.avatars.get(22).avatar_data["props"]["weaponGradeCores"])
        run(self.con, "give", "22", "vip", "30")
        self.assertEqual(self.game.avatars.get(22).props["subscriptionExpiryTime"], self.game.now() + 30 * 86400)
        self.assertIn("30 day", run(self.con, "take", "22", "vip", "all")[1])
        self.assertEqual(self.game.avatars.get(22).props["subscriptionExpiryTime"], 0)
        self.assertFalse(run(self.con, "give", "22", "gizmo", "1")[0])
        self.assertFalse(run(self.con, "give", "22", "gems")[0])

    @unittest.skipUnless(HAVE_CATALOG, "needs the extracted client config")
    def test_items_by_name_and_removal(self):
        ok, out = run(self.con, "give", "11", "weapon", "AK47")
        self.assertTrue(ok, out)
        self.assertIn("3", self.game.avatars.get(11).avatar_data["systemWeapons"])
        blob = self.online.client.notifyReceiveReward.call_args[0][0]
        self.assertEqual(message(COMMON + "RewardList").FromString(blob).rewards[0].itemId, 3)
        self.assertIn("already owns", run(self.con, "give", "11", "weapon", "3")[1])
        run(self.con, "give", "11", "armor", "Cop_Helmet")
        self.assertTrue(self.game.avatars.get(11).avatar_data["systemArmors"]["1"])
        ok, out = run(self.con, "take", "11", "weapon", "ak47")
        self.assertIn("logs in again", out)
        self.assertNotIn("3", self.game.avatars.get(11).avatar_data["systemWeapons"])
        run(self.con, "give", "11", "card", "12", "5")
        run(self.con, "take", "11", "cards", "12", "2")
        self.assertEqual(self.game.avatars.get(11).avatar_data["props"]["weaponInlayCards"]["12"], 3)
        skin = self.game.avatars.get(11).avatar_data["systemSkins"][0]
        run(self.con, "take", "11", "skin", str(skin))
        self.assertNotIn(skin, self.game.avatars.get(11).avatar_data["systemSkins"])
        self.assertFalse(run(self.con, "give", "11", "weapon", "NoSuchGun")[0])

    @unittest.skipUnless(HAVE_CATALOG, "needs the extracted client config")
    def test_setlevel_and_max(self):
        self.assertTrue(run(self.con, "setlevel", "22", "20")[0])
        self.assertEqual(self.game.avatars.get(22).props["level"], 20)
        ok, out = run(self.con, "max", "11")
        self.assertTrue(ok, out)
        rec = self.game.avatars.get(11)
        self.assertEqual(rec.props["level"], len(self.game.levels))
        self.assertGreater(len(rec.avatar_data["systemWeapons"]), 100)
        self.assertTrue(self.online.client.notifyReceiveReward.called)
        self.assertFalse(run(self.con, "max", "22", "--dry-run")[0])


class Bans(Base):
    def test_store_and_expiry(self):
        store = bans.of(self.storage)
        self.assertIs(store, bans.of(self.storage))
        store.ban(22, "x", 60)
        self.assertIsNotNone(store.active(22))
        store.now = lambda: 10 ** 12
        self.assertIsNone(store.active(22))
        self.assertEqual(len(store.all(include_expired=True)), 1)

    def test_ban_command_kicks_and_blocks_relogin(self):
        ch = Mock()
        self.online.data["_channel"] = ch
        self.online.rnd_uuid = 5
        ok, out = run(self.con, "ban", "11", "7d", "cheating", "a", "lot")
        self.assertTrue(ok, out)
        self.assertIn("kicked", out)
        name, body = ch.send.call_args[0]
        self.assertEqual(name, "Client_onKicked")
        self.assertEqual(body, P.build_uint16(console.error_id(bans.KICK_ERROR)))
        ch.close.assert_called_once()
        self.assertNotEqual(self.online.rnd_uuid, 5)
        b = bans.of(self.storage).active(11)
        self.assertEqual(b.reason, "cheating a lot")
        self.assertIn("BANNED", run(self.con, "info", "11")[1])
        self.assertIn("1 ban", run(self.con, "bans")[1])
        self.assertTrue(run(self.con, "unban", "11")[0])
        self.assertIsNone(bans.of(self.storage).active(11))

    def http_login(self, name):
        ctx = HttpContext(HttpConfig.from_dict({}), self.storage)
        req = message("riovox.protocol.account.client.LoginReq")(idp=0, accountName=name, password=name,
                                                                  autoCreate=True)
        return account.login(ctx, req)

    def test_http_login_answers_account_lock(self):
        res = self.http_login("device1")
        self.assertEqual(res.code, 1)
        uid = res.account.id
        bans.of(self.storage).ban(uid, "", 3 * 86400)
        res = self.http_login("device1")
        self.assertEqual(res.code, bans.ACCOUNT_LOCK)
        self.assertFalse(res.token)
        self.assertEqual(res.account.status, 1)
        self.assertGreater(res.account.statusTime, 2 * 86400)
        bans.of(self.storage).ban(uid)
        self.assertEqual(self.http_login("device1").account.statusTime, bans.PERMANENT_STATUS_TIME)

    def test_kbe_guard(self):
        acct = self.storage.create_account(0, "dev", "dev")
        token = self.storage.create_session(acct.id).token
        inner = Mock()

        async def ok(req):
            return AuthResult(True, "a1")
        inner.authenticate = ok
        guard = bans.guard(inner, self.storage, 15)
        datas = message(COMMON + "LoginReq")(token=token).SerializeToString()
        req = SimpleNamespace(datas=datas)
        self.assertTrue(asyncio.run(guard.authenticate(req)).ok)
        bans.of(self.storage).ban(acct.id)
        res = asyncio.run(guard.authenticate(req))
        self.assertFalse(res.ok)
        self.assertEqual(res.error_code, 15)


class Mail(Base):
    def setUp(self):
        super().setUp()
        self.ctx = HttpContext(None, None)
        mail.register_http(self.ctx, self.game)
        self.reg = register(self.game, mail)

    def send(self, uid, action, **args):
        req = message(M + "SubRequest")(**{action: args})
        res, key = answer_oneof(req, message(M + "SubResponse"), self.ctx.message, SessionRecord("", uid), self.ctx)
        return getattr(message(M + "SubResponse").FromString(res.SerializeToString()), key)

    def test_global_mail_reaches_later_players_and_rewards_once(self):
        ok, out = run(self.con, "mail", "all", "Welcome", "Hello\\nthere", "gems", "500", "stones", "5",
                      "--expires", "14d")
        self.assertTrue(ok, out)
        note = self.online.client.onServerNotifyList.call_args[0][0]
        self.assertEqual(message(COMMON + "ServerNotifyList").FromString(note).list[0].mail.type, mail.OFFICIAL)
        late = entity(self.game, 33)
        profile.save(self.game, late)
        created(self.reg, late)
        self.assertEqual(self.send(33, "getUnReadMessageCount").count, 1)
        page = self.send(11, "getMessages", count=12)
        d = page.details[0]
        self.assertEqual((d.content.title, d.content.header), ("Welcome", "Welcome"))
        self.assertEqual(d.content.body[0].text.content, "Hello\nthere")
        self.assertEqual(d.expiryTime, self.game.now() + 14 * 86400)
        self.assertEqual(len(d.attachments.rewards), 2)
        self.assertFalse(d.hasRead)

        self.assertEqual(self.send(11, "readMessage", id=d.id).errorCode, mail.SUCCESS)
        self.assertEqual(self.online.props["gems"], 550)
        self.assertTrue(self.online.client.notifyReceiveReward.called)
        self.assertEqual(self.send(11, "readMessage", id=d.id).errorCode, mail.DUPLICATED)
        self.assertEqual(self.online.props["gems"], 550)
        self.assertEqual(self.send(11, "readMessage", id=999).errorCode, mail.NOT_EXISTS)
        self.assertEqual(self.send(11, "getUnReadMessageCount").count, 0)
        self.assertTrue(self.send(11, "getMessages").details[0].hasRead)

        results = self.send(22, "takeAllRewards").results
        self.assertEqual([r.id for r in results], [d.id])
        self.assertEqual(self.game.avatars.get(22).avatar_data["props"]["weaponGradeStones"], 5)
        self.assertEqual(len(self.send(22, "takeAllRewards").results), 0)

        self.assertTrue(self.send(11, "clearMessages").isSuccess)
        self.assertEqual(len(self.send(11, "getMessages").details), 0)
        self.game.now.t += 15 * 86400
        self.assertEqual(self.send(33, "getUnReadMessageCount").count, 0)

    def test_personal_mail_paging_and_unmail(self):
        for i in range(5):
            run(self.con, "mail", "22", f"m{i}", "text")
        run(self.con, "mail", "11", "other", "text")
        page = self.send(22, "getMessages", count=2)
        self.assertEqual([d.content.title for d in page.details], ["m4", "m3"])
        self.assertTrue(page.hasMoreData)
        page2 = self.send(22, "getMessages", count=2, cursorId=page.nextCursorId)
        self.assertEqual([d.content.title for d in page2.details], ["m2", "m1"])
        top = self.send(22, "getMessages", count=2, cursorId=2 ** 64 - 1)
        self.assertEqual([d.content.title for d in top.details], ["m4", "m3"])
        self.assertEqual(self.send(22, "getUnReadMessageCount").count, 5)
        first = page.details[0].id
        self.assertEqual(self.send(22, "readMessage", id=first).errorCode, mail.SUCCESS)
        self.assertTrue(run(self.con, "unmail", str(first))[0])
        self.assertEqual(self.send(22, "getUnReadMessageCount").count, 4)
        self.assertIn("4 mail", run(self.con, "inbox", "22")[1])
        self.assertFalse(run(self.con, "mail", "99", "x", "y")[0])


class ServerCommands(Base):
    def test_status_log_and_stop(self):
        ok, out = run(self.con, "status")
        self.assertTrue(ok)
        self.assertIn("1 online", out)
        self.assertEqual(system.uptime(3725), "1h 2m")
        import logging
        self.addCleanup(logging.getLogger("cnrserver.http").setLevel, logging.NOTSET)
        self.assertEqual(run(self.con, "log", "http", "warning"), (True, "cnrserver.http: warning"))
        self.assertEqual(logging.getLogger("cnrserver.http").level, logging.WARNING)
        self.assertIn("cnrserver.http: warning", run(self.con, "log")[1])
        self.assertEqual(run(self.con, "log", "http", "default")[1], "cnrserver.http: default")
        self.assertFalse(run(self.con, "log", "http", "loud")[0])
        self.assertFalse(run(self.con, "stop")[0])
        stopped = []
        self.con.running = SimpleNamespace(request_stop=lambda: stopped.append(1))
        self.assertEqual(run(self.con, "shutdown"), (True, "stopping the server"))
        self.assertEqual(stopped, [1])

    def test_groupstate_and_bulletin_commands(self):
        self.assertFalse(run(self.con, "groupstate")[0])
        cfg = HttpConfig(group_state="Maintain", bulletin="starting up")
        self.con.running = SimpleNamespace(http_ctx=SimpleNamespace(config=cfg))
        self.assertEqual(run(self.con, "groupstate"), (True, "group state: Maintain"))
        self.assertEqual(run(self.con, "groupstate", "normal"), (True, "group state: Normal"))
        self.assertEqual(cfg.group_state, "Normal")
        self.assertFalse(run(self.con, "groupstate", "bogus")[0])
        self.assertEqual(run(self.con, "bulletin"), (True, "bulletin: starting up" + NOTE))
        self.assertEqual(run(self.con, "bulletin", "Server", "restarts", "at", "9pm"),
                         (True, "bulletin: Server restarts at 9pm" + NOTE))
        self.assertEqual(cfg.bulletin, "Server restarts at 9pm")
        out = run(self.con, "status")[1]
        self.assertIn("group       Normal", out)
        self.assertIn("bulletin    Server restarts at 9pm", out)
        self.assertEqual(run(self.con, "bulletin", "clear"), (True, "bulletin cleared"))
        self.assertEqual(run(self.con, "bulletin"), (True, "(no bulletin)" + NOTE))
        run(self.con, "groupstate", "maintain")
        self.assertEqual(run(self.con, "bulletin"), (True, "(no bulletin)"))

    def test_maintenance_warning_reaches_online_players(self):
        self.assertEqual(run(self.con, "maintenance"), (True, "no maintenance warning scheduled"))
        ok, out = run(self.con, "maintenance", "15", "30")
        self.assertTrue(ok, out)
        self.assertIn("10 min, 5 min, 1 min before the start", out)
        notes = message(COMMON + "ServerNotifyList").FromString(self.online.client.onServerNotifyList.call_args.args[0])
        plan = notes.list[0].config.serverMaintain
        self.assertEqual((plan.startTime, plan.durationMins), (self.game.now() + 900, 30))
        self.assertEqual(run(self.con, "maintenance"), (True, "maintenance starts in 15 min, downtime 30 min"))
        self.assertFalse(run(self.con, "maintenance", "0", "30")[0])
        self.assertTrue(run(self.con, "maintenance", "cancel")[0])
        notes = message(COMMON + "ServerNotifyList").FromString(self.online.client.onServerNotifyList.call_args.args[0])
        self.assertEqual(notes.list[0].config.removeConfig.configKey, "ServerMaintain")
        self.assertEqual(run(self.con, "maintenance"), (True, "no maintenance warning scheduled"))

    def test_tab_completion(self):
        self.assertEqual(terminal.candidates("sta"), (["status"], "sta"))
        self.assertIn("gems", terminal.candidates("give 11 ge")[0])
        self.assertEqual(terminal.candidates("give 11 gems 5")[0], [])
        self.assertEqual(terminal.candidates("help ba")[0], ["ban", "bans"])
        self.assertEqual(terminal.candidates("log http w")[0], ["warning"])
        self.assertEqual(terminal.candidates("nosuch x")[0], [])


class Prompt(unittest.IsolatedAsyncioTestCase):
    async def test_prompt_runs_commands_and_keeps_passwords_out_of_history(self):
        try:
            from prompt_toolkit.application import create_app_session
            from prompt_toolkit.input import create_pipe_input
            from prompt_toolkit.output import DummyOutput
        except ImportError:
            self.skipTest("prompt_toolkit not installed")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        history = Path(tmp.name) / "h"
        stopped = []
        con = console.Console(make_game(self), None, live=True,
                              running=SimpleNamespace(request_stop=lambda: stopped.append(1)))
        printed = []
        with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
            pipe.send_text("status\rpasswd 1 secret99\r\x04")
            prompt = terminal.PromptTerminal(con, str(history))
            from unittest.mock import patch
            with patch("builtins.print", lambda *a, **k: printed.append(" ".join(map(str, a)))):
                await asyncio.wait_for(prompt.run(), 10)
        self.assertEqual(stopped, [1])
        self.assertTrue(any("online" in line for line in printed))
        text = history.read_text()
        self.assertIn("status", text)
        self.assertNotIn("secret99", text)


class Startup(unittest.IsolatedAsyncioTestCase):
    async def test_no_terminal_starts_nothing(self):
        cfg = console_startup.settings({})
        self.assertNotIn("remote", cfg)
        self.assertTrue(cfg["stdin"])
        closers = await console_startup.start({"console": {"token_file": "/nonexistent/never-created"}},
                                              console.Console(make_game(self), None, live=True))
        self.assertEqual(closers, [])

    def test_empty_token_file_is_replaced(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "console.token"
            path.write_text("\n")
            token = console_startup.read_token({"token_file": str(path)})
            self.assertGreater(len(token), 20)
            self.assertEqual(path.read_text().strip(), token)
