import logging
import random
import sys
import unittest
from pathlib import Path

import _path  # noqa: F401

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "kbe"))
from kbe_client import CLIENT_SCRIPT_VERSION, CLIENT_VERSION, FakeClient  # noqa: E402

from cnrserver.app import http_config, kbe_config  # noqa: E402
from cnrserver.core.storage import SQLiteStorage  # noqa: E402
from cnrserver.game import names, register_all  # noqa: E402
from cnrserver.game.context import GameContext, load_seeds  # noqa: E402
from cnrserver.game.store import AvatarStore  # noqa: E402
from cnrserver.game.profile import avatar_data_message, new_avatar, repair  # noqa: E402
from cnrserver.kbe import protocol as P  # noqa: E402
from cnrserver.kbe.accounts import SessionAuthenticator  # noqa: E402
from cnrserver.kbe.config import KBEConfig  # noqa: E402
from cnrserver.kbe.dispatch import Registry  # noqa: E402
from cnrserver.kbe.server import start  # noqa: E402
from cnrserver.kbe.service import KBEContext  # noqa: E402
from cnrserver.photon.config import load_config as photon_config  # noqa: E402
from cnrserver.proto import message  # noqa: E402


def login_req(token: str) -> bytes:
    return message("riovox.protocol.common.client.LoginReq")(token=token, gameVersion="v8.2.0").SerializeToString()


class GameLogin(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        logging.getLogger("cnrserver").setLevel(logging.ERROR)
        self.storage = SQLiteStorage(":memory:")
        self.avatars = AvatarStore(":memory:")
        self.game = GameContext(self.storage, self.avatars, load_seeds(), {"home_event": "sakura_festival_2019"})
        self.registry = registry = Registry()
        register_all(registry, self.game)
        self.cfg = KBEConfig(bind_host="127.0.0.1", public_host="127.0.0.1", loginapp_port=0, baseapp_port=0)
        ctx = KBEContext(self.cfg)
        auth = SessionAuthenticator(self.storage, strict=True, error_code=ctx.error_id("SERVER_ERR_NAME_PASSWORD"))
        self.server = await start(self.cfg, registry=registry, auth=auth, ctx=ctx)
        self.client = FakeClient()

    async def asyncTearDown(self):
        self.client.close()
        await self.server.close()

    async def _loginapp(self, token: str) -> bytes:
        c = self.client
        await c.connect("127.0.0.1", self.cfg.loginapp_port)
        c.send("Loginapp_hello", P.build_hello(CLIENT_VERSION, CLIENT_SCRIPT_VERSION))
        await c.expect("Client_onHelloCB")
        c.send("Loginapp_importClientMessages")
        await c.expect("Client_onImportClientMessages")
        c.send("Loginapp_login", P.build_login(P.LoginRequest(7, login_req(token), "Riovox", "Riovox")))
        return token

    async def test_unknown_token_is_rejected(self):
        await self._loginapp("not-a-session")
        code = int.from_bytes((await self.client.expect("Client_onLoginFailed"))[:2], "little")
        self.assertEqual(code, 4)

    def test_old_profile_preserves_progress_and_repairs_zero_pack(self):
        rec = new_avatar(self.game, 42, 42)
        rec.avatar_data = {"equippeds": {"texturePkgId": 0}, "texturePkgs": [4],
                           "records": {"3": 1}, "systemWeapons": {"3": {"level": 7}}}
        rec.props["coins"] = 0
        repair(self.game, rec)
        repair(self.game, rec)
        saved = self.avatars.get(42)
        data = avatar_data_message(saved)
        self.assertEqual(data.equippeds.texturePkgId, 1)
        self.assertEqual(list(data.texturePkgs), [4, 1])
        self.assertEqual(data.records[3], 1)
        self.assertEqual(data.systemWeapons[3].level, 7)
        self.assertEqual(saved.props["coins"], 0)

    def test_default_name_is_random_adjective_combo(self):
        self.assertEqual(names.random_name(random.Random(7)), names.random_name(random.Random(7)))
        rec = new_avatar(self.game, 43, 43)
        adjective, first = rec.props["name"].split(" ", 1)
        self.assertIn(adjective, names.ADJECTIVES)
        self.assertIn(first, names.NAMES)

    async def _login_guest(self):
        account = self.storage.create_account(0, "dev-1", "")
        token = self.storage.create_session(account.id).token
        c = self.client
        await self._loginapp(token)
        ok = P.parse_login_successfully(await c.expect("Client_onLoginSuccessfully"))
        self.assertEqual(ok["account"], f"a{account.id}")

        await c.connect(ok["host"], ok["port"])
        c.send("Baseapp_hello", P.build_hello(CLIENT_VERSION, CLIENT_SCRIPT_VERSION))
        await c.expect("Client_onHelloCB")
        c.send("Baseapp_importClientMessages")
        await c.expect("Client_onImportClientMessages")
        c.send("Baseapp_importClientEntityDef")
        c.import_entitydef(await c.expect("Client_onImportClientEntityDef"))
        c.send("Baseapp_loginBaseapp", P.build_login_baseapp(ok["account"], "Riovox"))
        eid, props = c.decode_property_update(await c.expect("Client_onUpdatePropertys"))
        await c.expect("Client_onCreatedProxies")
        text_id, strings = c.decode_property_update(await c.expect("Client_onUpdatePropertys"))
        self.assertEqual(text_id, eid)
        self.assertEqual(set(strings), {"secret", "name", "icon", "introduction"})
        self.assertTrue(props.keys().isdisjoint(strings))
        props.update(strings)
        adjective, first = props["name"].split(" ", 1)
        self.assertIn(adjective, names.ADJECTIVES)
        self.assertIn(first, names.NAMES)
        self.assertEqual(props["level"], 1)
        self.assertTrue(props["secret"])

        _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
        self.assertEqual(method, "onConnectInitSuccessNew")
        i = c.arrivals.index("Client_onCreatedProxies")
        self.assertEqual(c.arrivals[i-1:i+3], [
            "Client_onUpdatePropertys", "Client_onCreatedProxies",
            "Client_onUpdatePropertys", "Client_onRemoteMethodCall",
        ])
        saved = self.avatars.get(account.id).props
        for key in ("coins", "gems", "giftBoxes", "guildCoin", "exp", "level"):
            self.assertEqual(props[key], saved[key])
        avatar_id, now, data, extra = args
        self.assertEqual(avatar_id, account.id)
        self.assertGreater(now, 1_500_000_000)
        avatar_data = message("riovox.protocol.common.client.AvatarData").FromString(data)
        self.assertEqual(avatar_data.equippeds.texturePkgId, 1)
        self.assertNotIn(3, avatar_data.records)
        self.assertEqual(set(avatar_data.systemWeapons), {1, 9, 10})
        self.assertFalse(avatar_data.props.weaponTryCards)
        self.assertEqual([w.id for w in avatar_data.equippeds.weapons.equippeds], [10, 9, 1])
        self.assertIn(avatar_data.equippeds.skins.equippeds[0].id, avatar_data.systemSkins)
        login = message("riovox.protocol.common.client.LoginExtraData").FromString(extra)
        self.assertEqual(login.token, token)
        self.assertEqual(len(login.slotItems), 12)
        _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
        self.assertEqual((method, args[2], args[3]), ("onSyncSakuraFestival2019", 0, 4102444800))
        _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
        self.assertEqual((method, args[2], args[3]), ("onSyncSpringFestival2019", 0, 4102444800))
        _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
        self.assertEqual((method, args[0]), ("onEnterGuildResult", -105))
        _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
        self.assertEqual(method, "onServerNotifyList")
        offers = message("riovox.protocol.common.client.ServerNotifyList").FromString(args[0]).list
        self.assertEqual([o.config.limitedPurchase.reward.itemId for o in offers], [25])
        _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
        self.assertEqual(method, "onDailyContent")
        daily = message("riovox.protocol.common.client.DailyContent").FromString(args[0])
        self.assertIn(1, [t.taskId for t in daily.tasks.list])
        _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
        self.assertEqual((method, tuple(args[:4])), ("onSyncEaster2019Specials", (0, 0, 0, 0)))
        _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
        self.assertEqual((method, tuple(args[:2])), ("onSyncXmas2018Specials", (0, 0)))
        _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
        self.assertEqual(method, "onSyncNewbieGiftPacks")
        _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
        self.assertEqual(method, "onServerNotifyList")
        configs = message("riovox.protocol.common.client.ServerNotifyList").FromString(args[0]).list
        season = configs[0].config.battleSeason
        event = configs[1].config.electionInfo
        self.assertEqual((event.id, event.type, list(event.fileTypes)), (1, 1, [1, 3, 8]))
        self.assertLess(event.officialFilterTime, event.secondPickTime)
        self.assertEqual(season.index, self.game.seeds["season"]["index"])
        self.assertEqual(dict(season.weeklyOpenTime), dict.fromkeys(range(1, 8), 86399))
        self.assertLess(season.startTime, now)
        self.assertGreater(season.endTime, now)
        self.assertEqual(season.rewards[6].rewards[0].itemId, 140)

        session = self.storage.resolve_session(token)
        self.assertEqual((session.avatar_id, session.secret), (account.id, props["secret"]))
        self.assertEqual(self.avatars.get(account.id).props["name"], props["name"])
        return account, eid, now, props

    async def test_sakura_purchase_and_level_upgrade(self):
        account, eid, _, props = await self._login_guest()
        c = self.client
        c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqBuySakuraFestival2019Items", 2))
        _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
        self.assertEqual((method, tuple(args[:2])), ("onReqBuySakuraFestival2019Items", (200, 2)))
        reward, = message("riovox.protocol.common.client.RewardList").FromString(args[2]).rewards
        self.assertEqual((reward.type, reward.itemId, reward.level), (4, 138, 1))
        rec = self.game.online[account.id].data["avatar"]
        rec.avatar_data["systemWeapons"]["138"]["inlayCards"] = [49, 0]
        for expected in (200, -2):
            c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqBuySystemWeapon", 138, 2, 0, 0))
            _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
            self.assertEqual((method, tuple(args)), ("onBuySystemWeaponResult", (expected, 138, 2)))
            saved = self.avatars.get(account.id)
            self.assertEqual(saved.props["gems"], props["gems"] - 230 - 30)
            weapon = avatar_data_message(saved).systemWeapons[138]
            self.assertEqual((weapon.level, weapon.grade, list(weapon.inlayCards)), (2, 5, [49, 0]))

    async def test_session_login_reaches_init_and_persists(self):
        account, eid, now, props = await self._login_guest()
        c = self.client

        for i, (requested, stored) in enumerate([(2, 2), (2, 2), (1, 1), (2, 1)]):
            c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "notifyCustomActionNew", 0, requested, ""))
            if i == 0:
                _, changes = c.decode_property_update(await c.expect("Client_onUpdatePropertys"))
                self.assertEqual(changes["exp"], 180)
            _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
            self.assertEqual(method, "onCustomActionResultNew")
            self.assertEqual(tuple(args[:3]), (200, 0, stored))
            if i == 0:
                reward, = message("riovox.protocol.common.client.RewardList").FromString(args[3]).rewards
                self.assertEqual((reward.type, reward.itemId, reward.level, reward.limit), (6, 3, 1, 86400))
            else:
                self.assertEqual(args[3], b"")
            saved = self.avatars.get(account.id)
            self.assertEqual(saved.props["exp"], 180)
            data = avatar_data_message(saved)
            self.assertEqual(data.records[3], stored)
            self.assertNotIn(3, data.systemWeapons)
            self.assertGreaterEqual(data.props.weaponTryCards[3].expire, now + 86400)

        state = message("riovox.protocol.common.client.AvatarState")(state=1, photonVersion="v8.2.0")
        c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "updateAvatarStateNew", state.SerializeToString()))
        c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqAbyssSlot", "game", 0))
        _, method, args = c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))
        self.assertEqual((method, tuple(args)), ("onReqAbyssSlot", (201, "game", 0, 0, b"")))

        del self.registry.methods["Avatar", "reqAbyssSlot"]
        with self.assertLogs("cnrserver.game.unhandled", logging.WARNING):
            c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqAbyssSlot", "game", 0))
            c.send("Baseapp_onClientActiveTick")
            await c.expect("Client_onAppActiveTickCB")


class Config(unittest.TestCase):
    def test_startcheck_advertises_kbe_and_photon(self):
        raw = {"server": {"public_host": "10.0.2.2", "storage": ":memory:"}, "kbe": {"loginapp_port": 20013}}
        kbe = kbe_config(raw)
        cfg = http_config(raw, kbe, photon_config())
        self.assertEqual((cfg.servers["KBE"].protocol, cfg.servers["KBE"].host, cfg.servers["KBE"].port),
                         ("tcp", "10.0.2.2", 20013))
        self.assertEqual((cfg.servers["Photon"].protocol, cfg.servers["Photon"].port), ("tcp", 4530))
        self.assertEqual(cfg.servers["ACCOUNT"].host, "10.0.2.2")
        self.assertEqual(kbe.public_host, "10.0.2.2")


if __name__ == "__main__":
    unittest.main()
