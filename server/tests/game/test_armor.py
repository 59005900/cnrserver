import unittest

from _store_fixture import data, last, setup

from cnrserver.game import armor
from cnrserver.proto import message

EXTRA = "riovox.protocol.common.client.SystemArmorExtraData"


class Armor(unittest.TestCase):
    def setUp(self):
        setup(self, armor)
        self.pool = {(p[0], p[1]): (p[2], p[3]) for p in self.game.seeds["armor"]["pool"]}

    def check_lines(self, lines):
        pairs = [(l.itemType, l.weaponType) for l in lines]
        self.assertEqual(len(pairs), len(set(pairs)))
        for line in lines:
            low, high = self.pool[line.itemType, line.weaponType]
            self.assertTrue(low <= line.value <= high)

    def test_buy_rolls_attributes_and_charges(self):
        self.req("reqBuySystemArmor", 1)
        code, armor_id, blob = last(self, "onBuySystemArmorResult")
        extra = message(EXTRA).FromString(blob)
        self.assertEqual((code, armor_id), (200, 1))
        self.assertIn(extra.maxItemNum, (1, 2, 3))
        self.assertEqual(len(extra.properties), extra.maxItemNum)
        self.check_lines(extra.properties)
        self.assertEqual(self.e.props["coins"], 7000)
        self.assertEqual(data(self).systemArmors[1], extra)
        self.req("reqBuySystemArmor", 1)
        self.assertEqual(last(self, "onBuySystemArmorResult"), (-2, 1, b""))
        self.e.props["coins"] = 10
        self.req("reqBuySystemArmor", 5)
        self.assertEqual(last(self, "onBuySystemArmorResult"), (-3, 5, b""))
        self.assertNotIn(5, data(self).systemArmors)

    def test_equip(self):
        self.req("reqBuySystemArmor", 5)
        self.req("reqEquippedArmor", 5, 1, 1)
        kind, blob = last(self, "onEquippedListChanged")
        slots = message("riovox.protocol.common.client.EquippedMap").FromString(blob).equippeds
        self.assertEqual((kind, slots[5].id, slots[5].isSystem), (16, 5, True))
        self.req("reqEquippedArmor", 5, 0, 1)
        self.assertEqual(len(data(self).equippeds.armors.equippeds), 0)

    def test_reforge_locks_cost_and_replace(self):
        self.game.seeds["armor"]["attribute_line_weights"] = [0, 0, 1]
        self.req("reqBuySystemArmor", 1)
        before = list(data(self).systemArmors[1].properties)
        self.e.props["coins"] = 2500
        self.req("reqReforgeArmor", 1, 1, 0, [1])
        code, _, system, free, blob = last(self, "onReforgeArmorResult")
        self.assertEqual((code, system, free), (200, 1, 0))
        extra = message(EXTRA).FromString(blob)
        self.assertEqual(self.e.props["coins"], 500)
        self.assertEqual(extra.tempProperties[1], before[1])
        self.assertEqual(list(extra.properties), before)
        self.check_lines(extra.tempProperties)
        self.req("reqReforgeArmor", 1, 1, 0, [])
        self.assertEqual(last(self, "onReforgeArmorResult")[0], 200)
        self.req("reqReforgeArmor", 1, 1, 0, [])
        self.assertEqual(last(self, "onReforgeArmorResult")[0], -3)
        self.req("reqReforgeArmor", 1, 1, 1, [])
        self.assertEqual(last(self, "onReforgeArmorResult")[0], 200)
        self.req("reqReforgeArmor", 1, 1, 1, [])
        self.assertEqual(last(self, "onReforgeArmorResult")[0], -10)
        self.req("reqReforgeArmor", 1, 1, 0, [0, 1, 2])
        self.assertEqual(last(self, "onReforgeArmorResult")[0], 201)
        temp = list(data(self).systemArmors[1].tempProperties)
        self.req("reqReplaceArmorReforge", 1, 1, 1)
        extra = message(EXTRA).FromString(last(self, "onReplaceArmorReforgeResult")[3])
        self.assertEqual((list(extra.properties), len(extra.tempProperties)), (temp, 0))
        self.assertEqual(data(self).systemArmors[1], extra)

    def test_reforge_keeps_roll_count_and_inlay(self):
        self.game.seeds["armor"]["attribute_line_weights"] = [1, 0, 0]
        self.req("reqBuySystemArmor", 1)
        self.req("reqArmorInlay", 1, 1, 1, 1)
        self.game.seeds["armor"]["attribute_line_weights"] = [0, 0, 1]
        self.req("reqReforgeArmor", 1, 1, 0, [0])
        self.assertEqual(last(self, "onReforgeArmorResult")[0], 201)
        self.assertEqual(self.e.props["coins"], 7000)
        self.req("reqReforgeArmor", 1, 1, 0, [])
        rolled = data(self).systemArmors[1]
        self.assertEqual((rolled.maxItemNum, len(rolled.tempProperties)), (1, 1))
        self.req("reqReplaceArmorReforge", 1, 1, 1)
        saved = data(self).systemArmors[1]
        self.assertEqual(saved.maxItemNum, 1)
        self.assertEqual(list(saved.properties), [rolled.tempProperties[0], rolled.properties[1]])
        self.assertEqual(saved.properties[1].itemType, 10)

    def test_two_lines_can_lock_one(self):
        self.game.seeds["armor"]["attribute_line_weights"] = [0, 1, 0]
        self.req("reqBuySystemArmor", 1)
        self.req("reqReforgeArmor", 1, 1, 0, [0, 1])
        self.assertEqual(last(self, "onReforgeArmorResult")[0], 201)
        self.req("reqReforgeArmor", 1, 1, 0, [0])
        saved = data(self).systemArmors[1]
        self.assertEqual((saved.maxItemNum, len(saved.tempProperties)), (2, 2))
        self.assertEqual(saved.properties[0], saved.tempProperties[0])
        self.req("reqReplaceArmorReforge", 1, 1, 0)
        self.assertEqual(data(self).systemArmors[1].properties, saved.properties)

    def test_inlay(self):
        self.req("reqBuySystemArmor", 1)
        self.req("reqArmorInlay", 1, 1, 1, 0)
        self.assertEqual(last(self, "onArmorInlayResult"), (-9, 1, 1, 1, 0))
        self.req("reqArmorInlay", 1, 1, 1, 1)
        self.assertEqual(last(self, "onArmorInlayResult"), (200, 1, 1, 1, 1))
        self.assertEqual(self.e.props["gems"], 50)
        lines = data(self).systemArmors[1].properties
        self.assertEqual([(l.itemType, l.value) for l in lines if l.itemType == 10], [(10, 1)])


if __name__ == "__main__":
    unittest.main()
