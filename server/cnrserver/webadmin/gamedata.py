from __future__ import annotations

import json
import re
import time
from pathlib import Path

from ..console import builtin
from ..game import catalog

ENGLISH = json.loads(Path(__file__).with_name("english.json").read_text(encoding="utf-8"))

KIND_NAMES = {
    "coins": "Coin", "gems": "Gem", "giftboxes": "Giftbox", "guildcoin": "Legion Coins", "exp": "Exp",
    "vip": "VIP days", "weapon": "Weapon", "armor": "Armor", "skin": "Skin", "weaponskin": "Weapon Skin",
    "texture": "Texture", "mould": "Weapon Mould", "mapblock": "Map Block", "effect": "Weapon Effect",
    "armoreffect": "Armor Effect", "card": "Weapon Enchanted Card", "armorcard": "Armor Enchanted Card",
    "trycard": "Try Card", "debris": "Weapon Debris (per weapon)", "weaponskindebris": "Weapon Skin Debris",
    "cores": "Core", "components": "Weapon Parts", "weapondebris": "Weapon Debris", "armordebris": "Armor Debris",
    "skindebris": "Skin Debris", "inlaydebris": "Weapon Enchanted Debris", "stones": "Quality Up Stone",
    "doublecards": "Double Card", "nickcards": "Nickname Card",
}
ROOM_MODES = {"MatchBattle": "Season match", "Abyss": "Abyss", "Survival": "Battle Royale",
              "Relay": "Custom room"}
CURRENCIES = [("coins", "coins"), ("gems", "gems"), ("giftboxes", "giftBoxes"), ("guildcoin", "guildCoin")]
COUNTERS = [("stones", "weaponGradeStones"), ("weapondebris", "weaponDebris"), ("armordebris", "armorDebris"),
            ("skindebris", "skinDebris"), ("inlaydebris", "weaponInlayDebris"), ("doublecards", "doubleRewardCards"),
            ("nickcards", "nickNameCard")]
STACKS = {"effect": "weaponEffects", "card": "weaponInlayCards", "armorcard": "armorInlayCards",
          "debris": "systemWeaponDebris",
          "weaponskindebris": "weaponSkinDebris"}
OWNED = {"weapon": "systemWeapons", "armor": "systemArmors", "skin": "systemSkins",
         "weaponskin": "systemWeaponSkins", "texture": "texturePkgs", "mould": "activedSystemMoulds"}
TABS = ["weapon", "armor", "skin", "weaponskin", "texture", "mould", "effect", "card", "armorcard", "debris",
        "trycard"]
GRADE_LETTERS = {1: "D", 2: "C", 3: "B", 4: "A", 5: "S", 6: "SS"}
GRADE_ITEMS = {4: "A", 5: "S"}
GRADED = {"cores": ("weaponGradeCores", "WeaponGradeCore"), "components": ("weaponComponents", "WeaponComponent")}


def kind_name(kind: str) -> str:
    return KIND_NAMES.get(kind, kind)


def item_name(con, kind: str, item_id: int) -> str:
    k = builtin.KINDS.get(kind)
    if k is not None and k.grades:
        letter = GRADE_LETTERS.get(item_id, str(item_id))
        return ENGLISH.get(f"{GRADED[kind][1]}_Grade{letter}", f"{kind_name(kind)} {letter}")
    table = getattr(catalog.load(con.game), k.table) if k is not None and k.table else {}
    entry = table.get(item_id) if table else None
    if entry is None:
        return f"#{item_id}"
    display = getattr(entry, "nameDisplay", "")
    name = ENGLISH.get(display, "") or getattr(entry, "name", "") or f"#{item_id}"
    if kind in ("weapon", "armor") and item_id >= 1000:
        name += f" ({ENGLISH.get('Mode_Survival', 'Battle Royale')})"
    return name


def grade_letter(entry) -> str:
    try:
        name = type(entry).DESCRIPTOR.fields_by_name["grade"].enum_type.values_by_number[entry.grade].name
    except (KeyError, AttributeError):
        return ""
    return name.replace("Grade_", "")


def graded_rows(pdata: dict) -> list[tuple[str, str, str, int]]:
    return [(kind, letter, ENGLISH.get(f"{prefix}_Grade{letter}", f"{kind_name(kind)} {letter}"),
             int((pdata.get(field) or {}).get(str(grade), 0)))
            for kind, (field, prefix) in GRADED.items() for grade, letter in GRADE_ITEMS.items()]


def item_number(item: str) -> int:
    if item.isdigit():
        return int(item)
    return builtin.GRADES.get(item.lower(), 0)


def current_amount(con, uid: int, kind: str, item_id: int = 0) -> int:
    p = con.player(uid)
    pdata = p.record.avatar_data.get("props", {})
    fields = dict(CURRENCIES)
    if kind in fields:
        return int(p.props.get(fields[kind], 0) or 0)
    counters = dict(COUNTERS)
    if kind in counters:
        return int(pdata.get(counters[kind], 0) or 0)
    field = STACKS.get(kind) or GRADED.get(kind, ("",))[0]
    if field:
        return int((pdata.get(field) or {}).get(str(item_id), 0) or 0)
    raise ValueError(f"{kind} is not a countable kind")


def enum_text(entry, field: str, prefix: str) -> str:
    if entry is None:
        return ""
    try:
        name = type(entry).DESCRIPTOR.fields_by_name[field].enum_type.values_by_number[getattr(entry, field)].name
    except (KeyError, AttributeError):
        return ""
    return ENGLISH.get(f"{prefix}_{name}", name)


def reward_text(con, reward: dict) -> str:
    rtype, rid, count = reward.get("type"), int(reward.get("itemId", 0) or 0), int(reward.get("num", 0) or 0)
    kind = next((k.name for k in builtin.KINDS.values() if k.type == rtype or k.type == _type_value(rtype)), None)
    if kind is None:
        return f"{rtype} {rid} x{count}"
    k = builtin.KINDS[kind]
    if k.needs_id:
        name = item_name(con, kind, rid)
        return f"{kind_name(kind)}: {name}" + (f" x{count}" if k.stack and count > 1 else "")
    return f"{count:,} {kind_name(kind)}"


def _type_value(rtype):
    if isinstance(rtype, int):
        return rtype
    try:
        from ..proto import message
        enum = message("riovox.protocol.common.client.Reward")().DESCRIPTOR.fields_by_name["type"].enum_type
        return enum.values_by_name[rtype].number
    except (KeyError, AttributeError, TypeError):
        return None


def when(ts) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "never"


def event_currency(rec) -> list[tuple[str, str]]:
    ex = rec.extra
    rows = [(ENGLISH.get("Common_XmasCandy", "Candy") + " (Christmas 2017)", (ex.get("xmas2017") or {}).get("candy", 0)),
            (ENGLISH.get("Common_XmasCandy", "Candy") + " (Ice Carnival)", (ex.get("xmas2018") or {}).get("candy", 0)),
            (ENGLISH.get("Common_EasterEgg", "Easter Egg"), (ex.get("easter2019") or {}).get("eggs", 0))]
    return [(name, f"{int(n or 0):,}") for name, n in rows]


def events(con) -> list[dict]:
    from ..game import hooks, season
    game = con.game
    rows = [season.status(game)] + [row for fn in hooks.get(game, "event_status") if (row := fn())]
    return [{"name": n, "active": a, "window": w} for n, a, w in rows]


def player_view(con, uid: int) -> dict:
    from ..core import bans
    from ..game import mail, reports
    p = con.player(uid)
    props, data = p.props, p.record.avatar_data
    pdata = data.get("props", {})
    cat = catalog.load(con.game)
    acct = con.storage.get_account(uid) if con.storage is not None else None
    lobby, rooms = con.lobby_online(), con.room_players()
    state = ("online" if uid in lobby else "offline") + (f", in room {rooms[uid]}" if uid in rooms else "")
    if uid in rooms and uid not in lobby:
        state = f"in room {rooms[uid]} (lobby disconnected)"

    eq = data.get("equippeds", {})
    skin_ids = [int(e.get("id", 0)) for e in eq.get("skins", {}).get("equippeds", [])]
    skin_id = skin_ids[0] if skin_ids else 0
    weapons = []
    for e in eq.get("weapons", {}).get("equippeds", []):
        wid = int(e.get("id", 0))
        entry = cat.weapons.get(wid)
        owned = data.get("systemWeapons", {}).get(str(wid), {})
        weapons.append({"id": wid, "name": item_name(con, "weapon", wid),
                        "type": enum_text(entry, "weaponType", "GunType"),
                        "level": owned.get("level", ""), "grade": str(owned.get("grade", "")).replace("Grade_", "")})
    armors = []
    for slot, e in sorted(eq.get("armors", {}).get("equippeds", {}).items(), key=lambda kv: int(kv[0])):
        aid = int(e.get("id", 0))
        entry = cat.armors.get(aid)
        armors.append({"id": aid, "name": item_name(con, "armor", aid),
                       "slot": enum_text(entry, "armorType", "ArmorType") or slot})

    store = bans.of(con.storage)
    ban = store.get(uid) if store else None
    ms = mail.store(con.game)
    now = con.game.now()
    ms.deliver(uid, now)
    inbox = ms.inbox(uid, now)
    report_count = reports.player_count(con.game, uid)
    return {
        "report_count": report_count,
        "id": uid, "name": str(props.get("name", "")), "level": props.get("level", 0), "state": state,
        "online": uid in lobby or uid in rooms, "account": "none" if acct is None else
                  ("registered" if acct.idp else "guest"),
        "info": [("ID", uid), ("Level", props.get("level", 0)),
                 ("Exp", f"{int(props.get('exp', 0) or 0):,}"), ("Signature", props.get("introduction", "") or "-"),
                 ("VIP until", when(props.get("subscriptionExpiryTime"))),
                 ("Account Type", ("Registered" if acct.idp else "Guest") if acct else "-"),
                 ("Username", (acct.account_name if acct.idp else "N/A") if acct else "-"),
                 ("Created", when(acct.create_time) if acct else "-"),
                 ("Last login", when(acct.last_login_time) if acct else "-")],
        "currency": [(kind_name(k), f"{int(props.get(f, 0) or 0):,}") for k, f in CURRENCIES]
                    + event_currency(p.record),
        "props": [(kind_name(k), f"{int(pdata.get(f, 0) or 0):,}") for k, f in COUNTERS]
                 + [(name, f"{n:,}") for _, _, name, n in graded_rows(pdata)]
                 + [(kind_name(k), f"{sum((pdata.get(f) or {}).values()):,}") for k, f in STACKS.items()
                    if k not in GRADED],
        "owned": [(kind_name(k), len(data.get(f, []) or [])) for k, f in OWNED.items()],
        "skin": item_name(con, "skin", skin_id) if skin_id else "-",
        "weapons": weapons, "armors": armors,
        "ban": None if ban is None else {"active": ban.active(store.now()), "reason": ban.reason,
                                         "until": "permanent" if not ban.expires else when(ban.expires)},
        "mail": [{"id": m.id, "title": m.title, "read": bool(m.read_at), "created": when(m.created),
                  "attachments": [reward_text(con, r) for r in m.attachments]} for m in inbox],
    }


def inventory(con, uid: int, kind: str, search: str = "", show: str = "all") -> dict:
    p = con.player(uid)
    data = p.record.avatar_data
    pdata = data.get("props", {})
    k = builtin.KINDS[kind]
    if kind in OWNED:
        held = data.get(OWNED[kind], {}) or {}
        owned = {int(i): (v if isinstance(v, dict) else {}) for i, v in
                 (held.items() if isinstance(held, dict) else ((x, {}) for x in held))}
    elif kind in STACKS:
        owned = {int(i): {"count": c} for i, c in (pdata.get(STACKS[kind]) or {}).items()}
    else:
        owned = {}
    table = getattr(catalog.load(con.game), k.table) if k.table else {}
    ids = sorted(set(table) | set(owned))
    weapons = catalog.load(con.game).weapons
    search = search.strip().lower()
    rows = []
    for item_id in ids:
        entry = table.get(item_id)
        name = item_name(con, kind, item_id)
        table_name = getattr(entry, "name", "") if entry is not None else ""
        if search and search not in name.lower() and search not in table_name.lower() and search != str(item_id):
            continue
        if kind == "debris" and (entry is None or not entry.debris):
            continue
        have = owned.get(item_id)
        if (show == "owned" and have is None) or (show == "missing" and have is not None):
            continue
        detail = ""
        if have is not None and kind == "weapon":
            detail = f"Lv.{have.get('level', 1)} {str(have.get('grade', '')).replace('Grade_', '')}"
        elif have is not None and "count" in have:
            detail = f"x{int(have['count']):,}"
        elif have is not None:
            detail = "Yes"
        extra = (enum_text(entry, "weaponType", "GunType") if kind in ("weapon", "trycard", "debris")
                 else enum_text(entry, "armorType", "ArmorType") if kind == "armor" else "")
        quality, weapon = "", ""
        if kind in ("weaponskin", "weaponskindebris") and entry is not None:
            quality = grade_letter(entry)
            weapon = item_name(con, "weapon", entry.weaponId)
        elif kind == "card" and entry is not None:
            quality = grade_letter(entry)
            prop = enum_text(entry, "propertyType", "PropertyName")
            name = f"{prop} Lv.{entry.propertyLevel}" if prop else name
        rows.append({"id": item_id, "name": name, "table": table_name, "type": extra, "owned": have is not None,
                     "detail": detail, "stack": k.stack, "quality": quality, "weapon": weapon,
                     "amount": int(have["count"]) if have and "count" in have else 0,
                     "needed": f"{entry.debris:,}" if kind == "debris" and entry is not None else ""})
    counts = {}
    for tab in TABS:
        if tab in OWNED:
            counts[tab] = len(data.get(OWNED[tab], []) or [])
        elif tab in STACKS:
            counts[tab] = len(pdata.get(STACKS[tab]) or {})
    return {"kind": kind, "rows": rows, "counts": counts, "player": p.describe(), "name": str(p.props.get("name", "")),
            "level": p.props.get("level", 0),
            "currency": [(k2, "", kind_name(k2), int(p.props.get(f, 0) or 0)) for k2, f in CURRENCIES]
                        + [(k2, "", kind_name(k2), int(pdata.get(f, 0) or 0)) for k2, f in COUNTERS]
                        + [(kd, item, name, n) for kd, item, name, n in graded_rows(pdata)]}


def mail_rows(con, include_deleted: bool = True) -> list[dict]:
    from ..game import mail
    ms, now = mail.store(con.game), con.game.now()
    out = []
    for m in reversed(ms.all(include_deleted=include_deleted)):
        held, read = ms.stats(m.id)
        status = "withdrawn" if m.deleted else ("expired" if m.expires and m.expires <= now else "active")
        out.append({"id": m.id, "title": m.title, "to": "everyone" if m.scope == "all" else f"{held} player(s)",
                    "sent": when(m.created), "expires": when(m.expires) if m.expires else "never",
                    "attachments": [reward_text(con, r) for r in m.attachments], "held": held, "read": read,
                    "status": status})
    return out


def mail_detail(con, mail_id: int) -> dict | None:
    from ..game import mail
    ms = mail.store(con.game)
    m = ms.get(mail_id)
    if m is None:
        return None
    held, read = ms.stats(m.id)
    with ms._lock:
        rows = ms._db.execute("SELECT avatar_id, read_at, deleted FROM mailbox WHERE mail_id=? ORDER BY avatar_id",
                              (mail_id,)).fetchall()
    recipients = []
    for uid, read_at, deleted in rows[:500]:
        rec = con.game.avatars.get(uid)
        recipients.append({"id": uid, "name": str(rec.props.get("name", "")) if rec else "?",
                           "state": "deleted" if deleted else ("collected" if read_at else "unread")})
    text = "\n".join(i.get("text", {}).get("content", "") for i in m.body if "text" in i)
    row = next((r for r in mail_rows(con) if r["id"] == mail_id), {})
    return {**row, "header": m.header or m.title, "text": text, "sender": m.sender, "scope": m.scope,
            "recipients": recipients}


_TOKEN = re.compile(r"\[(?:([0-9a-fA-F]{6})(?:[0-9a-fA-F]{2})?|-|/?(?:b|i|u|s|sub|sup))\]")
_TAGS = {"b": "b", "i": "i", "u": "u", "s": "s", "sub": "sub", "sup": "sup"}


def bbcode_colors(text: str) -> list[str]:
    return sorted({m.group(1).lower() for m in _TOKEN.finditer(text) if m.group(1)})


def bbcode_html(text: str) -> str:
    from html import escape
    out, stack, pos = [], [], 0
    for m in _TOKEN.finditer(text):
        out.append(escape(text[pos:m.start()]))
        pos = m.end()
        tok = m.group(0)[1:-1].lower()
        if m.group(1):
            out.append(f'<span class="bbc-{m.group(1).lower()}">')
            stack.append("span")
        elif tok == "-":
            if "span" in stack:
                while stack:
                    tag = stack.pop()
                    out.append(f"</{tag}>")
                    if tag == "span":
                        break
        elif tok.startswith("/"):
            tag = _TAGS[tok[1:]]
            if tag in stack:
                while stack:
                    t = stack.pop()
                    out.append(f"</{t}>")
                    if t == tag:
                        break
        else:
            out.append(f"<{_TAGS[tok]}>")
            stack.append(_TAGS[tok])
    out.append(escape(text[pos:]))
    out += [f"</{t}>" for t in reversed(stack)]
    return "".join(out).replace("\n", "<br>")
