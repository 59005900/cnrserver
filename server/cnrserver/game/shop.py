import logging
from zipfile import BadZipFile, ZipFile

from google.protobuf.message import DecodeError

from ..proto import message
from . import profile
from .context import ROOT

log = logging.getLogger(__name__)
DEFAULT_CONFIG = ROOT / "game/8.2.0/obb/assets/ConfigData/config.zip"
COMMON = "riovox.protocol.common.client."
OK, PARAM_ERROR, SERVER_ERROR = 200, 201, 202
INVALID, ALREADY_OWNED, CUT_CARD_NOT_EXIST = -1, -2, -6
CURRENCIES = {1: ("coins", -3), 2: ("gems", -4), 10: ("guildCoin", -11)}


def load_catalog(path=DEFAULT_CONFIG):
    try:
        with ZipFile(path) as config:
            weapons = message(COMMON + "SystemWeapons").FromString(config.read("system_weapon.data"))
            skins = message(COMMON + "SystemSkins").FromString(config.read("system_skin.data"))
            return weapons.weapons, skins.skins
    except (OSError, KeyError, BadZipFile, DecodeError) as exc:
        log.warning("Ordinary shop disabled, cannot load %s: %s", path, exc)
        return {}, {}


def _buy(game, entity, table, item_id, level=None, use_cut_card=False):
    if not table:
        return SERVER_ERROR
    item = table.get(item_id)
    if not item or not item_id or item.id != item_id:
        return PARAM_ERROR
    data = profile.avatar_record(entity).avatar_data
    key = str(item_id)
    owned = data.get("systemWeapons", {}).get(key) if level is not None else None
    current = owned.get("level", 0) if owned else 0
    if not current and (not item.isShowStore or item.isLimit or item.activityFlag
                        or item.unLockLv > entity.props["level"]):
        return INVALID
    if level is None:
        if item_id in data.get("systemSkins", []):
            return ALREADY_OWNED
        price = item
        free = item.isFree
    else:
        if current and level <= current:
            return ALREADY_OWNED
        if level <= 0 or level not in item.lvInfos:
            return PARAM_ERROR
        if level != (current + 1 if current else min(item.lvInfos)):
            return INVALID
        price = item.lvInfos[level]
        free = item.isFree and not current

    if price.purchasedType not in CURRENCIES:
        return INVALID
    from .catalog import discounted
    rates = [price.offRate]
    cut_cards = data.get("props", {}).get("weaponCutCards", {})
    if use_cut_card:
        card = cut_cards.get(key)
        if not card or int(card.get("expire", 0)) <= game.now():
            return CUT_CARD_NOT_EXIST
        rates.append(card.get("cut", 0))
    currency, insufficient = CURRENCIES[price.purchasedType]
    cost = 0 if free else discounted(price.price, *rates)
    balance = entity.props[currency]
    if balance < cost:
        return insufficient

    if level is None:
        data.setdefault("systemSkins", []).append(item_id)
    else:
        entry = data.setdefault("systemWeapons", {}).setdefault(key, {"grade": item.defaultGrade})
        entry["level"] = level
        props = data.get("props", {})
        trials = props.get("weaponTryCards", {})
        if key in trials and trials[key].get("level", 0) <= level:
            del trials[key]
        props.get("weaponCutCards", {}).pop(key, None)
    if cost:
        entity.set(**{currency: balance - cost})
    profile.save(game, entity)
    return OK


def register(registry, game):
    from . import tasks

    weapons, skins = load_catalog(game.config.get("catalog_path", DEFAULT_CONFIG))

    @registry.req("Avatar", "reqBuySystemWeapon")
    def buy_weapon(entity, item_id, level, use_cut_card, promotion):
        owned = str(item_id) in profile.avatar_record(entity).avatar_data.get("systemWeapons", {})
        code = INVALID if promotion else _buy(game, entity, weapons, item_id, level, bool(use_cut_card))
        entity.client.onBuySystemWeaponResult(code, item_id, level)
        if code == OK and owned:
            tasks.record(game, entity, "weapon_upgrade")

    @registry.req("Avatar", "reqBuySystemSkin")
    def buy_skin(entity, item_id):
        entity.client.onBuySystemSkinResult(_buy(game, entity, skins, item_id), item_id)
