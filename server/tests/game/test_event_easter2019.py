import unittest

from _helpers import COMMON, HAVE_CATALOG, call, created, entity, make_game, register, rewards_of
from cnrserver.game import arsenal, event_easter2019 as easter, events, modes_abyss, profile, rewards as R, tasks
from cnrserver.game import treasure
from cnrserver.proto import message

ON = {"home_event": "easter_2019"}
CHEST = {0: (29, 130, 200), 1: (29, 130, 150), 2: (29, 130, 100), 3: (29, 130, 50), 4: (16, 128, 1),
         5: (16, 129, 1), 6: (16, 130, 1), 7: (16, 131, 1), 8: (32, 4, 100), 9: (28, 0, 1000), 10: (16, 132, 1),
         11: (1, 0, 1000)}


def specials(e):
    args = e.client.onSyncEaster2019Specials.call_args.args
    return args[:4], message(COMMON + "Easter2019Specials").FromString(args[4])


def eggs(e):
    return easter.state(profile.avatar_record(e))["eggs"]


def set_eggs(e, n):
    easter.state(profile.avatar_record(e))["eggs"] = n


class Window(unittest.TestCase):
    def test_off_while_sakura_holds_the_home_slot(self):
        game = make_game(self, {"home_event": "sakura_festival_2019"})
        reg = register(game, events, easter)
        e = entity(game, 5)
        created(reg, e)
        e.client.onSyncSakuraFestival2019.assert_called_once_with(0, 4102444800, 0, 4102444800)
        e.client.onSyncEaster2019Specials.assert_called_once_with(0, 0, 0, 0, b"")
        call(reg, "reqSlot2019EasterChest", e)
        e.client.onReqSlot2019EasterChest.assert_called_with(-12, 0, 0, b"")
        call(reg, "reqExchange2019EasterEggs", e, 2)
        e.client.onReqExchange2019EasterEggs.assert_called_with(-12, 2, 0, b"")

    def test_runs_when_selected_and_sakura_is_closed(self):
        for how in ("config", "seed"):
            with self.subTest(how=how):
                game = make_game(self, ON if how == "config" else None)
                if how == "seed":
                    game.seeds["events"]["home_event"] = "easter_2019"
                reg = register(game, events, easter)
                e = entity(game, 6)
                created(reg, e)
                window, data = specials(e)
                self.assertEqual(window, (0, 4102444800, 0, 4102444800))
                self.assertTrue(all(0 <= t <= 0xFFFFFFFF for t in window))
                e.client.onSyncSakuraFestival2019.assert_called_once_with(0, 0, 0, 0)

    def test_off_when_another_or_no_event_is_selected(self):
        for selected in ("xmas_2018", "", "no_such_event"):
            with self.subTest(selected=selected):
                game = make_game(self, {"home_event": selected})
                reg = register(game, events, easter)
                e = entity(game, 7)
                created(reg, e)
                e.client.onSyncEaster2019Specials.assert_called_once_with(0, 0, 0, 0, b"")
                e.client.onSyncSakuraFestival2019.assert_called_once_with(0, 0, 0, 0)


class Chest(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self, ON)
        self.game.seeds["event_easter2019"]["vip"]["free"] = False
        self.reg = register(self.game, easter, arsenal)
        self.e = entity(self.game, 9)

    def slot(self):
        call(self.reg, "reqSlot2019EasterChest", self.e)
        return self.e.client.onReqSlot2019EasterChest.call_args.args

    def test_rates_match_the_rate_screen(self):
        items = {i["id"]: i for i in self.game.seeds["event_easter2019"]["chest"]["items"]}
        self.assertEqual(sum(items[i]["weight"] for i in (0, 1, 2, 3)), 18)
        self.assertEqual([items[i]["weight"] for i in (4, 5, 6, 7, 10, 8, 9, 11)], [6, 6, 6, 6, 2, 10, 20, 26])
        self.assertEqual(sum(i["weight"] for i in items.values()), 100)
        self.assertEqual({i: tuple(items[i]["reward"].get(k, 0) for k in ("type", "itemId", "num")) for i in items},
                         CHEST)

    def test_twelve_unique_draws_with_rising_price(self):
        self.assertEqual(self.slot(), (-1, 0, 0, b""))
        set_eggs(self.e, 7200)
        seen = []
        for n in range(12):
            code, left, item, blob = self.slot()
            self.assertEqual(code, 200)
            self.assertNotIn(item, seen)
            seen.append(item)
            self.assertEqual(rewards_of(blob), [CHEST[item]])
            self.assertEqual(left, 7200 - sum(50 + 100 * k for k in range(n + 1)))
        self.assertEqual((sorted(seen), eggs(self.e)), (list(range(12)), 0))
        set_eggs(self.e, 5000)
        self.assertEqual(self.slot(), (-1, 5000, 0, b""))
        rec = self.game.avatars.get(9)
        self.assertEqual(sorted(rec.extra["easter2019"]["sloted"]), list(range(12)))
        data = profile.avatar_data_message(rec)
        self.assertEqual(data.props.systemWeaponDebris[130], 500)
        self.assertTrue(all(a in data.systemArmors for a in range(128, 133)))
        call(self.reg, "reqExchangeSystemWeapon", self.e, 130)
        self.e.client.onReqExchangeSystemWeapon.assert_called_with(200, 130)

    def test_not_enough_eggs_keeps_balance(self):
        set_eggs(self.e, 49)
        self.assertEqual(self.slot(), (-1, 49, 0, b""))
        self.assertEqual(eggs(self.e), 49)


class Exchange(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self, ON)
        self.game.seeds["event_easter2019"]["vip"]["free"] = False
        self.reg = register(self.game, easter)
        self.e = entity(self.game, 10)

    def exchange(self, index):
        call(self.reg, "reqExchange2019EasterEggs", self.e, index)
        return self.e.client.onReqExchange2019EasterEggs.call_args.args

    def test_skin_card_effect(self):
        set_eggs(self.e, 3000)
        code, index, left, blob = self.exchange(0)
        self.assertEqual((code, index, left, rewards_of(blob)), (200, 0, 2400, [(31, 865, 1)]))
        self.assertEqual(self.exchange(0), (-2, 0, 2400, b""))
        self.assertEqual(self.exchange(4)[:3], (200, 4, 1200))
        self.assertEqual(self.exchange(6)[:3], (200, 6, 600))
        self.assertEqual(self.exchange(6)[:3], (200, 6, 0))
        self.assertEqual(self.exchange(5), (-1, 5, 0, b""))
        self.assertEqual(self.exchange(7), (201, 7, 0, b""))
        data = profile.avatar_data_message(self.game.avatars.get(10))
        self.assertIn(865, data.systemWeaponSkins)
        self.assertEqual((data.props.armorInlayCards[2], data.props.weaponEffects[206]), (1, 2))


@unittest.skipUnless(HAVE_CATALOG, "needs game/8.2.0 (scripts/extract_8_2_0.py)")
class TasksAndVip(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self, ON)
        self.reg = register(self.game, tasks, easter, treasure, modes_abyss)
        self.e = entity(self.game, 12, giftBoxes=0, gems=0)
        created(self.reg, self.e)

    def daily_ids(self):
        dc = message(COMMON + "DailyContent").FromString(self.e.client.onDailyContent.call_args.args[0])
        return {t.taskId for t in dc.tasks.list}

    def claim(self, task_id):
        call(self.reg, "reqReceiveTaskReward", self.e, task_id)
        return self.e.client.onReceiveTaskRewardResult.call_args.args

    def test_vip_granted_once_with_gift(self):
        (_, data) = specials(self.e)
        self.assertEqual(data.vipEndTime, self.game.now() + 15 * 86400)
        self.assertLess(data.vipEndTime, 2**31)
        gift = rewards_of(self.e.client.notifyReceiveReward.call_args.args[0])
        self.assertEqual(gift, [(4, 131, 1), (23, 13, 1), (2, 0, 165)])
        self.assertEqual(self.e.props["gems"], 165)
        self.game.now.t += 16 * 86400
        self.e.client.reset_mock()
        created(self.reg, self.e)
        self.e.client.notifyReceiveReward.assert_not_called()
        self.assertEqual(specials(self.e)[1].vipEndTime, data.vipEndTime)

    def test_event_tasks_listed_and_eggs_earned(self):
        self.assertTrue({20, 21, 22} <= self.daily_ids())
        tasks.record_match(self.game, self.e, "zombie_single", won=True, kills=60)
        code, tid, blob = self.claim(21)
        self.assertEqual((code, rewards_of(blob)), (200, [(R.EASTER_EGG, 0, 50)]))
        self.assertEqual(self.claim(22)[0], 200)
        self.assertEqual(eggs(self.e), 75)
        self.assertEqual(self.claim(22)[0], -1)
        self.assertEqual(self.claim(21)[0], -1)
        code, _, blob = self.claim(20)
        self.assertEqual((code, rewards_of(blob)), (200, [(28, 0, 100), (27, 0, 200), (8, 0, 10)]))
        self.assertEqual(self.game.avatars.get(12).extra["easter2019"]["eggs"], 75)
        self.game.now.t += 86400
        self.e.client.reset_mock()
        call(self.reg, "reqReceiveTaskReward", self.e, 21)
        self.assertTrue({20, 21, 22} <= self.daily_ids())
        self.assertEqual(self.e.client.onReceiveTaskRewardResult.call_args.args[0], -1)

    def test_vip_task_needs_vip(self):
        easter.state(profile.avatar_record(self.e))["vip_end"] = 0
        self.assertEqual(self.claim(20)[0], -1)

    def test_free_primary_chest_draw_once_a_day(self):
        call(self.reg, "reqNewSlots", self.e, 0)
        code, free, blob, index, nxt = self.e.client.onNewSlotsResult.call_args.args
        self.assertEqual((code, free), (200, 0))
        self.assertEqual(self.e.props["giftBoxes"], 0)
        self.assertEqual(specials_day(self.e), self.game.now() // 86400 * 86400)
        call(self.reg, "reqNewSlots", self.e, 0)
        self.e.client.onNewSlotsResult.assert_called_with(-5, 0, b"", 0, b"")

    def test_six_free_zombie_lucky_cards(self):
        rec = profile.avatar_record(self.e)
        tasks.add_limit(self.game, self.e, 15, 3)
        rec.extra["abyss_run"] = {"id": "77", "players": 1, "won": True, "draws": 0}
        call(self.reg, "reqAbyssSlot", self.e, "77", 0)
        self.assertEqual(self.e.client.onReqAbyssSlot.call_args.args[0], 200)
        easter.state(rec)["vip_end"] = 0
        rec.extra["abyss_run"] = {"id": "78", "players": 1, "won": True, "draws": 0}
        call(self.reg, "reqAbyssSlot", self.e, "78", 0)
        self.assertEqual(self.e.client.onReqAbyssSlot.call_args.args[0], 201)


def specials_day(e):
    return easter.state(profile.avatar_record(e))["free_slot_day"]


if __name__ == "__main__":
    unittest.main()
