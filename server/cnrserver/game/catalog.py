from __future__ import annotations

import logging
import struct
from functools import lru_cache
from types import SimpleNamespace
from zipfile import BadZipFile, ZipFile

from google.protobuf import json_format
from google.protobuf.message import DecodeError

from ..proto import message
from .shop import DEFAULT_CONFIG

log = logging.getLogger(__name__)
COMMON = "riovox.protocol.common.client."

WEAPON_EFFECT_FIELDS = {1: "muzzleFlashEffectId", 2: "bulletHoleEffectId", 3: "gunbodyEffectId"}

TABLES = {
    "weapons": ("system_weapon.data", "SystemWeapons", "weapons"),
    "skins": ("system_skin.data", "SystemSkins", "skins"),
    "weapon_skins": ("system_weapon_skin.data", "SystemWeaponSkins", "skins"),
    "armors": ("system_armor.data", "SystemArmors", "armors"),
    "moulds": ("system_mould.data", "AllSystemMoulds", "moulds"),
    "weapon_effects": ("weapon_effect.data", "AllWeaponEffect", "allEffects"),
    "weapon_cards": ("weapon_inlay.data", "WeaponInlayCards", "cards"),
    "armor_cards": ("armor_inlay.data", "InlayCardArmorMap", "cards"),
    "texture_pkgs": ("texture_pkg.data", "AllTexturePkgs", "pkgs"),
}


@lru_cache(maxsize=4)
def _load(path: str) -> SimpleNamespace:
    out = SimpleNamespace(const=message(COMMON + "ConstDataDefine")())
    try:
        with ZipFile(path) as z:
            names = set(z.namelist())
            for attr, (name, wrapper, field) in TABLES.items():
                table = message(COMMON + wrapper)()
                if name in names:
                    table = table.FromString(z.read(name))
                setattr(out, attr, getattr(table, field))
            if "const.data" in names:
                out.const = out.const.FromString(z.read("const.data"))
    except (OSError, BadZipFile, DecodeError) as exc:
        log.warning("client catalogue unavailable (%s): %s", path, exc)
        for attr, (_, wrapper, field) in TABLES.items():
            setattr(out, attr, getattr(message(COMMON + wrapper)(), field))
    return out


def load(game) -> SimpleNamespace:
    return _load(str(game.config.get("catalog_path", DEFAULT_CONFIG)))


class Edit:
    def __init__(self, game, entity):
        from . import profile
        self.game, self.entity, self.profile = game, entity, profile
        self.rec = profile.avatar_record(entity)

    def __enter__(self):
        self.data = self.profile.avatar_data_message(self.rec)
        return self.data

    def __exit__(self, kind, exc, tb):
        if kind is None:
            self.rec.avatar_data = json_format.MessageToDict(self.data)
            self.profile.save(self.game, self.entity)
        return False


class Reject(Exception):
    def __init__(self, code: int):
        super().__init__(code)
        self.code = code


BALANCES = {1: ("coins", -3), 2: ("gems", -4), 3: ("giftBoxes", -5), 10: ("guildCoin", -11)}


def charge(entity, props_type: int, amount: int) -> None:
    if amount <= 0:
        return
    if props_type not in BALANCES:
        raise Reject(-1)
    key, short = BALANCES[props_type]
    if entity.props.get(key, 0) < amount:
        raise Reject(short)
    entity.set(**{key: entity.props[key] - amount})


def _f32(x: float) -> float:
    return struct.unpack("<f", struct.pack("<f", x))[0]


def discounted(price: int, *rates: float) -> int:
    value = _f32(float(price))
    for rate in rates:
        if 0 < rate:
            value = _f32(value * _f32(rate))
    return int(value)


def can_pay(entity, props_type: int, amount: int) -> int:
    if amount <= 0:
        return 0
    if props_type not in BALANCES:
        return -1
    key, short = BALANCES[props_type]
    return 0 if entity.props.get(key, 0) >= amount else short
