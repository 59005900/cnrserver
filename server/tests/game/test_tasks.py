import unittest
from unittest.mock import patch

from _helpers import COMMON, HAVE_CATALOG, call, created, entity, make_game, register, rewards_of

from cnrserver.game import rewards as R, tasks
from cnrserver.proto import message


def daily(e):
    return message(COMMON + "DailyContent").FromString(e.client.onDailyContent.call_args.args[0])


def task_map(dc):
    return {t.taskId: t for t in dc.tasks.list}


@unittest.skipUnless(HAVE_CATALOG, "needs game/8.2.0 (scripts/extract_8_2_0.py)")
class Tasks(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self)
        self.reg = register(self.game, tasks)
        self.e = entity(self.game, 11)
        created(self.reg, self.e)

    def test_login_daily_content(self):
        dc = daily(self.e)
        got = task_map(dc)
        catalog, _ = tasks.catalog(self.game)
        self.assertIn(1, got)
        self.assertIn(19, got)
        self.assertEqual([t for t in got if 10001 <= t <= 10003], [10001, 10002, 10003])
        self.assertNotIn(13, got)
        groups = [catalog[t].randomType for t in got if catalog[t].type == tasks.DAILY]
        self.assertCountEqual(groups, {t.randomType for i, t in catalog.items() if t.type == tasks.DAILY and i != 13})
        self.assertEqual(dc.createTime, self.game.now() // 86400 * 86400)

    def test_online_task_pays_login_reward_then_gift_box(self):
        call(self.reg, "reqReceiveTaskReward", self.e, 1)
        code, tid, blob = self.e.client.onReceiveTaskRewardResult.call_args.args
        self.assertEqual((code, rewards_of(blob)), (200, [(R.COIN, 0, 50)]))
        update = message(COMMON + "TaskList").FromString(self.e.client.onTaskUpdate.call_args.args[0])
        self.assertEqual((update.list[0].taskId, update.list[0].level, update.list[0].gettedIndex), (1, 1, 0))
        call(self.reg, "reqReceiveTaskReward", self.e, 1)
        self.assertEqual(self.e.client.onReceiveTaskRewardResult.call_args.args[0], -1)
        self.game.now.t += 7200
        boxes = self.e.props["giftBoxes"]
        for _ in range(3):
            call(self.reg, "reqReceiveTaskReward", self.e, 1)
            self.assertEqual(self.e.client.onReceiveTaskRewardResult.call_args.args[0], 200)
        self.assertEqual(self.e.props["giftBoxes"], boxes + 1)
        state = self.game.avatars.get(11).extra["tasks"]["list"]["1"]
        self.assertEqual((state[0], state[2]), (3, 1))

    def test_record_progress_and_claim(self):
        got = task_map(daily(self.e))
        kill = next(t for t in got if t in (2,))
        goal = tasks.catalog(self.game)[0][kill].levels[got[kill].level].goal
        tasks.record(self.game, self.e, "kill", goal - 1)
        call(self.reg, "reqReceiveTaskReward", self.e, kill)
        self.assertEqual(self.e.client.onReceiveTaskRewardResult.call_args.args[0], -1)
        tasks.record(self.game, self.e, "kill", 5)
        update = message(COMMON + "TaskList").FromString(self.e.client.onTaskUpdate.call_args.args[0])
        self.assertEqual(update.list[0].curNum, goal)
        exp = self.e.props["exp"]
        call(self.reg, "reqReceiveTaskReward", self.e, kill)
        self.assertEqual(self.e.client.onReceiveTaskRewardResult.call_args.args[0], 200)
        self.assertGreater(self.e.props["exp"], exp)
        call(self.reg, "reqReceiveTaskReward", self.e, kill)
        self.assertEqual(self.e.client.onReceiveTaskRewardResult.call_args.args[0], -1)

    def test_new_day_rerolls(self):
        call(self.reg, "reqReceiveTaskReward", self.e, 1)
        self.game.now.t += 86400
        self.e.client.reset_mock()
        tasks.record(self.game, self.e, "kill", 1)
        dc = daily(self.e)
        self.assertEqual(task_map(dc)[1].level, 0)
        self.assertEqual(dc.createTime, self.game.now() // 86400 * 86400)

    def test_match_saves_combined_progress_once(self):
        store = self.game.avatars
        with patch.object(store, "save", wraps=store.save) as save:
            tasks.record_match(self.game, self.e, "team", won=True, kills=4, headshots=2)
            save.assert_called_once()
        rec = store.get(11)
        self.assertEqual(rec.extra["rookie"]["list"]["10002"][1], 1)
        counts = rec.avatar_data["achievements"]["achievements"]
        self.assertEqual((counts["2"], counts["3"], counts["6"]), (4, 2, 1))

    def test_rookie_stage_advances_next_day(self):
        tasks.record(self.game, self.e, "win:zombie_single")
        tasks.record(self.game, self.e, "match:team")
        self.e.props["level"] = 3
        for tid in (10001, 10002, 10003):
            call(self.reg, "reqReceiveTaskReward", self.e, tid)
            self.assertEqual(self.e.client.onReceiveTaskRewardResult.call_args.args[0], 200, tid)
        self.game.now.t += 86400
        self.e.client.reset_mock()
        tasks.record(self.game, self.e, "noop")
        self.assertIn(10101, task_map(daily(self.e)))

    def test_late_final_claim_pushes_next_stage(self):
        tasks.record(self.game, self.e, "win:zombie_single")
        tasks.record(self.game, self.e, "match:team")
        self.e.props["level"] = 3
        self.game.now.t += 86400
        for tid in (10001, 10002):
            call(self.reg, "reqReceiveTaskReward", self.e, tid)
        self.e.client.reset_mock()
        call(self.reg, "reqReceiveTaskReward", self.e, 10003)
        self.assertIn(10101, task_map(daily(self.e)))
        self.assertNotIn(10003, task_map(daily(self.e)))
        self.e.client.onTaskUpdate.assert_not_called()

    def test_achievement_claim(self):
        tasks.record(self.game, self.e, "kill", 120)
        self.e.client.onAchievementUpdate.assert_called_with(2, 120)
        call(self.reg, "reqReceiveAchievementReward", self.e, 2)
        code, aid, lv, blob = self.e.client.onReceiveAchievementRewardResult.call_args.args
        self.assertEqual((code, aid, lv, rewards_of(blob)), (200, 2, 1, [(R.COIN, 0, 100)]))
        call(self.reg, "reqReceiveAchievementReward", self.e, 2)
        self.assertEqual(self.e.client.onReceiveAchievementRewardResult.call_args.args[0], -1)
        self.e.props["level"] = 3
        call(self.reg, "reqReceiveAchievementReward", self.e, 1)
        self.assertEqual(self.e.client.onReceiveAchievementRewardResult.call_args.args[:3], (200, 1, 1))
        saved = self.game.avatars.get(11).avatar_data["achievements"]
        self.assertEqual((saved["achievements"]["2"], saved["recordGots"]["2"]), (120, 1))
