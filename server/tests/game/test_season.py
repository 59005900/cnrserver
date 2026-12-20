import unittest

from _helpers import COMMON, call, created, entity, make_game, register
from cnrserver.game import battle, mail, progression, season
from cnrserver.http.context import HttpContext
from cnrserver.proto import message


class Season(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self)
        self.reg = register(self.game, season, progression)
        self.ctx = HttpContext(None, None)
        battle.register(self.ctx, self.game)

    def test_calendar(self):
        self.game.seeds["season"].update(open_second=3600, close_second=7200, weekdays=[2, 4])
        packed = (3600 << 32) + 7200
        self.assertEqual(dict(season.config(self.game).weeklyOpenTime), {2: packed, 4: packed})

    def test_legacy_and_rollover(self):
        game = self.game
        e = entity(game, 51)
        bl = battle.battle_level(e.data["avatar"], game)
        bl.update(score=120, level=2, win=6, highestLevel=3)
        created(self.reg, e)
        old = season.index(game)
        self.assertEqual(game.avatars.get(51).extra["battle_level"], bl)
        expected = [{"type": 4, "itemId": 139, "num": 1}]
        game.seeds["season"].update(index=old + 1, rewards={})
        ranks = self.ctx.social_public["getBattleLevelRankList"]
        req = message(battle.SOCIAL + "GetBattleLevelRankListRequest")(count=10)
        self.assertFalse(ranks(req, None, self.ctx).rankInfos)
        req.seasonIndex = old
        self.assertEqual(ranks(req, None, self.ctx).rankInfos[0].battleLevel.win, 6)
        self.assertFalse(mail.store(game).inbox(51, game.now()))
        for _ in range(2):
            created(self.reg, entity(game, 51))
        reward, = mail.store(game).inbox(51, game.now())
        self.assertEqual(reward.attachments, expected)
        rec = game.avatars.get(51)
        self.assertEqual(season.level_message(game, rec, 0).score, 0)
        self.assertEqual(season.level_message(game, rec, old).score, 120)
        self.assertEqual(ranks(req, None, self.ctx).rankInfos[0].info.id, 51)

    def test_asura_rewards(self):
        game = self.game
        expected = {3: [(4, 139)], 4: [(16, i) for i in range(138, 142)],
                    5: [(16, 142)], 6: [(4, 140)]}
        preview = season.config(game).rewards
        self.assertEqual(set(preview), set(expected))
        for tier in range(1, 8):
            uid = 100 + tier
            game.seeds["season"]["index"] = 3
            e = entity(game, uid)
            rec = e.data["avatar"]
            battle.battle_level(rec, game).update(win=1, highestLevel=tier)
            created(self.reg, e)
            if tier == 7:
                rec.extra["season_prize"] = 700
                game.avatars.save(rec)
            game.seeds["season"]["index"] = 4
            created(self.reg, entity(game, uid))
            inbox = mail.store(game).inbox(uid, game.now())
            if tier < 3:
                self.assertFalse(inbox)
                continue
            rank = min(tier, 6)
            self.assertEqual([(r.type, r.itemId) for r in preview[rank].rewards], expected[rank])
            reward, = inbox
            granted = mail.claim(game, uid, reward)
            self.assertEqual([(r.type, r.itemId) for r in granted.rewards], expected[rank])
            self.assertIsNone(mail.claim(game, uid, reward))

    def test_classic_history(self):
        e = entity(self.game, 52)
        result = message(COMMON + "CompetitionResult")(mode=2, createTime=self.game.now(), mapName="Test",
                                                       killedNum=5, headShotNum=3, hurt=2**32-1)
        for _ in range(2):
            call(self.reg, "reqCompetitionResult", e, result.SerializeToString())
        recent = self.ctx.social_public["getAvatarLastCompetitionList"]
        req = message(battle.SOCIAL + "GetAvatarLastCompetitionListRequest")(avatarId=52, count=10)
        row, = recent(req, None, self.ctx).records
        self.assertEqual((row.mapName, row.kill, row.headShot, row.hurt), ("Test", 5, 3, 2**31 - 1))
        req.mode = 9
        self.assertFalse(recent(req, None, self.ctx).records)
