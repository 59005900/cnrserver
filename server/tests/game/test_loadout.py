import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import _path  # noqa: F401

from cnrserver.game import profile, register_all
from cnrserver.game.context import GameContext, load_seeds
from cnrserver.game.store import AvatarStore
from cnrserver.kbe.dispatch import Registry
from cnrserver.proto import message


class Loadout(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = AvatarStore()
        self.addCleanup(self.store.close)
        game = GameContext(None, self.store, load_seeds(), {"home_event": "sakura_festival_2019"})
        self.registry = Registry()
        register_all(self.registry, game)
        rec = profile.new_avatar(game, 100000, 100000)
        self.game = game
        self.data = rec.avatar_data
        self.entity = SimpleNamespace(type_name="Avatar", data={"avatar": rec}, client=Mock(), props=rec.props)

    async def change(self, method, *args):
        await self.registry.call(self.entity, method, args)
        item_type, blob = self.entity.client.onEquippedListChanged.call_args.args
        self.assertEqual(item_type, 4 if method == "reqEquippedWeapon" else 5)
        equipped = message("riovox.protocol.common.client.EquippedList").FromString(blob)
        return [(item.id, item.isSystem) for item in equipped.equippeds]

    async def test_sakura_offer_is_charged_once(self):
        self.entity.set = self.entity.props.update
        async def buy(index, code):
            await self.registry.call(self.entity, "reqBuySakuraFestival2019Items", [index])
            result, echoed, payload = self.entity.client.onReqBuySakuraFestival2019Items.call_args.args
            self.assertEqual((result, echoed), (code, index))
            return payload

        self.entity.props["gems"] = 229
        await buy(2, -4)
        self.entity.props["gems"] = 500
        await buy(99, 201)
        payload = await buy(2, 200)
        reward, = message("riovox.protocol.common.client.RewardList").FromString(payload).rewards
        self.assertEqual((reward.type, reward.itemId, reward.level), (4, 138, 1))
        await buy(2, -2)
        saved = self.store.get(100000)
        self.assertEqual(saved.props["gems"], 270)
        self.assertEqual(profile.avatar_data_message(saved).systemWeapons[138].grade, 5)

    async def test_real_unequip_then_equip_is_persistent_and_idempotent(self):
        self.data["systemWeapons"]["3"] = {"level": 1}
        self.data["equippeds"]["weapons"]["equippeds"].insert(0, {"id": 3, "isSystem": True})
        method = "reqEquippedWeapon"
        remaining = [(10, True), (9, True), (1, True)]
        for _ in range(2):
            self.assertEqual(await self.change(method, 3, 0, 1), remaining)
        saved = self.store.get(100000)
        self.assertEqual([x.id for x in profile.avatar_data_message(saved).equippeds.weapons.equippeds], [10, 9, 1])
        self.entity.data["avatar"] = saved
        for _ in range(2):
            self.assertEqual(await self.change(method, 3, 1, 1), remaining + [(3, True)])
        self.assertIn("3", self.store.get(100000).avatar_data["systemWeapons"])

    async def test_ownership_capacity_and_last_item(self):
        self.data["systemWeapons"]["3"] = {"level": 1}
        self.data["equippeds"]["weapons"]["equippeds"].insert(0, {"id": 3, "isSystem": True})
        method = "reqEquippedWeapon"
        original = [(3, True), (10, True), (9, True), (1, True)]
        self.data["systemWeapons"]["20"] = {"level": 1}
        self.assertEqual(await self.change(method, 20, 1, 1), original)
        for item_id in (3, 10, 9):
            await self.change(method, item_id, 0, 1)
        for args in ((1, 0, 1), (12, 1, 1), (3, 1, 0), (3, 2, 1), (3, 1, 2)):
            self.assertEqual(await self.change(method, *args), [(1, True)])
        self.data["ugcItems"] = {"1": {"weapons": {"properties": {"3": {}}}}}
        self.assertEqual(await self.change(method, 3, 1, 0), [(1, True), (3, False)])

    async def test_trial_expiry_removes_only_the_trial_slot(self):
        self.game.now = lambda: 100
        self.data["props"]["weaponTryCards"] = {"3": {"level": 1, "expire": "101"}}
        self.assertIn((3, True), await self.change("reqEquippedWeapon", 3, 1, 1))
        self.game.now = lambda: 101
        self.assertEqual(await self.change("reqEquippedWeapon", 3, 1, 1), [(10, True), (9, True), (1, True)])
        self.assertFalse(self.store.get(100000).avatar_data["props"]["weaponTryCards"])

    async def test_stuck_skin_guide_repaired_without_resetting_selection(self):
        self.data["systemSkins"] = [48, 70]
        self.data["records"] = {"3": 2}
        profile.repair(self.game, self.entity.data["avatar"])
        self.assertEqual(self.data["systemSkins"], [48, 70, 49])
        self.assertEqual(self.data["equippeds"]["skins"]["equippeds"][0]["id"], 48)

    async def test_skin_and_texture_are_owned_and_persisted(self):
        self.data["texturePkgs"] = [1, 4]
        for skin_id in (49, 50):
            self.assertEqual(await self.change("reqEquippedSkin", skin_id, 1), [(49, True)])
        for pack_id, code in ((4, 200), (0, -9), (2, -9)):
            await self.registry.call(self.entity, "reqEquippedTexturePkg", [pack_id])
            self.entity.client.onEquippedTexturePkgResult.assert_called_with(code, pack_id)
        saved = profile.avatar_data_message(self.store.get(100000))
        self.assertEqual(saved.equippeds.texturePkgId, 4)
        self.assertEqual(saved.equippeds.skins.equippeds[0].id, 49)
