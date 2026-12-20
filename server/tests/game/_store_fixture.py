import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from zipfile import ZipFile

import _path  # noqa: F401

from cnrserver.game import catalog, profile
from cnrserver.game.context import GameContext, load_seeds
from cnrserver.game.store import AvatarStore
from cnrserver.kbe.dispatch import Registry
from cnrserver.proto import message

C = "riovox.protocol.common.client."


def build_catalog(path: Path) -> None:
    weapons = message(C + "SystemWeapons")()
    for wid, grade, top, wtype in ((10, 2, 5, 7), (11, 4, 5, 5), (12, 1, 1, 1)):
        w = weapons.weapons[wid]
        w.id, w.defaultGrade, w.maxGrade, w.weaponType, w.isShowStore = wid, grade, top, wtype, True
        w.lvInfos[1].price, w.lvInfos[1].purchasedType, w.lvInfos[1].offRate = 1000, 1, 0.5
    ex = weapons.weapons[20]
    ex.id, ex.defaultGrade, ex.maxGrade, ex.exchangeType, ex.debris = 20, 3, 5, 29, 500
    ex.lvInfos[1].price = 1
    skins = message(C + "SystemSkins")()
    s = skins.skins[80]
    s.id, s.isShowStore, s.purchasedType, s.price = 80, True, 2, 100
    wskins = message(C + "SystemWeaponSkins")()
    k = wskins.skins[300]
    k.id, k.weaponId, k.isShowStore, k.purchasedType, k.price, k.offRate, k.debris = 300, 10, True, 1, 3000, 0.5, 20
    armors = message(C + "SystemArmors")()
    for aid, atype in ((1, 1), (5, 5)):
        a = armors.armors[aid]
        a.id, a.armorType, a.purchaseType, a.purchasePrice, a.isShowStore, a.canRinse = aid, atype, 1, 3000, True, True
    cards = message(C + "WeaponInlayCards")()
    for cid, grade in ((1, 1), (2, 2), (3, 3), (4, 4), (5, 5), (6, 6), (7, 6)):
        c = cards.cards[cid]
        c.id, c.grade, c.isSlots, c.weaponTypeLimit, c.purchaseType, c.price = cid, grade, True, 252, 2, 9999
    limited = cards.cards[8]
    limited.id, limited.grade, limited.isSlots, limited.isLimit = 8, 5, True, True
    acards = message(C + "InlayCardArmorMap")()
    ac = acards.cards[1]
    ac.id, ac.purchaseType, ac.price = 1, 2, 50
    moulds = message(C + "AllSystemMoulds")()
    m = moulds.moulds[7]
    m.id, m.purchasedType, m.price, m.offRate = 7, 1, 5000, 0.4
    effects = message(C + "AllWeaponEffect")()
    ef = effects.allEffects[9]
    ef.id, ef.type, ef.purchaseType, ef.price = 9, 2, 2, 30
    pkgs = message(C + "AllTexturePkgs")()
    p = pkgs.pkgs[4]
    p.id, p.purchasedType, p.price, p.isFree, p.isShowStore = 4, 2, 45, True, True
    const = message(C + "ConstDataDefine")(maxWeaponSlotNum=8, modifyNameGemCost=30)
    const.weaponSlotsUnLockLv.extend([0, 0, 0, 0, 15, 40, 70, 100])
    const.weaponSlotsUnLockCoinCost.extend([0, 0, 0, 0, 2000, 4000, 8000, 20000])
    with ZipFile(path, "w") as z:
        for name, msg in (("system_weapon.data", weapons), ("system_skin.data", skins),
                          ("system_weapon_skin.data", wskins), ("system_armor.data", armors),
                          ("weapon_inlay.data", cards), ("armor_inlay.data", acards), ("system_mould.data", moulds),
                          ("weapon_effect.data", effects), ("texture_pkg.data", pkgs), ("const.data", const)):
            z.writestr(name, msg.SerializeToString())


def setup(case, *modules, **props):
    temp = tempfile.TemporaryDirectory()
    case.addCleanup(temp.cleanup)
    path = Path(temp.name) / "config.zip"
    build_catalog(path)
    catalog._load.cache_clear()
    game = GameContext(None, AvatarStore(), load_seeds(), {"catalog_path": path})
    game.now = lambda: 1_000_000
    case.addCleanup(game.avatars.close)
    rec = profile.new_avatar(game, 1, 1)
    values = dict(rec.props, coins=10000, gems=100, giftBoxes=30, level=20)
    values.update(props)
    entity = SimpleNamespace(id=1, props=values, set=values.update, data={"avatar": rec}, client=Mock())
    registry = Registry()
    for mod in modules:
        mod.register(registry, game)
    case.game, case.e, case.rec = game, entity, rec
    case.req = lambda name, *args: registry.methods["Avatar", name](entity, *args)
    case.registry = registry
    return game


def data(case):
    return profile.avatar_data_message(case.game.avatars.get(1))


def last(case, callback):
    return getattr(case.e.client, callback).call_args.args
