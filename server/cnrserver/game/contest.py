import logging
from copy import deepcopy
from dataclasses import dataclass

from .. import console
from ..proto import message
from . import events, hooks, mail, rewards

log = logging.getLogger(__name__)


def schedule(game):
    seed = game.seeds.get("contest", {}) if game else {}
    if not seed.get("enabled"):
        return None
    if getattr(game, "_contest_seed", None) == seed:
        return game._contest_info
    start = seed["start"]
    db = getattr(game.storage, "workshop", None)
    if start == "auto":
        start = game.now()
        if db:
            row = db.single("SELECT start FROM contest_calendar WHERE contest=?", seed["id"])
            if row:
                start = row[0]
    info = build_schedule(seed, start)
    if db:
        db.query("INSERT OR IGNORE INTO contest_calendar(contest,start) VALUES(?,?)", info.id, start)
    game._contest_seed, game._contest_info = deepcopy(seed), info
    return info


def build_schedule(seed, start):
    t = seed["times"]
    info = message("riovox.protocol.common.client.ElectionInfo")(
        id=seed["id"], type=seed["theme"], fileTypes=seed["file_types"],
        validTime=start + t["valid_time"], openTime=start + t["open_time"],
        firstPickTime=start + t["first_pick_time"], officialFilterTime=start + t["official_filter_time"],
        secondPickTime=start + t["second_pick_time"], bulletinTime=start + t["bulletin_time"],
        closeTime=start + t["close_time"])
    times = (info.openTime, info.firstPickTime, info.officialFilterTime, info.secondPickTime,
             info.bulletinTime, info.closeTime)
    if not info.id or not info.type or not info.fileTypes or not set(info.fileTypes) <= {1, 2, 3, 7, 8, 9, 10}:
        raise ValueError("contest.toml requires a positive ID, theme and publishable file types")
    if times != tuple(sorted(times)) or info.officialFilterTime >= info.secondPickTime or not (
            0 <= info.validTime <= info.officialFilterTime and info.openTime >= 0):
        raise ValueError("Invalid contest.toml schedule")
    if seed["minimum_level"] < 1 or seed["finalists"] < 1:
        raise ValueError("contest.toml minimum_level and finalists must be positive")
    return info


def active(game):
    info = schedule(game)
    if info and info.openTime <= game.now() <= info.closeTime:
        return info
    return None


def voting(info, now):
    return (info.firstPickTime <= now <= info.officialFilterTime
            or info.secondPickTime <= now <= info.bulletinTime)


def phase(info, now):
    if now < info.openTime:
        return "Upcoming"
    if now < info.firstPickTime:
        return "Submissions"
    if now <= info.officialFilterTime:
        return "First vote"
    if now < info.secondPickTime:
        return "Review"
    if now <= info.bulletinTime:
        return "Final vote"
    return "Results" if now <= info.closeTime else "Closed"


@dataclass
class Entry:
    share: int
    owner: int
    kind: int
    preliminary: int
    final: int


def standings(game, info):
    rows = game.storage.workshop.query(
        "SELECT e.share,e.owner,e.kind,count(CASE WHEN v.round=1 THEN 1 END),"
        "count(CASE WHEN v.round=2 THEN 1 END) FROM contest_entries e LEFT JOIN contest_votes v "
        "ON e.contest=v.contest AND e.share=v.share WHERE e.contest=? GROUP BY e.share "
        "ORDER BY e.kind,4 DESC,e.share", info.id)
    groups = {}
    for row in rows:
        entry = Entry(*row)
        if entry.kind in info.fileTypes:
            groups.setdefault(entry.kind, []).append(entry)
    if game.now() >= info.secondPickTime:
        limit = game.seeds["contest"]["finalists"]
        for entries in groups.values():
            entries[:limit] = sorted(entries[:limit], key=lambda x: -x.final)
    return groups


def visible(game, info):
    final = game.now() >= info.secondPickTime
    limit = game.seeds["contest"]["finalists"] if final else None
    return {entry.share: entry.final if final else entry.preliminary
            for group in standings(game, info).values() for entry in group[:limit]}


def prize_config(game):
    seed = game.seeds["contest"]
    return getattr(game, "overrides", {}).get(f"contest_prizes:{seed['id']}", seed["prizes"])


def prizes(seed, place):
    cfg = seed["prizes"]
    items = []
    if place <= min(seed["finalists"], len(cfg["vip_days"])):
        days = cfg["vip_days"][place - 1]
        if days:
            items.append({"type": rewards.VIP_DAY, "num": days})
        weapon = cfg["podium_weapon"]
    elif place <= seed["finalists"]:
        weapon = cfg["finalist_weapon"]
    elif place <= cfg["commemorative_limit"]:
        weapon = cfg["commemorative_weapon"]
    else:
        weapon = 0
    if weapon:
        items.append({"type": rewards.WEAPON, "itemId": weapon, "num": 1})
    if cfg["participation_boxes"]:
        items.append({"type": rewards.GIFT_BOX, "num": cfg["participation_boxes"]})
    return items


def settle(game):
    info = schedule(game)
    if not info or game.now() <= info.closeTime:
        return
    db = game.storage.workshop
    if db.single("SELECT settled FROM contest_calendar WHERE contest=?", info.id)[0]:
        return
    seed = {**game.seeds["contest"], "prizes": prize_config(game)}
    for kind, group in standings(game, info).items():
        for place, entry in enumerate(group, 1):
            mail.send(game, [entry.owner], f"Workshop contest {info.id} rewards",
                      f"Your creation #{entry.share} placed #{place} in category {kind}.",
                      prizes(seed, place),
                      delivery_key=f"contest/{info.id}/{kind}/{entry.owner}")
    db.query("UPDATE contest_calendar SET settled=1 WHERE contest=?", info.id)


def start_timer(game, loop):
    def check():
        nonlocal timer
        if timer:
            timer.cancel()
        info = schedule(game)
        if not info:
            return
        now = game.now()
        try:
            if now > info.closeTime:
                settle(game)
                return
            boundaries = (info.openTime, info.firstPickTime, info.officialFilterTime + 1,
                          info.secondPickTime, info.bulletinTime + 1, info.closeTime + 1)
            end = next(t for t in boundaries if t > now)
            if now >= info.openTime:
                stage = phase(info, now)
                level = game.seeds["contest"]["minimum_level"]
                texts = {
                    "Submissions": "Use Join Event when publishing your creation. Enter once per category.",
                    "First vote": f"Enter once per category. Players at level {level} or above can vote once per creation.",
                    "Review": "Submissions and preliminary voting have closed. Entries are under review.",
                    "Final vote": f"The finalists are ready. Players at level {level} or above can vote again.",
                    "Results": "Review the results in the Workshop. Report problems before prizes go out.",
                }
                mail.send(game, "all", f"Workshop contest {info.id} - {stage}", texts[stage],
                          expires=end, delivery_key=f"contest/{info.id}/news/{stage}")
            delay = end - now
        except Exception:
            log.exception("Workshop contest mail delivery failed")
            delay = 60
        timer = loop.call_later(min(delay, 3600), check)

    timer = None
    game.refresh_contest = check
    check()
    return lambda: timer and timer.cancel()


def register(game):
    schedule(game)

    def status():
        info = schedule(game)
        if not info:
            return "Workshop contest", False, "Disabled"
        window = events.window_text(info.openTime, info.closeTime)
        return (f"Workshop contest {info.id}", bool(active(game)), f"{phase(info, game.now())} ({window})")

    hooks.add(game, "event_status", status)


@console.command("contest", "contest [reports|disqualify <share ID>]", "Show Workshop contest standings or disqualify an entry.", live_only=True)
def contest_cmd(con, args):
    game = con.game
    info = schedule(game)
    if not info:
        return ["Workshop contest disabled"]
    if args == ["reports"]:
        rows = game.storage.workshop.query(
            "SELECT id,target,reporter,reason,description FROM reports WHERE contest=? AND resolved=0 ORDER BY id", info.id)
        return [f"Report {rid}  target {sid}  reporter {uid}  reason {reason}  {text!r}"
                for rid, sid, uid, reason, text in rows] or ["No contest reports"]
    if args:
        if (len(args) != 2 or args[0] != "disqualify" or not args[1].isdecimal()
                or len(args[1]) > 19 or int(args[1]) >= 2**63):
            raise console.CommandError("contest disqualify <share ID>")
        if not active(game):
            raise console.CommandError("Contest is closed")
        sid = int(args[1])
        with game.storage.workshop.transaction() as conn:
            row = conn.execute("SELECT owner,kind FROM contest_entries WHERE contest=? AND share=?",
                               (info.id, sid)).fetchone()
            if not row:
                raise console.CommandError("Unknown entry")
            conn.execute("INSERT INTO contest_bans VALUES(?,?,?)", (info.id, *row))
            conn.execute("DELETE FROM contest_entries WHERE contest=? AND share=?", (info.id, sid))
        return [f"Disqualified share {sid}"]
    lines = [f"Workshop contest {info.id} - {phase(info, game.now())}"]
    for kind, group in standings(game, info).items():
        for place, entry in enumerate(group, 1):
            lines.append(f"Type {kind} #{place}  share {entry.share}  player {entry.owner}  "
                         f"preliminary {entry.preliminary}  final {entry.final}")
    return lines
