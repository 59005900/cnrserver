import json
import unittest
from types import SimpleNamespace

from _store_fixture import data, last, setup

from cnrserver.game import armor, custom, naming, offers, shop, store_items
from cnrserver.proto import message


class StoreItems(unittest.TestCase):
    def setUp(self):
        setup(self, store_items, naming, custom, shop)

    def test_texture_pack(self):
        self.req("reqBuyTexturePkg", 4)
        self.assertEqual(last(self, "onBuyTexturePkgResult"), (200, 4))
        self.assertEqual(self.e.props["gems"], 55)
        self.req("reqBuyTexturePkg", 4)
        self.assertEqual(last(self, "onBuyTexturePkgResult"), (-2, 4))

    def test_buy_all_is_atomic(self):
        self.game.seeds["armor"]["attribute_line_weights"] = [0, 1, 0]
        self.e.props["gems"] = 50
        self.req("reqBuySystemItemGroup", [11], [80], [1], [300])
        self.assertEqual(last(self, "onBuySystemItemGroupResult")[0], -4)
        self.assertEqual(self.e.props["coins"], 10000)
        self.assertNotIn(11, data(self).systemWeapons)
        self.e.props["gems"] = 100
        self.req("reqBuySystemItemGroup", [11], [80], [1], [300])
        result = last(self, "onBuySystemItemGroupResult")
        self.assertEqual(result[:5], (200, [11], [80], [1], [300]))
        self.assertEqual(len(result[5]), 1)
        self.assertEqual(self.e.props["coins"], 10000 - 500 - 3000 - 1500)
        d = data(self)
        self.assertEqual(d.systemArmors[1].maxItemNum, 2)
        self.assertEqual(d.systemArmors[1].SerializeToString(), result[5][0])
        self.assertEqual((d.systemWeapons[11].grade, d.systemWeapons[11].level), (4, 1))
        self.assertIn(80, d.systemSkins)
        self.assertIn(300, d.systemWeaponSkins)

    def test_weapon_price_uses_off_rate_and_cut_card(self):
        self.req("reqBuySystemWeapon", 11, 1, 1, 0)
        self.assertEqual(last(self, "onBuySystemWeaponResult"), (-6, 11, 1))
        self.rec.avatar_data["props"]["weaponCutCards"] = {"11": {"cut": 0.8, "expire": "2000000"}}
        self.req("reqBuySystemWeapon", 11, 1, 1, 0)
        self.assertEqual(last(self, "onBuySystemWeaponResult"), (200, 11, 1))
        self.assertEqual(self.e.props["coins"], 10000 - 400)
        self.assertNotIn(11, data(self).props.weaponCutCards)

    def test_rename(self):
        self.req("reqModifyAvatarNickName", "Robber", 0)
        self.assertEqual(last(self, "onModifyAvatarNickNameResult"), (200, "Robber", 0))
        self.req("reqModifyAvatarNickName", "Cop", 1)
        self.assertEqual(last(self, "onModifyAvatarNickNameResult"), (-9, "Cop", 1))
        self.req("reqModifyAvatarNickName", "Cop", 0)
        self.assertEqual(last(self, "onModifyAvatarNickNameResult"), (200, "Cop", 0))
        self.assertEqual(self.e.props["gems"], 70)
        saved = self.game.avatars.get(1)
        self.assertEqual((saved.props["name"], data(self).records[4]), ("Cop", 2))
        self.req("reqModifyIntroduction", "hello")
        self.assertEqual(self.game.avatars.get(1).props["introduction"], "hello")

    def test_expired_cut_card_and_missing_custom_items(self):
        self.rec.avatar_data["props"]["weaponCutCards"] = {"11": {"cut": 0.8, "expire": "10"}}
        self.req("notifyPropsExpired", 7, 11)
        self.assertNotIn(11, data(self).props.weaponCutCards)
        self.req("reqUpgradeCustomWeaponNew", 5, 1, 1)
        self.assertEqual(last(self, "onUpgradeCustomWeaponNewResult"), (-9, 5, 1))
        self.req("reqActiveCustomSkinNew", 5, 1)
        self.assertEqual(last(self, "onActiveCustomSkinNewResult"), (-9, 5))

    def test_custom_weapon_level_up(self):
        self.rec.avatar_data["ugcItems"] = {"1": {"weapons": {"properties": {"5": {"type": "Rifle",
                                                                                      "extraData": {"level": 1}}}}}}
        self.req("reqUpgradeCustomWeaponNew", 5, 2, 1)
        self.assertEqual(last(self, "onUpgradeCustomWeaponNewResult"), (200, 5, 2))
        self.assertEqual(self.e.props["coins"], 5000)
        self.assertEqual(data(self).ugcItems[1].weapons.properties[5].extraData.level, 2)

    def test_custom_armor_activation_and_reforge(self):
        self.game.seeds["armor"]["attribute_line_weights"] = [1, 0, 0]
        self.rec.avatar_data["ugcItems"] = {"7": {"armors": {"properties": {"42": {"type": 1}}}}}
        self.req("reqActiveCustomArmorNew", 42, 2)
        prop = data(self).ugcItems[7].armors.properties[42]
        self.assertEqual(last(self, "onActiveCustomArmorNewResult"), (200, 42, prop.SerializeToString()))
        self.assertEqual((prop.maxItemNum, len(prop.properties)), (1, 1))
        self.game.seeds["armor"]["attribute_line_weights"] = [0, 0, 1]
        self.req("reqActiveCustomArmorNew", 42, 2)
        self.assertEqual(last(self, "onActiveCustomArmorNewResult")[0], -2)
        self.assertEqual(data(self).ugcItems[7].armors.properties[42], prop)
        armor.register(self.registry, self.game)
        self.req("reqReforgeArmor", 42, 0, 0, [])
        self.assertEqual(len(data(self).ugcItems[7].armors.properties[42].tempProperties), 1)


if __name__ == "__main__":
    unittest.main()


class LimitedOffers(unittest.TestCase):
    def setUp(self):
        setup(self, store_items)
        saved = {}
        self.game.storage = SimpleNamespace(game_settings=lambda: json.loads(json.dumps(saved)),
                                            save_settings=saved.__setitem__)

    def login(self):
        for fn in self.registry.created["Avatar"]:
            fn(self.e)
        raw = last(self, "onServerNotifyList")[0]
        notes = message("riovox.protocol.common.client.ServerNotifyList").FromString(raw)
        return {n.config.limitedPurchase.itemIndex: n.config.limitedPurchase for n in notes.list}

    def test_fr_f2_offer_is_listed_and_sold_once(self):
        offer = self.login()[1]
        self.assertEqual((offer.reward.type, offer.reward.itemId, offer.propsType), (4, 25, 1))
        self.assertEqual((offer.originalPrice, offer.currentPrice, offer.totalCount), (5000, 2500, 1000))
        self.assertEqual((offer.hasSoldCount, offer.hasPurchased), (0, False))
        self.req("reqBuyLimitedPurchase", 1)
        self.assertEqual(last(self, "onBuyLimitedPurchase")[:2], (200, 1))
        self.assertEqual(self.e.props["coins"], 7500)
        self.assertIn("25", self.rec.avatar_data["systemWeapons"])
        self.req("reqBuyLimitedPurchase", 1)
        self.assertEqual(last(self, "onBuyLimitedPurchase")[:2], (-10, 1))
        self.assertEqual(self.e.props["coins"], 7500)
        offer = self.login()[1]
        self.assertEqual((offer.hasSoldCount, offer.hasPurchased), (1, True))

    def test_owned_weapon_and_sold_out_offers_are_refused(self):
        self.rec.avatar_data.setdefault("systemWeapons", {})["25"] = {"id": 25}
        self.req("reqBuyLimitedPurchase", 1)
        self.assertEqual(last(self, "onBuyLimitedPurchase")[0], -2)
        del self.rec.avatar_data["systemWeapons"]["25"]
        self.game.storage.save_settings(offers.SOLD, {"1": 1000})
        self.req("reqBuyLimitedPurchase", 1)
        self.assertEqual(last(self, "onBuyLimitedPurchase")[0], -10)
        self.assertEqual(self.e.props["coins"], 10000)
