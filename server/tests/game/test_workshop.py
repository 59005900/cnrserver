import gzip
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from _helpers import COMMON, call, entity, make_game, message, register
from cnrserver.core.storage import SQLiteStorage
from cnrserver.game import contest, custom, mail, loadout, profile, workshop
from cnrserver.http import election
from cnrserver.http.context import HttpContext, answer_oneof
from cnrserver.http.shares import SHARES
from cnrserver.http.ugc import HANDLERS, U


class WorkshopTest(unittest.TestCase):
    def setUp(self):
        self.game = make_game(self)
        self.game.storage = SQLiteStorage()
        self.addCleanup(self.game.storage.close)
        self.ctx = HttpContext(None, self.game.storage, game=self.game)
        self.e = entity(self.game, 1)
        self.game.online.update({1: self.e, 2: entity(self.game, 2)})
        self.registry = register(self.game, custom, loadout)

    def send(self, op, uid=1, **fields):
        req = message(U + "SubRequest")()
        target = getattr(req, op)
        target.CopyFrom(type(target)(**fields))
        result, _ = answer_oneof(req, message(U + "SubResponse"), {**HANDLERS, **SHARES}, uid, self.ctx)
        return getattr(result, op)

    def data(self, uid=1):
        return profile.avatar_data_message(self.game.avatars.get(uid))

    def test_reset_before_activation_and_reload(self):
        added = self.send("addUserFile", type=1)
        self.assertEqual(added.file.index, 1)
        for payload in (b"draft", b"edited"):
            self.assertTrue(self.send("modUserFile", type=1, index=1, content=gzip.compress(payload)).isSuccess)
        for blob in ("0805180c200428083001", "08051808200528053004380140014801"):
            call(self.registry, "reqResetCustomWeaponAttribute", self.e, 1, 1, bytes.fromhex(blob))
            status, index, reply = self.e.client.onResetCustomWeaponAttributeResult.call_args.args
            self.assertEqual((status, index), (200, 1))
            prop = message(COMMON + "WeaponProperty").FromString(reply)
            self.assertEqual(prop.extraData.level, 0)
            self.assertEqual(self.data().ugcItems[1].weapons.properties[1], prop)
        self.assertEqual((prop.powerPoint, prop.arpPoint, prop.resetTime), (8, 1, 0))
        call(self.registry, "reqUpgradeCustomWeaponNew", self.e, 1, 1, 1)
        self.e.client.onUpgradeCustomWeaponNewResult.assert_called_once_with(200, 1, 1)
        call(self.registry, "reqEquippedWeapon", self.e, 1, 1, 0)
        self.assertTrue(any(not it.isSystem for it in self.data().equippeds.weapons.equippeds))
        self.assertTrue(self.send("delUserFile", type=1, index=1).isSuccess)
        self.assertTrue(all(it.isSystem for it in self.data().equippeds.weapons.equippeds))
        self.assertNotIn(1, self.data().ugcItems[1].weapons.properties)

    def test_attribute_save_reset_reopen_and_publish(self):
        self.send("addUserFile", type=1, content=gzip.compress(b"design"))
        for flag, body, resets in (
            (1, "08051808200528053004380140014801", 0),
            (1, "08051806200728083004", 0),
            (0, "08051002", 1),
            (1, "08051003180d200728043001", 1),
        ):
            call(self.registry, "reqResetCustomWeaponAttribute", self.e, 1, flag, bytes.fromhex(body))
            code, index, reply = self.e.client.onResetCustomWeaponAttributeResult.call_args.args
            self.assertEqual((code, index), (200, 1))
            prop = message(COMMON + "WeaponProperty").FromString(reply)
            self.assertEqual(prop.resetTime, resets)
            self.assertEqual(sum(getattr(prop, f) for f in custom.EDITABLE if f.endswith("Point")), 25 * flag)
            self.e = self.game.online[1] = entity(self.game, 1)
            rec = self.e.data["avatar"]
            workshop.backfill(self.game, rec)
            login = message(COMMON + "AvatarData").FromString(profile.avatar_data_message(rec).SerializeToString())
            self.assertEqual(login.ugcItems[1].weapons.properties[1], prop)
        sid = self.send("addOrUpdateShareFile", type=1, index=1, name="Design").shareId
        published = self.send("getShareFile", shareIds=[sid]).files[0]
        self.assertEqual(message(COMMON + "WeaponProperty").FromString(published.property), prop)

    def test_activation_payment_options_and_vip(self):
        for vip, prices in [(False, (7500, 90, 750)), (True, (6750, 81, 675))]:
            self.e.props["subscriptionExpiryTime"] = self.game.now() + int(vip)
            for kind, amount in zip((1, 2, 17), prices):
                with self.subTest(vip=vip, kind=kind):
                    self.e.props.update(coins=10000, gems=1000)
                    rec = self.e.data["avatar"]
                    rec.avatar_data.setdefault("props", {})["weaponDebris"] = 1000
                    initial = message(COMMON + "WeaponProperty")(type=5, powerPoint=13, fireRatePoint=7,
                                                               accuracyPoint=4, clipPoint=1)
                    idx = self.send("addUserFile", type=1, initProperty=initial.SerializeToString()).file.index
                    call(self.registry, "reqUpgradeCustomWeaponNew", self.e, idx, 1, kind)
                    self.e.client.onUpgradeCustomWeaponNewResult.assert_called_with(200, idx, 1)
                    data = self.data()
                    self.assertEqual(data.ugcItems[1].weapons.properties[idx].extraData.level, 1)
                    self.assertEqual(self.e.props["coins"], 10000 - (amount if kind == 1 else 0))
                    self.assertEqual(self.e.props["gems"], 1000 - (amount if kind == 2 else 0))
                    self.assertEqual(data.props.weaponDebris, 1000 - (amount if kind == 17 else 0))

    def test_activation_rejects_missing_debris_and_hidden_payment(self):
        initial = message(COMMON + "WeaponProperty")(type=3, aimRate=4)
        self.e.data["avatar"].avatar_data.setdefault("props", {})["weaponDebris"] = 1000
        idx = self.send("addUserFile", type=1, initProperty=initial.SerializeToString()).file.index
        for kind in (1, 17):
            call(self.registry, "reqUpgradeCustomWeaponNew", self.e, idx, 1, kind)
            self.assertNotEqual(self.e.client.onUpgradeCustomWeaponNewResult.call_args.args[0], 200)
            self.assertEqual(self.data().ugcItems[1].weapons.properties[idx].extraData.level, 0)
            self.assertEqual(self.data().props.weaponDebris, 1000)

    def test_backfill_and_editor_validation(self):
        self.game.storage.put_user_file(1, 1, 1, b"saved", "md5")
        rec = self.e.data["avatar"]
        rec.avatar_data["ugcItems"] = {"1": {"limit": 15}}
        workshop.backfill(self.game, rec)
        self.assertEqual(self.data().ugcItems[1].limit, 15)
        self.assertIn(1, self.data().ugcItems[1].weapons.properties)
        self.assertEqual(self.send("addUserFile", type=1, index=1).errorCode, 6)
        self.assertEqual(self.send("addUserFile", type=1, initProperty=b"\xff").errorCode, 5)
        prop = message(COMMON + "WeaponProperty")(type=5)
        prop.extraData.level = 99
        added = self.send("addUserFile", type=1, initProperty=prop.SerializeToString())
        self.assertEqual(added.file.index, 2)
        self.assertEqual(self.data().ugcItems[1].weapons.properties[2].extraData.level, 0)

    def test_publish_browse_and_copy(self):
        for kind, field in workshop.GROUPS.items():
            raw = gzip.compress(b"content")
            added = self.send("addUserFile", type=kind, content=raw)
            self.assertEqual(added.file.index, 1)
            self.assertIn(1, getattr(self.data().ugcItems[kind], field).properties)
            if kind == 8:
                continue
            sid = self.send("addOrUpdateShareFile", type=kind, index=1, name="Test", versionInfo="First").shareId
            self.assertGreater(sid, 0)
            self.send("modUserFile", type=kind, index=1, content=b"changed")
            self.assertEqual(self.send("batchDownloadShareFiles", shareIds=[sid]).files[sid], raw)
            self.assertEqual(self.send("searchShareFile", type=kind, keyword="test").files[0].id, sid)
            self.assertEqual(self.send("getShareFileRank", userfile=kind, rank=1).files[0].id, sid)
            self.assertEqual(self.send("getShareFileVersionInfo", shareId=sid).versionInfos[0].info, "First")
            copy = self.send("copyShareFile", uid=2, shareId=sid)
            self.assertTrue(copy.file.isDownloaded)
            self.assertEqual(self.send("getUserFile", uid=2, type=kind, fileIndex=1).files[0].creatorId, 1)
            self.assertIn(1, getattr(self.data(2).ugcItems[kind], field).properties)
            shadow = self.send("addShadowFile", type=kind, index=1)
            self.assertEqual(self.send("getShadowFile", shadowId=shadow.shadowId).file.shareId, sid)
            self.assertEqual(self.send("copyShadowFile", uid=2, shadowId=shadow.shadowId).file.index, 2)
            self.assertEqual(self.send("cancelShareFile", type=kind, index=1).errorCode, 0)
            self.assertFalse(self.send("getShareFile", shareIds=[sid]).files)

    def publish_map(self, uid=1):
        index = self.send("addUserFile", uid, type=3, content=b"map").file.index
        sid = self.send("addOrUpdateShareFile", uid, type=3, index=index, name="Island", detail="Arena").shareId
        self.assertGreater(sid, 0)
        return index, sid

    def test_contest_weapon_activation_and_creation_date(self):
        self.send("addUserFile", type=1, content=b"weapon")
        call(self.registry, "reqResetCustomWeaponAttribute", self.e, 1, 1, bytes.fromhex("0805180c200428083001"))
        self.send("addOrUpdateShareFile", type=1, index=1, name="Set", detail="Rifle")
        self.assertEqual(self.send("joinElection", type=1, index=1).errorCode, 3)
        call(self.registry, "reqUpgradeCustomWeaponNew", self.e, 1, 1, 1)
        self.assertEqual(self.send("joinElection", type=1, index=1).electionId, 1)
        self.publish_map()
        self.game.storage.workshop.query("UPDATE user_files SET create_time=1 WHERE type=3")
        self.assertEqual(self.send("joinElection", type=3, index=1).errorCode, 6)

    def test_legacy_contest_migration(self):
        _, sid = self.publish_map()
        db = self.game.storage.workshop
        old = self.send("getShareFile", shareIds=[sid]).files[0]
        old.electionId = old.electionLikeCount = 1
        db.query("UPDATE workshop SET info=? WHERE id=?", old.SerializeToString(), sid)
        db.query("INSERT INTO workshop_actions VALUES(2,'like',?,1)", sid)
        election.migrate(db)
        election.migrate(db)
        likes = self.send("getElectionLikes", 2, shareId=sid)
        self.assertEqual((likes.likeCount, likes.isLiked), (1, True))
        self.game.seeds["contest"]["id"] = 2
        self.assertFalse(self.send("getShareFile", shareIds=[sid]).files[0].electionId)

    def test_contest_entry(self):
        seed = self.game.seeds["contest"]
        index, sid = self.publish_map()
        def join(slot=index):
            return self.send("joinElection", type=3, index=slot).errorCode

        seed["enabled"] = False
        self.assertEqual(join(), 4)
        seed["enabled"] = True
        self.assertEqual(join(99), 1)
        self.assertEqual(join(), 0)
        self.assertEqual(join(), 8)
        self.assertEqual(join(self.publish_map()[0]), 9)
        self.e.props["level"] = 4
        self.assertEqual(self.send("likeElectionItem", shareId=sid).errorCode, 0)
        self.assertTrue(self.send("quitElection", type=3, index=index).isSuccess)
        self.assertEqual(join(), 0)
        self.assertFalse(self.send("getElectionLikes", shareId=sid).isLiked)
        contest.contest_cmd(SimpleNamespace(game=self.game), ["disqualify", str(sid)])
        self.assertEqual(join(), 9)
        seed["id"] += 1
        self.assertEqual(join(), 0)
        self.send("cancelShareFile", type=3, index=index)
        self.assertFalse(contest.standings(self.game, contest.active(self.game)))

    def test_contest_rounds_and_mail(self):
        game = self.game
        game.seeds["contest"]["finalists"] = 1
        info = contest.schedule(game)
        first, second = [self.publish_map(uid)[1] for uid in (1, 2)]
        for uid in (1, 2):
            self.assertEqual(self.send("joinElection", uid, type=3, index=1).electionId, info.id)

        def vote(sid, op="likeElectionItem"):
            return self.send(op, shareId=sid).errorCode

        self.assertEqual(vote(second), 5)
        self.e.props["level"] = 4
        game.now.t = info.officialFilterTime
        self.assertEqual(vote(second), 0)
        self.assertEqual(vote(second), 3)
        self.assertEqual(vote(second, "unlikeElectionItem"), 0)
        self.assertEqual(vote(second), 0)
        page = self.send("getShareFileRank", userfile=3, rank=4, count=1)
        more = self.send("getShareFileRank", userfile=3, rank=4, count=1, cursorId=page.nextCursorId)
        self.assertEqual({page.files[0].id, more.files[0].id}, {first, second})
        report = self.send("complaint", targetId=second, type=2, description="Stolen")
        self.assertTrue(report.isSuccess)
        self.assertIn("Stolen", contest.contest_cmd(SimpleNamespace(game=game), ["reports"])[0])
        game.now.t += 1
        self.assertEqual(vote(first), 4)
        self.assertEqual(self.send("addOrUpdateShareFile", type=3, index=1, name="Changed").errorCode, 1)
        self.assertEqual(self.send("joinElection", type=3, index=1).errorCode, 7)
        game.now.t = info.secondPickTime
        self.assertFalse(self.send("getElectionLikeList").files)
        self.assertEqual(vote(first), 2)
        self.assertEqual(vote(second), 0)
        self.assertEqual(self.send("getElectionLikes", shareId=second).likeCount, 1)
        game.now.t = info.bulletinTime + 1
        self.assertEqual(vote(second, "unlikeElectionItem"), 4)
        self.assertEqual([f.id for f in self.send("getShareFileRank", userfile=3, rank=4).files], [second])
        game.now.t = info.closeTime + 1
        self.assertEqual(vote(second), 1)
        contest.settle(game)
        game.storage.workshop.query("UPDATE contest_calendar SET settled=0")
        contest.settle(game)
        inbox = mail.store(game).inbox(2, game.now())
        self.assertEqual(len(inbox), 1)
        self.assertEqual([a["type"] for a in inbox[0].attachments], [35, 4, 3])
        self.assertEqual(inbox[0].attachments[1]["itemId"], 132)
        self.assertEqual(len(mail.claim(game, 2, inbox[0]).rewards), 3)
        self.assertIsNone(mail.claim(game, 2, inbox[0]))

    def test_contest_schedule_survives_restart(self):
        game = self.game
        loop = Mock()
        info = contest.schedule(game)
        contest.start_timer(game, loop)()
        game.now.t += 60
        del game._contest_seed
        self.assertEqual(contest.schedule(game), info)
        stop = contest.start_timer(game, loop)
        self.assertEqual(len(mail.store(game).inbox(1, game.now())), 1)
        game.now.t = info.officialFilterTime + 1
        loop.call_later.call_args.args[1]()
        self.assertIn("Review", mail.store(game).inbox(1, game.now())[0].title)
        stop()
        loop.call_later.return_value.cancel.assert_called()
        game.seeds["contest"]["times"]["second_pick_time"] = 1
        with self.assertRaises(ValueError):
            contest.schedule(game)

    def test_suit_and_social(self):
        ids = []
        for kind in (1, 2, 7):
            self.send("addUserFile", type=kind, content=b"data")
            ids.append(self.send("addOrUpdateShareFile", type=kind, index=1, name="Set").shareId)
        result = self.send("makeSuit", shareIds=ids, name="All", detail="Outfit")
        self.assertTrue(result.isSuccess)
        self.assertEqual(set(self.send("buySuit", uid=2, suitId=result.file.shareId).items), set(ids))
        self.assertTrue(self.send("rateShareFile", uid=2, shareId=ids[0], score=5).isSuccess)
        self.assertEqual(self.send("addUserFollow", uid=2, type=2, followId=1).errorCode, 0)
        self.assertEqual(self.send("getUserFollow", uid=2, type=2, isFindAll=True).follows[0].followId, 1)
        self.assertEqual(self.send("getUserRank", rankType=1).infos[0].follows, 1)
        self.assertEqual(self.send("joinElection", type=8, index=result.file.index).electionId, 1)
        self.game.online[2].props["level"] = 4
        self.assertEqual(self.send("likeElectionItem", uid=2, shareId=result.file.shareId).errorCode, 0)
        self.assertEqual(self.send("getElectionLikeList", uid=2).files[0].id, result.file.shareId)
        self.assertTrue(self.send("cancelShareFile", type=1, index=1).isSuitDropped)
        self.assertFalse(self.send("getShareFile", shareIds=[result.file.shareId]).files)

    def test_skin_and_armor_activation(self):
        self.send("addUserFile", type=2)
        call(self.registry, "reqActiveCustomSkinNew", self.e, 1, 1)
        self.e.client.onActiveCustomSkinNewResult.assert_called_once_with(200, 1)
        prop = message(COMMON + "ArmorProperty")(type=2, level=4)
        self.send("addUserFile", type=7, initProperty=prop.SerializeToString())
        self.assertEqual(self.data().ugcItems[7].armors.properties[1].level, 0)
        call(self.registry, "reqActiveCustomArmorNew", self.e, 1, 2)
        armor = self.data().ugcItems[7].armors.properties[1]
        self.assertEqual((armor.type, armor.level), (2, 1))
        self.assertEqual(self.data().ugcItems[2].skins.properties[1].level, 1)

    def test_login_backfill_gives_every_type_an_entry(self):
        rec = self.game.avatars.get(1)
        rec.avatar_data["ugcItems"] = {"2": {"limit": 10, "nextId": 2, "skins": {"properties": {"1": {}}}}}
        workshop.backfill(self.game, rec)
        items = self.data().ugcItems
        self.assertEqual(set(items), set(workshop.GROUPS))
        self.assertEqual({k: items[k].limit for k in (1, 2, 3, 7, 8, 9)}, {1: 0, 2: 10, 3: 0, 7: 10, 8: 10, 9: 0})
        self.assertEqual(items[3].WhichOneof("Items"), "maps")
        self.assertEqual(list(items[2].skins.properties), [1])

    def test_vip_can_fill_the_slots_its_client_shows(self):
        self.e.props["subscriptionExpiryTime"] = self.game.now() + 3600
        for i in range(12):
            self.assertEqual(self.send("addUserFile", type=3).errorCode, 0, i)
        self.e.props["subscriptionExpiryTime"] = 0
        self.assertEqual(self.send("addUserFile", type=3).errorCode, 2)

    def test_free_prefab_counts_cover_both_prefab_types(self):
        infos = self.send("getFreePrefabs", type=9).infos
        self.assertEqual([(i.type, i.freeCount > 0) for i in infos], [(9, True)])
        self.assertEqual({i.type for i in self.send("getFreePrefabs").infos}, {9, 10})
        self.assertTrue(self.send("watchAdsForFreePrefab", type=10).isSuccess)

    def test_debris_activation(self):
        from cnrserver.game.catalog import Edit
        self.send("addUserFile", type=2)
        self.send("addUserFile", type=2)
        cape = message(COMMON + "ArmorProperty")(type=5)
        self.send("addUserFile", type=7, initProperty=cape.SerializeToString())
        with Edit(self.game, self.e) as data:
            data.props.skinDebris, data.props.armorDebris = 250, 399
        call(self.registry, "reqActiveCustomSkinNew", self.e, 1, 19)
        self.e.client.onActiveCustomSkinNewResult.assert_called_with(200, 1)
        call(self.registry, "reqActiveCustomSkinNew", self.e, 2, 19)
        self.e.client.onActiveCustomSkinNewResult.assert_called_with(-11, 2)
        call(self.registry, "reqActiveCustomArmorNew", self.e, 1, 18)
        self.assertEqual(self.e.client.onActiveCustomArmorNewResult.call_args.args[:2], (-11, 1))
        with Edit(self.game, self.e) as data:
            data.props.armorDebris = 400
        call(self.registry, "reqActiveCustomArmorNew", self.e, 1, 18)
        self.assertEqual(self.e.client.onActiveCustomArmorNewResult.call_args.args[:2], (200, 1))
        data = self.data()
        self.assertEqual((data.props.skinDebris, data.props.armorDebris), (50, 0))
        self.assertEqual([data.ugcItems[2].skins.properties[i].level for i in (1, 2)], [1, 0])
        self.assertEqual(data.ugcItems[7].armors.properties[1].level, 1)

    def test_custom_user_and_guild_icons(self):
        from cnrserver.game import legion
        from cnrserver.http.ugc import _shown_icon
        self.assertTrue(self.send("setUserIcon", iconId=3).isSuccess)
        self.e.client.onAvatarIconUpdate.assert_called_with(1, 3, "")
        self.assertFalse(self.send("setUserIcon", iconId=-1).isSuccess)
        self.send("addUserFile", type=5, content=gzip.compress(b"face"))
        self.assertTrue(self.send("setUserIcon", iconId=-1).isSuccess)
        md5 = self.e.props["icon"]
        self.e.client.onAvatarIconUpdate.assert_called_with(1, -1, md5)
        self.assertEqual(_shown_icon(self.ctx, 5, 1), b"face")
        self.assertIsNone(_shown_icon(self.ctx, 5, 2))
        reg = register(self.game, legion)
        self.e.props.update(level=30, gems=10000, coins=100000)
        call(reg, "reqCreateGuild", self.e, "icons", "hi")
        gid = legion.guild_id(self.game, legion.member_of(self.game, 1))
        self.send("addUserFile", type=6, content=gzip.compress(b"flag"))
        self.assertFalse(self.send("setGuildIcon", uid=2, guildId=gid, iconId=4).isSuccess)
        self.assertFalse(self.send("setGuildIcon", guildId=gid, iconId=-2).isSuccess)
        self.assertTrue(self.send("setGuildIcon", guildId=gid, iconId=-1).isSuccess)
        info = legion.info(self.game, legion.member_of(self.game, 1))
        self.assertEqual(info["iconId"], -1)
        note = message(COMMON + "ServerNotifyList").FromString(self.e.client.onServerNotifyList.call_args.args[0])
        self.assertEqual(note.list[0].guild.guildId, gid)
        self.assertEqual((note.list[0].guild.guildIconChanged.iconId, note.list[0].guild.guildIconChanged.iconMD5),
                         (-1, info["icon"]))
        self.assertEqual(_shown_icon(self.ctx, 6, gid), b"flag")

    def test_weapon_preview_and_backfill(self):
        import hashlib
        from cnrserver.http import shares
        png = shares.PNG + b"gun"
        weapon = message(COMMON + "UGCWeaponFile")(model=b"model", preview=png).SerializeToString()
        self.send("addUserFile", type=1, content=gzip.compress(weapon))
        sid = self.send("addOrUpdateShareFile", type=1, index=1, name="Gun").shareId
        db = self.game.storage.workshop

        def check(expected):
            row = db.single("SELECT info,preview FROM workshop WHERE id=?", sid)
            self.assertEqual(row["preview"], expected)
            self.assertEqual(shares.read(row).previewMd5, hashlib.md5(expected).hexdigest())

        check(png)
        db.query("UPDATE workshop SET preview=x'' WHERE id=?", sid)
        shares.backfill_previews(db)
        check(png)
        self.send("addOrUpdateShareFile", type=1, index=1, name="Gun", screenShot=b"override")
        shares.backfill_previews(db)
        check(b"override")
        self.assertEqual(shares.embedded_preview(1, weapon), png)
        self.assertEqual(shares.embedded_preview(1, weapon[:-1]), b"")

    def test_skin_share_uses_its_texture_as_thumbnail(self):
        import hashlib
        from cnrserver.http import shares
        png = shares.PNG + b"\x00\x00\x00\rIHDR" + bytes(20)
        skin = gzip.compress(b"\x0a\x00\x12" + bytes([len(png)]) + png)
        self.send("addUserFile", type=2, content=skin)
        sid = self.send("addOrUpdateShareFile", type=2, index=1, name="s").shareId
        row = self.game.storage.workshop.single("SELECT info,preview FROM workshop WHERE id=?", sid)
        self.assertEqual(row["preview"], png)
        self.assertEqual(shares.read(row).previewMd5, hashlib.md5(png).hexdigest())
        self.game.storage.workshop.query("UPDATE workshop SET preview=x'' WHERE id=?", sid)
        shares.backfill_previews(self.game.storage.workshop)
        row = self.game.storage.workshop.single("SELECT info,preview FROM workshop WHERE id=?", sid)
        self.assertEqual((row["preview"], shares.read(row).previewMd5), (png, hashlib.md5(png).hexdigest()))
        self.assertEqual(shares.embedded_preview(2, gzip.compress(b"\x0a\x02hi")), b"")


class ArmorLinesTest(unittest.TestCase):
    def test_defence_is_always_the_first_line(self):
        import random
        from cnrserver.game import armor
        pool = make_game(self).seeds["armor"]["pool"]
        rng = random.Random(7)
        for count in (1, 2, 3) * 50:
            lines = armor.roll_lines(pool, count, rng=rng)
            self.assertEqual(len(lines), count)
            self.assertEqual(lines[0].itemType, armor.DEFENSE)
            self.assertTrue(all(l.itemType != armor.DEFENSE for l in lines[1:]))
        rifle = message(COMMON + "ArmorPropertyItem")(itemType=1, weaponType=2, value=3)
        fixed = armor.roll_lines(pool, 2, keep={0: rifle}, rng=rng)
        self.assertEqual(fixed[0].itemType, armor.DEFENSE)
