import unittest

from _helpers import HAVE_CATALOG, call, entity, make_game, register
from cnrserver.game import arsenal, profile, shop


@unittest.skipUnless(HAVE_CATALOG, "needs game/8.2.0 (scripts/extract_8_2_0.py)")
class WeaponLevels(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self)
        self.reg = register(self.game, shop, arsenal)
        self.e = entity(self.game, 1, coins=5000, gems=100)
        self.data = profile.avatar_record(self.e).avatar_data

    def buy(self, wid, level, expected):
        call(self.reg, "reqBuySystemWeapon", self.e, wid, level, 0, 0)
        self.e.client.onBuySystemWeaponResult.assert_called_with(expected, wid, level)

    def test_sakura_level_two_and_replay(self):
        self.data["props"]["weaponTryCards"] = {"138": {"level": 1, "expire": "4102444800"}}
        self.buy(138, 1, shop.INVALID)
        self.buy(138, 2, shop.INVALID)
        self.data["systemWeapons"]["138"] = {"level": 1, "grade": 5, "skinId": 1381}
        self.buy(138, 3, shop.INVALID)
        self.buy(138, 2, 200)
        self.buy(138, 2, shop.ALREADY_OWNED)
        saved = self.game.avatars.get(1)
        self.assertEqual(saved.props["gems"], 70)
        data = profile.avatar_data_message(saved)
        weapon = data.systemWeapons[138]
        self.assertEqual((weapon.level, weapon.grade, weapon.skinId), (2, 5, 1381))
        self.assertNotIn(138, data.props.weaponTryCards)
        self.buy(138, 3, 200)
        self.buy(138, 4, -4)
        self.assertEqual(self.game.avatars.get(1).props["gems"], 40)

    def test_owned_guild_and_starter_upgrades_and_grade(self):
        self.buy(74, 1, shop.INVALID)
        self.data["systemWeapons"]["74"] = {"level": 1, "grade": 2}
        self.buy(74, 2, 200)
        self.buy(10, 2, 200)
        self.assertEqual(self.e.props["coins"], 1000)
        self.data["props"]["weaponGradeStones"] = 1000
        call(self.reg, "reqUpgradeWeaponGrade", self.e, 1, 10)
        self.e.client.onReqUpgradeWeaponGrade.assert_called_with(200, 1, 10, 3)
        saved = profile.avatar_data_message(self.game.avatars.get(1))
        self.assertEqual((saved.systemWeapons[10].grade, saved.systemWeapons[10].level), (3, 2))
        self.assertEqual(saved.props.weaponGradeStones, 0)
