from copy import deepcopy
from datetime import datetime, timezone
from functools import wraps

from . import CommandError, command
from ..game import events, offers, reports, settings
from ..http import shares, workshop_admin as workshop


def validated(fn):
    @wraps(fn)
    def run(con, args):
        try:
            return fn(con, args)
        except (ValueError, OverflowError) as exc:
            raise CommandError(str(exc)) from exc
    return run


def number(value):
    if not value.isdecimal() or len(value) > 19 or not 0 < int(value) < 2**63:
        raise CommandError("Expected a positive numeric ID.")
    return int(value)


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


@command("reports", "reports [<target ID>|by <player ID>] [open|resolved|all] [before <ID>] | resolve|reopen <ID>",
         "Review player reports.", live_only=True)
@validated
def review(con, args):
    if len(args) == 2 and args[0] in ("resolve", "reopen"):
        return reports.review(con.game, number(args[1]), args[0])
    before = None
    if len(args) >= 2 and args[-2] == "before":
        before = number(args.pop())
        args.pop()
    state = args.pop() if args and args[-1] in ("open", "resolved", "all") else "open"
    target = reporter = None
    if len(args) == 2 and args[0] == "by":
        reporter = number(args[1])
    elif len(args) == 1:
        target = number(args[0])
    elif args:
        raise CommandError("Use reports [target ID] or reports by <player ID>.")
    rows = reports.find(con.game, state, target, reporter, before)
    lines = []
    for row in rows[:50]:
        date = stamp(row["created"]) if row["created"] else "-"
        status = "resolved" if row["resolved"] else "open"
        lines.append(f'#{row["id"]} {date} {status}  {reports.target_kind(row["reason"])} {row["target"]}  reporter {row["reporter"]}  '
                     f'{reports.reason(row["reason"])}  {row["description"]!r}')
    if len(rows) > 50:
        lines.append(f'For older reports append before {rows[49]["id"]}')
    return lines or ["No matching reports."]


@command("workshop", 'workshop list [player ID] [page] | info|unpublish <share ID> | edit <share ID> "title" "description" | delete <player ID> <type> <slot> --confirm',
         "Browse, edit, unpublish or delete Workshop files.", live_only=True)
@validated
def creations(con, args):
    db = con.game.storage.workshop
    op = args.pop(0) if args else "list"
    if op == "list" and len(args) <= 2:
        sql, params = workshop.SELECT, []
        if args:
            sql += " AND u.avatar_id=?"
            params.append(number(args[0]))
        page = number(args[1]) if len(args) == 2 else 1
        if page > 10000000:
            raise CommandError("Page out of range.")
        rows = db.query(sql + " ORDER BY u.update_time DESC,u.avatar_id,u.type,u.idx LIMIT 51 OFFSET ?",
                        *params, 50 * (page - 1))
        lines = []
        for row in rows[:50]:
            state, name = workshop.entry(row)
            lines.append(f'Player {row["avatar_id"]}  type {row["type"]}  slot {row["idx"]}  '
                         f'share {row["id"] or "-"}  {state}  {name!r}')
        if len(rows) > 50:
            lines.append("More files available. Use workshop list <player ID> [page].")
        return lines or ["No creations."]
    form = {"action": op}
    if op == "delete" and len(args) == 4 and args[3] == "--confirm":
        key = tuple(map(number, args[:3]))
    elif (op in ("unpublish", "info") and len(args) == 1) or (op == "edit" and len(args) == 3):
        data = db.single("SELECT owner,kind,idx,info FROM workshop WHERE id=? AND shadow=0", number(args[0]))
        if not data:
            raise CommandError("No such listing.")
        key = tuple(data[:3])
        if op == "info":
            info = shares.read(data)
            return (f"Player {key[0]}  type {key[1]}  slot {key[2]}  version {info.version}  "
                    f"{info.downloads} downloads  {info.views} views\n{info.name!r}\n{info.detail!r}")
        if op == "edit":
            form.update(name=args[1], detail=args[2])
    else:
        raise CommandError("See help workshop. Account deletion requires --confirm.")
    row = workshop.get(con.game, key)
    if not row:
        raise CommandError("No such file.")
    form["version"] = workshop.version(row)
    return workshop.change(con.game, key, form)


@command("events", "events [home <easter_2019|xmas_2018|sakura_festival_2019|off> | spring|xmas2017 <on|off> | reset]",
         "Show or change which events are on.", live_only=True)
@validated
def festivals(con, args):
    game = con.game
    if not hasattr(game, "file_settings"):
        settings.load(game)
    values = settings.current(game, "events").copy()
    if args == ["reset"]:
        settings.save(game, "events", None)
    elif args:
        if len(args) == 2 and args[0] == "home" and args[1] in (*events.HOME_SLOT, "off"):
            values["home_event"] = "" if args[1] == "off" else args[1]
        elif len(args) == 2 and args[0] in ("spring", "xmas2017") and args[1] in ("on", "off"):
            values["spring_festival_2019" if args[0] == "spring" else "xmas_2017"] = args[1] == "on"
        else:
            raise CommandError("See help events.")
        settings.save(game, "events", values)
    return [f"{k} = {v or 'off'}" for k, v in settings.current(game, "events").items()]


@command("schedule", "schedule <season|contest> [key=value ... | reset]",
         "Show or change the season and contest schedules. Times are in UTC.", live_only=True)
@validated
def schedule(con, args):
    game = con.game
    if not hasattr(game, "file_settings"):
        settings.load(game)
    if not args or args[0] not in ("contest", "season"):
        raise CommandError("Choose schedule season or schedule contest.")
    section = args.pop(0)
    values = deepcopy(settings.current(game, section))
    if args == ["reset"]:
        settings.save(game, section, None)
    elif args:
        if section == "contest":
            start = settings.start_time(game, values)
            dates = {key: start + offset for key, offset in values["times"].items()}
        for arg in args:
            key, _, value = arg.partition("=")
            if section == "contest" and key in dates:
                dates[key] = settings.parse_date(value)
            elif section == "season" and key in ("start_time", "end_time"):
                values[key] = settings.parse_date(value)
            elif section == "season" and key in ("open_second", "close_second"):
                values[key] = settings.parse_time(value)
            elif section == "season" and key == "weekdays":
                values[key] = sorted({number(day) for day in value.split(",")})
            elif section == "contest" and key == "enabled" and value in ("on", "off"):
                values[key] = value == "on"
            elif section == "contest" and key in ("id", "minimum_level", "finalists"):
                values[key] = number(value)
            else:
                raise CommandError(f"Unknown schedule option {arg!r}.")
        if section == "contest":
            values["start"] = dates["open_time"]
            values["times"] = {k: t - values["start"] for k, t in dates.items()}
        settings.save(game, section, values)
    values = settings.current(game, section).copy()
    if section == "contest":
        start = settings.start_time(game, values)
        values.pop("start")
        values.update({k: stamp(start + t) for k, t in values.pop("times").items()})
    else:
        for key in ("start_time", "end_time"):
            values[key] = stamp(values[key])
        for key in ("open_second", "close_second"):
            values[key] = stamp(values[key])[11:]
    return [f"{key} = {value}" for key, value in values.items()]


OFFER_KEYS = {"price": "currentPrice", "original": "originalPrice", "stock": "totalCount", "perplayer": "perPlayer",
              "currency": "propsType"}


def offer_line(con, offer):
    from .builtin import KINDS, label
    reward = offer["reward"]
    kind = next((k for k in KINDS.values() if k.type == reward["type"]), None)
    what = (f"{kind.name} {label(con, kind, reward.get('itemId', 0))}" if kind and kind.needs_id
            else kind.name if kind else f"type {reward['type']}")
    if reward.get("num", 1) != 1 or (kind and not kind.needs_id):
        what = f"{reward.get('num', 1)} {what}"
    index = offer["itemIndex"]
    currency = offers.CURRENCIES[offer["propsType"]]
    return (f"#{index} {what}: {offer['currentPrice']} {currency} (was {offer['originalPrice']}), "
            f"sold {offers.sold(con.game, index)}/{offer['totalCount']}, {offer['perPlayer']} per player")


def offer_fields(offer, args):
    for text in args:
        key, sep, value = text.partition("=")
        if not sep or key.lower() not in OFFER_KEYS:
            raise CommandError(f"Unknown offer option {text!r}; use {', '.join(k + '=' for k in OFFER_KEYS)}.")
        if key.lower() == "currency":
            codes = {name: code for code, name in offers.CURRENCIES.items()}
            if value.lower() not in codes:
                raise CommandError("currency is coins or gems.")
            offer["propsType"] = codes[value.lower()]
        elif value.isdecimal() and len(value) < 11:
            offer[OFFER_KEYS[key.lower()]] = int(value)
        else:
            raise CommandError(f"{key} needs a whole number.")


@command("offers", "offers [add <kind> <item> [count] price=N [original=N] [currency=coins|gems] [stock=N] [perplayer=N] "
         "| set <#> key=value ... | remove <#> | resetsales <#> | reset]",
         "List or edit the limited offers. Players see changes after they sign in again.")
@validated
def limited_offers(con, args):
    from .builtin import parse_item
    game = con.game
    items = offers.current(game)
    action = args[0].lower() if args else ""
    if action == "reset" and len(args) == 1:
        offers.save(game, None)
    elif action == "add":
        rest = args[1:]
        split = next((i for i, a in enumerate(rest) if "=" in a), len(rest))
        kind, item_id, count = parse_item(con, rest[:split], 0)
        if count == "all" or count < 1:
            raise CommandError("The reward amount must be at least 1.")
        offer = {"itemIndex": offers.next_index(game), "propsType": 1, "totalCount": 1000, "perPlayer": 1,
                 "reward": {"type": kind.type, "itemId": item_id, "num": count}}
        offer_fields(offer, rest[split:])
        if "currentPrice" not in offer:
            raise CommandError("Set the sale price with price=N.")
        offer.setdefault("originalPrice", offer["currentPrice"])
        offers.save(game, items + [offer])
    elif action in ("set", "remove", "resetsales") and len(args) >= 2:
        index = number(args[1].lstrip("#"))
        offer = next((o for o in items if int(o["itemIndex"]) == index), None)
        if offer is None:
            raise CommandError(f"No offer #{index}; run offers to list them.")
        if action == "set":
            offer_fields(offer, args[2:])
            offers.save(game, items)
        elif action == "remove":
            offers.save(game, [o for o in items if o is not offer])
        else:
            offers.reset_sales(game, index)
    elif args:
        raise CommandError("See help offers.")
    lines = [offer_line(con, o) for o in offers.current(game)] or ["No limited offers."]
    source = "edited (offers reset restores seeds/store.toml)" if offers.edited(game) else "from seeds/store.toml"
    return lines + [f"Offers are {source}."]
