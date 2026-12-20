import hashlib

from ..game import contest
from ..proto import message
from . import shares, ugc
from .context import HttpContext

KINDS = {1: "Weapon", 2: "Skin", 3: "Map", 7: "Armor", 8: "Suit", 9: "Map prefab", 10: "Weapon prefab"}
STATES = {"published": "Published", "draft": "Unpublished", "copy": "Downloaded", "contest": "Contest entries"}
SELECT = """
SELECT u.avatar_id, u.type, u.idx, u.md5, u.create_time, u.update_time, length(u.content) AS size,
       w.id, w.info, length(w.preview) AS preview_size, c.source
FROM user_files u
LEFT JOIN workshop w ON w.owner=u.avatar_id AND w.kind=u.type AND w.idx=u.idx AND w.shadow=0
LEFT JOIN workshop_copies c ON c.uid=u.avatar_id AND c.kind=u.type AND c.idx=u.idx
WHERE u.type IN (1,2,3,7,8,9,10)
"""


def version(row):
    key = tuple(row[k] for k in ("avatar_id", "type", "idx", "md5", "create_time", "update_time", "id"))
    info = shares.read(row) if row["id"] else None
    if info:
        key += (info.version, info.name, info.detail, info.suitId)
    return hashlib.sha256(repr(key).encode()).hexdigest()


def entry(row):
    if row["id"]:
        info = shares.read(row)
        return "published", info.name
    if row["source"]:
        source = message(ugc.U + "UserFileData").FromString(row["source"])
        return "copy", source.name or f"Copy of #{source.shareId}"
    return "draft", f'{KINDS[row["type"]]} slot {row["idx"]}'


def get(game, key):
    return game.storage.workshop.single(SELECT + " AND u.avatar_id=? AND u.type=? AND u.idx=?", *key)


def change(game, key, form):
    row = get(game, key)
    if not row or form.get("version") != version(row):
        raise ValueError("This creation changed or was removed. Reload before trying again.")
    uid, kind, index = key
    action = form.get("action")
    db = game.storage.workshop
    if action == "delete":
        ctx = HttpContext(None, game.storage, game=game)
        req = message(ugc.U + "DelUserFileRequest")(type=kind, index=index)
        if not ugc.del_user_file(req, uid, ctx).isSuccess:
            raise ValueError("Could not remove the file.")
        return "Removed the file from the account."
    if not row["id"]:
        raise ValueError("This file is unpublished.")
    if action == "unpublish":
        shares.unpublish(db, *key)
        return "Unpublished the creation. The player still has the file."
    if action != "edit":
        raise ValueError("Unknown action.")
    info = shares.read(row)
    name, description = form.get("name", "").strip(), form.get("detail", "").strip()
    if not name or len(name) > 100 or len(description) > 2000:
        raise ValueError("Enter a title up to 100 characters and a description up to 2000 characters.")
    event = contest.active(game)
    if event and not description and db.single("SELECT 1 FROM contest_entries WHERE contest=? AND share=?", event.id, info.id):
        raise ValueError("Contest entries require a description.")
    info.name, info.detail, info.updateTime = name, description, game.now()
    info.version += 1
    with db.transaction() as conn:
        conn.execute("UPDATE workshop SET info=? WHERE id=?", (info.SerializeToString(), info.id))
        conn.execute("INSERT INTO workshop_versions VALUES(?,?,?,?)", (info.id, info.version, "Listing edited", info.updateTime))
    return "Updated the Workshop listing."
