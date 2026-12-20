import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import _path  # noqa: F401

from cnrserver.game import profile, shop
from cnrserver.game.context import GameContext, load_seeds
from cnrserver.game.store import AvatarStore
from cnrserver.kbe.dispatch import Registry
from cnrserver.proto import message


class Shop(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "config.zip"
        weapons = message(shop.COMMON + "SystemWeapons")()
        item = weapons.weapons[104]
        item.id, item.defaultGrade, item.isShowStore = 104, 3, True
        item.lvInfos[1].price, item.lvInfos[1].purchasedType = 6000, 1
        skins = message(shop.COMMON + "SystemSkins")()
        skin = skins.skins[80]
        skin.id, skin.isShowStore, skin.purchasedType, skin.price = 80, True, 2, 100
        with ZipFile(path, "w") as archive:
            archive.writestr("system_weapon.data", weapons.SerializeToString())
            archive.writestr("system_skin.data", skins.SerializeToString())
        self.game = GameContext(None, AvatarStore(), load_seeds(), {"catalog_path": path})
        self.addCleanup(self.game.avatars.close)
        rec = profile.new_avatar(self.game, 1, 1)
        props = dict(rec.props, coins=10000, gems=100)
        self.entity = SimpleNamespace(props=props, set=props.update, data={"avatar": rec}, client=Mock())
        registry = Registry()
        shop.register(registry, self.game)
        self.buy = registry.methods["Avatar", "reqBuySystemWeapon"]
        self.skin = registry.methods["Avatar", "reqBuySystemSkin"]

    def test_purchase_replay(self):
        for expected in (200, -2):
            self.buy(self.entity, 104, 1, 0, 0)
            self.entity.client.onBuySystemWeaponResult.assert_called_with(expected, 104, 1)
        saved = self.game.avatars.get(1)
        self.assertEqual(saved.props["coins"], 4000)
        self.assertEqual(profile.avatar_data_message(saved).systemWeapons[104].grade, 3)
        self.skin(self.entity, 80)
        self.entity.client.onBuySystemSkinResult.assert_called_with(200, 80)
        self.assertEqual(self.game.avatars.get(1).props["gems"], 0)
        self.assertIn(80, self.game.avatars.get(1).avatar_data["systemSkins"])

    def test_rejections_do_not_charge(self):
        self.entity.props["coins"] = 5999
        for item, card, code in ((104, 0, -3), (104, 1, -6), (999, 0, 201)):
            self.buy(self.entity, item, 1, card, 0)
            self.entity.client.onBuySystemWeaponResult.assert_called_with(code, item, 1)
        self.assertEqual(self.entity.props["coins"], 5999)
        self.assertNotIn("104", self.entity.data["avatar"].avatar_data["systemWeapons"])
        with self.assertLogs(shop.log, "WARNING"):
            self.assertEqual(shop.load_catalog("missing-catalog.zip"), ({}, {}))
