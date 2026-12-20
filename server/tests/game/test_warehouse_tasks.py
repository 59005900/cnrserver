import unittest
from types import SimpleNamespace
from unittest.mock import patch

from _store_fixture import setup
from cnrserver.game import armor, arsenal, custom, shop, tasks


class WarehouseTasks(unittest.TestCase):
    def setUp(self):
        setup(self, armor, arsenal, custom)
        self.game.task_catalog = ({tid: SimpleNamespace(type=tasks.ROOKIE, style=tasks.ORDER)
                                   for tid in (10101, 10201, 10202, 10302, 10602)}, {})

    def stage(self, stage):
        self.rec.extra["rookie"] = {"start": tasks.today(self.game), "stage": stage, "list": {}}
        tasks.ensure_day(self.game, self.e)

    def progress(self, tid):
        return self.game.avatars.get(1).extra["rookie"]["list"][str(tid)][1]

    def test_only_owned_level_up_counts(self):
        self.stage(2)
        weapons, skins = shop.load_catalog(self.game.config["catalog_path"])
        weapons[10].lvInfos[2].CopyFrom(weapons[10].lvInfos[1])
        with patch.object(shop, "load_catalog", return_value=(weapons, skins)):
            shop.register(self.registry, self.game)
        self.rec.avatar_data["systemWeapons"].pop("10", None)
        for level in (1, 1, 2, 2):
            self.req("reqBuySystemWeapon", 10, level, 0, 0)
        self.assertEqual(self.progress(10201), 1)
        self.e.client.onTaskUpdate.assert_called_once()

    def test_reforge_counts_once_even_if_discarded(self):
        self.stage(2)
        self.req("reqBuySystemArmor", 1)
        self.req("reqReforgeArmor", 1, 1, 0, [99])
        self.req("reqReforgeArmor", 1, 1, 0, [])
        self.req("reqReplaceArmorReforge", 1, 1, 0)
        self.assertEqual(self.progress(10202), 1)

    def test_grade_above_b(self):
        self.stage(6)
        self.rec.avatar_data["systemWeapons"]["10"] = {"level": 1, "grade": 2}
        self.rec.avatar_data.setdefault("props", {}).update(weaponGradeStones=2000, weaponGradeCores={"4": 100})
        self.req("reqUpgradeWeaponGrade", 1, 10)
        self.e.client.onTaskUpdate.assert_not_called()
        self.req("reqUpgradeWeaponGrade", 1, 10)
        self.assertEqual(self.progress(10602), 1)

    def test_custom_skin_activation(self):
        self.stage(3)
        self.rec.avatar_data["ugcItems"] = {"2": {"skins": {"properties": {"42": {"level": 0}}}}}
        for _ in range(2):
            self.req("reqActiveCustomSkinNew", 42, 1)
        self.assertEqual(self.progress(10302), 1)

    def test_existing_ownership_when_stage_opens(self):
        self.rec.extra["friends"] = [42]
        self.rec.avatar_data["systemWeapons"]["10"] = {"level": 1, "grade": 4}
        for stage, tid in ((1, 10101), (6, 10602)):
            self.stage(stage)
            dc = tasks.daily_content(self.game, self.e)
            self.assertEqual({t.taskId: t.curNum for t in dc.tasks.list}[tid], 1)

    def test_free_reforge_limit_survives_daily_refresh(self):
        self.stage(2)
        self.req("reqBuySystemArmor", 1)
        self.req("reqReforgeArmor", 1, 1, 1, [])
        self.assertEqual(tasks.daily_content(self.game, self.e).dailyLimit[9], 1)
        self.game.now = lambda: 1_086_400
        tasks.ensure_day(self.game, self.e)
        self.assertEqual(tasks.daily_content(self.game, self.e).dailyLimit[9], 0)
