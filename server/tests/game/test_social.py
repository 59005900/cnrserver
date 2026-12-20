import unittest

from _helpers import COMMON, HAVE_CATALOG, call, created, entity, make_game, register, rewards_of

from cnrserver.core.storage import SessionRecord
from cnrserver.game import bonuses, chat, friends, legion, profile, rewards, tasks
from cnrserver.http.context import HttpContext, answer_oneof
from cnrserver.proto import message


class Social(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self)
        self.ctx = HttpContext(None, None)
        friends.register_http(self.ctx, self.game)
        legion.register_http(self.ctx, self.game)
        self.reg = register(self.game, legion, chat, tasks, bonuses)
        self.a, self.b = (entity(self.game, uid, level=3) for uid in (30, 40))
        for player in (self.a, self.b):
            profile.save(self.game, player)
            created(self.reg, player)

    def send(self, player, action, **args):
        session = SessionRecord("", player.data["avatar_id"])
        for kind in ("Friend", "Guild", "Public"):
            request = message(legion.SOCIAL + kind + "SubRequest")
            if action in request.DESCRIPTOR.fields_by_name:
                env = request(**{action: args})
                response = message(legion.SOCIAL + kind + "SubResponse")
                handlers = getattr(self.ctx, "social_" + kind.lower())
                result, key = answer_oneof(env, response, handlers, session, self.ctx)
                return getattr(response.FromString(result.SerializeToString()), key)
        self.fail(action)

    def test_friend_lifecycle(self):
        a, b = self.a, self.b
        self.assertEqual(self.send(a, "getFriendRecommendList").avatars[0].info.id, 40)
        self.assertEqual(self.send(a, "addFriendReq", toId=30).code, 2)
        self.assertEqual(self.send(a, "addFriendReq", toId=40, reqInfo="hello").code, 1)
        self.assertEqual(self.send(b, "getFriendReqCount").count, 1)
        self.assertEqual(self.send(b, "getFriendReqList", type=1).reqs[0].reqInfo, "hello")
        self.assertEqual(self.send(a, "removeFriendReq", reqType=0, avatarId=40).code, 1)
        self.assertEqual(self.send(b, "agreeFriendReq", fromId=30).code, 2)
        self.send(a, "addFriendReq", toId=40)
        del self.game.online[30]
        self.assertEqual(self.send(b, "agreeFriendReq", fromId=30).code, 1)
        self.assertEqual(self.game.avatars.get(30).extra["friends"], [40])
        self.assertEqual(self.send(b, "getFriendList").avatars[0].state.state, 0)
        self.assertEqual(self.send(b, "getAvatarsState", avatarIds=[40]).states[40].state, 1)
        self.assertEqual(self.send(b, "getAvatarsShareData", avatarIds=[30]).avatars[0].info.level, 3)
        self.assertEqual(self.send(b, "deleteFriend", friendId=30).code, 1)
        self.assertFalse(self.game.avatars.get(30).extra["friends"])

    def test_profile_of_another_player(self):
        resp = self.send(self.a, "getAvatarsAllData", avatarIds=[40, 40, 999], seasonIndex=2)
        self.assertEqual(set(resp.avatars), {40})
        self.assertEqual(resp.seasonIndex, 2)
        row = resp.avatars[40]
        self.assertEqual((row.info.id, row.info.level), (40, 3))
        self.assertTrue(row.data.systemWeapons)
        self.assertGreaterEqual(row.battleLevel.level, 1)
        self.assertEqual(row.guildId, 0)

    def test_chat_history_and_read_receipts(self):
        for body in ("first", "second"):
            call(self.reg, "reqSendMessage", self.a, chat.FRIEND, 40, body)
        note = message(COMMON + "ServerNotifyList").FromString(self.b.client.onServerNotifyList.call_args.args[0])
        self.assertEqual(note.list[0].friend.friendMessage.chat.message, "second")
        self.assertEqual(self.send(self.b, "getUnReadMsgCount").unReadCount[30], 2)
        latest = self.send(self.b, "getMsgs", avatarId=30, count=1)
        self.assertEqual(latest.msgs[0].message, "second")
        older = self.send(self.b, "getMsgs", avatarId=30, beginId=latest.nextId)
        self.assertEqual([m.message for m in older.msgs], ["first"])
        self.send(self.b, "setMsgReaded", avatarId=30, readedMaxMsgId=older.msgs[0].id)
        self.assertEqual(self.send(self.b, "getUnReadMsgCount").unReadCount[30], 1)
        call(self.reg, "reqSendMessage", self.a, chat.CUSTOM, 40, "{}")
        self.assertEqual(len(self.send(self.a, "getMsgs", avatarId=40).msgs), 2)

    def test_pending_requests_arrive_on_login(self):
        del self.game.online[40]
        self.send(self.a, "addFriendReq", toId=40, reqInfo="offline")
        player = entity(self.game, 40)
        created(self.reg, player)
        note = message(COMMON + "ServerNotifyList").FromString(player.client.onServerNotifyList.call_args.args[0])
        self.assertEqual(note.list[0].friend.friendReqAdded.reqInfo, "offline")

    def guild(self):
        call(self.reg, "reqCreateGuild", self.a, "test", "hello")
        self.a.client.onCreateGuildResult.assert_called_with(200)
        self.assertEqual(self.send(self.b, "getGuildRankList", count=5).guilds[0].id, 1)
        self.assertEqual(self.send(self.b, "addGuildReq", guildId=30, reqInfo="join").code, 2)
        self.assertEqual(self.send(self.b, "addGuildReq", guildId=1, reqInfo="join").code, 1)
        self.assertEqual(self.send(self.a, "agreeGuildReq", avatarId=40).code, 1)
        self.assertEqual(len(self.send(self.a, "getGuildMembersInfo").members), 2)

    def test_legion(self):
        self.guild()
        call(self.reg, "reqGuildSignIn", self.b)
        self.b.client.onGuildSignInResult.assert_called_with(200)
        call(self.reg, "reqGuildSignIn", self.b)
        self.b.client.onGuildSignInResult.assert_called_with(legion.LIMIT)
        call(self.reg, "reqGuildDonate", self.b, 1, 1)
        call(self.reg, "reqAddGuildFunds", self.a, 100, 1)
        self.assertEqual(self.game.avatars.get(40).props["guildCoin"], 500)
        g = self.game.avatars.get(30).extra["guild"]
        self.assertEqual((g["coins"], g["atp"]), (650, 30))
        call(self.reg, "reqUpgradeGuild", self.b)
        self.b.client.onUpgradeGuildResult.assert_called_with(legion.NO_RIGHT, 1)
        call(self.reg, "reqSendMessage", self.b, chat.GUILD, 30, "hi")
        self.a.client.onServerNotifyList.assert_called_once()
        call(self.reg, "reqAppointGuildAvatar", self.a, 40, legion.CAPTAIN)
        self.assertEqual(legion.member_of(self.game, 30).avatar_id, 40)
        call(self.reg, "reqKickGuild", self.b, 30)
        self.assertIsNone(legion.member_of(self.game, 30))
        call(self.reg, "reqDisbandGuild", self.b, 1)
        self.game.now.t += 86400
        legion.expire(self.game)
        self.assertFalse(self.game.avatars.guilds())

    def test_legion_ids_are_their_own_sequence(self):
        for player, t in ((self.b, 200), (self.a, 100)):
            rec, uid = profile.avatar_record(player), player.data["avatar_id"]
            rec.extra["guild"] = dict(name=f"g{uid}", declaration="", time=t, members=[uid], requests={})
            self.game.avatars.save(rec)
        register(self.game, legion)
        self.assertEqual({c.avatar_id: c.extra["guild"]["id"] for c in self.game.avatars.guilds()}, {30: 1, 40: 2})
        self.assertEqual([g.id for g in self.send(self.a, "getGuildInfos", guildIds=[2]).guilds], [2])
        call(self.reg, "reqDisbandGuild", self.a, 1)
        self.game.now.t += 86400
        legion.expire(self.game)
        self.assertEqual(self.game.avatars.next_id("guild"), 3)

    @unittest.skipUnless(HAVE_CATALOG, "needs guild store catalogue")
    def test_legion_store(self):
        self.guild()
        call(self.reg, "reqGuildDonate", self.a, 2, 0)
        call(self.reg, "reqBuyGuildItem", self.a, 1)
        code, item, blob = self.a.client.onBuyGuildItemResult.call_args.args
        self.assertEqual((code, item, rewards_of(blob)[0][0]), (200, 1, rewards.DOUBLE_CARD))
        call(self.reg, "reqBuyGuildItem", self.a, 1)
        self.a.client.onBuyGuildItemResult.assert_called_with(legion.LIMIT, 1, b"")
        self.assertEqual(self.game.avatars.get(30).props["guildCoin"], 300)

    def test_newbie_and_ugc(self):
        call(self.reg, "reqReceiveNewbitRewards", self.a, 3, [0, 1])
        self.assertEqual(self.a.props["giftBoxes"], 1)
        call(self.reg, "reqReceiveNewbitRewards", self.a, 3, [1])
        self.a.client.onReqReceiveNewbitRewards.assert_called_with(-1, 3, [1], b"")
        profile.avatar_record(self.a).avatar_data["ugcItems"] = None
        call(self.reg, "reqExtendUgcItemLimit", self.a, 7)
        self.a.client.onExtendUgcItemLimit.assert_called_with(200, 7, 10)
        call(self.reg, "reqExtendUgcItemLimit", self.a, 3)
        self.a.client.onExtendUgcItemLimit.assert_called_with(200, 3, 10)
        call(self.reg, "reqExtendUgcItemLimit", self.a, 3)
        self.a.client.onExtendUgcItemLimit.assert_called_with(200, 3, 20)
        call(self.reg, "reqActiveCustomMapBlock", self.a, 5)
        call(self.reg, "reqActiveCustomMapBlock", self.a, 5)
        call(self.reg, "reqActiveCustomMapBlock", self.a, 78)
        call(self.reg, "reqActiveCustomMapBlock", self.a, 4109)
        rec = self.game.avatars.get(30)
        data = profile.avatar_data_message(rec)
        self.assertEqual((rec.props["coins"], rec.props["gems"]), (9900, 400))
        self.assertEqual((data.ugcItems[7].limit, data.ugcItems[3].limit), (10, 20))
        self.assertEqual(list(data.customMapBlocks), [5, 78, 4109])

    def test_unavailable_services_reply_without_charging(self):
        before = self.game.avatars.get(30)
        cases = [
            ("reqReceiveFirstRechargeRewards", (), "onReqReceiveFirstRechargeRewards", (-1, b"")),
            ("reqTakeRechargeEncourageRewards", (1, 0), "onTakeRechargeEncourageRewards", (-1, b"")),
            ("reqTakeShareEncourageRewards", (1, 0), "onTakeShareEncourageRewards", (-1, b"")),
            ("reqShareCompetitionResult", (), "onShareCompetitionResult", (-1, b"")),
        ]
        for action, args, callback, response in cases:
            with self.subTest(action=action):
                call(self.reg, action, self.a, *args)
                getattr(self.a.client, callback).assert_called_once_with(*response)
        self.assertEqual(self.game.avatars.get(30), before)
