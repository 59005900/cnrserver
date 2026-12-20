import unittest

from _helpers import COMMON, HAVE_CATALOG, call, created, entity, make_game, register, rewards_of
from cnrserver.game import arsenal, event_easter2019 as easter, event_xmas2018 as xmas, events, profile
from cnrserver.game import rewards as R, tasks
from cnrserver.proto import message

ON = {"home_event": "xmas_2018"}
UINT32 = 0xFFFFFFFF


def specials(e):
    args = e.client.onSyncXmas2018Specials.call_args.args
    return args[:2], message(COMMON + "Xmas2018Specials").FromString(args[2])


def candy(e):
    return xmas.state(profile.avatar_record(e))["candy"]


def set_candy(e, n):
    xmas.state(profile.avatar_record(e))["candy"] = n


class HomeSlot(unittest.TestCase):
    def login(self, config=None, seed=None):
        game = make_game(self, config)
        if seed is not None:
            game.seeds["events"]["home_event"] = seed
        reg = register(game, events, easter, xmas)
        e = entity(game, 40)
        created(reg, e)
        names = ("onSyncSakuraFestival2019", "onSyncEaster2019Specials", "onSyncXmas2018Specials")
        for name in names:
            getattr(e.client, name).assert_called_once()
        return {name for name in names if getattr(e.client, name).call_args.args[1] > 0}

    def test_default_is_easter_only(self):
        self.assertEqual(events.home_event(make_game(self)), "easter_2019")
        self.assertEqual(self.login(), {"onSyncEaster2019Specials"})

    def test_exactly_one_event_syncs(self):
        expected = {"sakura_festival_2019": "onSyncSakuraFestival2019", "easter_2019": "onSyncEaster2019Specials",
                    "xmas_2018": "onSyncXmas2018Specials"}
        for selected, callback in expected.items():
            with self.subTest(selected=selected):
                self.assertEqual(self.login({"home_event": selected}), {callback})
                self.assertEqual(self.login(seed=selected), {callback})

    def test_config_overrides_seed_and_unknown_or_empty_means_none(self):
        self.assertEqual(self.login({"home_event": "easter_2019"}, seed="xmas_2018"), {"onSyncEaster2019Specials"})
        self.assertEqual(self.login({"home_event": ""}), set())
        self.assertEqual(self.login({"home_event": "xmas_2017"}), set())

    def test_unselected_sakura_shop_is_closed(self):
        game = make_game(self, ON)
        reg = register(game, events)
        e = entity(game, 41, gems=1000)
        call(reg, "reqBuySakuraFestival2019Items", e, 3)
        e.client.onReqBuySakuraFestival2019Items.assert_called_with(-12, 3, b"")


class Window(unittest.TestCase):
    def test_sync_payload(self):
        game = make_game(self, ON)
        reg = register(game, xmas)
        e = entity(game, 42)
        xmas.state(profile.avatar_record(e)).update(candy=77, sloted=[3, 5])
        created(reg, e)
        window, data = specials(e)
        self.assertEqual(window, (0, 4102444800))
        self.assertTrue(all(0 <= t <= UINT32 for t in window))
        self.assertEqual((data.candy, list(data.slotedItems), data.iceSpecialEndTime, data.lastFreeSlotDay),
                         (77, [3, 5], 0, 0))

    def test_closed_when_not_selected(self):
        game = make_game(self)
        reg = register(game, xmas)
        e = entity(game, 43)
        set_candy(e, 5000)
        created(reg, e)
        e.client.onSyncXmas2018Specials.assert_called_once_with(0, 0, b"")
        call(reg, "reqSlot2018XmasChest", e)
        e.client.onReqSlot2018XmasChest.assert_called_with(-12, 5000, 0, b"")
        call(reg, "reqExchange2018XmasCandyForWeaponSkin", e, 1)
        e.client.onReqExchange2018XmasCandyForWeaponSkin.assert_called_with(-12, 1, 5000, 0)
        self.assertEqual(candy(e), 5000)


class Chest(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self, ON)
        self.reg = register(self.game, xmas, arsenal)
        self.e = entity(self.game, 44)

    def slot(self):
        call(self.reg, "reqSlot2018XmasChest", self.e)
        return self.e.client.onReqSlot2018XmasChest.call_args.args

    def test_twelve_draws_never_repeat_and_price_rises(self):
        set_candy(self.e, 7200)
        seen = []
        for n in range(12):
            code, left, item, blob = self.slot()
            self.assertEqual(code, 200)
            self.assertEqual(left, 7200 - sum(50 + 100 * k for k in range(n + 1)))
            self.assertNotIn(item, seen)
            self.assertEqual(len(rewards_of(blob)), 1)
            seen.append(item)
        self.assertEqual(sorted(seen), list(range(12)))
        self.assertEqual(candy(self.e), 0)
        self.assertEqual(self.slot(), (-1, 0, 0, b""))
        rec = self.game.avatars.get(44)
        self.assertEqual(rec.avatar_data["props"]["systemWeaponDebris"]["124"], 500)
        self.assertTrue({"122", "123", "124", "125", "126"} <= set(rec.avatar_data["systemArmors"]))

    def test_not_enough_candy(self):
        set_candy(self.e, 49)
        self.assertEqual(self.slot(), (-1, 49, 0, b""))
        self.assertEqual(candy(self.e), 49)


class Exchange(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self, ON)
        self.reg = register(self.game, xmas)
        self.e = entity(self.game, 45)

    def exchange(self, index):
        call(self.reg, "reqExchange2018XmasCandyForWeaponSkin", self.e, index)
        return self.e.client.onReqExchange2018XmasCandyForWeaponSkin.call_args.args

    def test_carnival_skins(self):
        set_candy(self.e, 1300)
        self.assertEqual(self.exchange(0), (200, 0, 700, 1044))
        self.assertEqual(self.exchange(0), (-2, 0, 700, 1044))
        self.assertEqual(self.exchange(2), (200, 2, 100, 104))
        self.assertEqual(self.exchange(3), (-1, 3, 100, 24))
        self.assertEqual(self.exchange(4), (201, 4, 100, 0))
        data = profile.avatar_data_message(self.game.avatars.get(45))
        self.assertTrue({1044, 104} <= set(data.systemWeaponSkins))


@unittest.skipUnless(HAVE_CATALOG, "needs game/8.2.0 (scripts/extract_8_2_0.py)")
class TasksAndVip(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self, ON)
        self.reg = register(self.game, tasks, easter, xmas)
        self.e = entity(self.game, 46, gems=0)
        created(self.reg, self.e)

    def daily_ids(self):
        dc = message(COMMON + "DailyContent").FromString(self.e.client.onDailyContent.call_args.args[0])
        return {t.taskId for t in dc.tasks.list}

    def claim(self, task_id):
        call(self.reg, "reqReceiveTaskReward", self.e, task_id)
        return self.e.client.onReceiveTaskRewardResult.call_args.args

    def test_tasks_pay_candy_not_eggs(self):
        self.assertTrue({20, 21, 22} <= self.daily_ids())
        tasks.record_match(self.game, self.e, "zombie_single", won=True, kills=60)
        code, _, blob = self.claim(21)
        self.assertEqual((code, rewards_of(blob)), (200, [(R.XMAS_CANDY, 0, 50)]))
        code, _, blob = self.claim(22)
        self.assertEqual((code, rewards_of(blob)), (200, [(R.XMAS_CANDY, 0, 25)]))
        self.assertEqual(candy(self.e), 75)
        self.assertEqual(self.game.avatars.get(46).extra.get("easter2019", {}).get("eggs", 0), 0)
        self.assertEqual(self.claim(20)[0], -1)

    def test_free_vip_with_gift_and_daily_reward(self):
        self.game.seeds["event_xmas2018"]["vip"]["free"] = True
        e = entity(self.game, 47, gems=0)
        self.e = e
        created(self.reg, e)
        _, data = specials(e)
        self.assertEqual(data.iceSpecialEndTime, self.game.now() + 30 * 86400)
        self.assertLess(data.iceSpecialEndTime, 2**31)
        gift = rewards_of(e.client.notifyReceiveReward.call_args.args[0])
        self.assertEqual(gift, [(4, 123, 1), (23, 11, 1), (2, 0, 330)])
        self.assertEqual(e.props["gems"], 330)
        code, _, blob = self.claim(20)
        self.assertEqual((code, rewards_of(blob)),
                         (200, [(28, 0, 100), (18, 0, 10), (19, 0, 10), (17, 0, 10), (27, 0, 200), (8, 0, 2)]))
        e.client.reset_mock()
        created(self.reg, e)
        e.client.notifyReceiveReward.assert_not_called()


if __name__ == "__main__":
    unittest.main()
