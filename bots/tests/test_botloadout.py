import gzip
import math
import random
import struct
import unittest

import _path  # noqa: F401

from cnrbots import botloadout as B
from cnrserver.photon.protocol16 import Byte, Short

try:
    from cnrserver.proto import message
    _P = "riovox.protocol.photon.client."
    message(_P + "PhotonWeaponSyncData")
except Exception:
    message = None


def _have_catalog():
    return B._catalog() is not None


class Mix(unittest.TestCase):
    def setUp(self):
        self.cfg = B.load_config()

    def test_parse_mix(self):
        self.assertEqual(B.parse_mix("easy=2, hard=1"), {"easy": 2.0, "hard": 1.0})
        self.assertEqual(B.parse_mix("elite"), {"elite": 1.0})
        self.assertEqual(B.parse_mix(""), {})
        for bad in ("insane=1", "easy=-1", "easy=x"):
            with self.assertRaises(ValueError):
                B.parse_mix(bad)

    def test_pick_tier(self):
        rng = random.Random(1)
        self.assertEqual(B.pick_tier(self.cfg, rng, fixed="Hard"), "hard")
        with self.assertRaises(ValueError):
            B.pick_tier(self.cfg, rng, fixed="godlike")
        self.assertEqual({B.pick_tier(self.cfg, rng, mix="elite=1") for _ in range(20)}, {"elite"})
        seen = [B.pick_tier(self.cfg, rng, mix="easy=3,hard=1") for _ in range(400)]
        self.assertEqual(set(seen), {"easy", "hard"})
        self.assertGreater(seen.count("easy"), seen.count("hard"))
        self.assertEqual(B.pick_tier(self.cfg, rng, mix={"easy": 0}), self.cfg["default_tier"])
        self.assertTrue({B.pick_tier(self.cfg, rng) for _ in range(200)} <= set(B.TIERS))


class Loadouts(unittest.TestCase):
    def setUp(self):
        self.cfg = B.load_config()

    def check_common(self, lo, tier):
        lv = self.cfg["tiers"][tier]["level"]
        self.assertTrue(lv[0] <= lo.level <= lv[1])
        self.assertIn(lo.skin, self.cfg["tiers"][tier]["skins"])
        self.assertTrue(lo.weapons)
        self.assertEqual(len({w.id for w in lo.weapons}), len(lo.weapons))
        self.assertLessEqual(len(lo.weapons), B._slots_for_level(B._catalog(), lo.level))
        for w in lo.weapons:
            self.assertLessEqual(len(w.cards), B.INLAY_SLOTS.get(w.grade, 0))
            self.assertNotIn(w.id, self.cfg["exclude_weapons"])
            self.assertLess(w.id, 1000)
        types = [a.type for a in lo.armour]
        self.assertEqual(len(types), len(set(types)))
        for a in lo.armour:
            pairs = [(p, wt) for p, wt, _ in a.attrs]
            self.assertEqual(len(pairs), len(set(pairs)))

    def test_every_tier_with_and_without_catalog(self):
        for cat in (..., None):
            for tier in B.TIERS:
                for seed in range(15):
                    lo = B.build_loadout(tier, random.Random(seed), self.cfg, catalog=cat)
                    self.assertEqual(lo.tier, tier)
                    self.check_common(lo, tier)
                    for i in range(len(lo.weapons)):
                        st = B.stats(lo, i)
                        self.assertGreater(st.power, 0)
                        self.assertGreater(st.shot_interval, 0)

    def test_elite_is_perfect(self):
        pool = {(r[0], r[1]): r[3] for r in self.cfg["armor_pool"]}
        for cat in (..., None):
            for seed in range(25):
                lo = B.build_loadout("elite", random.Random(seed), self.cfg, catalog=cat)
                guns = [w for w in lo.weapons if w.type != B.MELEE]
                self.assertTrue(guns and all(w.type in (B.RIFLE, B.SMG) for w in guns))
                self.assertGreaterEqual(sum(w.type == B.RIFLE for w in guns), 1)
                self.assertGreaterEqual(sum(w.type == B.SMG for w in guns), 1)
                cards = B._cards(B._catalog() if cat is ... else None)
                for w in lo.weapons:
                    self.assertEqual(w.grade, 5)
                    self.assertEqual(len(w.cards), B.INLAY_SLOTS[5])
                    self.assertTrue(all(cards[c][1] == 5 for c in w.cards))
                    self.assertEqual(len({cards[c][0] for c in w.cards}), len(w.cards))
                    if w.type in (B.RIFLE, B.SMG):
                        strike = B.SHORT if w.role in ("close", "indoor") else B.LONG
                        self.assertEqual({cards[c][0] for c in w.cards}, {strike, B.BATTER})
                if cat is ...:
                    self.assertTrue({"close", "long", "indoor"} <= {w.role for w in guns})
                if cat is ...:
                    for w in guns:
                        self.assertEqual(w.level, 7)
                self.assertEqual(sorted(a.type for a in lo.armour), [1, 2, 3, 4, 5])
                for a in lo.armour:
                    self.assertEqual(len(a.attrs), 3)
                    for p, wt, v in a.attrs:
                        self.assertEqual(v, pool[(p, wt)])
                        self.assertIn(wt, (0, B.RIFLE, B.SMG))
                self.assertTrue(any(a.cards for a in lo.armour))
                self.assertEqual(B.armor_value(lo), 120)
                self.assertGreater(lo.skill.accuracy, 0.5)
                self.assertEqual(lo.skill.tactics, 1.0)

    def test_easy_is_weak(self):
        for seed in range(20):
            lo = B.build_loadout("easy", random.Random(seed), self.cfg)
            self.assertTrue(all(w.grade <= 2 for w in lo.weapons))
            self.assertLessEqual(len(lo.armour), 1)
            self.assertTrue(all(len(a.attrs) == 1 for a in lo.armour))
            self.assertFalse(any(a.cards for a in lo.armour))

    def test_tiers_get_stronger(self):
        def avg_power(tier):
            vals = []
            for seed in range(20):
                lo = B.build_loadout(tier, random.Random(seed), self.cfg)
                vals += [B.stats(lo, w).power for w in lo.weapons if w.type in (B.RIFLE, B.SMG)]
            return sum(vals) / len(vals)
        powers = [avg_power(t) for t in B.TIERS]
        self.assertEqual(powers, sorted(powers))
        lv = [self.cfg["tiers"][t]["level"] for t in B.TIERS]
        self.assertEqual(lv, sorted(lv))

    @unittest.skipUnless(_have_catalog(), "config.zip not extracted")
    def test_catalog_ids_are_real(self):
        cat = B._catalog()
        for tier in B.TIERS:
            for seed in range(10):
                lo = B.build_loadout(tier, random.Random(seed), self.cfg)
                self.assertIn(lo.skin, cat.skins)
                for w in lo.weapons:
                    row = cat.weapons[w.id]
                    self.assertEqual(row.weaponType, w.type)
                    self.assertIn(w.level, row.lvInfos)
                    self.assertTrue(row.defaultGrade <= w.grade <= max(row.maxGrade, row.defaultGrade))
                    if w.skin:
                        self.assertEqual(cat.weapon_skins[w.skin].weaponId, w.id)
                    for c in w.cards:
                        card = cat.weapon_cards[c]
                        self.assertFalse(card.isLimit)
                        self.assertTrue(card.weaponTypeLimit & (1 << w.type))
                for a in lo.armour:
                    self.assertEqual(cat.armors[a.id].armorType, a.type)
                    self.assertFalse(cat.armors[a.id].isLimit)
                    for c in a.cards:
                        self.assertFalse(cat.armor_cards[c].isLimit)


class Formulas(unittest.TestCase):
    def weapon(self, **points):
        base = {"power": 40, "fire_rate": 100, "accuracy": 80, "clip": 40, "range": 43, "reload": 44, "arp": 74,
                "move": 220}
        base.update(points)
        return B.WeaponPick(104, "HK416", B.RIFLE, 7, 3, points=base)

    def loadout(self, weapons, armour=()):
        return B.Loadout("hard", 50, 1, list(weapons), list(armour), B.Skill())

    def test_grade_addition(self):
        self.assertEqual(B.grade_power(B.RIFLE, 5, 3), 2 + 3)
        self.assertEqual(B.grade_power(B.RIFLE, 5, 2), 1 + 2 + 3)
        self.assertEqual(B.grade_power(B.SHOTGUN, 5, 2), 30)
        self.assertEqual(B.grade_power(B.RIFLE, 3, 3), 0)

    def test_stats(self):
        w = self.weapon()
        w.grade = 5
        w.default_grade = 3
        w.card_values = {B.LONG: 320, B.BATTER: 320}
        arm = [B.ArmorPiece(1, 1, [(B.POWER, B.RIFLE, 4), (B.POWER, 0, 4), (B.POWER, B.SMG, 4)]),
               B.ArmorPiece(2, 3, [(B.FIRE_RATE, B.RIFLE, 6), (B.CLIP, B.RIFLE, 9), (B.SPECIAL_1, 0, 3)])]
        st = B.stats(self.loadout([w], arm), 0)
        self.assertEqual(st.power, 40 + 5 + 4 + 4)
        self.assertEqual(st.clip, 49)
        self.assertAlmostEqual(st.shot_interval, 8 / (106 - 20))
        self.assertAlmostEqual(st.reload_seconds, math.exp(44 * -0.03) * 5 + 0.3)
        self.assertAlmostEqual(st.spread_degrees, math.exp((80 - 40) * -0.034) * 4)
        self.assertAlmostEqual(st.valid_range, math.exp(43 * -0.081))
        self.assertAlmostEqual(st.near_distance, 0.5 * 43)
        self.assertAlmostEqual(st.long_range, 0.32)
        self.assertAlmostEqual(st.double_hit, 0.32)
        self.assertEqual(st.arp, 74)

    def test_shot_damage(self):
        st = B.stats(self.loadout([self.weapon()]), 0)
        rng = random.Random(0)
        falloff = 1 - 0.0788 * 30 * st.valid_range
        self.assertEqual(B.shot_damage(st, 30, "body", rng=rng).damage, int(40 * falloff))
        self.assertEqual(B.shot_damage(st, 30, "head", rng=rng).damage, int(4 * 40 * falloff))
        self.assertEqual(B.shot_damage(st, 30, "foot", rng=rng).damage, int(40 * falloff * 0.5))
        st.long_range, st.near_range, st.double_hit = 0.32, 0.1, 0.32
        self.assertEqual(B.shot_damage(st, 30, "body", rng=rng, bullet_count=2).damage,
                         int(40 * falloff * (1 + 0.32 + 0.32)))
        self.assertEqual(B.shot_damage(st, 5, "body", rng=rng).damage,
                         int(40 * (1 - 0.0788 * 5 * st.valid_range) * 1.1))

    def test_incoming(self):
        lo = self.loadout([self.weapon()], [B.ArmorPiece(1, 2, [(B.DEFENSE, 0, 10)]),
                                            B.ArmorPiece(2, 5, [(B.DEFENSE, 0, 10)])])
        self.assertEqual(B.armor_value(lo), 120)
        r = B.incoming(lo, 40, 70, B.RIFLE)
        self.assertAlmostEqual(r.reduction, 50 * 0.005)
        self.assertEqual(r.damage, int(40 * 0.75))
        self.assertEqual(r.armor, 120 - int(40 * 0.25 * 0.5))
        self.assertEqual(B.incoming(lo, 40, 200).damage, 40)
        self.assertEqual(B.incoming(lo, 40, 70, ignore_armor=True).damage, 40)
        self.assertEqual(B.incoming(lo, 0.2, 70).damage, 1)
        self.assertEqual(B.incoming(lo, 500, 0, hp=30).damage, 30)
        self.assertAlmostEqual(B.incoming(lo, 100, 0, armor=1000).reduction, 0.8)
        weak = B.incoming(lo, 40, 70, weakness=0.3, hp=40)
        self.assertTrue(weak.weak_strike)
        self.assertEqual(weak.damage, int(40 * 0.75 * 1.3))
        lo.weapons[0].card_values = {B.AGILE: 100}
        self.assertEqual(B.incoming(lo, 40, 70, shooting=True).damage, int(40 * 0.75 * 0.9))


class Wire(unittest.TestCase):
    def setUp(self):
        self.cfg = B.load_config()
        self.lo = B.build_loadout("elite", random.Random(7), self.cfg)

    def test_instantiate_data(self):
        data = B.instantiate_data(self.lo)
        self.assertEqual(len(data), 6)
        self.assertEqual(data[0], f"Skin_{self.lo.skin}")
        self.assertIsNone(data[1])
        self.assertIsInstance(data[2], bytes)
        self.assertEqual(data[3:5], [0, 1])
        self.assertIsInstance(data[5], bytes)

    def test_player_props(self):
        p = B.player_props(self.lo, "Bot", 2, name_key=Byte(255))
        self.assertEqual(p["a"], self.lo.level)
        self.assertIsInstance(p["d"], Byte)
        self.assertEqual(p["d"], 0)
        self.assertEqual(p["z"], B.armor_value(self.lo))
        self.assertIs(type(p["z"]), int)
        self.assertEqual(p["x"], 2)
        self.assertIsInstance(p["9"], Short)
        self.assertEqual(p[Byte(255)], "Bot")

    @unittest.skipUnless(message, "protobuf descriptors unavailable")
    def test_weapon_sync_parses(self):
        msg = message(_P + "PhotonWeaponSyncData").FromString(B.weapon_sync(self.lo))
        self.assertEqual(len(msg.items), len(self.lo.weapons))
        for item, w in zip(msg.items, self.lo.weapons):
            self.assertEqual((item.id, item.level, item.isSystem), (w.id, w.level, True))
            x = item.property.extraData
            self.assertEqual((x.grade, x.level, list(x.inlayCards), x.skinId), (w.grade, w.level, w.cards, w.skin))

    @unittest.skipUnless(message, "protobuf descriptors unavailable")
    def test_armor_sync_parses(self):
        msg = message(_P + "ArmorSyncData").FromString(B.armor_sync(self.lo))
        lines = [(p.itemType, p.weaponType, p.value) for p in msg.properties]
        want = [l for a in self.lo.armour for l in a.attrs + [(B.SPECIAL_1, 0, c) for c in a.cards]]
        self.assertEqual(lines, want)
        self.assertEqual({k: (v.id, v.isSystem) for k, v in msg.equippeds.equippeds.items()},
                         {a.type: (a.id, True) for a in self.lo.armour})
        self.assertEqual(dict(msg.armorHides), {t: False for t in B.ARMOR_TYPES})

    def test_damage(self):
        from cnrbots.bots import pb_fields
        p = B.damage_payload(self.lo, 0, 10.0, "head", rng=random.Random(1))
        self.assertTrue(p["headshot"])
        self.assertEqual(p["weapon_level"], self.lo.weapons[0].level)
        w = self.lo.weapons[0]
        buf = B.encode_damage(5, p["damage"], w, B.stats(self.lo, w), headshot=True, ignore_armor=True)
        f = dict(pb_fields(buf))
        self.assertEqual((f[1], f[2], bytes(f[3]).decode(), f[4], f[5], f[6], f[10]),
                         (5, p["damage"], w.kill_icon, w.type, w.level, 1, 1))
        self.assertEqual(p["weapon_name"], w.kill_icon)


class ArmorModel(unittest.TestCase):
    CLIENT_EMPTY = bytes.fromhex("010000000100000000")

    def test_merge_bytes_layout(self):
        raw = gzip.decompress(B.merge_bytes([b"\x00"]))
        self.assertEqual(raw, self.CLIENT_EMPTY)
        parts = [b"\x02\x00\x03", b"abc", b""]
        raw = gzip.decompress(B.merge_bytes(parts))
        self.assertEqual(raw[:16], struct.pack("<4i", 3, 3, 3, 0))
        self.assertEqual(B.split_bytes(B.merge_bytes(parts)), parts)

    def test_no_armour_is_answered_like_a_client(self):
        lo = B.build_loadout("easy", random.Random(1), catalog=None)
        lo.armour = []
        self.assertEqual(gzip.decompress(B.armor_model_data(lo)), self.CLIENT_EMPTY)

    @unittest.skipUnless(B._armor_zip().is_file(), "needs the obb armor.zip (game/8.2.0/obb/assets/ConfigData)")
    def test_full_set_parts_in_client_order(self):
        lo = B.build_loadout("elite", random.Random(2))
        parts = B.split_bytes(B.armor_model_data(lo))
        header = parts[0]
        self.assertEqual(header[0], len(header) - 1)
        self.assertEqual(header[0], len(parts) - 1)
        order = [p for _, ids in B.ARMOR_PARTS for p in ids]
        self.assertEqual(list(header[1:]), [p for p in order if p in header[1:]])
        self.assertTrue(all(B.voxel_count(p) > 0 for p in parts[1:]))


if __name__ == "__main__":
    unittest.main()
