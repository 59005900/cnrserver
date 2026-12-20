import unittest
from copy import deepcopy

from _helpers import COMMON, call, entity, make_game, register, rewards_of
from cnrserver.game import events, profile
from cnrserver.proto import message


SUIT = [(16, i, 1) for i in range(133, 138)] + [(5, 56, 1)]
EFFECTS = [(23, 14, 1), (21, 31, 1), (21, 147, 1)]


class Sakura(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self, {"home_event": "sakura_festival_2019"})
        self.e = entity(self.game, 42, gems=1000)
        self.registry = register(self.game, events)

    def buy(self, index, expected=200):
        call(self.registry, "reqBuySakuraFestival2019Items", self.e, index)
        code, echoed, blob = self.e.client.onReqBuySakuraFestival2019Items.call_args.args
        self.assertEqual((code, echoed), (expected, index))
        if expected != 200:
            self.assertEqual(blob, b"")
        return blob

    def test_suit_and_rifle_independent(self):
        self.game.seeds["armor"]["attribute_line_weights"] = [0, 1, 0]
        blob = self.buy(1)
        self.assertCountEqual(rewards_of(blob), SUIT)
        self.assertEqual(self.e.props["gems"], 700)
        self.buy(1, -2)
        self.buy(0, -2)
        self.buy(2)
        self.assertEqual(self.e.props["gems"], 470)
        data = profile.avatar_data_message(self.game.avatars.get(42))
        self.assertIn(56, data.systemSkins)
        for reward in message(COMMON + "RewardList").FromString(blob).rewards:
            if reward.type == 16:
                armor = message(COMMON + "SystemArmorExtraData").FromString(reward.extraData)
                self.assertEqual((armor.maxItemNum, len(armor.properties)), (2, 2))
                self.assertEqual(armor, data.systemArmors[reward.itemId])

    def test_buy_all_and_relogin(self):
        self.e.props["gems"] = 600
        self.e.data["avatar"].avatar_data.setdefault("props", {})["weaponTryCards"] = {"138": {"level": 1}}
        self.assertCountEqual(rewards_of(self.buy(0)), SUIT + [(4, 138, 1)] + EFFECTS)
        self.e = entity(self.game, 42)
        self.assertEqual(self.e.props["gems"], 0)
        data = profile.avatar_data_message(self.e.data["avatar"])
        self.assertEqual(data.systemWeapons[138].grade, 5)
        self.assertNotIn(138, data.props.weaponTryCards)
        self.assertEqual(data.props.armorInlayCards[14], 1)
        self.assertEqual((data.props.weaponEffects[31], data.props.weaponEffects[147]), (1, 1))
        for index in (0, 1, 2):
            self.buy(index, -2)

    def test_stackable_items(self):
        for index, expected in enumerate(EFFECTS, start=3):
            for _ in range(2):
                self.assertEqual(rewards_of(self.buy(index)), [expected])
        saved = self.game.avatars.get(42)
        self.assertEqual(saved.props["gems"], 560)
        props = profile.avatar_data_message(saved).props
        self.assertEqual((props.armorInlayCards[14], props.weaponEffects[31], props.weaponEffects[147]), (2, 2, 2))

    def test_insufficient_balance_or_closed(self):
        data = self.e.data["avatar"].avatar_data
        before = deepcopy(data)
        for index, price in enumerate((600, 300, 230, 160, 30, 30)):
            self.e.props["gems"] = price - 1
            self.buy(index, -4)
            self.assertEqual(self.e.props["gems"], price - 1)
        self.game.now.t = 4102444800
        self.buy(0, -12)
        self.assertEqual(data, before)

    def test_partial_suit_blocks_bundle_without_charging(self):
        data = self.e.data["avatar"].avatar_data
        data.setdefault("systemArmors", {})["137"] = {}
        before = deepcopy(data)
        self.buy(0, -2)
        self.buy(1, -2)
        self.assertEqual(self.e.props["gems"], 1000)
        self.assertEqual(data, before)
