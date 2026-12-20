"""Config > Limited offers: edit the offers players see in the home Activity panel."""
from ..game import offers
from . import gamedata
from .pages import esc, hidden
from .prizes import KINDS_BY_TYPE, picker
from .schedules import revision

NUMBERS = (("originalPrice", "Original price"), ("currentPrice", "Sale price"), ("totalCount", "Stock"),
           ("perPlayer", "Per player"))


def state(game):
    return [offers.current(game), offers.sales(game)]


def offer_box(game, n, offer):
    reward = offer.get("reward", {})
    code = f'{reward["type"]}:{reward.get("itemId", 0)}' if reward else ""
    index = offer.get("itemIndex")
    title = f"Offer #{index}" if index else "New offer"
    currency = "".join(f'<option value="{c}"{" selected" if offer.get("propsType", 1) == c else ""}>{name.title()}</option>'
                       for c, name in offers.CURRENCIES.items())
    out = [f'<fieldset class="box settings" data-offer><legend>{title}</legend>',
           f'<input type="hidden" name="index_{n}" value="{index or "new"}">',
           f'<div class="row prize"><select name="item_{n}" data-value="{esc(code)}" aria-label="{title} item"></select>'
           f'<label>Amount <input name="amount_{n}" type="number" min="1" value="{int(reward.get("num", 1))}" required></label></div>',
           f'<label>Currency<select name="propsType_{n}">{currency}</select></label>']
    defaults = {"totalCount": 1000, "perPlayer": 1}
    for key, label in NUMBERS:
        value = offer.get(key, defaults.get(key, ""))
        out.append(f'<label>{label}<input type="number" min="{0 if key == "currentPrice" else 1}" '
                   f'max="{offers.LIMIT}" name="{key}_{n}" value="{value}"{" required" if index else ""}></label>')
    if index:
        sold = offers.sold(game, index)
        out.append(f'<div class="row"><span>Sold {sold} of {offer["totalCount"]}</span>'
                   f'<label><input type="checkbox" name="resetsales_{n}" value="1"> Reset sales</label>'
                   f'<label><input type="checkbox" name="remove_{n}" value="1"> Remove offer</label></div>')
    else:
        out.append('<p class="dim">Choose an item to add this offer.</p>')
    return "".join(out) + "</fieldset>"


def render(v, con):
    game = con.game
    items = offers.current(game)
    reset = ('<button name="reset" value="1" formnovalidate>Use file settings</button>' if offers.edited(game) else "")
    boxes = "".join(offer_box(game, n, o) for n, o in enumerate(items)) + offer_box(game, len(items), {})
    return "Limited offers", (
        '<a href="/config#offers">Back to config</a>'
        '<p>Offers appear in the home Activity "Limited" panel and the promotion window. The panel shows both prices '
        'and the discount between them, so the sale price cannot exceed the original price. It hides an offer the player '
        'has bought up to the per-player limit, or whose weapon, skin or armor they own. Players see changes when they '
        'sign in again.</p>'
        f'<form class="settings prizes" method="post">{hidden(v)}'
        f'<input type="hidden" name="revision" value="{revision(state(game))}">{picker(con, "Choose an item")}'
        f'<div class="boxes">{boxes}</div>'
        f'<div class="row"><button class="primary">Save offers</button>{reset}</div></form>')


def summary(v, con):
    game = con.game
    lines = []
    for o in offers.current(game):
        kind = KINDS_BY_TYPE.get(o["reward"]["type"])
        name = gamedata.item_name(con, kind.name, o["reward"].get("itemId", 0)) if kind and kind.needs_id else (
            gamedata.kind_name(kind.name) if kind else f'type {o["reward"]["type"]}')
        lines.append(f'<li>{esc(name)}: {o["currentPrice"]} {offers.CURRENCIES[o["propsType"]]}, '
                     f'sold {offers.sold(game, o["itemIndex"])} of {o["totalCount"]}</li>')
    body = f'<ul>{"".join(lines)}</ul>' if lines else '<p class="dim">No limited offers.</p>'
    return (f'<h4 class="section" id="offers">Store</h4><div class="boxes"><fieldset class="box settings">'
            f'<legend>Limited offers</legend>{body}'
            '<div class="row"><a href="/config/offers">Edit offers</a></div></fieldset></div>')


def number(form, key, minimum=0):
    value = form.get(key, "").strip()
    if not value.isdecimal() or not minimum <= int(value) <= offers.LIMIT:
        raise ValueError(f"Enter whole numbers from {minimum} for every price, stock and limit.")
    return int(value)


def update(game, form):
    if revision(state(game)) != form.get("revision"):
        raise ValueError("The offers or their sales changed. Reload before saving.")
    if form.get("reset") == "1":
        offers.save(game, None)
        return "Restored offers from seeds/store.toml. Players can sign in again to refresh their game."
    old = {o["itemIndex"]: o for o in offers.current(game)}
    result, resets, n = [], [], 0
    while f"index_{n}" in form:
        index, item = form[f"index_{n}"], form.get(f"item_{n}", "")
        if form.get(f"remove_{n}") == "1" or (index == "new" and not item):
            n += 1
            continue
        if not item:
            raise ValueError("Choose an item for every offer, or tick Remove offer.")
        code, item_id = map(int, item.split(":"))
        kind = KINDS_BY_TYPE.get(code)
        if kind is None:
            raise ValueError("Select an item from the catalogue.")
        num = number(form, f"amount_{n}", 1) if kind.stack and form.get(f"amount_{n}") else 1
        offer = {"itemIndex": offers.next_index(game) if index == "new" else int(index),
                 "marketId": old.get(int(index), {}).get("marketId", 1) if index != "new" else 1,
                 "propsType": int(form.get(f"propsType_{n}", 1)),
                 "reward": {"type": code, "itemId": item_id, "num": num}}
        for key, _ in NUMBERS:
            offer[key] = number(form, f"{key}_{n}", 0 if key == "currentPrice" else 1)
        if index != "new" and int(index) not in old:
            raise ValueError("The offers changed. Reload before saving.")
        if form.get(f"resetsales_{n}") == "1":
            resets.append(offer["itemIndex"])
        result.append(offer)
        n += 1
    if not n:
        raise ValueError("Incomplete offer form. Reload the page.")
    offers.save(game, result)
    for index in resets:
        offers.reset_sales(game, index)
    return "Offers saved. Players can sign in again to refresh their game."
