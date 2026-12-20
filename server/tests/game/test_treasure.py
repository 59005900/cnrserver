import random
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from _helpers import COMMON, HAVE_CATALOG, call, entity, make_game, register, rewards_of

from cnrserver.game import profile, rewards as R, treasure
from cnrserver.proto import message

CHEST_1 = {552: "S", 62: "S", 34: "A", 44: "A", 814: "A", 864: "A", 33: "B", 43: "B", 813: "B", 863: "B",
           32: "C", 42: "C", 812: "C", 862: "C"}


@unittest.skipUnless(HAVE_CATALOG, "needs game/8.2.0 (scripts/extract_8_2_0.py)")
class SkinChest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = str(Path(temp.name) / "cnr.sqlite")
        self.game = make_game(self, path=self.db)
        self.reg = register(self.game, treasure)
        self.e = entity(self.game, 7, giftBoxes=30)

    def test_catalogue_matches_rate_screen(self):
        pool = dict(treasure._catalog(self.game).skins[0])
        self.assertEqual(pool, CHEST_1)
        rates = self.game.seeds["treasure"]["skin_chest"]["rates_1"]
        self.assertAlmostEqual(sum(rates[g] for g in pool.values()), 100.0)
        self.assertEqual(len(treasure._catalog(self.game).skins[1]), 14)

    def test_weights_follow_grades(self):
        random.seed(1)
        counts = Counter(g for _, g in (treasure.draw_skin(self.game, 0) for _ in range(40000)))
        for grade, share in {"S": 2, "A": 8, "B": 22, "C": 68}.items():
            self.assertAlmostEqual(counts[grade] / 400, share, delta=1.0)

    def test_every_new_skin_is_granted_and_survives_relogin(self):
        won = []
        for skin_id in (552, 34, 862):
            with patch.object(treasure, "draw_skin", return_value=(skin_id, CHEST_1[skin_id])):
                call(self.reg, "reqSlotSystemWeaponSkinOrDebris", self.e, 0)
            code, chest, item, blob = self.e.client.onReqSlotSystemWeaponSkinOrDebris.call_args.args
            self.assertEqual((code, chest, item), (200, 0, skin_id))
            self.assertEqual(rewards_of(blob), [(R.WEAPON_SKIN, skin_id, 1)])
            won.append(skin_id)
        self.assertEqual(self.e.props["giftBoxes"], 21)
        saved = profile.avatar_data_message(self.game.avatars.get(7))
        self.assertEqual(sorted(saved.systemWeaponSkins), sorted(won))
        self.assertEqual(self.game.avatars.get(7).props["giftBoxes"], 21)

    def test_duplicate_gives_weapon_debris(self):
        for _ in range(2):
            with patch.object(treasure, "draw_skin", return_value=(62, "S")):
                call(self.reg, "reqSlotSystemWeaponSkinOrDebris", self.e, 0)
        code, _, item, blob = self.e.client.onReqSlotSystemWeaponSkinOrDebris.call_args.args
        debris = self.game.seeds["treasure"]["skin_chest"]["duplicate_debris"]["S"]
        self.assertEqual((code, item, rewards_of(blob)), (200, 62, [(R.WEAPON_DEBRIS, 0, debris)]))
        saved = self.game.avatars.get(7).avatar_data
        self.assertEqual(saved["systemWeaponSkins"].count(62), 1)
        self.assertEqual(saved["props"]["weaponDebris"], debris)

    def test_not_enough_gift_boxes(self):
        self.e.props["giftBoxes"] = 2
        call(self.reg, "reqSlotSystemWeaponSkinOrDebris", self.e, 1)
        self.e.client.onReqSlotSystemWeaponSkinOrDebris.assert_called_with(-5, 1, 0, b"")


@unittest.skipUnless(HAVE_CATALOG, "needs game/8.2.0 (scripts/extract_8_2_0.py)")
class Wheel(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self)
        self.reg = register(self.game, treasure)
        self.e = entity(self.game, 8, giftBoxes=200)

    def test_wheel_effects_can_be_equipped(self):
        from cnrserver.game import catalog
        effects = catalog.load(self.game).weapon_effects
        pool = treasure._catalog(self.game).effects
        self.assertEqual({i: effects[i].name for i in pool},
                         {225: "FxStream_Golden", 206: "FxStream_Silver", 203: "FxStream_Red"})
        self.assertTrue(all(effects[i].type == 3 for i in pool))

    def test_wheel_weapon_overrides(self):
        cat = treasure._catalog(self.game)
        names = {w.name for w in cat.wheel_weapons.values()}
        self.assertTrue({"SantaGun", "M4Xmas17", "AK47Xmas17", "GingerbreadKnife"} <= names)
        self.assertFalse({"TeslaStormP17", "TeslaSwordofStorm", "TeslaRollingThunder",
                          "HawkSniper", "RailgunGX6"} & names)
        self.assertNotIn(125, cat.weapons)
        self.assertEqual([len(cat.by_grade[g]) for g in "CBAS"], [14, 28, 24, 11])

    def test_rates_are_the_confirmed_screen(self):
        rates = self.game.seeds["treasure"]["wheel"]["rates"]
        self.assertEqual(rates, {"weapon": 2, "armor": 6, "activity": 25, "debris": 10, "grade": 15,
                                 "weapon_effect": 1, "armor_inlay_card": 1, "gem": 15, "coin": 25})
        random.seed(3)
        counts = Counter(treasure.draw_type(self.game) for _ in range(40000))
        for name, pct in rates.items():
            self.assertAlmostEqual(counts[name] / 400, pct, delta=1.0)

    def test_draws_land_on_matching_slots_and_persist(self):
        rec = profile.avatar_record(self.e)
        slots = treasure.previews(self.game, rec)
        self.assertEqual(len(slots), 12)
        random.seed(5)
        for _ in range(150):
            before = [dict(s) for s in treasure.wheel(self.game, rec)]
            call(self.reg, "reqNewSlots", self.e, 0)
            code, free, blob, index, nxt = self.e.client.onNewSlotsResult.call_args.args
            self.assertEqual(code, 200)
            new = message(COMMON + "SlotShowItem").FromString(nxt)
            self.assertEqual(new.type, before[index]["type"])
            (kind, item, num), = rewards_of(blob)
            if before[index]["type"] == 1 and kind == R.WEAPON:
                self.assertEqual(item, before[index]["itemId"])
        self.assertEqual(self.e.props["giftBoxes"], 50)
        saved = self.game.avatars.get(8)
        self.assertEqual(saved.props["giftBoxes"], 50)
        self.assertEqual(treasure.previews(self.game, saved), treasure.wheel(self.game, rec))

    def test_needs_a_gift_box(self):
        self.e.props["giftBoxes"] = 0
        call(self.reg, "reqNewSlots", self.e, 0)
        self.e.client.onNewSlotsResult.assert_called_with(-5, 0, b"", 0, b"")

    def test_legacy_wheel_and_replacements_keep_all_four_grades(self):
        rec = profile.avatar_record(self.e)
        rec.extra["slot_wheel"] = [{"type": t, "itemId": 0} for t in (5, 2, 9, 3, 1, 6, 5, 2, 7, 4, 9, 8)]
        weapons = treasure._catalog(self.game).wheel_weapons
        def grades(slots):
            return [weapons[s["itemId"]].defaultGrade for s in slots if s["type"] == 1]
        self.assertEqual(grades(treasure.previews(self.game, rec)), [2, 3, 4, 5])
        with patch.object(treasure, "draw_type", return_value="weapon"):
            layout = self.game.seeds["treasure"]["wheel"]["layout"]
            fb = self.game.seeds["treasure"]["wheel"]["fallback"]["weapon"]
            positions = [i for i, n in enumerate(layout) if n == "weapon"]
            for _ in range(45):
                call(self.reg, "reqNewSlots", self.e, 0)
                slots = self.game.avatars.get(8).extra["slot_wheel"]
                for i, (letter, grade) in zip(positions, zip("CBAS", (2, 3, 4, 5))):
                    if slots[i]["type"] == 1:
                        self.assertEqual(weapons[slots[i]["itemId"]].defaultGrade, grade)
                    else:
                        self.assertEqual(slots[i], {"type": treasure.SLOT_TYPES[fb[letter]], "itemId": 0})

    def test_owned_grade_switches_to_its_fallback(self):
        rec = profile.avatar_record(self.e)
        cat = treasure._catalog(self.game)
        fb = self.game.seeds["treasure"]["wheel"]["fallback"]
        layout = self.game.seeds["treasure"]["wheel"]["layout"]
        c_index = [i for i, n in enumerate(layout) if n == "weapon"][0]
        b_pool = cat.by_grade["B"]
        rec.avatar_data["systemWeapons"].update({str(i): {"level": 1} for i in cat.by_grade["C"] + b_pool[1:]})
        slots = treasure.wheel(self.game, rec)
        self.assertEqual(slots[c_index], {"type": treasure.SLOT_TYPES[fb["weapon"]["C"]], "itemId": 0})
        b_index = [i for i, n in enumerate(layout) if n == "weapon"][1]
        self.assertEqual(slots[b_index], {"type": 1, "itemId": b_pool[0]})
        expected = {"coin": R.COIN, "gem": R.GEM, "grade": R.GRADE_STONE}.get(fb["weapon"]["C"])
        with patch.object(treasure, "draw_type", return_value="weapon"), \
                patch.object(treasure.random, "choice", side_effect=lambda seq: seq[0]):
            call(self.reg, "reqNewSlots", self.e, 0)
        code, _, blob, index, nxt = self.e.client.onNewSlotsResult.call_args.args
        self.assertEqual((code, index), (200, c_index))
        (kind, _, _), = rewards_of(blob)
        if expected:
            self.assertEqual(kind, expected)
        self.assertNotEqual(kind, R.WEAPON)
        self.assertEqual(message(COMMON + "SlotShowItem").FromString(nxt).type, treasure.SLOT_TYPES[fb["weapon"]["C"]])

    def test_armor_slot_shows_unowned_then_fallback(self):
        rec = profile.avatar_record(self.e)
        armors = treasure._catalog(self.game).armors
        index = self.game.seeds["treasure"]["wheel"]["layout"].index("armor")
        rec.avatar_data["systemArmors"] = {str(i): {} for i in armors[1:]}
        self.assertEqual(treasure.wheel(self.game, rec)[index], {"type": 7, "itemId": armors[0]})
        rec.avatar_data["systemArmors"][str(armors[0])] = {}
        fb = self.game.seeds["treasure"]["wheel"]["fallback"]["armor"]
        self.assertEqual(treasure.wheel(self.game, rec)[index], {"type": treasure.SLOT_TYPES[fb], "itemId": 0})

    def test_activity_cards_persist_without_weapon_enchants(self):
        cfg = self.game.seeds["treasure"]["wheel"]["activity"]
        weapons = treasure._catalog(self.game).weapons
        for name, kind in (("trial", R.WEAPON_TRY_CARD), ("discount", R.WEAPON_CUT_CARD),
                           ("double_reward", R.DOUBLE_CARD), ("nickname", R.NICK_CARD)):
            with patch.object(treasure, "draw_type", return_value="activity"), patch.dict(cfg, weights={name: 1}):
                call(self.reg, "reqNewSlots", self.e, 0)
            blob = self.e.client.onNewSlotsResult.call_args.args[2]
            reward, = message(COMMON + "RewardList").FromString(blob).rewards
            self.assertEqual((reward.type, reward.num), (kind, 1))
            saved = profile.avatar_data_message(self.game.avatars.get(8))
            self.assertFalse(saved.props.weaponInlayCards)
            if name in ("trial", "discount"):
                self.assertNotIn(reward.itemId, saved.systemWeapons)
                if name == "trial":
                    self.assertTrue(weapons[reward.itemId].isTryCardSlots)
                    card = saved.props.weaponTryCards[reward.itemId]
                    self.assertEqual(card.level, reward.level)
                else:
                    self.assertTrue(weapons[reward.itemId].isCutCardSlots)
                    card = saved.props.weaponCutCards[reward.itemId]
                    self.assertEqual(card.cut, reward.cut)
                self.assertEqual(card.expire, self.game.now() + reward.limit)
            else:
                self.assertEqual(getattr(saved.props, R.COUNTERS[kind]), 1)

    def test_activity_when_all_weapons_owned(self):
        rec = profile.avatar_record(self.e)
        rec.avatar_data["systemWeapons"].update({str(i): {"level": 1} for i in treasure._catalog(self.game).weapons})
        prize = treasure._prize(self.game, rec, "activity", 0)
        self.assertIn(prize["type"], (R.DOUBLE_CARD, R.NICK_CARD))

    def test_empty_legacy_armor_is_repaired_once(self):
        self.game.seeds["armor"]["attribute_line_weights"] = [1, 0, 0]
        rec = profile.avatar_record(self.e)
        rec.avatar_data["systemArmors"] = {"3": {}, "7": {"maxItemNum": 2}}
        profile.repair(self.game, rec)
        saved = self.game.avatars.get(8)
        self.assertEqual(len(saved.avatar_data["systemArmors"]["3"]["properties"]), 1)
        self.game.seeds["armor"]["attribute_line_weights"] = [0, 0, 1]
        self.assertEqual(saved.avatar_data["systemArmors"]["7"], {"maxItemNum": 2})
        profile.repair(self.game, saved)
        self.assertEqual(saved.avatar_data["systemArmors"], rec.avatar_data["systemArmors"])

    def test_armor_reply_matches_persistent_attributes(self):
        with patch.object(treasure, "draw_type", return_value="armor"):
            call(self.reg, "reqNewSlots", self.e, 0)
        blob = self.e.client.onNewSlotsResult.call_args.args[2]
        reward = message(COMMON + "RewardList").FromString(blob).rewards[0]
        self.assertEqual(reward.type, R.ARMOR)
        stats = message(COMMON + "SystemArmorExtraData").FromString(reward.extraData)
        self.assertIn(stats.maxItemNum, (1, 2, 3))
        self.assertEqual(len(stats.properties), stats.maxItemNum)
        self.assertEqual(stats, profile.avatar_data_message(self.game.avatars.get(8)).systemArmors[reward.itemId])
        duplicate = R.grant(self.game, self.e, [dict(type=R.ARMOR, itemId=reward.itemId, num=1)])
        self.assertEqual(duplicate.rewards[0].extraData, reward.extraData)
