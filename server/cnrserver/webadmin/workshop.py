import gzip
import zlib
from datetime import datetime, timezone
from urllib.parse import urlencode

from ..game import contest
from ..http import shares
from ..http.workshop_admin import KINDS, SELECT, STATES, entry, version
from .pages import cell, esc, hidden, player_link, table

PAGE = 30


def path(row):
    return f'/workshop/{row["avatar_id"]}/{row["type"]}/{row["idx"]}'


def preview(game, key):
    if key[1] not in KINDS:
        return None
    db = game.storage.workshop
    row = db.single("SELECT preview FROM workshop WHERE owner=? AND kind=? AND idx=? AND shadow=0", *key)
    if row:
        data = row[0] or b""
    else:
        file = game.storage.get_user_file(*key)
        if not file:
            return None
        data = shares.embedded_preview(file.type, file.content)
    if data.startswith(b"\x1f\x8b"):
        try:
            data = gzip.decompress(data)
        except (OSError, EOFError, zlib.error):
            return None
    if data.startswith(shares.PNG):
        return data, "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return data, "image/jpeg"


def thumbnail(row, size):
    if not row["preview_size"] and (row["id"] or row["type"] not in shares.PREVIEW_FIELDS):
        return "-"
    return (f'<img class="creation" loading="lazy" src="{path(row)}/preview" '
            f'width="{size}" height="{size}" alt="No preview">')


def options(values, selected):
    return "".join(f'<option value="{k}"{" selected" if str(k) == selected else ""}>{v}</option>'
                   for k, v in values.items())


def rating(info):
    return f"{info.avgScore:.1f} ({info.reviews})" if info.reviews else "-"


def stats(game, info):
    db = game.storage.workshop
    when = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M") if t else "-"
    raters = db.query("SELECT uid,value FROM workshop_actions WHERE target=? AND action='rate' ORDER BY value DESC,uid", info.id)
    followers = db.query("SELECT uid FROM workshop_actions WHERE target=? AND action='content' ORDER BY uid", info.id)
    seen = {uid: t for uid, t in db.query("SELECT uid,time FROM workshop_downloads WHERE share=? ORDER BY time DESC", info.id)}
    holders = []
    for uid, blob in db.query("SELECT uid,source FROM workshop_copies"):
        if uid not in seen and shares.message(shares.U + "UserFileData").FromString(blob).shareId == info.id:
            holders.append((uid, 0))
    downloaders = sorted(seen.items(), key=lambda kv: -kv[1]) + holders
    spread = {n: sum(1 for _, v in raters if v == n) for n in range(5, 0, -1)}
    out = (f'<h4 class="section">Statistics</h4><p>{info.downloads} downloads | {info.views} views | '
           f'{info.currentViews} recent views | Rating {rating(info)} | {len(followers)} following</p>')
    if raters:
        out += "<p>" + " | ".join(f"{n} star: {c}" for n, c in spread.items()) + "</p>"
    out += table(["Rated by", "Stars"], [[cell(player_link(u, u)), v] for u, v in raters], "wide") if raters else '<p class="dim">No ratings yet.</p>'
    out += (table(["Downloaded by", "When (UTC)"], [[cell(player_link(u, u)), when(t) if t else "Before tracking"]
                                                     for u, t in downloaders], "wide")
            if downloaders else '<p class="dim">No tracked downloads. Counts from before tracking began have no names.</p>')
    out += (table(["Following"], [[cell(player_link(u, u))] for u, in followers], "wide")
            if followers else '<p class="dim">No followers.</p>')
    return out


def browse(game, q, owner=None, compact=False):
    base = f"/player/{owner}/workshop" if owner else "/workshop"
    search, kind, state = (q.get(k, "").strip() for k in ("q", "kind", "state"))
    number = q.get("page", "")
    page = int(number) if number.isascii() and number.isdigit() and len(number) < 8 else 1
    page = max(1, page)
    sql, args = SELECT, []
    if owner:
        sql += " AND u.avatar_id=?"
        args.append(owner)
    if kind in map(str, KINDS):
        sql += " AND u.type=?"
        args.append(int(kind))
    event = contest.active(game)
    db = game.storage.workshop
    if state == "published":
        sql += " AND w.id IS NOT NULL"
    elif state == "draft":
        sql += " AND w.id IS NULL AND c.source IS NULL"
    elif state == "copy":
        sql += " AND w.id IS NULL AND c.source IS NOT NULL"
    elif state == "contest":
        sql += " AND w.id IN (SELECT share FROM contest_entries WHERE contest=?)"
        args.append(event.id if event else 0)
    rows = []
    limit = 5 if compact else PAGE
    offset = (page - 1) * limit
    sql += " ORDER BY u.update_time DESC,u.avatar_id,u.type,u.idx"
    if not search:
        sql += " LIMIT ? OFFSET ?"
        args.extend([limit + 1, offset])
    results = db.query(sql, *args)
    if search:
        results = [r for r in results if search in (str(r["avatar_id"]), str(r["id"] or ""))
                   or search.casefold() in entry(r)[1].casefold()][offset:offset + limit + 1]
    ids = [r["id"] for r in results if r["id"]]
    entries = set()
    if event and ids:
        placeholders = ",".join("?" for _ in ids)
        entries = {r[0] for r in db.query("SELECT share FROM contest_entries WHERE contest=? "
                                         f"AND share IN ({placeholders})", event.id, *ids)}
    for row in results[:limit]:
        uid, sid = row["avatar_id"], row["id"]
        status, title = entry(row)
        title_link = f'<a href="{path(row)}">{esc(title or "Untitled")}</a>'
        updated = datetime.fromtimestamp(row["update_time"], timezone.utc).strftime("%Y-%m-%d %H:%M")
        info = shares.read(row) if sid else None
        rows.append([cell(thumbnail(row, 48)), cell(title_link), KINDS[row["type"]], sid or "-",
                     info.downloads if info else "-", rating(info) if info else "-",
                     *([] if owner else [cell(player_link(uid, uid))]),
                     STATES[status] + (" (contest)" if sid in entries else ""), updated])
    head = ["Preview", "Creation", "Type", "Share ID", "Downloads", "Rating", *([] if owner else ["Player ID"]), "Status", "Saved (UTC)"]
    body = table(head, rows, "wide creations") if rows else '<p class="dim">No matching creations.</p>'
    if compact:
        return f'<h4 class="section">Workshop - <a href="{base}">View all creations</a></h4>' + body
    links = []
    for label, number in (("Previous", page - 1), ("Next", page + 1)):
        if number < 1 or (number > page and len(results) <= limit):
            continue
        params = urlencode(dict(q=search, kind=kind, state=state, page=number))
        links.append(f'<a href="{base}?{esc(params)}">{label}</a>')
    return (f'<form class="row" method="get"><input name="q" value="{esc(search)}" placeholder="Title, player or share ID">'
            f'<select name="kind"><option value="">All types</option>{options(KINDS, kind)}</select>'
            f'<select name="state"><option value="">All statuses</option>{options(STATES, state)}</select>'
            f'<button>Search</button><a href="{base}">Clear</a></form>' + body + f'<p>{" | ".join(links)}</p>')


def detail(v, game, row):
    uid = row["avatar_id"]
    status, title = entry(row)
    token = hidden(v) + f'<input type="hidden" name="version" value="{version(row)}">'
    out = (f'<p><a href="/workshop">Workshop</a> | {player_link(uid, f"Player {uid}")} | '
           f'<a href="/player/{uid}/workshop">All creations by this player</a></p>'
           f'<div class="row">{thumbnail(row, 128)}<div><b>{esc(title)}</b>'
           f'<p>{KINDS[row["type"]]} slot {row["idx"]} - {STATES[status]} - {row["size"]:,} bytes</p></div></div>')
    if row["id"]:
        info = shares.read(row)
        event = contest.active(game)
        if event:
            votes = game.storage.workshop.query(
                "SELECT v.round,COUNT(v.uid) FROM contest_entries e LEFT JOIN contest_votes v "
                "ON e.contest=v.contest AND e.share=v.share WHERE e.contest=? AND e.share=? GROUP BY v.round",
                event.id, info.id)
            if votes:
                counts = dict(votes)
                out += (f'<p>Contest #{event.id} | Preliminary votes {counts.get(1, 0)} | Final votes {counts.get(2, 0)}</p>')
        out += (f'<p><a href="/reports?target={info.id}&amp;state=all">Check reports matching this share ID</a></p>'
                f'<p>Share #{info.id} | Version {info.version} | {info.downloads} downloads | {info.views} views</p>'
                f'<form class="settings" method="post">{token}<label>Title<input required maxlength="100" name="name" '
                f'value="{esc(info.name)}"></label><label>Description<textarea name="detail" maxlength="2000" '
                f'rows="4">{esc(info.detail)}</textarea></label><button name="action" value="edit">Save listing</button></form>')
        out += stats(game, info)
        if info.suitId:
            out += f'<p>Removing this listing also unpublishes suit #{info.suitId}.</p>'
        out += (f'<form method="post" data-confirm="Unpublish this listing and withdraw any contest entry?">{token}'
                '<button name="action" value="unpublish">Unpublish and keep account file</button></form>')
    else:
        out += '<p>This file has no public listing to edit.</p>'
    return out + (f'<form method="post" data-confirm="Permanently delete this file from player {uid} and remove any listing?">'
                  f'{token}<button class="danger" name="action" value="delete">Delete from account</button></form>')
