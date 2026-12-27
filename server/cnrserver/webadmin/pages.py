from __future__ import annotations

import time
from dataclasses import dataclass, field
from html import escape

from .. import __version__
from ..console import when
from ..console.system import uptime
from ..core.bans import Ban

PANEL_BRAND = f"<b>cnrserver v{__version__}</b> control panel"

NAV = [("/", "overview"), ("/players", "players"), ("/workshop", "workshop"), ("/reports", "reports"), ("/rooms", "rooms"), ("/bans", "bans"), ("/mail", "mail"),
       ("/console", "console"), ("/log", "log"), ("/config", "config")]


def esc(value) -> str:
    return escape(str(value), quote=True)


@dataclass
class View:
    csrf: str
    line: str
    info: dict
    online: list
    rooms: list
    log: list
    seq: int
    flash: list = field(default_factory=list)
    nonce: str = ""


def hidden(v: View) -> str:
    return f'<input type="hidden" name="csrf" value="{esc(v.csrf)}">'


def table(head: list[str], rows: list[list], cls: str = "") -> str:
    out = [f'<table class="{cls}"><tr>' + "".join(f"<th>{esc(h)}</th>" for h in head) + "</tr>"]
    for row in rows:
        out.append("<tr>" + "".join(c if isinstance(c, Raw) else f"<td>{esc(c)}</td>" for c in row) + "</tr>")
    return "".join(out) + "</table>"


class Raw(str):
    pass


def cell(html_text: str) -> Raw:
    return Raw(f"<td>{html_text}</td>")


def box(title: str, rows: list[tuple]) -> str:
    return (f'<fieldset class="box"><legend>{esc(title)}</legend>'
            + table(["Metric", "Value"], [[k, val] for k, val in rows], "kv") + "</fieldset>")


def pre(text: str) -> str:
    return f"<pre>{esc(text)}</pre>"


def player_link(uid, name) -> str:
    return f'<a href="/player/{esc(uid)}">{esc(name or uid)}</a>'


def player_where(p: dict) -> str:
    parts = [f"({p['id']})"]
    if p.get("room"):
        parts.append(str(p["room"]))
    if not p.get("lobby", True):
        parts.append("no lobby")
    return " | ".join(parts)


def room_item(r: dict) -> str:
    bots = f"+{r['bots']} bots" if r["bots"] else ""
    names = "".join(f"<li>{player_link(i, n) if i else esc(n)}</li>"
                    for n, i in zip(r["players"], r["player_ids"])) or '<li class="dim">bots only</li>'
    return (f'<li><details><summary data-room="{esc(r["name"])}">{esc(r["mode"])} | {esc("Map " + r["map"] if r["map"] else r["name"])} '
            f'<span class="dim">({len(r["players"])}{bots})</span></summary><ul>{names}</ul></details></li>')


def layout(v: View, title: str, active: str, body: str, side: bool = True) -> str:
    info = v.info
    nav = " | ".join(f'<a href="{h}"{" class=on" if h == active else ""}>{n}</a>' for h, n in NAV)
    online = "".join(f'<li>{player_link(p["id"], p["name"])} <span class="dim">{esc(player_where(p))}</span></li>'
                     for p in v.online) or '<li class="dim">nobody</li>'
    rooms = "".join(room_item(r) for r in v.rooms) or '<li class="dim">no rooms</li>'
    flash = "".join(f'<div class="flash {"ok" if ok else "err"}">{pre(text)}</div>' for ok, text in v.flash)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>cnrserver - {esc(title)}</title><link rel="stylesheet" href="/static/panel.css">
<style id="bbc-colors" nonce="{esc(v.nonce)}"></style>
<script src="/static/panel.js" defer></script></head>
<body data-seq="{v.seq}">
<header class="top"><span>{PANEL_BRAND}</span><span id="status">{esc(v.line)}</span></header>
<nav class="bar"><span class="addr">Game Version: <b>{esc(info.get("version", ""))}</b> | Public Host address: <b>{esc(info.get("public_host", ""))}</b></span>
<span class="links">{nav} | <form method="post" action="/logout" class="inline">{hidden(v)}<button class="link">lock</button></form></span></nav>
<div class="wrap">
{f"""<aside class="side">
<details open><summary>Online players <span class="dim" id="online-count">({len(v.online)})</span></summary><ul id="online" class="list">{online}</ul></details>
<details open><summary>Rooms <span class="dim" id="rooms-count">({len(v.rooms)})</span></summary><ul id="rooms" class="list">{rooms}</ul></details>
</aside>""" if side else ""}
<main class="main">{flash}<h2>{esc(title)}</h2>
{body}
</main></div></body></html>"""


def login(error: str = "") -> str:
    err = f'<p class="flash err">{esc(error)}</p>' if error else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>cnrserver - sign in</title><link rel="stylesheet" href="/static/panel.css"></head>
<body><header class="top"><span>{PANEL_BRAND}</span><span>locked</span></header>
<main class="login">{err}<h2>Authentication required</h2>
<p>Type <code>panel</code> in the server window for a one-time sign-in link, or paste the console token from
<code>server/data/console.token</code>.</p>
<form method="post" action="/login" class="row"><input type="password" name="token" placeholder="console token"
autocomplete="current-password" autofocus size="34"><button>sign in</button></form></main></body></html>"""


def overview(v: View, events: list) -> str:
    i = v.info
    port_names = {"http": "HTTP", "kbe loginapp": "KBE login server", "kbe baseapp": "KBE lobby server"}
    for role, name in (("nameserver", "name"), ("master", "master"), ("gameserver", "game")):
        for protocol in ("tcp", "udp"):
            port_names[f"photon {role} {protocol}"] = f"Photon {name} server ({protocol.upper()})"
    boxes = [
        box("Server", [("Status", i["state"].capitalize()), ("Uptime", uptime(i.get("uptime", 0))),
                       ("Public host", i.get("public_host", "")), ("Errors logged", i.get("errors", 0)),
                       ("Warnings logged", i.get("warnings", 0))]),
        box("Players", [("Online", i["online"]), ("In the lobby", i.get("in_lobby", i["online"])),
                        ("Profiles in memory", i["in_memory"]),
                        ("Saved profiles", i.get("registered", "?")), ("Active bans", i.get("bans", "?"))]),
        box("Matches", [("Rooms", i.get("rooms", 0)), ("Players in rooms", i.get("in_rooms", 0)),
                        ("Bots", i.get("bots", 0))]),
        box("Ports", [(port_names.get(key, key), port) for key, port in i.get("ports", {}).items()]),
    ]
    problems = [e for e in v.log if e.levelno >= 30][-10:]
    return (f'<div class="boxes">{"".join(boxes)}</div>'
            f'<h4 class="section">Events</h4><p><a href="/config#events">Manage schedules</a></p>'
            + table(["Event", "Status", "Window"], [[e["name"], "Active" if e["active"] else "Inactive", e["window"]]
                                                    for e in events], "wide")
            + f'<h4 class="section">Rooms</h4>{rooms_table(v.rooms)}'
            f'<h4 class="section">Recent warnings and errors</h4>'
            + (table(["Time", "Level", "Logger", "Message"],
                     [[time.strftime("%H:%M:%S", time.localtime(e.time)), e.level, e.name, e.message]
                      for e in reversed(problems)], "wide") if problems else '<p class="dim">None</p>'))


def rooms_table(rooms: list) -> str:
    if not rooms:
        return '<p class="dim">no rooms</p>'
    return table(["Room", "Mode", "Map", "Players", "Bots", "Max", "Open", "Age"],
                 [[r["name"], r["mode"], f'Map {r["map"]}' if r["map"] else "-",
                   cell(", ".join(player_link(i, n) if i else esc(n) for n, i in zip(r["players"], r["player_ids"]))
                        or "-"), r["bots"], r["max"] or "-",
                   "yes" if r["open"] else "no", uptime(r["age"])] for r in rooms], "wide")


def rooms_page(v: View) -> str:
    return rooms_table(v.rooms)


PLAYER_SORTS = [("newest", "Newest first"), ("oldest", "Oldest first"), ("name", "Name (A-Z)"),
                ("level_high", "Highest level"), ("level_low", "Lowest level")]
PLAYER_SORT_KEYS = {key for key, _ in PLAYER_SORTS}


def players(v: View, rows: list, search: str, online_only: bool, sort: str = "newest") -> str:
    checked = " checked" if online_only else ""
    options = "".join(f'<option value="{esc(k)}"{" selected" if k == sort else ""}>{esc(label)}</option>'
                      for k, label in PLAYER_SORTS)
    form = (f'<form method="get" action="/players" class="row player-filters"><input name="q" value="{esc(search)}" '
            f'placeholder="name, username or ID" autofocus><label>Sort <select name="sort">{options}</select></label>'
            f'<label><input type="checkbox" name="online" value="1"{checked}> Online only</label>'
            f'<button>Search</button></form>')
    body = table(["Player ID", "Display name", "Username", "Lv.", "State"],
                 [[cell(player_link(r["id"], r["id"])),
                   "-" if r.get("pending") else cell(player_link(r["id"], r["name"])),
                   r["username"], r["level"], r["state"]] for r in rows], "wide")
    return form + body + f'<p class="dim">{len(rows)} shown</p>'


def kind_select(kinds: list[tuple[str, str]], name: str = "kind", blank: str = "", selected: str = "") -> str:
    from ..console.builtin import KINDS

    def attrs(k: str) -> str:
        kind = KINDS.get(k)
        return f' data-id="{int(kind.needs_id)}" data-stack="{int(kind.stack)}"' if kind else ""
    opts = (f'<option value="">{esc(blank)}</option>' if blank else "") + "".join(
        f'<option value="{esc(k)}"{" selected" if k == selected else ""}{attrs(k)}>{esc(label)}</option>'
        for k, label in kinds)
    return f'<select name="{esc(name)}">{opts}</select>'


def player(v: View, d: dict) -> str:
    uid = d["id"]
    weapons = [[w["name"], w["type"], f"Lv.{w['level']}" if w["level"] else "", w["grade"]] for w in d["weapons"]]
    armors = [[a["slot"], a["name"]] for a in d["armors"]]
    ban = d["ban"]
    banned = ban is not None and ban["active"]
    moderation = [("Banned", "Yes" if banned else "No")]
    if banned:
        moderation.append(("Until", ban["until"]))
        if ban["reason"]:
            moderation.append(("Reason", ban["reason"]))
    moderation.append(("Mailbox", f"{len(d['mail'])} mail, {sum(not m['read'] for m in d['mail'])} unread"))
    equipped = (f'<fieldset class="box"><legend>Equipped</legend>'
                + table(["Metric", "Value"], [["Skin", d["skin"]]], "kv")
                + "<h3 class=sub>Weapons</h3>" + table(["Weapon", "Type", "Lv", "Quality"], weapons, "kv")
                + "<h3 class=sub>Armor</h3>" + table(["Slot", "Armor"], armors, "kv") + "</fieldset>")
    mails = table(["ID", "Title", "Sent", "Attachments", "State"],
                  [[m["id"], m["title"], m["created"], ", ".join(m["attachments"]) or "-",
                    "Collected" if m["read"] else "Unread"] for m in d["mail"]], "wide") if d["mail"] else \
        '<p class="dim">empty</p>'
    def account_form(action: str, fields: str, button: str, confirm: str = "") -> str:
        return (f'<form method="post" action="/player/{uid}" class="inline">{hidden(v)}'
                f'<input type="hidden" name="action" value="{action}">{fields}<button>{button}</button></form>')
    account = {"registered": account_form("passwd", '<input type="password" name="password" size="14" '
                                          'placeholder="Set password" autocomplete="new-password" required>',
                                          "Reset password"),
               "guest": account_form("bindname", '<input name="username" size="14" placeholder="Set username" required>'
                                     '<input type="password" name="password" size="14" placeholder="Set password" '
                                     'autocomplete="new-password" required>', "Convert to account")}.get(d["account"], "")
    count = d["report_count"]
    severity = "high" if count >= 5 else "medium" if count >= 3 else "low" if count else "none"
    return (f'<p class="row"><span class="state {"on" if d["online"] else ""}">{esc(d["state"])}</span>'
            f'<a class="button reports-{severity}" href="/reports?target={uid}&amp;state=all" '
            f'title="Open and resolved reports matching this ID">Reports received ({count})</a>'
            f'<a class="button" href="/player/{uid}/inventory">Inventory editor</a>'
            f'<a class="button" href="/player/{uid}/friends">Friends &amp; messages</a>'
            f'<a class="button" href="/player/{uid}/workshop">Workshop</a>'
            f'<a class="button" href="/reports?reporter={uid}&amp;state=all">Reports sent</a>'
            f'<a class="button" href="/player/{uid}/log">Activity log</a>'
            f'<a class="button" href="/mail/new?to={uid}">Send mail</a></p>'
            + (f'<p class="row">{account}</p>' if account else "") +
            f'<div class="boxes">{box("Personal Info", d["info"])}{box("Currency", d["currency"])}{equipped}'
            f'{box("Props", d["props"])}{box("Inventory", d["owned"])}{box("Moderation", moderation)}</div>'
            f'<h4 class="section">Mailbox</h4>{mails}')


def friends(player, roster) -> str:
    back = f'<p>Back to {player_link(player.uid, player.props["name"])}</p>'
    if not roster:
        return back + '<p class="dim">No friends.</p>'
    return back + table(["ID", "Friend", "Level", "Status", "Conversation"], [
        [p.uid, cell(player_link(p.uid, p.props["name"])), p.props["level"],
         "Online" if p.connected else "Offline",
         cell(f'<a href="/player/{player.uid}/friends/{p.uid}">View messages</a>')]
        for p in roster], "wide")


def conversation(player, other, rows) -> str:
    url = f"/player/{player.uid}/friends"
    names = {p.uid: p.props["name"] for p in (player, other)}
    links = " and ".join(player_link(uid, name) for uid, name in names.items())
    body = f'<p><a href="{url}">Back to friends</a> | {links}</p>'
    if not rows:
        return body + '<p class="dim">No saved messages.</p>'
    if len(rows) > 50:
        body += f'<p><a href="{url}/{other.uid}?before={rows[49][0]}">Older messages</a></p>'
    return body + table(["Sent", "From", "Message"],
                        [[when(stamp), names[sender], text]
                         for _, sender, _, text, stamp, _ in reversed(rows[:50])], "wide conversation")


COLUMNS = {"weapon": [("Type", "type")], "armor": [("Slot", "type")], "trycard": [("Type", "type")],
           "debris": [("Type", "type"), ("Debris needed", "needed")], "card": [("Quality", "quality")]}
LEADING = {"weaponskin": [("Weapon", "weapon")], "weaponskindebris": [("Weapon", "weapon")]}


def inventory(v: View, uid: int, inv: dict, tabs: list[tuple[str, str]], search: str, show: str) -> str:
    kind = inv["kind"]
    here = f"/player/{uid}/inventory?kind={esc(kind)}&q={esc(search)}&show={esc(show)}"

    def form(action: str, inner: str, button: str, confirm: str = "", cls: str = "row") -> str:
        c = f' data-confirm="{esc(confirm)}"' if confirm else ""
        return (f'<form method="post" action="/player/{uid}/inventory" class="{cls}"{c}>{hidden(v)}'
                f'<input type="hidden" name="back" value="{here}"><input type="hidden" name="action" value="{action}">'
                f'{inner}<button>{button}</button></form>')

    def set_amount(kind_: str, item: str, amount: int) -> str:
        return (f'<form method="post" action="/player/{uid}/inventory" class="inline">{hidden(v)}'
                f'<input type="hidden" name="back" value="{here}"><input type="hidden" name="action" value="set">'
                f'<input type="hidden" name="kind" value="{esc(kind_)}"><input type="hidden" name="item" value="{esc(item)}">'
                f'<input name="count" type="number" min="0" size="10" value="{amount}"><button>Set</button></form>')

    amounts = [[label, cell(set_amount(k, item, n))] for k, item, label, n in inv["currency"]]
    top = (f'<div class="boxes wide-boxes"><fieldset class="box"><legend>Currency and props</legend>'
           + table(["Item", "Amount"], amounts, "kv") + "</fieldset>"
           f'<fieldset class="box actions"><legend>Level</legend>'
           + form("setlevel", f'<input name="level" type="number" min="1" max="100" value="{esc(inv["level"])}">', "Set")
           + "<h3>Moderation</h3>" + form("kick", "", "Kick", "Disconnect this player?")
           + form("ban", '<input name="duration" placeholder="7d, 12h or perm" size="12">'
                         '<input name="reason" placeholder="reason" size="22">', "Ban", "Ban this account?")
           + form("unban", "", "Unban") + "</fieldset></div>")
    counts = inv["counts"]
    tab_links = " ".join(
        f'<a href="/player/{uid}/inventory?kind={esc(k)}" class="chip{" on" if k == kind else ""}">{esc(label)}'
        + (f" ({counts[k]})" if k in counts else "") + "</a>" for k, label in tabs)
    show_opts = "".join(f'<option value="{o}"{" selected" if o == show else ""}>{label}</option>'
                        for o, label in (("all", "All"), ("owned", "Owned"), ("missing", "Not Owned")))
    search_form = (f'<form method="get" class="row"><input type="hidden" name="kind" value="{esc(kind)}">'
                   f'<input name="q" value="{esc(search)}" placeholder="name or ID"><select name="show">{show_opts}'
                   f'</select><button>Filter</button></form>')
    rows = []
    cols = [c for _, c in COLUMNS.get(kind, [])]
    for r in inv["rows"]:
        hidden_item = f'<input type="hidden" name="kind" value="{esc(kind)}"><input type="hidden" name="item" value="{r["id"]}">'
        if r["stack"]:
            act = set_amount(kind, str(r["id"]), r["amount"])
        elif r["owned"]:
            act = form("take", hidden_item, "Take", f"Take {r['name']} away?", cls="inline")
        else:
            act = form("give", hidden_item, "Give", cls="inline")
        rows.append([r["id"]] + [r[c] or "-" for _, c in LEADING.get(kind, [])] + [r["name"]]
                    + [r[c] or "-" for c in cols] + [r["detail"] or "-", cell(act)])
    listing = table(["ID"] + [h for h, _ in LEADING.get(kind, [])] + ["Name"] + [h for h, _ in COLUMNS.get(kind, [])]
                    + ["Owned", ""], rows,
                    "wide") if rows else '<p class="dim">nothing matches</p>'
    return (f'<p class="row"><a href="/player/{uid}">&larr; Back to profile</a></p>'
            f'{top}<h4 class="section">Inventory</h4><p class="tabs">{tab_links}</p>{search_form}{listing}'
            f'<p class="dim">{len(rows)} shown</p>')


def bans(v: View, rows: list[Ban] | None) -> str:
    if rows is None:
        return '<p>This storage does not support bans.</p>'
    now = int(time.time())
    listing = table(["Account ID", "Status", "Since", "Expires", "Reason"],
                    [[cell(player_link(b.account_id, b.account_id)), "Active" if b.active(now) else "Expired", when(b.created),
                      when(b.expires) if b.expires else "Permanent", b.reason or "-"]
                     for b in rows], "wide bans") if rows else '<p class="dim">No bans.</p>'
    return (f'<form method="post" action="/bans" class="row" data-confirm="Ban this account?">{hidden(v)}'
            f'<input name="id" placeholder="user id" size="10"><input name="duration" placeholder="7d, 12h or perm" '
            f'size="12"><input name="reason" placeholder="reason" size="28"><button>ban</button></form>'
            f'<form method="post" action="/bans" class="row">{hidden(v)}<input type="hidden" name="action" '
            f'value="unban"><input name="id" placeholder="user id" size="10"><button>unban</button></form>'
            f'<h4 class="section">All bans ({len(rows)})</h4>{listing}')


def mail(v: View, rows: list) -> str:
    body = table(["ID", "Title", "To", "Sent", "Expiry Date", "Attachments", "Collected", "Status"],
                 [[r["id"], cell(f'<a href="/mail/{r["id"]}">{esc(r["title"] or "(no title)")}</a>'), r["to"],
                   r["sent"], r["expires"], ", ".join(r["attachments"]) or "-", f'{r["read"]}/{r["held"]}',
                   r["status"]] for r in rows], "wide") if rows else '<p class="dim">No mail sent yet.</p>'
    return f'<p class="row"><a class="button" href="/mail/new">New mail</a></p>{body}'


def mail_preview(v: View, header: str, text: str, attachments: list) -> str:
    from .gamedata import bbcode_colors, bbcode_html
    att = "".join(f"<li>{esc(a)}</li>" for a in attachments)
    colors = bbcode_colors(header) + [c for c in bbcode_colors(text) if c not in bbcode_colors(header)]
    styles = (f'<style nonce="{esc(v.nonce)}">'
              + "".join(f".bbc-{c}{{color:#{c}}}" for c in colors) + "</style>") if colors else ""
    return (f'{styles}<div class="game-mail"><div class="gm-head" id="pv-head">{bbcode_html(header)}</div>'
            f'<div class="gm-text" id="pv-text">{bbcode_html(text)}</div>'
            f'<ul class="gm-att" id="pv-att">{att}</ul></div>')


def mail_detail(v: View, d: dict) -> str:
    withdraw = "" if d["status"] == "withdrawn" else (
        f'<form method="post" action="/mail/{d["id"]}" class="row" data-confirm="Withdraw this mail from every '
        f'mailbox? Rewards already collected stay.">{hidden(v)}<input type="hidden" name="action" value="withdraw">'
        f'<button>Withdraw</button></form>')
    facts = [("Title (list row)", d["title"]), ("To", d["to"]), ("Sent", d["sent"]), ("Expiry Date", d["expires"]),
             ("From", d["sender"] or "-"), ("Status", d["status"]), ("Collected / held", f'{d["read"]}/{d["held"]}')]
    recipients = table(["ID", "Name", "State"],
                       [[cell(player_link(r["id"], r["id"])), r["name"], r["state"]] for r in d["recipients"]],
                       "wide") if d["recipients"] else '<p class="dim">nobody has it yet</p>'
    return (f'<div class="cols"><fieldset class="box"><legend>In game</legend>'
            f'{mail_preview(v, d["header"], d["text"], d["attachments"])}</fieldset>'
            f'<div>{box("Details", facts)}{withdraw}</div></div>'
            f'<h4 class="section">Mailboxes</h4>{recipients}')


COLORS = [("FF0000", "red"), ("FF9900", "orange"), ("FFFF00", "yellow"), ("00FF00", "green"), ("00CCFF", "cyan"),
          ("3366FF", "blue"), ("C800FA", "purple"), ("FF66CC", "pink"), ("FFFFFF", "white"), ("999999", "grey")]


def mail_compose(v: View, kinds: list[tuple[str, str]], form: dict | None = None) -> str:
    f = form or {}
    to = f.get("to", "")
    swatches = "".join(f'<button type="button" class="swatch" data-color="{c}" title="{n}"></button>'
                       for c, n in COLORS)
    toolbar = ('<div class="toolbar row" data-for="mailtext">'
               '<button type="button" data-wrap="b"><b>B</b></button><button type="button" data-wrap="i"><i>I</i></button>'
               '<button type="button" data-wrap="u"><u>U</u></button><button type="button" data-wrap="s"><s>S</s></button>'
               '<button type="button" data-wrap="sub" title="subscript"><sub>sub</sub></button>'
               '<button type="button" data-wrap="sup" title="superscript"><sup>sup</sup></button>'
               f'{swatches}<input type="color" value="#ff9900" data-custom-color title="other colour">'
               '<button type="button" data-color-pick>colour</button></div>')
    att_rows = "".join(
        f'<div class="row att-row">{kind_select(kinds, f"att_kind_{i}", "(no attachment)")}'
        f'<input name="att_item_{i}" placeholder="item name or ID" size="14" list="items-{i}" hidden>'
        f'<datalist id="items-{i}"></datalist><input name="att_count_{i}" placeholder="amount" size="8" hidden></div>' for i in range(6))
    return f"""<form method="post" action="/mail/new" class="compose" data-confirm="Send this mail?">{hidden(v)}
<div class="cols"><div>
<fieldset class="box"><legend>Recipients</legend>
<input name="to" class="full" value="{esc(to)}" placeholder="all, or IDs: 100001,100002" size="34" required>
</fieldset>
<fieldset class="box"><legend>Message</legend>
<label class="field">Title <input name="title" id="mailtitle" value="{esc(f.get("title", ""))}" size="40" required></label>
<label class="field">Heading <input name="header" id="mailheader" value="{esc(f.get("header", ""))}" size="40"></label>
{toolbar}
<textarea name="text" id="mailtext" rows="8" cols="70">{esc(f.get("text", ""))}</textarea>
</fieldset>
<fieldset class="box"><legend>Attachments</legend>{att_rows}
</fieldset>
<fieldset class="box"><legend>Options</legend>
<label class="field">Expiry Date <input name="expires" value="{esc(f.get("expires", ""))}" placeholder="e.g. 14d (empty: never)" size="20"></label>
<label class="field">From <input name="from" value="{esc(f.get("from", ""))}" placeholder="optional" size="16"></label></fieldset>
<p class="row"><button class="primary">Send mail</button> <a href="/mail">cancel</a></p>
</div>
<fieldset class="box"><legend>Preview</legend>{mail_preview(v, f.get("header") or f.get("title", ""), f.get("text", ""), [])}</fieldset>
</div></form>"""


def console_page(v: View, history: list, commands: list) -> str:
    runs = "".join(f'<tr class="run {"ok" if ok else "err"}"><td><code>cnr&gt; {esc(line)}</code>'
                   f'{pre(out)}</td></tr>' for line, ok, out in history)
    if not runs:
        runs = '<tr><td>Type help or select a command below to get started.</td></tr>'
    cmds = table(["command", "what it does"],
                 [[cell(f'<a href="#line" data-cmd="{esc(c.name)}">{esc(c.usage)}</a>'), c.help] for c in commands],
                 "wide")
    return (f'<div class="terminal"><div id="transcript" tabindex="0">'
            f'<table aria-label="Command history">{runs}</table></div>'
            f'<form method="post" action="/console">{hidden(v)}<label for="line">cnr&gt;</label>'
            f'<input id="line" name="line" aria-label="Console command" autofocus autocomplete="off" '
            f'spellcheck="false"><button>run</button></form></div>'
            f'<h4 class="section">Commands</h4>{cmds}')


LOG_LEVELS = [("all", "All levels"), ("debug", "Debug+"), ("info", "Info+"), ("warning", "Warning+"),
              ("error", "Error+")]


def log_user(e) -> str | Raw:
    if e.avatar_id:
        text = player_link(e.avatar_id, e.avatar_id)
        if e.account_id and e.account_id != e.avatar_id:
            text += f' (account {player_link(e.account_id, e.account_id)})'
        return cell(text)
    if e.account_id:
        return cell(player_link(e.account_id, e.account_id))
    return "-"


def log_filters(action: str, level: str, logger: str, text: str, loggers: list[str],
                user: str = "", show_user: bool = False) -> str:
    options = "".join(f'<option value="{esc(k)}"{" selected" if k == level else ""}>{esc(label)}</option>'
                      for k, label in LOG_LEVELS)
    names = "".join(f'<option value="{esc(name)}"></option>' for name in loggers)
    user_field = (f'<label>user <input type="search" name="user" value="{esc(user)}" '
                  f'placeholder="user ID" size="10"></label>') if show_user else ""
    return (f'<form method="get" action="{esc(action)}" class="row">'
            f'<label>level <select name="level">{options}</select></label>'
            f'<label>logger <input name="logger" value="{esc(logger)}" placeholder="name contains" '
            f'list="log-names"></label>{user_field}'
            f'<label>message <input type="search" name="q" value="{esc(text)}" placeholder="text contains"></label>'
            f'<button>Filter</button> <a href="{esc(action)}">reset</a></form>'
            f'<datalist id="log-names">{names}</datalist>')


def log_table(entries: list, levelno: int, logger: str, text: str, show_user: bool,
              account_id: int | None = None, avatar_id: int | None = None, user: str = "") -> str:
    rows = [[time.strftime("%H:%M:%S", time.localtime(e.time)), e.level, e.name]
            + ([log_user(e)] if show_user else []) + [e.ip or "-", e.message] for e in reversed(entries)]
    head = ["time", "level", "logger"] + (["user"] if show_user else []) + ["IP address", "message"]
    attrs = (f' data-level="{levelno}" data-logger="{esc(logger)}" data-q="{esc(text)}"'
             + (' data-users="1"' if show_user else "")
             + (f' data-user="{esc(user)}"' if user else "")
             + (f' data-account="{account_id}"' if account_id else "")
             + (f' data-avatar="{avatar_id}"' if avatar_id else ""))
    return f'<div id="logtable"{attrs}>' + table(head, rows, "wide log-table") + "</div>"


def log_page(v: View, entries: list, level: str, levelno: int, logger: str = "", text: str = "",
             loggers: list[str] | None = None, user: str = "") -> str:
    return (log_filters("/log", level, logger, text, loggers or [], user=user, show_user=True)
            + log_table(entries, levelno, logger, text, True, user=user))


def player_log(v: View, uid: int, account_id: int | None, entries: list, level: str, levelno: int,
               logger: str = "", text: str = "", loggers: list[str] | None = None) -> str:
    return (f'<p><a href="/player/{uid}">Back to profile</a></p>'
            + log_filters(f"/player/{uid}/log", level, logger, text, loggers or [])
            + log_table(entries, levelno, logger, text, False, account_id, uid))


def config(v: View, raw: dict) -> str:
    def flat(d: dict, prefix: str = "") -> list:
        rows = []
        for k, val in d.items():
            if isinstance(val, dict):
                rows += flat(val, f"{prefix}{k}.")
            else:
                rows.append((f"{prefix}{k}", val))
        return rows

    boxes = []
    for name, section in raw.items():
        if not isinstance(section, dict):
            continue
        rows = flat(section)
        if name == "account":
            rows = [(key, f"{'Enabled' if value else 'Disabled'}. Allows guests to add a username "
                     "and password while keeping their progress." if key == "allow_binding" else value)
                    for key, value in rows if key != "allow_email_binding"]
        boxes.append(box(f"[{name}]", rows))
    return ('<h4 class="section">Server configuration</h4><div class="boxes">' + "".join(boxes) + "</div>")


def missing(v: View, text: str) -> str:
    return pre(text)
