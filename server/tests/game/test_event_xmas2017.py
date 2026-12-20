import unittest

from _helpers import COMMON, call, created, entity, make_game, register, rewards_of
from cnrserver.game import battle, event_xmas2017 as xmas, event_xmas2018, profile, rewards as R
from cnrserver.proto import message

PRICES = {1: 200, 2: 1000, 3: 5000}


def activity(e):
    flag, begin, end, blob = e.client.onServerActivityData.call_args.args
    return (flag, begin, end), message(COMMON + "Xmas2017").FromString(blob)


def christmas_game(test, *args):
    game = make_game(test, *args)
    game.seeds["event_xmas2017"]["event"]["enabled"] = True
    return game


def st(e):
    return xmas.state(profile.avatar_record(e))


class Login(unittest.TestCase):
    def setUp(self):
        self.game = christmas_game(self)
        self.reg = register(self.game, xmas)
        self.e = entity(self.game, 60, coins=0, gems=0)

    def claim(self):
        call(self.reg, "reqGetXmasLoginReward", self.e)
        return self.e.client.onGetXmasLoginRewardResult.call_args.args

    def test_sync_flag_window_and_payload(self):
        created(self.reg, self.e)
        window, data = activity(self.e)
        self.assertEqual(window, (1, 0, 4102444800))
        self.assertEqual((data.loginDays, data.loginRewardGot, data.lastLoginTime), (1, 0, self.game.now()))

    def test_login_days_accumulate_and_rewards_wait(self):
        created(self.reg, self.e)
        created(self.reg, self.e)
        self.assertEqual(st(self.e)["loginDays"], 1)
        self.game.now.t += 86400
        created(self.reg, self.e)
        self.game.now.t += 3 * 86400
        created(self.reg, self.e)
        self.assertEqual(st(self.e)["loginDays"], 3)
        code, blob = self.claim()
        self.assertEqual((code, rewards_of(blob)), (200, [(R.XMAS_CANDY, 0, 200)]))
        code, blob = self.claim()
        self.assertEqual(sorted(rewards_of(blob)), sorted([(R.COIN, 0, 1000), (R.XMAS_CANDY, 0, 200)]))
        self.assertEqual(self.claim()[0], 200)
        self.assertEqual(self.claim(), (-1, b""))
        _, data = activity(self.e)
        self.assertEqual((data.candy, data.loginRewardGot), (700, 3))
        self.assertEqual(self.e.props["coins"], 1000)

    def test_disabled_sends_nothing_and_closes(self):
        self.game.seeds["event_xmas2017"]["event"]["enabled"] = False
        reg = register(self.game, xmas)
        created(reg, self.e)
        self.e.client.onServerActivityData.assert_not_called()
        call(reg, "reqXmasSlots", self.e, 1, 0)
        self.e.client.onXmasSlotsResult.assert_called_with(-12, 1, 0, b"")
        call(reg, "reqGetXmasLoginReward", self.e)
        self.e.client.onGetXmasLoginRewardResult.assert_called_with(-12, b"")


class Machines(unittest.TestCase):
    def setUp(self):
        self.game = christmas_game(self)
        self.reg = register(self.game, xmas)
        self.e = entity(self.game, 61, coins=0, gems=0)

    def spin(self, lv, free=0):
        call(self.reg, "reqXmasSlots", self.e, lv, free)
        return self.e.client.onXmasSlotsResult.call_args.args

    def test_prices_and_insufficient_candy(self):
        for lv, price in PRICES.items():
            with self.subTest(lv=lv):
                st(self.e)["candy"] = price - 1
                self.assertEqual(self.spin(lv), (-1, lv, 0, b""))
                st(self.e)["candy"] = price
                code, echoed, free, blob = self.spin(lv)
                self.assertEqual((code, echoed, free, len(rewards_of(blob))), (200, lv, 0, 1))
                got_candy = sum(n for t, _, n in rewards_of(blob) if t == R.XMAS_CANDY)
                self.assertEqual(st(self.e)["candy"], got_candy)
                _, data = activity(self.e)
                self.assertEqual(data.candy, st(self.e)["candy"])
        self.assertEqual(self.spin(4), (201, 4, 0, b""))

    def test_three_free_primary_spins_a_day(self):
        for _ in range(3):
            self.assertEqual(self.spin(1, 1)[:3], (200, 1, 1))
        self.assertEqual(self.spin(1, 1), (-1, 1, 1, b""))
        self.assertEqual(self.spin(2, 1), (-1, 2, 1, b""))
        self.assertEqual(st(self.e)["dailyWatchAdsTimes"], 3)
        self.game.now.t += 86400
        created(self.reg, self.e)
        self.assertEqual(st(self.e)["dailyWatchAdsTimes"], 0)

    def test_stars_force_a_weapon_or_armor(self):
        machine = next(m for m in self.game.seeds["event_xmas2017"]["machine"] if m["lv"] == 3)
        machine["epic_rate"] = 0
        st(self.e)["candy"] = 5 * 5000
        types = []
        for _ in range(5):
            types.append(rewards_of(self.spin(3)[3])[0][0])
        self.assertTrue(all(t not in (R.WEAPON, R.ARMOR) for t in types[:4]))
        self.assertIn(types[4], (R.WEAPON, R.ARMOR))
        self.assertEqual(st(self.e)["luckyLv3"], 0)
        self.assertEqual(activity(self.e)[1].luckyLv3, 0)

    def test_owned_epics_are_not_drawn_again(self):
        machine = next(m for m in self.game.seeds["event_xmas2017"]["machine"] if m["lv"] == 1)
        machine["epic"] = machine["epic"][:1]
        machine["epic_rate"], machine["pool"] = 1, [{"rate": 0.000001, "reward": {"type": 1, "num": 1}}]
        st(self.e)["candy"] = 400
        self.assertEqual(rewards_of(self.spin(1)[3]), [(R.WEAPON, 71, 1)])
        self.assertEqual(rewards_of(self.spin(1)[3]), [(R.COIN, 0, 1)])
        self.assertIn("71", self.game.avatars.get(61).avatar_data["systemWeapons"])


class Candy(unittest.TestCase):
    def player(self, team):
        return {"team": team, "kill": 3, "death": 1, "assist": 0, "damage": 0, "hurt": 0, "head_shot": 0,
                "combo_kill": 0, "escaped": False, "time": 300, "name": ""}

    def test_battles_pay_candy_equal_to_coins(self):
        game = christmas_game(self)
        register(game, xmas)
        e = entity(game, 62)
        result = {"game_id": 9, "win_team": battle.COP, "rounds": 1, "scores": {battle.COP: 1, battle.ROBBER: 0},
                  "players": {62: self.player(battle.COP), 63: self.player(battle.ROBBER)}}
        rewards = battle.settle(game, result, {62: e})
        self.assertGreater(rewards[62]["coins"], 0)
        self.assertEqual(st(e)["candy"], rewards[62]["coins"])
        offline = game.avatars.get(63)
        if offline is not None:
            self.assertEqual(offline.extra.get("xmas2017", {}).get("candy", 0), rewards[63]["coins"])

    def test_xmas2018_takes_candy_rewards_when_both_run(self):
        game = christmas_game(self, {"home_event": "xmas_2018"})
        register(game, event_xmas2018, xmas)
        e = entity(game, 64)
        R.grant(game, e, [{"type": R.XMAS_CANDY, "num": 30}])
        self.assertEqual((event_xmas2018.state(profile.avatar_record(e))["candy"], st(e)["candy"]), (30, 0))
        game2 = christmas_game(self)
        register(game2, event_xmas2018, xmas)
        e2 = entity(game2, 65)
        R.grant(game2, e2, [{"type": R.XMAS_CANDY, "num": 30}])
        self.assertEqual(st(e2)["candy"], 30)


if __name__ == "__main__":
    unittest.main()
