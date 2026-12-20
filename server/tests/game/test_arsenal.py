import unittest

from _store_fixture import data, last, setup

from cnrserver.game import arsenal


class Arsenal(unittest.TestCase):
    def setUp(self):
        setup(self, arsenal)

    def give(self, **props):
        d = self.rec.avatar_data.setdefault("props", {})
        d.update(props)

    def test_grade_up_costs_match_client(self):
        self.rec.avatar_data["systemWeapons"]["10"] = {"grade": 2, "level": 1}
        self.req("reqUpgradeWeaponGrade", 1, 10)
        self.assertEqual(last(self, "onReqUpgradeWeaponGrade"), (-11, 1, 10, 0))
        self.give(weaponGradeStones=2500, weaponGradeCores={"4": 150, "5": 100})
        self.req("reqUpgradeWeaponGrade", 1, 10)
        self.assertEqual(last(self, "onReqUpgradeWeaponGrade"), (200, 1, 10, 3))
        self.req("reqUpgradeWeaponGrade", 1, 10)
        self.assertEqual(last(self, "onReqUpgradeWeaponGrade"), (200, 1, 10, 4))
        d = data(self)
        self.assertEqual(d.props.weaponGradeStones, 500)
        self.assertEqual(dict(d.props.weaponGradeCores), {4: 50, 5: 100})
        self.assertEqual(list(d.systemWeapons[10].inlayCards), [0, 0])
        self.req("reqUpgradeWeaponGrade", 1, 10)
        self.assertEqual(last(self, "onReqUpgradeWeaponGrade")[0], -11)
        self.give(weaponGradeStones=2000)
        self.req("reqUpgradeWeaponGrade", 1, 10)
        self.assertEqual(last(self, "onReqUpgradeWeaponGrade"), (200, 1, 10, 5))
        self.assertNotIn(5, data(self).props.weaponGradeCores)
        self.req("reqUpgradeWeaponGrade", 1, 10)
        self.assertEqual(last(self, "onReqUpgradeWeaponGrade")[0], -10)
        self.req("reqUpgradeWeaponGrade", 1, 99)
        self.assertEqual(last(self, "onReqUpgradeWeaponGrade")[0], -9)

    def test_unlock_slots(self):
        self.req("reqUnlockWeaponSlots")
        self.assertEqual(last(self, "onUnlockWeaponSlotsResult"), (200, 5))
        self.assertEqual(self.e.props["coins"], 8000)
        self.assertEqual(data(self).equippeds.weaponLimitNum, 5)
        self.req("reqUnlockWeaponSlots")
        self.assertEqual(last(self, "onUnlockWeaponSlotsResult"), (-1, 0))

    def test_component_and_debris_exchange(self):
        self.give(weaponComponents={"5": 2}, systemWeaponDebris={"20": 600})
        self.req("reqExchangeSystemWeaponComponent", 5, 1, 28, 0)
        self.assertEqual(last(self, "onReqExchangeSystemWeaponComponent"), (200, 5, 1, 28, 0, 300))
        self.req("reqExchangeSystemWeaponComponent", 5, 1, 32, 5)
        self.assertEqual(last(self, "onReqExchangeSystemWeaponComponent"), (200, 5, 1, 32, 5, 15))
        self.req("reqExchangeSystemWeaponComponent", 5, 1, 32, 4)
        self.assertEqual(last(self, "onReqExchangeSystemWeaponComponent")[0], -11)
        self.req("reqExchangeSystemWeapon", 20)
        self.assertEqual(last(self, "onReqExchangeSystemWeapon"), (200, 20))
        d = data(self)
        self.assertEqual((d.systemWeapons[20].grade, d.systemWeapons[20].level), (3, 1))
        self.assertEqual(d.props.systemWeaponDebris[20], 100)
        self.assertEqual((d.props.weaponGradeStones, d.props.weaponGradeCores[5]), (300, 15))
        self.req("reqExchangeSystemWeapon", 20)
        self.assertEqual(last(self, "onReqExchangeSystemWeapon"), (-2, 20))

    def test_weapon_skin_buy_debris_and_equip(self):
        self.req("reqActiveSystemWeaponSkin", 300, 0)
        self.assertEqual(last(self, "onReqActiveSystemWeaponSkin"), (200, 300, 0))
        self.assertEqual(self.e.props["coins"], 8500)
        self.req("reqActiveSystemWeaponSkin", 300, 1)
        self.assertEqual(last(self, "onReqActiveSystemWeaponSkin")[0], -2)
        self.req("reqEquippedSystemWeaponSkin", 300)
        self.assertEqual(last(self, "onReqEquippedSystemWeaponSkin"), (200, 300))
        self.assertEqual(data(self).systemWeapons[10].skinId, 300)

    def test_mould_and_effects(self):
        self.req("reqActiveSystemMould", 7)
        self.assertEqual(last(self, "onActiveSystemMouldResult"), (200, 7))
        self.assertEqual(self.e.props["coins"], 8000)
        self.req("reqBuyWeaponEffect", 9, 2)
        self.assertEqual(last(self, "onBuyWeaponEffectResult"), (200, 9, 2))
        self.assertEqual(self.e.props["gems"], 40)
        self.assertEqual(data(self).props.weaponEffects[9], 2)
        self.req("reqUseWeaponEffect", 1, 0, 9, 0)
        self.assertEqual(last(self, "onUseWeaponEffectResult"), (-9, 1, 0, 9, 0))


if __name__ == "__main__":
    unittest.main()
