from ..console.builtin import KINDS
from ..game import catalog, contest, season, settings
from . import gamedata
from .pages import esc, hidden
from .schedules import revision

TIERS = ("Bronze", "Silver", "Gold", "Platinum", "Diamond", "Master")
KINDS_BY_TYPE = {KINDS[name].type: KINDS[name] for name in (
    "coins", "gems", "giftboxes", "vip", "exp", "guildcoin", "stones", "nickcards", "doublecards",
    "weapon", "armor", "skin", "weaponskin", "mould", "texture", "card", "armorcard")}
WEAPONS = (("podium_weapon", "Podium weapon"), ("finalist_weapon", "Other finalists"),
           ("commemorative_weapon", "Commemorative weapon"))


def current(game, section):
    if not hasattr(game, "file_settings"):
        settings.load(game)
    if section == "season":
        number = season.index(game)
        data = {str(tier): items for tier, items in season.prizes(game, number).items()}
    else:
        number = game.seeds["contest"]["id"]
        data = contest.prize_config(game)
    return f"{section}_prizes:{number}", data


def choices(con, kind):
    items = getattr(catalog.load(con.game), kind.table)
    for i in sorted(items):
        name = gamedata.item_name(con, kind.name, i)
        yield i, esc(f"{name} (#{i})" if name != f"#{i}" else name)


def picker(con, blank="No prize"):
    """The item list the prize and offer rows fill their two selects from (static/panel.js)."""
    options = [f'<option value="">{blank}</option>']
    for kind in KINDS_BY_TYPE.values():
        label = esc(gamedata.kind_name(kind.name))
        if not kind.needs_id:
            options.append(f'<option value="{kind.type}:0">{label}</option>')
        else:
            options.append(f'<optgroup label="{label}">')
            options.extend(f'<option value="{kind.type}:{i}" data-single>{name}</option>'
                           for i, name in choices(con, kind))
            options.append('</optgroup>')
    return '<template id="prize-options">' + "".join(options) + '</template>'


def season_editor(con, data):
    out = ['<p>Each player receives the prizes for their highest tier. Choose No prize to remove an item.</p>',
           picker(con)]
    for tier, title in enumerate(TIERS, 1):
        out.append(f'<fieldset data-tier="{tier}"><legend>{title}</legend>'
                   f'<input type="hidden" name="tier_{tier}" value="1">')
        for n, item in enumerate(data.get(str(tier), []) or [{}]):
            code = f'{item["type"]}:{item.get("itemId", 0)}' if item else ""
            out.append(f'<div class="row prize"><select name="item_{tier}_{n}" data-value="{esc(code)}" '
                       f'aria-label="{title} prize"></select><label>Amount <input name="amount_{tier}_{n}" '
                       f'type="number" min="1" value="{int(item.get("num", 1))}" required></label>'
                       '<button type="button" class="remove-prize">Remove</button></div>')
        out.append('<button type="button" class="add-prize">Add prize</button></fieldset>')
    return "".join(out)


def contest_editor(con, data):
    def number(key, label, value):
        return (f'<label>{label}<input type="number" min="0" required name="{key}" value="{value}"></label>')

    limit = con.game.seeds["contest"]["finalists"]
    out = [f'<p>Each category has {limit} finalists. Set an amount to zero to disable that reward.</p>']
    for i, days in enumerate(data["vip_days"]):
        out.append(number(f"vip_{i}", f"Place {i + 1} VIP days", days))
    weapons = [(0, "None"), *choices(con, KINDS["weapon"])]
    for key, title in WEAPONS:
        opts = "".join(f'<option value="{i}"{" selected" if i == data[key] else ""}>{name}</option>'
                       for i, name in weapons)
        if data[key] not in dict(weapons):
            opts += f'<option selected value="{data[key]}">Unknown weapon #{data[key]}</option>'
        out.append(f'<label>{title}<select name="{key}">{opts}</select></label>')
    out.append(number("commemorative_limit", "Last commemorative place", data["commemorative_limit"]))
    out.append(number("participation_boxes", "Gift boxes per entry", data["participation_boxes"]))
    return "".join(out)


def render(v, con, section):
    key, data = current(con.game, section)
    number = key.split(":")[1]
    title = f"Season {number} prizes" if section == "season" else f"Workshop contest {number} prizes"
    body = season_editor(con, data) if section == "season" else contest_editor(con, data)
    reset = ('<button name="reset" value="1" formnovalidate>Use file settings</button>'
             if key in con.game.overrides else "")
    return title, ('<a href="/config#events">Back to events and schedules</a>'
                   f'<form class="settings prizes" method="post">{hidden(v)}'
                   f'<input type="hidden" name="revision" value="{revision([key, data])}">{body}'
                   f'<div class="row"><button class="primary">Save prizes</button>{reset}</div></form>')


def amount(value, minimum=0, maximum=2147483647):
    n = int(value)
    if not minimum <= n <= maximum:
        raise ValueError(f"Enter an amount between {minimum} and {maximum}.")
    return n


def parse_season(game, form):
    data = {}
    for tier in range(1, len(TIERS) + 1):
        if f"tier_{tier}" not in form:
            raise ValueError("Incomplete prize form. Reload the page.")
        for field, value in form.items():
            if not field.startswith(f"item_{tier}_") or not value:
                continue
            code, item_id = map(int, value.split(":"))
            kind = KINDS_BY_TYPE.get(code)
            if not kind or (kind.needs_id and item_id not in getattr(catalog.load(game), kind.table)):
                raise ValueError("Select an item from the catalogue.")
            count = amount(form[field.replace("item_", "amount_")], 1, 20000 if kind.name == "vip" else 2147483647) if kind.stack else 1
            item = {"type": code, "num": count}
            if kind.needs_id:
                item["itemId"] = item_id
            elif item_id:
                raise ValueError("Invalid item ID.")
            items = data.setdefault(str(tier), [])
            if any(i["type"] == code and i.get("itemId", 0) == item_id for i in items):
                raise ValueError(f"Duplicate prize in {TIERS[tier - 1]}.")
            items.append(item)
    return data


def parse_contest(game, form, old):
    data = {"vip_days": [amount(form[f"vip_{i}"], 0, 20000) for i in range(len(old["vip_days"]))]}
    for key, _ in WEAPONS:
        weapon = amount(form[key])
        if weapon and weapon not in catalog.load(game).weapons:
            raise ValueError("Select a weapon from the catalogue.")
        data[key] = weapon
    for key in ("commemorative_limit", "participation_boxes"):
        data[key] = amount(form[key])
    return data


def update(game, section, form):
    key, old = current(game, section)
    if revision([key, old]) != form.get("revision"):
        raise ValueError("The prizes or event changed. Reload before saving.")
    if section == "contest":
        info = contest.schedule(game)
        if (info and game.now() > info.closeTime) or game.storage.workshop.single(
                "SELECT 1 FROM contest_calendar WHERE contest=? AND settled=1", game.seeds["contest"]["id"]):
            raise ValueError("This contest has ended. Choose a new contest ID first.")
    if form.get("reset") == "1":
        game.storage.save_settings(key, None)
        game.overrides.pop(key, None)
        return "Restored prizes from the seed file."
    data = parse_season(game, form) if section == "season" else parse_contest(game, form, old)
    game.storage.save_settings(key, data)
    game.overrides[key] = data
    return "Prizes saved. Players can sign in again to refresh their game."
