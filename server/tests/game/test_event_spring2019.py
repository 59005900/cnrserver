import unittest
from unittest import mock

from _helpers import COMMON, HAVE_CATALOG, call, created, entity, make_game, register, rewards_of
from cnrserver.game import event_spring2019 as sf, profile
from cnrserver.proto import message

DAY = 86400


def pick(entry_id):
    return mock.patch.object(sf, "draw", side_effect=lambda pool: next(p for p in pool if p["id"] == entry_id))


class SpringChest(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self)
        self.e = entity(self.game, 51, gems=1000)
        self.registry = register(self.game, sf)

    def slot(self, use_free, expected=200):
        call(self.registry, "reqSlotSF2019Chest", self.e, use_free)
        args = self.e.client.onReqSlotSF2019Chest.call_args.args
        self.assertEqual(args[0], expected)
        self.assertIsInstance(args[1], int)
        self.assertIn(args[2], (0, 1))
        self.assertTrue(0 <= args[3] < 2 ** 32)
        self.assertIsInstance(args[4], bytes)
        return args

    def test_seed_matches_rate_screen(self):
        pool = self.game.seeds["event_spring2019"]["spring_festival_2019"]["pool"]
        self.assertEqual(len(pool), 16)
        self.assertAlmostEqual(sum(float(p["rate"]) for p in pool), 100.0)
        ids = {(p["reward"]["type"], p["reward"].get("itemId")) for p in pool}
        for expected in [(4, 128), (31, 63), (31, 1072), (23, 12), (16, 127), (4, 83), (4, 84), (4, 85),
                         (16, 58), (16, 59), (16, 60), (16, 61), (16, 62)]:
            self.assertIn(expected, ids)

    def test_login_sync(self):
        created(self.registry, self.e)
        args = self.e.client.onSyncSpringFestival2019.call_args.args
        self.assertEqual(args[:4], (0, 4102444800, 0, 4102444800))
        msg = message(COMMON + "SpringFestival2019").FromString(args[4])
        self.assertEqual((msg.lastFreeSlotDay, list(msg.slotedItems)), (0, []))

    def test_free_draw_once_per_utc_day(self):
        today = self.game.now() // DAY * DAY
        with pick(16):
            code, day, add, item, blob = self.slot(1)
        self.assertEqual((day, add, item), (today, 0, 16))
        self.assertEqual(rewards_of(blob), [(28, 0, 100)])
        self.assertEqual(self.slot(1, -1)[1], today)
        self.game.now.t += DAY
        with pick(14):
            _, day, _, _, blob = self.slot(1)
        self.assertEqual((day, rewards_of(blob)), (today + DAY, [(32, 5, 10)]))
        saved = profile.avatar_data_message(self.game.avatars.get(51))
        self.assertEqual((saved.props.weaponGradeStones, saved.props.weaponGradeCores[5]), (100, 10))

    def test_permanent_item_recorded_then_duplicate(self):
        with pick(3):
            _, _, add, item, blob = self.slot(1)
        self.assertEqual((add, item, rewards_of(blob)), (1, 3, [(31, 1072, 1)]))
        rec = self.game.avatars.get(51)
        self.assertIn(1072, rec.avatar_data["systemWeaponSkins"])
        self.e = entity(self.game, 51)
        created(self.registry, self.e)
        msg = message(COMMON + "SpringFestival2019").FromString(self.e.client.onSyncSpringFestival2019.call_args.args[4])
        self.assertEqual(list(msg.slotedItems), [3])
        self.game.now.t += DAY
        with pick(3):
            _, _, add, item, blob = self.slot(1)
        self.assertEqual((add, item, rewards_of(blob)), (0, 3, [(17, 0, 30)]))

    @unittest.skipUnless(HAVE_CATALOG, "client config.zip not extracted")
    def test_weapon_and_armor(self):
        with pick(1):
            _, _, add, _, blob = self.slot(1)
        self.assertEqual(add, 1)
        self.assertEqual(rewards_of(blob)[0][:2], (4, 128))
        data = profile.avatar_data_message(self.game.avatars.get(51))
        self.assertEqual(data.systemWeapons[128].grade, 5)
        self.game.now.t += DAY
        with pick(1):
            _, _, add, _, blob = self.slot(1)
        self.assertEqual((add, rewards_of(blob)), (0, [(29, 128, 30)]))
        self.game.now.t += DAY
        with pick(9):
            _, _, add, _, blob = self.slot(1)
        self.assertEqual((add, rewards_of(blob)[0][:2]), (1, (16, 58)))
        self.assertIn(58, profile.avatar_data_message(self.game.avatars.get(51)).systemArmors)

    def test_paid_draw_disabled_by_default_and_priced_when_set(self):
        self.slot(0, 201)
        self.assertEqual(self.e.props["gems"], 1000)
        self.game.seeds["event_spring2019"]["spring_festival_2019"]["paid_gems"] = 60
        self.registry = register(self.game, sf)
        with pick(16):
            self.slot(0)
            self.slot(0)
        self.assertEqual(self.e.props["gems"], 880)
        self.e.props["gems"] = 59
        self.slot(0, -4)
        self.assertEqual(self.e.props["gems"], 59)

    def test_closed_window_and_bad_param(self):
        self.slot(2, 201)
        self.game.now.t = 4102444800
        self.slot(1, -12)
        self.assertNotIn("spring_festival_2019", self.game.avatars.get(51).extra)

    def test_config_switch_off(self):
        game = make_game(self, config={"spring_festival_2019": False})
        e = entity(game, 52)
        registry = register(game, sf)
        created(registry, e)
        e.client.onSyncSpringFestival2019.assert_not_called()
        call(registry, "reqSlotSF2019Chest", e, 1)
        self.assertEqual(e.client.onReqSlotSF2019Chest.call_args.args, (-12, 0, 0, 0, b""))


if __name__ == "__main__":
    unittest.main()
