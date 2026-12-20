from datetime import datetime, timezone
from urllib.parse import urlencode

from ..game import reports
from .pages import cell, esc, hidden, player_link, table


def queue(v, game, q):
    target, reporter, state = q.get("target", ""), q.get("reporter", ""), q.get("state", "open")
    rows = reports.find(game, state, target, reporter, q.get("before"))
    options = "".join(f'<option value="{k}"{" selected" if state == k else ""}>{k.title()}</option>'
                      for k in ("open", "resolved", "all"))
    out = (f'<form class="row"><input name="target" placeholder="Target ID" value="{esc(target)}">'
           f'<input name="reporter" placeholder="Reporter ID" value="{esc(reporter)}">'
           f'<select name="state">{options}</select><button>Filter</button><a href="/reports">Clear</a></form>')
    items = []
    for row in rows[:50]:
        rid, uid, sender = row["id"], row["target"], row["reporter"]
        kind = reports.target_kind(row["reason"])
        links = []
        if kind != "share":
            links.append(player_link(uid, f"Player {uid}") if uid in game.online or game.avatars.get(uid)
                         else f"Player {uid}")
        if kind != "player":
            share = game.storage.workshop.single("SELECT owner,kind,idx FROM workshop WHERE id=? AND shadow=0", uid)
            links.append(f'<a href="/workshop/{share[0]}/{share[1]}/{share[2]}">Share #{uid}</a>'
                         if share else f"Share #{uid} (unavailable)")
        if row["contest"]:
            links.append(f'Contest #{row["contest"]}')
        stamp = datetime.fromtimestamp(row["created"], timezone.utc).strftime("%Y-%m-%d %H:%M") if row["created"] else "-"
        action = "reopen" if row["resolved"] else "resolve"
        items.append([rid, stamp, cell(player_link(sender, sender)), cell("<br>".join(links) or str(uid)),
                      reports.reason(row["reason"]), row["description"], "Resolved" if row["resolved"] else "Open",
                      cell(f'<form method="post" action="/reports/{rid}">{hidden(v)}'
                           f'<button name="action" value="{action}">{action.title()}</button></form>')])
    out += table(["ID", "UTC", "Reporter", "Target", "Reason", "Description", "Status", ""],
                 items, "wide reports") if items else "<p>No matching reports.</p>"
    if len(rows) > 50:
        params = urlencode(dict(target=target, reporter=reporter, state=state, before=rows[49]["id"]))
        out += f'<p><a href="/reports?{esc(params)}">Older reports</a></p>'
    return out
