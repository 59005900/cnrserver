from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass

from . import COMMANDS, INFO_LINES, CommandError, Console, Player, arg, avatar_id, command, integer, options, when
from ..game import catalog, profile, rewards as R

GRADES = {"d": 1, "c": 2, "b": 3, "a": 4, "s": 5, "ss": 6}


@dataclass(frozen=True)
class Kind:
    name: str
    type: int
    table: str | None = None
    needs_id: bool = False
    stack: bool = True
    grades: bool = False


KINDS = {k.name: k for k in [
    Kind("coins", R.COIN), Kind("gems", R.GEM), Kind("giftboxes", R.GIFT_BOX), Kind("guildcoin", R.GUILD_COIN),
    Kind("exp", R.EXP), Kind("vip", R.VIP_DAY),
    Kind("weapon", R.WEAPON, "weapons", True, False),
    Kind("armor", R.ARMOR, "armors", True, False),
    Kind("skin", R.SKIN, "skins", True, False),
    Kind("weaponskin", R.WEAPON_SKIN, "weapon_skins", True, False),
    Kind("texture", R.TEXTURE_PKG, "texture_pkgs", True, False),
    Kind("mould", R.WEAPON_MOULD, "moulds", True, False),
    Kind("mapblock", R.MAP_BLOCK, None, True, False),
    Kind("effect", R.WEAPON_EFFECT, "weapon_effects", True),
    Kind("armoreffect", R.ARMOR_EFFECT, None, True),
    Kind("card", R.WEAPON_INLAY_CARD, "weapon_cards", True),
    Kind("armorcard", R.ARMOR_INLAY_CARD, "armor_cards", True),
    Kind("trycard", R.WEAPON_TRY_CARD, "weapons", True),
    Kind("debris", R.SYSTEM_WEAPON_DEBRIS, "weapons", True),
    Kind("weaponskindebris", R.WEAPON_SKIN_DEBRIS, "weapon_skins", True),
    Kind("cores", R.GRADE_CORE, None, True, grades=True),
    Kind("components", R.WEAPON_COMPONENT, None, True, grades=True),
    Kind("weapondebris", R.WEAPON_DEBRIS), Kind("armordebris", R.ARMOR_DEBRIS), Kind("skindebris", R.SKIN_DEBRIS),
    Kind("inlaydebris", R.WEAPON_INLAY_DEBRIS), Kind("stones", R.GRADE_STONE),
    Kind("doublecards", R.DOUBLE_CARD), Kind("nickcards", R.NICK_CARD),
]}
KIND_ALIASES = {
    "coin": "coins", "gem": "gems", "giftbox": "giftboxes", "box": "giftboxes", "boxes": "giftboxes",
    "gift": "giftboxes", "gifts": "giftboxes", "guildcoins": "guildcoin", "xp": "exp", "vipdays": "vip",
    "weapons": "weapon", "gun": "weapon", "armors": "armor", "skins": "skin", "weaponskins": "weaponskin",
    "texturepack": "texture", "texturepacks": "texture", "texturepkg": "texture", "textures": "texture",
    "pack": "texture", "moulds": "mould", "mold": "mould", "molds": "mould", "mapblocks": "mapblock",
    "effects": "effect", "weaponeffect": "effect", "weaponeffects": "effect", "armoreffects": "armoreffect",
    "cards": "card", "weaponcard": "card", "weaponcards": "card", "inlaycard": "card", "inlaycards": "card",
    "enchant": "card", "armorcards": "armorcard", "trycards": "trycard", "weapondebris_": "debris",
    "systemweapondebris": "debris", "wdebris": "debris", "core": "cores", "component": "components",
    "stone": "stones", "gradestones": "stones", "doublecard": "doublecards", "nickcard": "nickcards",
    "namecard": "nickcards", "namecards": "nickcards", "genericweapondebris": "weapondebris",
}


def kind_of(text: str) -> Kind:
    key = text.lower().replace("-", "").replace("_", "")
    key = KIND_ALIASES.get(key, key)
    if key not in KINDS:
        raise CommandError(f"unknown item kind {text!r}; one of: {', '.join(KINDS)}")
    return KINDS[key]


def resolve(con: Console, kind: Kind, text: str) -> int:
    if kind.grades:
        if text.lower() in GRADES:
            return GRADES[text.lower()]
        return integer(text, "grade")
    if text.isdigit():
        item_id = int(text)
        table = getattr(catalog.load(con.game), kind.table) if kind.table else None
        if table and item_id not in table:
            raise CommandError(f"{kind.name} {item_id} is not in the client tables")
        return item_id
    if not kind.table:
        raise CommandError(f"{kind.name} takes a numeric id")
    hits = find(con, kind, text)
    low = text.lower()
    for exact in ([i for i, names in hits if names[0].lower() == low][:1],
                  [i for i, names in hits if low in (n.lower() for n in names)],
                  [i for i, _ in hits] if len(hits) == 1 else []):
        if len(exact) == 1:
            return exact[0]
    if not hits:
        raise CommandError(f"no {kind.name} named {text!r} (try: items {kind.name} {text[:3]})")
    raise CommandError(f"{text!r} matches several {kind.name}s: "
                       + ", ".join(f"{i} {names[0]}" for i, names in hits[:12]))


def names_of(entry) -> list[str]:
    out = [getattr(entry, "name", "")]
    display = getattr(entry, "nameDisplay", "")
    if display:
        out.append(display)
        for prefix in ("Store_Weapon_", "Store_Armor_", "Store_Skin_", "WeaponEffect_", "WeaponSkin_"):
            if display.startswith(prefix):
                out.append(display[len(prefix):])
    return [n for n in out if n]


def find(con: Console, kind: Kind, text: str = "") -> list[tuple[int, list[str]]]:
    table = getattr(catalog.load(con.game), kind.table) if kind.table else {}
    text = text.lower()
    rows = []
    for item_id in sorted(table):
        names = names_of(table[item_id])
        if not text or any(text in n.lower() for n in names):
            rows.append((item_id, names))
    return rows


def label(con: Console, kind: Kind, item_id: int) -> str:
    if kind.grades:
        return next((g.upper() for g, v in GRADES.items() if v == item_id), str(item_id))
    table = getattr(catalog.load(con.game), kind.table) if kind.table else {}
    entry = table.get(item_id) if table else None
    return f"{item_id} {entry.name}" if entry is not None and entry.name else str(item_id)


def parse_item(con: Console, args: list, i: int) -> tuple[Kind, int, int | str]:
    kind = kind_of(arg(args, i, "item kind"))
    rest = args[i + 1:]
    item_id = 0
    if kind.needs_id:
        item_id = resolve(con, kind, arg(rest, 0, f"{kind.name} id or name"))
        rest = rest[1:]
    count: int | str = 1
    if rest:
        count = "all" if rest[0].lower() == "all" else integer(rest[0], "count")
        if len(rest) > 1:
            raise CommandError(f"unexpected {' '.join(rest[1:])!r}")
    elif not kind.needs_id:
        raise CommandError(f"missing amount for {kind.name}")
    return kind, item_id, count


@command("help", "help [command]", "List all commands, or show how to use one.", aliases=("?",))
def help_(con: Console, args):
    from . import lookup
    if args:
        cmd = lookup(args[0])
        if cmd is None:
            raise CommandError(f"unknown command {args[0]!r}")
        return [f"usage: {cmd.usage}", cmd.help] + ([] if con.live or not cmd.live_only else ["(live server only)"])
    out = []
    for c in sorted(COMMANDS.values(), key=lambda c: c.name):
        short = c.help.split(", e.g.")[0].split(". ")[0].rstrip(".") if c.help else ""
        out.append(f"{c.usage:<38} {short}" if len(c.usage) <= 38 else f"{c.usage}\n{'':<38} {short}")
    return out + ["'help <command>' for details and examples; 'kinds' for item kinds"]


@command("players", "players [search] [--online] [--limit N]",
         "List players. You can search by ID or name.", aliases=("list", "who"))
def players(con: Console, args):
    rest, opts = options(args, "limit", flags=("online",))
    search = " ".join(rest).lower()
    limit = integer(opts.get("limit", "200"), "limit")
    game = con.game
    in_rooms, lobby = con.room_players(), con.lobby_online()
    ids = game.avatars.recommendations(set(), 10 ** 9) if not opts.get("online") else sorted(lobby | set(in_rooms))
    rows, shown = [], 0
    for uid in ids:
        p = con.player(uid) if uid in game.online else None
        rec = p.record if p else game.avatars.get(uid)
        if rec is None:
            continue
        props = p.props if p else rec.props
        name = str(props.get("name", ""))
        if search and search not in name.lower() and search != str(uid):
            continue
        if opts.get("online") and uid not in lobby and uid not in in_rooms:
            continue
        state = "online" if uid in lobby else ""
        if uid in in_rooms:
            state = f"{state + ', ' if state else ''}room {in_rooms[uid]}" + ("" if uid in lobby else " (no lobby)")
        rows.append(f"{uid:>9}  {name:<20} Lv.{props.get('level', 0):<4} {state}")
        shown += 1
        if shown >= limit:
            rows.append(f"... (--limit {limit})")
            break
    return rows + [f"{shown} shown, {len(lobby | set(in_rooms))} online"]


@command("info", "info <id>", "Show a player's details, like their balances, items, bans and mail.")
def info(con: Console, args):
    p = con.player(avatar_id(args))
    props, data = p.props, p.record.avatar_data
    pdata = data.get("props", {})
    acct = con.storage.get_account(p.uid) if con.storage is not None else None
    out = [p.describe()]
    if acct is not None:
        out.append(f"account: idp={acct.idp} name={acct.account_name!r} created={when(acct.create_time)} "
                   f"last login={when(acct.last_login_time)}")
    out.append("balances: " + ", ".join(f"{k}={props.get(k, 0)}" for k in ("coins", "gems", "giftBoxes", "guildCoin")))
    out.append(f"level {props.get('level')} exp {props.get('exp')}; VIP until {when(props.get('subscriptionExpiryTime'))}")
    out.append(f"weapons {len(data.get('systemWeapons', {}))}, armors {len(data.get('systemArmors', {}))}, "
               f"skins {len(data.get('systemSkins', []))}, weapon skins {len(data.get('systemWeaponSkins', []))}, "
               f"textures {len(data.get('texturePkgs', []))}, moulds {len(data.get('activedSystemMoulds', []))}")
    counters = {name: pdata.get(field, 0) for name, field in (
        ("stones", "weaponGradeStones"), ("weapondebris", "weaponDebris"), ("armordebris", "armorDebris"),
        ("skindebris", "skinDebris"), ("inlaydebris", "weaponInlayDebris"), ("doublecards", "doubleRewardCards"),
        ("nickcards", "nickNameCard"))}
    out.append("counters: " + ", ".join(f"{k}={v}" for k, v in counters.items()))
    stacks = {name: sum(pdata.get(field, {}).values()) for name, field in (
        ("effects", "weaponEffects"), ("cards", "weaponInlayCards"), ("armorcards", "armorInlayCards"),
        ("cores", "weaponGradeCores"), ("components", "weaponComponents"), ("debris", "systemWeaponDebris"))}
    out.append("stacks: " + ", ".join(f"{k}={v}" for k, v in stacks.items()))
    for extra in INFO_LINES:
        line = extra(con, p)
        if line:
            out.append(line)
    return out


@command("items", "items <kind> [search]", "Search the game for item IDs and names.", aliases=("find",))
def items(con: Console, args):
    kind = kind_of(arg(args, 0, "item kind"))
    if not kind.table:
        return f"{kind.name} has no name table; ids only" + (" (grades d c b a s)" if kind.grades else "")
    rows = find(con, kind, " ".join(args[1:]))
    return [f"{i:>6}  {' / '.join(names)}" for i, names in rows[:200]] + [f"{len(rows)} match(es)"]


def give_items(con: Console, p: Player, reward_items: list[dict]):
    granted = R.grant(con.game, p.entity, reward_items, save=not con.dry_run)
    p.push_rewards(granted)
    return granted


@command("give", "give <id> <kind> [item] [count]",
         "Give a player items or currency. Run kinds to see what you can give.", aliases=("add",))
def give(con: Console, args):
    p = con.player(avatar_id(args))
    kind, item_id, count = parse_item(con, args, 1)
    if count == "all" or count <= 0:
        raise CommandError("give needs a positive count")
    if not kind.stack and count != 1:
        raise CommandError(f"{kind.name} is a permanent item; give it without a count")
    item = {"type": kind.type, "itemId": item_id, "num": count}
    if kind.type == R.WEAPON_TRY_CARD:
        item.update(num=1, level=1, limit=count * 3600)
    if not kind.stack and R.owned(p.record, item):
        return f"{p.describe()} already owns {kind.name} {label(con, kind, item_id)}"
    granted = give_items(con, p, [item])
    if not len(granted.rewards):
        raise CommandError(f"{kind.name} could not be granted")
    what = label(con, kind, item_id) if kind.needs_id else ("day(s)" if kind.type == R.VIP_DAY else "")
    return f"gave {count if kind.stack else ''} {kind.name} {what}".replace("  ", " ").strip() + f" to {p.describe()}"


@command("kinds", "kinds", "List the item kinds you can give and take.")
def kinds(con: Console, args):
    return [f"{k.name:<17} {'<item> ' if k.needs_id else ''}{'[count]' if k.stack else ''}"
            f"{'   (item = grade d/c/b/a/s)' if k.grades else ''}" for k in KINDS.values()]


def _clamp(have: int, count) -> int:
    return have if count == "all" else min(have, count)


def _unequip_weapon(data: dict, key: str) -> None:
    slots = data.get("equippeds", {}).get("weapons", {}).get("equippeds", [])
    slots[:] = [s for s in slots if not (s.get("isSystem") and str(s.get("id")) == key)]
    if not slots and data.get("systemWeapons"):
        slots.append({"id": int(next(iter(data["systemWeapons"]))), "isSystem": True})


def take_items(con: Console, p: Player, kind: Kind, item_id: int, count) -> int:
    data = p.record.avatar_data
    pdata = data.setdefault("props", {})
    key = str(item_id)
    t = kind.type
    if t in R.BALANCES:
        field = R.BALANCES[t]
        n = _clamp(int(p.props.get(field, 0)), count)
        p.set(**{field: int(p.props.get(field, 0)) - n})
        return n
    if t == R.EXP:
        n = _clamp(int(p.props.get("exp", 0)), count)
        exp = int(p.props.get("exp", 0)) - n
        p.set(exp=exp, level=max(1, bisect_right(con.game.levels, exp)))
        return n
    if t == R.VIP_DAY:
        end = int(p.props.get("subscriptionExpiryTime", 0))
        left = max(0, end - con.game.now())
        cut = left if count == "all" else min(left, count * 86400)
        end -= cut
        if end <= con.game.now():
            p.set(subscriptionExpiryTime=0, subscriptionLevel=0)
        else:
            p.set(subscriptionExpiryTime=end)
        return (cut + 86399) // 86400
    if t in R.COUNTERS:
        field = R.COUNTERS[t]
        n = _clamp(int(pdata.get(field, 0)), count)
        pdata[field] = int(pdata.get(field, 0)) - n
        return n
    if t in R.ITEM_COUNTERS:
        table = pdata.get(R.ITEM_COUNTERS[t], {})
        n = _clamp(int(table.get(key, 0)), count)
        if n:
            table[key] = int(table[key]) - n
            if not table[key]:
                del table[key]
        return n
    if t == R.WEAPON_TRY_CARD:
        return 1 if pdata.get("weaponTryCards", {}).pop(key, None) is not None else 0
    if t == R.WEAPON:
        if data.get("systemWeapons", {}).pop(key, None) is None:
            return 0
        _unequip_weapon(data, key)
        return 1
    if t == R.ARMOR:
        if data.get("systemArmors", {}).pop(key, None) is None:
            return 0
        armors = data.get("equippeds", {}).get("armors", {}).get("equippeds", {})
        for slot, item in list(armors.items()):
            if item.get("isSystem") and int(item.get("id", 0)) == item_id:
                del armors[slot]
        return 1
    lists = {R.SKIN: "systemSkins", R.WEAPON_SKIN: "systemWeaponSkins", R.TEXTURE_PKG: "texturePkgs",
             R.WEAPON_MOULD: "activedSystemMoulds", R.MAP_BLOCK: "customMapBlocks"}
    if t in lists:
        owned = data.get(lists[t], [])
        if item_id not in owned:
            return 0
        owned.remove(item_id)
        equipped = data.get("equippeds", {})
        if t == R.SKIN:
            slots = equipped.get("skins", {}).get("equippeds", [])
            slots[:] = [s for s in slots if not (s.get("isSystem") and int(s.get("id", 0)) == item_id)]
            if not slots and owned:
                slots.append({"id": owned[0], "isSystem": True})
        elif t == R.WEAPON_SKIN:
            for entry in data.get("systemWeapons", {}).values():
                if int(entry.get("skinId", 0)) == item_id:
                    entry.pop("skinId", None)
        elif t == R.TEXTURE_PKG and int(equipped.get("texturePkgId", 0)) == item_id:
            equipped["texturePkgId"] = owned[0] if owned else 0
            profile.repair(con.game, p.record)
        return 1
    raise CommandError(f"cannot remove {kind.name}")


@command("take", "take <id> <kind> [item] [count|all]",
         "Take items or currency from a player. Online players see the change after they sign in again.",
         aliases=("remove",))
def take(con: Console, args):
    p = con.player(avatar_id(args))
    kind, item_id, count = parse_item(con, args, 1)
    if count != "all" and count <= 0:
        raise CommandError("take needs a positive count or 'all'")
    removed = take_items(con, p, kind, item_id, count)
    p.save()
    what = label(con, kind, item_id) if kind.needs_id else ""
    note = ""
    if removed and p.connected and kind.type not in (*R.BALANCES, R.EXP, R.VIP_DAY):
        note = " (the client shows this after the player logs in again; 'kick' to force it)"
    unit = " day(s)" if kind.type == R.VIP_DAY else ""
    return f"removed {removed}{unit} {kind.name} {what}".replace("  ", " ").strip() + f" from {p.describe()}{note}"


def _levels(con: Console):
    if len(con.game.levels) <= 2:
        from ..game import progression
        from ..kbe.dispatch import Registry
        progression.register(Registry(), con.game)
    return con.game.levels


@command("setlevel", "setlevel <id> <level>", "Set a player's level. Their experience is set to match.",
         aliases=("level",))
def setlevel(con: Console, args):
    p = con.player(avatar_id(args))
    levels = _levels(con)
    level = integer(arg(args, 1, "level"), "level")
    if not 1 <= level <= len(levels):
        raise CommandError(f"level must be 1..{len(levels)}")
    exp = levels[level - 1] if level - 1 < len(levels) else levels[-1]
    p.set(level=level, exp=exp)
    p.save()
    return f"{p.describe()}: level {level}, exp {exp}"


BALANCES = {"coins": 9_999_999, "gems": 999_999, "giftBoxes": 9_999, "guildCoin": 99_999}
STACK = 999
COUNTER = 99_999
SS_GRADE = 6


def max_player(con: Console, p: Player) -> dict:
    game = con.game
    levels = _levels(con)
    cat = catalog.load(game)
    rec = p.record
    items = [{"type": R.WEAPON, "itemId": i} for i in cat.weapons]
    items += [{"type": R.ARMOR, "itemId": i} for i in cat.armors]
    items += [{"type": R.SKIN, "itemId": i} for i in cat.skins]
    items += [{"type": R.WEAPON_SKIN, "itemId": i} for i in cat.weapon_skins]
    items += [{"type": R.TEXTURE_PKG, "itemId": i} for i in cat.texture_pkgs]
    items += [{"type": R.WEAPON_MOULD, "itemId": i} for i in cat.moulds]
    items += [{"type": R.WEAPON_EFFECT, "itemId": i, "num": STACK} for i in cat.weapon_effects]
    items += [{"type": R.ARMOR_INLAY_CARD, "itemId": i, "num": STACK} for i in cat.armor_cards]
    items += [{"type": R.WEAPON_INLAY_CARD, "itemId": i, "num": STACK}
              for i, c in cat.weapon_cards.items() if c.grade != SS_GRADE]
    items += [{"type": t, "num": COUNTER} for t in R.COUNTERS]
    items += [{"type": R.GRADE_CORE, "itemId": g, "num": COUNTER} for g in (4, 5)]
    items += [{"type": R.WEAPON_COMPONENT, "itemId": g, "num": COUNTER} for g in (4, 5)]
    granted = R.grant(game, p.entity, items, save=False)

    for key, entry in rec.avatar_data["systemWeapons"].items():
        w = cat.weapons.get(int(key))
        if w is not None:
            entry["level"] = max(w.lvInfos) if w.lvInfos else entry.get("level", 1)
            entry["grade"] = max(int(w.maxGrade), int(w.defaultGrade))

    props = p.props
    top = len(levels)
    p.set(level=top, exp=max(props.get("exp", 0), levels[-1]),
          **{k: max(v, props.get(k, 0)) for k, v in BALANCES.items()},
          subscriptionExpiryTime=max(props.get("subscriptionExpiryTime", 0), game.now()) + 365 * 86400,
          subscriptionLevel=max(props.get("subscriptionLevel", 0), 1))
    if not con.dry_run:
        profile.repair(game, rec)
    p.save()
    p.push_rewards(granted)
    data = rec.avatar_data
    return {"level": top, "weapons": len(data["systemWeapons"]), "armors": len(data.get("systemArmors", {})),
            "skins": len(data.get("systemSkins", [])), "weapon_skins": len(data.get("systemWeaponSkins", []))}


@command("max", "max <id> [--dry-run]",
         "Give a player level 100, every item maxed out, lots of currency and 365 VIP days.")
def max_(con: Console, args):
    rest, opts = options(args, flags=("dry-run",))
    p = con.player(avatar_id(rest))
    if opts.get("dry-run"):
        if con.live:
            raise CommandError("--dry-run only works offline")
        con.dry_run = True
    result = max_player(con, p)
    return f"{p.describe()}: {result}" + (" (dry run, nothing saved)" if con.dry_run else "")


@command("kick", "kick <id>", "Disconnect a player who is online.",
         live_only=True)
def kick(con: Console, args):
    uid = avatar_id(args)
    if not con.kick(uid):
        raise CommandError(f"user {uid} is not connected")
    return f"kicked {uid}"
