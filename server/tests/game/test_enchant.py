import random
import unittest
from collections import Counter

from _store_fixture import data, last, setup

from cnrserver.game import catalog, enchant
from cnrserver.proto import message


class Enchant(unittest.TestCase):
    def setUp(self):
        setup(self, enchant)

    def rewards(self):
        blob = last(self, "onReqSlotWeaponInlayCardOrDebris")[3]
        return list(message("riovox.protocol.common.client.RewardList").FromString(blob).rewards)

    def test_ss_and_limited_cards_never_drop(self):
        cards = catalog.load(self.game).weapon_cards
        pool = enchant.chest_pool(cards)
        self.assertEqual(sorted(pool), [1, 2, 3, 4, 5])
        self.assertNotIn(6, pool)
        self.assertNotIn(8, sum(pool.values(), []))
        rng = random.Random(7)
        drawn = Counter(cards[enchant.roll_card(pool, self.game.seeds["enchant"]["chest_odds"], rng)].grade
                        for _ in range(20000))
        self.assertNotIn(6, drawn)
        self.assertAlmostEqual(drawn[3] / 20000, 0.45, delta=0.02)
        self.assertAlmostEqual(drawn[5] / 20000, 0.02, delta=0.006)

    def test_chest_prices_and_multi_draw(self):
        self.req("reqSlotWeaponInlayCardOrDebris", 1, 1)
        rewards = self.rewards()
        self.assertEqual((len(rewards), rewards[0].type), (1, 30))
        self.assertEqual(self.e.props["coins"], 9000)
        self.game.seeds["enchant"]["chest_odds"] = {"1": 100}
        before = data(self).props.weaponInlayDebris
        self.req("reqSlotWeaponInlayCardOrDebris", 3, 10)
        rewards = self.rewards()
        self.assertEqual(len(rewards), 11)
        self.assertEqual((rewards[0].type, rewards[0].num), (27, 0))
        self.assertEqual(data(self).props.weaponInlayDebris, before)
        cards = catalog.load(self.game).weapon_cards
        self.assertEqual(Counter(cards[r.itemId].grade for r in rewards[1:]), {1: 9, 4: 1})
        self.assertTrue(all(r.type == 30 and r.num == 1 for r in rewards[1:]))
        self.assertEqual(self.e.props["giftBoxes"], 0)
        self.assertEqual(sum(data(self).props.weaponInlayCards.values()), 11)
        self.req("reqSlotWeaponInlayCardOrDebris", 3, 1)
        self.assertEqual(last(self, "onReqSlotWeaponInlayCardOrDebris"), (-5, 3, 1, b""))
        self.req("reqSlotWeaponInlayCardOrDebris", 2, 1)
        self.assertEqual(last(self, "onReqSlotWeaponInlayCardOrDebris")[0], 201)

    def test_equip_decompose_exchange(self):
        self.rec.avatar_data["systemWeapons"]["10"] = {"grade": 4, "level": 1}
        self.rec.avatar_data["props"] = {"weaponInlayCards": {"3": 2}, "weaponInlayDebris": 990}
        self.req("reqEquippedWeaponInlayCard", 1, 10, 3, 1)
        self.assertEqual(last(self, "onReqEquippedWeaponInlayCard"), (200, 1, 10, 3, 1))
        self.req("reqEquippedWeaponInlayCard", 1, 10, 3, 2)
        self.assertEqual(last(self, "onReqEquippedWeaponInlayCard")[0], 201)
        self.req("reqEquippedWeaponInlayCard", 1, 1, 3, 0)
        self.assertEqual(last(self, "onReqEquippedWeaponInlayCard")[0], 201)
        d = data(self)
        self.assertEqual(list(d.systemWeapons[10].inlayCards), [0, 3])
        self.assertEqual(d.props.weaponInlayCards[3], 1)
        self.req("reqDestroyWeaponInlayCardsForDebris", 3)
        self.assertEqual(last(self, "onReqDestroyWeaponInlayCardsForDebris"), (200, 50, 3))
        self.req("reqExchangeWeaponInlayDebrisForCards")
        code, card, cost = last(self, "onReqExchangeWeaponInlayDebrisForCards")
        self.assertEqual((code, cost), (200, 1000))
        d = data(self)
        self.assertEqual(d.props.weaponInlayDebris, 40)
        self.assertEqual(d.props.weaponInlayCards[card], 1)


if __name__ == "__main__":
    unittest.main()
