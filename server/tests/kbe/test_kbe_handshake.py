import asyncio
import hashlib
import logging
import unittest

import _path  # noqa: F401
from kbe_client import CLIENT_SCRIPT_VERSION, CLIENT_VERSION, FakeClient

from cnrserver.kbe import protocol as P
from cnrserver.kbe.config import KBEConfig
from cnrserver.kbe.dispatch import Registry
from cnrserver.kbe.messages import Protocol, encode_message
from cnrserver.kbe.server import start
from cnrserver.kbe.stream import Reader


class SampleHandshakeBytes(unittest.TestCase):
    def test_loginapp_hello_bytes(self):
        proto = Protocol.load()
        data = encode_message(proto.loginapp["Loginapp_hello"], P.build_hello(CLIENT_VERSION, CLIENT_SCRIPT_VERSION))
        self.assertEqual(data.hex(" "),
                         "04 00 10 00 31 2e 30 2e 30 00 30 2e 31 2e 30 00 00 00 00 00")
        hello = P.parse_hello(data[4:])
        self.assertEqual((hello.version, hello.script_version, hello.encrypted_key), ("1.0.0", "0.1.0", b""))

    def test_import_and_login_bytes(self):
        proto = Protocol.load()
        self.assertEqual(encode_message(proto.loginapp["Loginapp_importClientMessages"]), b"\x05\x00")
        self.assertEqual(encode_message(proto.baseapp["Baseapp_importClientEntityDef"]), b"\xd0\x00")
        login = P.build_login(P.LoginRequest(7, b"", "tok", "pw"))
        self.assertEqual(login, b"\x07" + b"\x00\x00\x00\x00" + b"tok\x00pw\x00")
        cb = P.build_hello_cb("1.0.0", "0.1.0", "a" * 32, "b" * 32, P.LOGINAPP_TYPE)
        self.assertEqual(P.parse_hello_cb(cb)["ctype"], 2)
        ok = P.build_login_successfully("tok", "127.0.0.1", 20015)
        self.assertEqual(ok, b"tok\x00127.0.0.1\x00\x2f\x4e\x00\x00\x00\x00")
        self.assertEqual(P.build_created_proxies(1, 2, "Avatar"),
                         (1).to_bytes(8, "little") + (2).to_bytes(4, "little") + b"Avatar\x00")


class FullLogin(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        logging.getLogger("cnrserver").setLevel(logging.ERROR)
        self.registry = Registry()
        self.bought = []

        @self.registry.on_created("Avatar")
        def created(avatar):
            avatar.client.onConnectInitSuccessNew(avatar.id, 1_555_000_000, b"\x08\x01", b"")
            avatar.client.onSyncSakuraFestival2019(0, 2**32 - 1, 0, 2**32 - 1)

        @self.registry.req("Avatar", "reqBuySystemSkin")
        async def buy(avatar, skin_id):
            self.bought.append(skin_id)
            avatar.set(gems=avatar.props["gems"] - 10)
            avatar.client.onBuySystemSkinResult(200, skin_id)

        @self.registry.req("Avatar", "reqBuySystemItemGroup")
        def group(avatar, weapons, skins, armors, weapon_skins):
            avatar.client.onBuySystemItemGroupResult(200, weapons, skins, armors, weapon_skins, [b"a"])

        cfg = KBEConfig(bind_host="127.0.0.1", public_host="127.0.0.1", loginapp_port=0, baseapp_port=0)
        self.server = await start(cfg, registry=self.registry)
        self.cfg = cfg
        self.client = FakeClient()

    async def asyncTearDown(self):
        self.client.close()
        await self.server.close()

    async def test_login_to_avatar_and_rpc(self):
        c = self.client
        await c.connect("127.0.0.1", self.cfg.loginapp_port)
        c.send("Loginapp_hello", P.build_hello(CLIENT_VERSION, CLIENT_SCRIPT_VERSION))
        cb = P.parse_hello_cb(await c.expect("Client_onHelloCB"))
        self.assertEqual((cb["version"], cb["script_version"], cb["ctype"]), ("1.0.0", "0.1.0", 2))
        c.send("Loginapp_importClientMessages")
        await c.expect("Client_onImportClientMessages")
        self.assertIn("Loginapp_login", c.messages)
        self.assertIn("Client_onCreatedProxies", c.client_table)
        c.send("Loginapp_importServerErrorsDescr")
        login_req = b"\x0a\x06tok-01" + b"\x12\x06v8.2.0"
        c.send("Loginapp_login", P.build_login(P.LoginRequest(7, login_req, "Riovox", "Riovox")))
        errors = await c.expect("Client_onImportServerErrorsDescr")
        self.assertEqual(int.from_bytes(errors[:2], "little"), 38)
        ok = P.parse_login_successfully(await c.expect("Client_onLoginSuccessfully"))
        self.assertEqual((ok["host"], ok["port"]), ("127.0.0.1", self.cfg.baseapp_port))
        self.assertEqual(ok["account"], "t" + hashlib.sha1(b"tok-01").hexdigest()[:24])
        c.send("Loginapp_onClientActiveTick")
        await c.expect("Client_onAppActiveTickCB")

        await c.connect(ok["host"], ok["port"])
        c.send("Baseapp_hello", P.build_hello(CLIENT_VERSION, CLIENT_SCRIPT_VERSION))
        self.assertEqual(P.parse_hello_cb(await c.expect("Client_onHelloCB"))["ctype"], 6)
        c.send("Baseapp_importClientMessages")
        await c.expect("Client_onImportClientMessages")
        self.assertIn("Base_onRemoteMethodCall", c.messages)
        c.send("Baseapp_importClientEntityDef")
        c.import_entitydef(await c.expect("Client_onImportClientEntityDef"))
        self.assertIn("Avatar", c.entitydef["entities"])
        c.send("Baseapp_loginBaseapp", P.build_login_baseapp(ok["account"], "Riovox"))

        body = await c.expect("Client_onCreatedProxies")
        eid, props = c.decode_property_update(await c.expect("Client_onUpdatePropertys"))
        self.assertEqual(props["coins"], 0)
        self.assertIn("secret", props)
        i = c.arrivals.index("Client_onCreatedProxies")
        self.assertEqual(c.arrivals[i:i + 3], ["Client_onCreatedProxies", "Client_onUpdatePropertys",
                                               "Client_onRemoteMethodCall"])
        r = Reader(body)
        rnd, peid, etype = r.uint64(), r.int32(), r.string()
        self.assertEqual((peid, etype), (eid, "Avatar"))
        self.assertEqual(c.decode_remote_call(await c.expect("Client_onRemoteMethodCall")),
                         (eid, "onConnectInitSuccessNew", [eid, 1_555_000_000, b"\x08\x01", b""]))
        self.assertEqual(c.decode_remote_call(await c.expect("Client_onRemoteMethodCall"))[1],
                         "onSyncSakuraFestival2019")

        c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqBuySystemSkin", 1381))
        _, update = c.decode_property_update(await c.expect("Client_onUpdatePropertys"))
        self.assertEqual(update, {"gems": -10})
        self.assertEqual(c.decode_remote_call(await c.expect("Client_onRemoteMethodCall")),
                         (eid, "onBuySystemSkinResult", [200, 1381]))
        self.assertEqual(self.bought, [1381])

        c.send("Base_onRemoteMethodCall", c.base_call_body(eid, "reqBuySystemItemGroup", [138], [1381], [], []))
        self.assertEqual(c.decode_remote_call(await c.expect("Client_onRemoteMethodCall")),
                         (eid, "onBuySystemItemGroupResult", [200, [138], [1381], [], [], [b"a"]]))

        c.send("Baseapp_onClientActiveTick")
        await c.expect("Client_onAppActiveTickCB")

    async def test_baseapp_rejects_login_without_loginapp(self):
        c = self.client
        await c.connect("127.0.0.1", self.cfg.baseapp_port)
        c.send("Baseapp_hello", P.build_hello(CLIENT_VERSION, CLIENT_SCRIPT_VERSION))
        await c.expect("Client_onHelloCB")
        c.send("Baseapp_importClientMessages")
        await c.expect("Client_onImportClientMessages")
        proto = Protocol.load()
        c.client_table.add(proto.client["Client_onLoginBaseappFailed"])
        c.send("Baseapp_loginBaseapp", P.build_login_baseapp("nobody", "x"))
        code = await c.expect("Client_onLoginBaseappFailed")
        self.assertEqual(int.from_bytes(code, "little"), 3)


if __name__ == "__main__":
    unittest.main()
