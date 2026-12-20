from __future__ import annotations

import asyncio
import gzip
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from cnrserver import proto  # noqa: E402
from cnrserver.core.storage import SQLiteStorage  # noqa: E402
from cnrserver.http.app import build  # noqa: E402
from cnrserver.app import ROOT, load_http_config  # noqa: E402

M = proto.message
P = "riovox.protocol."


async def post(port: int, path: str, body: bytes, method: str = "POST") -> tuple[int, bytes]:
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(f"{method} {path} HTTP/1.1\r\nHost: test\r\nContent-Length: {len(body)}\r\n"
                 f"Connection: close\r\n\r\n".encode() + body)
    await writer.drain()
    raw = await reader.read()
    writer.close()
    head, _, payload = raw.partition(b"\r\n\r\n")
    return int(head.split()[1]), payload


class HttpServicesTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        cfg = load_http_config(ROOT / "server" / "config" / "cnrserver.example.toml")
        cfg.ports, cfg.bind_host, cfg.log_requests = [0], "127.0.0.1", False
        self.server, self.ctx = build(cfg, SQLiteStorage(":memory:"))
        await self.server.start()
        self.port = self.server.bound_ports[0]

    async def asyncTearDown(self):
        await self.server.close()

    async def call(self, path, msg, res_type):
        status, body = await post(self.port, path, msg.SerializeToString())
        self.assertEqual(status, 200)
        self.assertTrue(body, "kits treat an empty body as a network error")
        return M(res_type).FromString(body)

    async def login_visitor(self, device="abc123"):
        req = M(P + "account.client.LoginReq")(idp=0, accountName=device, password=device, autoCreate=True,
                                               countryCode=0, deviceId=device, platform=2)
        return await self.call("/reqLogin", req, P + "account.client.LoginRes")

    async def test_start_check(self):
        req = M(P + "front.client.StartCheckReq")(platform="GOOGLEPLAY", gameVersion="v8.2.0",
                                                  lastAgreementVersion="v0.0.0")
        res = await self.call("/startCheck", req, P + "front.client.StartCheckRes")
        self.assertEqual(res.code, 1)
        servers = res.serverGroup[0].servers
        for key in ("ACCOUNT", "KBE", "Photon", "DATA", "MSG", "PUSH", "SOCIAL", "UGC", "S3", "PAY"):
            self.assertIn(key, servers)
        self.assertEqual((servers["ACCOUNT"].protocol, servers["ACCOUNT"].address, servers["ACCOUNT"].port),
                         (1, "127.0.0.1", 8080))
        self.assertEqual(servers["S3"].address, "127.0.0.1:8080")
        self.assertEqual(servers["KBE"].port, 20013)
        self.assertEqual(res.platformConfig, '{"state": 0}')
        self.assertFalse(res.HasField("agreement"))
        group = res.serverGroup[0]
        self.assertEqual(group.state, proto.enum_value(P + "common.enum.ServerGroupState", "Normal"))
        self.assertEqual(group.bulletin, "")
        self.ctx.config.group_state = "Maintain"
        self.ctx.config.bulletin = "back at 9pm"
        res = await self.call("/startCheck", req, P + "front.client.StartCheckRes")
        group = res.serverGroup[0]
        self.assertEqual(group.state, proto.enum_value(P + "common.enum.ServerGroupState", "Maintain"))
        self.assertEqual(group.bulletin, "back at 9pm")

    async def test_expect_100_continue_upload(self):
        body = M(P + "front.client.StartCheckReq")(platform="GOOGLEPLAY", gameVersion="v8.2.0",
                                                  lastAgreementVersion="v0.0.0").SerializeToString()
        reader, writer = await asyncio.open_connection("127.0.0.1", self.port)
        try:
            writer.write(f"POST /startCheck HTTP/1.1\r\nHost: test\r\nContent-Length: {len(body)}\r\n"
                         f"Expect: 100-continue\r\nConnection: close\r\n\r\n".encode())
            await writer.drain()
            interim = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)
            self.assertIn(b"100 Continue", interim)
            writer.write(body)
            await writer.drain()
            raw = await asyncio.wait_for(reader.read(), 5)
            head, _, payload = raw.partition(b"\r\n\r\n")
            self.assertEqual(int(head.split()[1]), 200)
            self.assertTrue(payload)
        finally:
            writer.close()

    async def test_visitor_login_autocreates_and_relogs(self):
        first = await self.login_visitor()
        self.assertEqual(first.code, 1)
        self.assertEqual(first.account.idp, 0)
        self.assertEqual(first.account.accountName, "abc123")
        self.assertGreater(first.account.createTime, 0)
        self.assertTrue(first.token)
        session = self.ctx.storage.resolve_session(first.token)
        self.assertEqual(session.account_id, first.account.id)
        again = await self.login_visitor()
        self.assertEqual(again.account.id, first.account.id)
        self.assertNotEqual(again.token, first.token)
        bad = M(P + "account.client.LoginReq")(idp=0, accountName="abc123", password="wrong")
        res = await self.call("/reqLogin", bad, P + "account.client.LoginRes")
        self.assertEqual(res.code, 3)

    async def test_riovox_account(self):
        c = M(P + "account.client.CreateAccountReq")(accountName="alice1", password="secret1")
        self.assertEqual((await self.call("/reqCreateAccount", c, P + "account.client.CreateAccountRes")).code, 1)
        self.assertEqual((await self.call("/reqCreateAccount", c, P + "account.client.CreateAccountRes")).code, 8)
        ex = await self.call("/isAccountNameExist", M(P + "account.client.IsNameExistReq")(accountName="alice1"),
                             P + "account.client.IsNameExistRes")
        self.assertTrue(ex.isExist)
        login = M(P + "account.client.LoginReq")(idp=1, accountName="alice1", password="secret1")
        self.assertEqual((await self.call("/reqLogin", login, P + "account.client.LoginRes")).code, 1)

    async def test_riovox_kits(self):
        token = (await self.login_visitor()).token
        WReq, WRes = M(P + "componentset.client.RiovoxWebRequest"), P + "componentset.client.RiovoxWebResponse"
        cases = [
            ("/Process", M(P + "data.client.SubRequest")(switch=M(P + "data.client.SwitchRequest")()),
             P + "data.client.SubResponse", "switch"),
            ("/Process", M(P + "message.client.SubRequest")(
                getUnReadMessageCount=M(P + "message.client.GetUnReadMessageCountRequest")()),
             P + "message.client.SubResponse", "getUnReadMessageCount"),
            ("/Process", M(P + "push.client.SubRequest")(
                uploadDeviceToken=M(P + "push.client.UploadDeviceTokenRequest")(deviceToken="x")),
             P + "push.client.SubResponse", "uploadDeviceToken"),
            ("/friend/process", M(P + "social.client.FriendSubRequest")(
                getFriendList=M(P + "social.client.GetFriendListRequest")()),
             P + "social.client.FriendSubResponse", "getFriendList"),
            ("/guild/process", M(P + "social.client.GuildSubRequest")(
                getGuildJoinLimit=M(P + "social.client.GetGuildJoinLimitRequest")()),
             P + "social.client.GuildSubResponse", "getGuildJoinLimit"),
        ]
        for path, sub, res_type, which in cases:
            with self.subTest(which=which):
                res = await self.call(path, WReq(token=token, request=proto.pack_any(sub)), WRes)
                self.assertEqual(res.errorCode, 0)
                self.assertEqual(proto.any_type_name(res.response), res_type)
                inner = M(res_type).FromString(res.response.value)
                self.assertEqual(inner.WhichOneof(inner.DESCRIPTOR.oneofs[0].name), which)
        sw = M(P + "data.client.SubResponse").FromString(
            (await self.call("/Process", WReq(token=token, request=proto.pack_any(cases[0][1])), WRes)).response.value)
        self.assertEqual(dict(sw.switch.states), {"IOSEvaluation": False})

    async def test_ugc_user_files_and_download(self):
        login = await self.login_visitor()
        avatar = login.account.id
        self.ctx.storage.bind_avatar(login.token, avatar, "s3cr3t")
        WReq, WRes, Sub = (M(P + "ugc.client.WebRequest"), P + "ugc.client.WebResponse", M(P + "ugc.client.SubRequest"))
        hint = await self.call("/Process", WReq(token=login.token, request=Sub(hintLogin=M(P + "ugc.client.HintLoginRequest")())), WRes)
        self.assertEqual((hint.errorCode, hint.response.WhichOneof("Response")), (0, "hintLogin"))
        content = gzip.compress(b"voxel weapon")
        add = Sub(addUserFile=M(P + "ugc.client.AddUserFileRequest")(type=1, content=content, index=3))
        res = await self.call("/Process", WReq(token=login.token, request=add), WRes)
        self.assertEqual(res.response.addUserFile.errorCode, 0)
        self.assertEqual(res.response.addUserFile.file.index, 3)
        get = Sub(getUserFile=M(P + "ugc.client.GetUserFileRequest")(isFindAll=True, type=1, count=50))
        files = (await self.call("/Process", WReq(token=login.token, request=get), WRes)).response.getUserFile.files
        self.assertEqual([(f.type, f.index) for f in files], [(1, 3)])
        for path in (f"{avatar}/s3cr3t/UserFile_Weapon", f"{avatar}/s3cr3t/1", f"0123abcd4567ef89/{avatar}/UserFileWeapon"):
            status, body = await post(self.port, f"/ugc/User/{path}/3?timestamp=1", b"", "GET")
            self.assertEqual((status, body), (200, content))
        status, _ = await post(self.port, f"/ugc/User/{avatar}/s3cr3t/UserFile_Skin/3", b"", "GET")
        self.assertEqual(status, 404)
        empty_map = Sub(addUserFile=M(P + "ugc.client.AddUserFileRequest")(type=3))
        res = await self.call("/Process", WReq(token=login.token, request=empty_map), WRes)
        index = res.response.addUserFile.file.index
        status, body = await post(self.port, f"/ugc/User/s3cr3t/{avatar}/UserFileMap/{index}", b"", "GET")
        self.assertEqual((status, gzip.decompress(body)), (200, b""))
        self.assertTrue(body)
        preview = gzip.compress(b"preview")
        share = Sub(addOrUpdateShareFile=M(P + "ugc.client.AddOrUpdateShareFileRequest")(
            type=1, index=3, name="Test", screenShot=preview))
        sid = (await self.call("/Process", WReq(token=login.token, request=share), WRes)).response.addOrUpdateShareFile.shareId
        shadow = Sub(addShadowFile=M(P + "ugc.client.AddShadowFileRequest")(type=1, index=3))
        shadow_id = (await self.call("/Process", WReq(token=login.token, request=shadow), WRes)).response.addShadowFile.shadowId
        for folder, index in (("Share", sid), ("Shadow", shadow_id)):
            for part, expected in (("Data", content), ("Preview", preview)):
                response = await post(self.port, f"/ugc/{folder}/UserFile_Weapon/{index}/{part}", b"", "GET")
                self.assertEqual(response, (200, expected))
                response = await post(self.port, f"/ugc/{folder}/{part}/UserFileWeapon/{index}", b"", "GET")
                self.assertEqual(response, (200, expected))

    async def test_ugc_init_path(self):
        token = (await self.login_visitor("fresh")).token
        WReq, WRes, Sub = (M(P + "ugc.client.WebRequest"), P + "ugc.client.WebResponse", M(P + "ugc.client.SubRequest"))
        for t in range(1, 11):
            get = Sub(getUserFile=M(P + "ugc.client.GetUserFileRequest")(isFindAll=True, type=t, count=50))
            res = await self.call("/Process", WReq(token=token, request=get), WRes)
            self.assertEqual((res.errorCode, res.response.WhichOneof("Response")), (0, "getUserFile"))
            self.assertFalse(res.response.getUserFile.hasMore)
        follow = Sub(getUserFollow=M(P + "ugc.client.GetUserFollowRequest")(isFindAll=True, type=1, count=50))
        res = await self.call("/Process", WReq(token=token, request=follow), WRes)
        self.assertEqual((res.errorCode, res.response.WhichOneof("Response")), (0, "getUserFollow"))

    async def test_pay_stub(self):
        V = "voxpay_web_proto."
        res = await self.call("/GetIAPCount", M(V + "WebRequest")(token="t", getIapCount=M(V + "GetIAPCountRequest")()),
                              V + "WebResponse")
        self.assertEqual((res.errorCode, res.WhichOneof("SubResponse")), (0, "getIapCount"))
        # Every player counts as a purchaser, so the client shows no ads and no first-purchase offer.
        self.assertEqual((res.getIapCount.count, res.getIapCount.hasFirstRecharged), (1, True))
        self.ctx.config.pay["treat_as_purchaser"] = False
        res = await self.call("/GetIAPCount", M(V + "WebRequest")(token="t", getIapCount=M(V + "GetIAPCountRequest")()),
                              V + "WebResponse")
        self.assertEqual((res.getIapCount.count, res.getIapCount.hasFirstRecharged), (0, False))
        res = await self.call("/ProcessPayment", M(V + "WebRequest")(
            token="t", generateOrder=M(V + "GenerateOrderRequest")(product="com.cnr.gem1")), V + "WebResponse")
        self.assertEqual(res.errorCode, 6)

    async def test_strict_tokens(self):
        self.ctx.config.strict_tokens = True
        WReq = M(P + "componentset.client.RiovoxWebRequest")
        sub = M(P + "data.client.SubRequest")(switch=M(P + "data.client.SwitchRequest")())
        res = await self.call("/Process", WReq(token="nope", request=proto.pack_any(sub)),
                              P + "componentset.client.RiovoxWebResponse")
        self.assertEqual(res.errorCode, 5)


if __name__ == "__main__":
    unittest.main()
