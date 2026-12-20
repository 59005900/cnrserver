from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_http_services as base  # noqa: E402  (module import: discovery must not collect its class twice)

from cnrserver import console  # noqa: E402
from cnrserver.core import passwords  # noqa: E402
from cnrserver.core.storage import SQLiteStorage  # noqa: E402
from cnrserver.http import account_admin  # noqa: E402
from cnrserver.kbe.accounts import SessionAuthenticator  # noqa: E402
from cnrserver.kbe.protocol import LoginRequest  # noqa: E402

M, P = base.M, base.P
AC = P + "account.client."


class AccountFlows(base.HttpServicesTest):
    async def login(self, idp, name, password, device="dev-A"):
        req = M(AC + "LoginReq")(idp=idp, accountName=name, password=password, deviceId=device,
                                 autoCreate=idp == 0, platform=2)
        return await self.call("/reqLogin", req, AC + "LoginRes")

    async def register(self, name, password):
        return (await self.call("/reqCreateAccount", M(AC + "CreateAccountReq")(accountName=name, password=password,
                                                                                platform=2),
                                AC + "CreateAccountRes")).code

    async def test_register_and_login(self):
        self.assertEqual(await self.register("Player01", "hunter22"), 1)
        self.assertEqual(await self.register("player01", "other123"), 8)
        with self.assertLogs("cnrserver.http.account", level="INFO") as logs:
            res = await self.login(1, "Player01", "hunter22")
        self.assertNotIn(res.token, "\n".join(logs.output))
        self.assertEqual(res.code, 1)
        self.assertEqual((res.account.idp, res.account.accountName, res.account.password), (1, "Player01", ""))
        self.assertTrue(self.ctx.storage.resolve_session(res.token))
        stored = self.ctx.storage.find_account(1, "Player01").password
        self.assertTrue(stored.startswith("scrypt$") and "hunter22" not in stored)

    async def test_register_rules(self):
        for name, pw in (("short", "hunter22"), ("Player01", "short"), ("bad name!", "hunter22"),
                         ("Player01", "with space"), ("x" * 19, "hunter22"), ("Player01", "p" * 19)):
            self.assertEqual(await self.register(name, pw), 2, (name, pw))
        self.ctx.config.account["allow_registration"] = False
        self.assertEqual(await self.register("Player01", "hunter22"), 4)

    async def test_wrong_password_and_unknown_user(self):
        await self.register("Player01", "hunter22")
        self.assertEqual((await self.login(1, "Player01", "wrongpw1")).code, 3)
        self.assertEqual((await self.login(1, "Nobody01", "hunter22")).code, 9)
        self.assertEqual((await self.login(1, "", "hunter22")).code, 2)
        locked = self.ctx.storage.find_account(1, "Player01")
        locked.status = 1
        self.ctx.storage.update_account(locked)
        res = await self.login(1, "Player01", "hunter22")
        self.assertEqual((res.code, res.account.status), (5, 1))

    async def test_bind_guest_keeps_avatar_and_other_device(self):
        guest = await self.login(0, "deviceAAA", "deviceAAA")
        self.assertEqual(guest.code, 1)
        req = M(AC + "RebindAccountReq")(oldIdp=0, oldAccountName="deviceAAA", oldPassword="deviceAAA",
                                         newIdp=1, newAccountName="Bound001", newPassword="secret12")
        self.assertEqual((await self.call("/reqRebindAccount", req, AC + "RebindAccountRes")).code, 1)
        self.assertEqual((await self.call("/reqRebindAccount", req, AC + "RebindAccountRes")).code, 9)
        other = await self.login(1, "Bound001", "secret12", device="dev-B")
        self.assertEqual((other.code, other.account.id), (1, guest.account.id))
        auth = SessionAuthenticator(self.ctx.storage, strict=True)
        for token in (guest.token, other.token):
            datas = M(P + "common.client.LoginReq")(token=token).SerializeToString()
            result = await auth.authenticate(LoginRequest(7, datas, "Riovox", "Riovox"))
            self.assertEqual(result.account, f"a{guest.account.id}")
        fresh = await self.login(0, "deviceAAA", "deviceAAA")
        self.assertEqual(fresh.code, 1)
        self.assertNotEqual(fresh.account.id, guest.account.id)

    async def test_bind_refusals(self):
        await self.login(0, "deviceAAA", "deviceAAA")
        await self.register("Taken001", "secret12")
        base = dict(oldIdp=0, oldAccountName="deviceAAA", oldPassword="deviceAAA", newIdp=1, newPassword="secret12")
        cases = ((dict(newAccountName="Taken001"), 8), (dict(newAccountName="taken001"), 8),
                 (dict(newAccountName="ab"), 2), (dict(newAccountName="Fresh001", oldPassword="nope"), 3),
                 (dict(newAccountName="Fresh001", oldIdp=1, oldAccountName="Taken001", oldPassword="secret12"), 2))
        for extra, want in cases:
            req = M(AC + "RebindAccountReq")(**{**base, **extra})
            self.assertEqual((await self.call("/reqRebindAccount", req, AC + "RebindAccountRes")).code, want, extra)
        self.ctx.config.account["allow_binding"] = False
        req = M(AC + "RebindAccountReq")(**base, newAccountName="Fresh001")
        self.assertEqual((await self.call("/reqRebindAccount", req, AC + "RebindAccountRes")).code, 4)

    async def test_change_password(self):
        await self.register("Player01", "hunter22")

        async def change(old, new):
            req = M(AC + "ResetPasswordReq")(idp=1, accountName="Player01", oldPassword=old, newPassword=new)
            return (await self.call("/reqResetPassword", req, AC + "ResetPasswordRes")).code

        self.assertEqual(await change("wrongpw1", "newpass1"), 3)
        self.assertEqual(await change("hunter22", "x"), 2)
        self.assertEqual(await change("hunter22", "newpass1"), 1)
        self.assertEqual((await self.login(1, "Player01", "hunter22")).code, 3)
        self.assertEqual((await self.login(1, "Player01", "newpass1")).code, 1)

    async def test_email_binding_and_retrieval(self):
        await self.register("Player01", "hunter22")
        req = M(AC + "BindValidateReq")(type=0, idp=1, accountName="Player01",
                                       password="hunter22", target="a@example.org")
        for legacy_config in ({}, {"allow_email_binding": True}):
            self.ctx.config.account.update(legacy_config)
            bound = await self.call("/reqBindVaildate", req, AC + "BindValidateRes")
            self.assertEqual(bound.code, 4)
            self.assertEqual((await self.login(1, "Player01", "hunter22")).account.email, "")
        with self.assertLogs("cnrserver.http.account", level="WARNING") as logs:
            req = M(AC + "RetrievePasswordReq")(type=0, emailOrPhone="a@example.org")
            res = await self.call("/reqRetrievePassword", req, AC + "RetrievePasswordRes")
        self.assertNotIn(req.emailOrPhone, "\n".join(logs.output))
        self.assertEqual(res.code, 4)

    async def test_guest_switches(self):
        self.ctx.config.account["allow_guest_login"] = False
        self.assertEqual((await self.login(0, "deviceAAA", "deviceAAA")).code, 4)
        self.ctx.config.account["allow_guest_login"] = True
        self.ctx.config.account["visitor_auto_create"] = False
        self.assertEqual((await self.login(0, "deviceAAA", "deviceAAA")).code, 9)


for _name in [n for n in dir(base.HttpServicesTest) if n.startswith("test_")]:
    if _name not in AccountFlows.__dict__:
        setattr(AccountFlows, _name, None)


class AdminFunctions(unittest.TestCase):
    def setUp(self):
        self.storage = SQLiteStorage(":memory:")
        self.con = console.Console(game=None, storage=self.storage)

    def run_cmd(self, *argv):
        return console.execute_sync(self.con, list(argv))

    def test_functions(self):
        guest = self.storage.create_account(0, "deviceAAA", passwords.hash_password("deviceAAA"))
        rec = account_admin.bind_username(self.storage, guest.id, "Bound001", "secret12")
        self.assertEqual((rec.id, rec.idp), (guest.id, 1))
        self.assertIn("'Bound001'", account_admin.login_name(self.storage, guest.id))
        account_admin.set_password(self.storage, "Bound001", "newpass1")
        self.assertTrue(passwords.verify(self.storage.get_account(guest.id).password, "newpass1"))
        made = account_admin.create_user(self.storage, "Admin001", "adminpw1")
        self.assertEqual(self.storage.find_account(1, "Admin001").id, made.id)
        with self.assertRaises(ValueError):
            account_admin.create_user(self.storage, "admin001", "adminpw1")
        with self.assertRaises(ValueError):
            account_admin.set_password(self.storage, "Admin001", "x")
        other = self.storage.create_account(0, "deviceBBB", passwords.hash_password("deviceBBB"))
        with self.assertRaises(ValueError):
            account_admin.set_password(self.storage, other.id, "newpass1")

    def test_requested_ids(self):
        for name, requested, expected in [("UGCMAP", 1, 1), ("NextTest", 1, 2),
                                           ("Future1", 100001, 100001), ("Future2", 100001, 100002)]:
            ok, out = self.run_cmd("createuser", name, "secret12", "--id", str(requested))
            self.assertTrue(ok, out)
            self.assertIn(f"account {expected}:", out)
            self.assertEqual(self.storage.find_account(1, name).id, expected)
        self.assertEqual(self.storage.get_account(1).account_name, "UGCMAP")
        self.assertEqual(self.storage.create_account(0, "guest001", "deviceAAA").id, 100000)
        self.assertEqual(self.storage.create_account(1, "Normal01", "secret12").id, 100003)
        for bad in ("0", "-1", "abc", "2147483648"):
            self.assertFalse(self.run_cmd("adduser", "Invalid1", "secret12", "--id", bad)[0])

    def test_future_id_survives_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "accounts.sqlite"
            storage = SQLiteStorage(path)
            storage.create_account(1, "Future01", "secret12", account_id=500000)
            storage.close()
            storage = SQLiteStorage(path)
            try:
                self.assertEqual(storage.create_account(0, "device01", "secret12").id, 100000)
            finally:
                storage.close()

    def test_console_commands(self):
        ok, out = self.run_cmd("adduser", "Admin001", "adminpw1")
        self.assertTrue(ok, out)
        uid = self.storage.find_account(1, "Admin001").id
        ok, out = self.run_cmd("whois", str(uid))
        self.assertTrue(ok and "Admin001" in out, out)
        ok, out = self.run_cmd("passwd", "Admin001", "changed1")
        self.assertTrue(ok, out)
        self.assertTrue(passwords.verify(self.storage.get_account(uid).password, "changed1"))
        ok, out = self.run_cmd("passwd", "Nobody", "changed1")
        self.assertFalse(ok)
        guest = self.storage.create_account(0, "deviceAAA", "deviceAAA")
        ok, out = self.run_cmd("bindname", str(guest.id), "Bound001", "secret12")
        self.assertTrue(ok, out)
        self.assertEqual(self.storage.get_account(guest.id).account_name, "Bound001")


OLD_SCHEMA = """
CREATE TABLE accounts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    idp             INTEGER NOT NULL,
    account_name    TEXT    NOT NULL,
    password        TEXT    NOT NULL,
    country_code    INTEGER NOT NULL DEFAULT 0,
    platform        INTEGER NOT NULL DEFAULT 0,
    device_id       TEXT    NOT NULL DEFAULT '',
    create_time     INTEGER NOT NULL,
    last_login_time INTEGER NOT NULL DEFAULT 0,
    status          INTEGER NOT NULL DEFAULT 0,
    UNIQUE (idp, account_name)
);
CREATE TABLE sessions (token TEXT PRIMARY KEY, account_id INTEGER NOT NULL REFERENCES accounts(id),
                       avatar_id INTEGER NOT NULL DEFAULT 0, secret TEXT NOT NULL DEFAULT '', create_time INTEGER NOT NULL);
INSERT INTO accounts(id, idp, account_name, password, create_time, last_login_time)
    VALUES (100000, 0, 'aaaa1111', 'aaaa1111', 1, 2), (100001, 0, 'bbbb2222', 'bbbb2222', 3, 4);
INSERT INTO sqlite_sequence(name, seq) SELECT 'accounts', 100001 WHERE NOT EXISTS (SELECT 1 FROM sqlite_sequence);
"""


class Migration(unittest.TestCase):
    def test_old_schema_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cnr.sqlite"
            db = sqlite3.connect(path)
            db.executescript(OLD_SCHEMA)
            db.commit()
            db.close()
            storage = SQLiteStorage(path)
            rec = storage.find_account(0, "bbbb2222")
            self.assertEqual((rec.id, rec.create_time, rec.last_login_time, rec.email), (100001, 3, 4, ""))
            self.assertTrue(passwords.is_hashed(rec.password))
            self.assertTrue(passwords.verify(rec.password, "bbbb2222"))
            self.assertEqual(storage.create_account(1, "Player01", "secret12").id, 100002)
            storage.close()
            backups = list(Path(tmp).glob("cnr.pre-accounts-*.sqlite"))
            self.assertEqual(len(backups), 1)
            old = sqlite3.connect(backups[0])
            self.assertEqual(old.execute("SELECT password FROM accounts WHERE id=100001").fetchone()[0], "bbbb2222")
            old.close()
            again = SQLiteStorage(path)
            self.assertEqual(again.find_account(0, "bbbb2222").password, rec.password)
            again.close()
            self.assertEqual(len(list(Path(tmp).glob("cnr.pre-accounts-*.sqlite"))), 1)


if __name__ == "__main__":
    unittest.main()
