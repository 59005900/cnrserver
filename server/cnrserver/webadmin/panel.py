from __future__ import annotations

import asyncio
import hmac
import json
import logging
import re
import secrets
import shlex
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs

from ..console import CommandError, execute
from ..console.system import status_info, status_line
from ..core import bans, logring
from ..http import workshop_admin
from ..http.server import HttpServer, Request, Response
from ..game import reports
from . import gamedata, moderation, offers as offers_admin, pages, prizes, schedules, workshop

log = logging.getLogger("cnrserver.webadmin")

STATIC = Path(__file__).with_name("static")
STATIC_TYPES = {"panel.css": "text/css; charset=utf-8", "panel.js": "text/javascript; charset=utf-8"}
CREATION = r"/workshop/([1-9][0-9]{0,17})/([0-9]{1,2})/([0-9]{1,10})"
COOKIE = "cnr_panel"
DEFAULTS = {"bind": "127.0.0.1", "port": 20021, "allowed_hosts": [], "session_hours": 12}
def csp_header(nonce: str = "") -> str:
    style = "style-src 'self'" + (f" 'nonce-{nonce}'" if nonce else "")
    return f"default-src 'self'; {style}; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"


SECURITY_HEADERS = {
    "Content-Security-Policy": csp_header(),
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}
LOCAL_BINDS = ("0.0.0.0", "", "::", "127.0.0.1", "localhost", "::1")
ACTIONS = {"give": ("kind", "item", "count"), "take": ("kind", "item", "count"), "setlevel": ("level",),
           "passwd": ("password",), "bindname": ("username", "password"), "kick": (), "ban": ("duration", "reason"), "unban": (), "mail": ("title", "text")}
LOG_LEVELS = {"all": logging.NOTSET, "debug": logging.DEBUG, "info": logging.INFO,
              "warning": logging.WARNING, "error": logging.ERROR}


@dataclass
class Session:
    csrf: str
    expires: float
    flash: list = field(default_factory=list)
    history: list = field(default_factory=list)


def html(body: str, status: int = 200, headers: dict | None = None) -> Response:
    return Response(status, body.encode("utf-8"), "text/html; charset=utf-8", dict(headers or {}))


def redirect(location: str, headers: dict | None = None) -> Response:
    return Response(303, b"", "text/plain", {"Location": location, **(headers or {})})


def form_of(req: Request) -> dict[str, str]:
    fields = parse_qs(req.body.decode("utf-8", "replace"), keep_blank_values=True)
    return {k: v[-1] for k, v in fields.items()}


def log_options(q: dict[str, str]) -> tuple[str, int, str, str]:
    level = q.get("level", "info").strip().lower()
    if level not in LOG_LEVELS:
        level = "info"
    return level, LOG_LEVELS[level], q.get("logger", "").strip(), q.get("q", "").strip()


class Panel:
    def __init__(self, con, cfg: dict, token: str) -> None:
        self.con, self.cfg, self.token = con, cfg, token
        self.sessions: dict[str, Session] = {}
        self.codes: dict[str, float] = {}
        self.failures = 0
        self.http = HttpServer(self, cfg["bind"], [int(cfg["port"])], log_requests=False, player_traffic=False)
        self.port = int(cfg["port"])

    async def start(self) -> "Panel":
        await self.http.start()
        self.port = self.http.bound_ports[0]
        return self

    async def close(self) -> None:
        await self.http.close()

    def base_url(self) -> str:
        bind = self.cfg["bind"]
        host = "127.0.0.1" if bind in ("0.0.0.0", "", "::") else (f"[{bind}]" if ":" in bind else bind)
        return f"http://{host}:{self.port}"

    def login_url(self) -> str:
        now = time.time()
        self.codes = {c: t for c, t in self.codes.items() if t > now}
        code = secrets.token_urlsafe(18)
        self.codes[code] = now + 120
        return f"{self.base_url()}/login?code={code}"

    def _new_session(self) -> tuple[str, str]:
        now, hours = time.time(), float(self.cfg["session_hours"])
        self.sessions = {k: s for k, s in self.sessions.items() if s.expires > now}
        sid = secrets.token_urlsafe(32)
        self.sessions[sid] = Session(secrets.token_urlsafe(24), now + hours * 3600)
        cookie = f"{COOKIE}={sid}; Path=/; HttpOnly; SameSite=Strict; Max-Age={int(hours * 3600)}"
        return sid, cookie

    def _session(self, req: Request) -> tuple[str, Session | None]:
        for part in req.headers.get("cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE:
                s = self.sessions.get(value)
                if s is not None and s.expires > time.time():
                    s.expires = max(s.expires, time.time() + float(self.cfg["session_hours"]) * 3600 / 2)
                    return value, s
        return "", None

    def allowed_host(self, host: str) -> bool:
        host = host.lower()
        local = {f"{h}:{self.port}" for h in ("127.0.0.1", "localhost", "[::1]")}
        if self.cfg["bind"] not in LOCAL_BINDS:
            local.add(f"{self.cfg['bind']}:{self.port}".lower())
        return host in local or host in {str(h).lower() for h in self.cfg.get("allowed_hosts") or ()}

    @staticmethod
    def same_origin(req: Request) -> bool:
        site = req.headers.get("sec-fetch-site")
        if site is not None and site not in ("same-origin", "none"):
            return False
        origin = req.headers.get("origin")
        if origin == "null":
            return site == "same-origin"
        return origin is None or origin == f"http://{req.headers.get('host', '')}"

    async def dispatch(self, req: Request) -> Response:
        try:
            resp = await self._route(req)
        except Exception:
            log.exception("web admin %s %s failed", req.method, req.path)
            resp = Response.text(500, "internal error (see the server log)")
        resp.headers = {**SECURITY_HEADERS, **resp.headers}
        return resp

    async def _route(self, req: Request) -> Response:
        if not self.allowed_host(req.headers.get("host", "")):
            return Response.text(421, "unknown Host header; add it to [webadmin] allowed_hosts")
        if req.method not in ("GET", "POST"):
            return Response.text(405, "method not allowed")
        if req.method == "POST" and not self.same_origin(req):
            return Response.text(403, "cross-site request refused")
        if req.path.startswith("/static/"):
            return self.static(req.path[len("/static/"):])
        if req.path == "/login":
            return await self.login(req)
        sid, session = self._session(req)
        if session is None:
            if req.path.startswith("/api/"):
                return Response(401, b'{"error": "sign in"}', "application/json")
            return redirect("/login")
        form: dict[str, str] = {}
        if req.method == "POST":
            form = form_of(req)
            if not hmac.compare_digest(form.get("csrf", "").encode(), session.csrf.encode()):
                return Response.text(403, "stale form; reload the page")
        return await self.page(req, sid, session, form)

    def static(self, name: str) -> Response:
        if name not in STATIC_TYPES:
            return Response.text(404, "not found")
        return Response(200, (STATIC / name).read_bytes(), STATIC_TYPES[name], {"Cache-Control": "no-cache"})

    async def login(self, req: Request) -> Response:
        code = (req.query.get("code") or [""])[0]
        if req.method == "GET" and code:
            if self.codes.pop(code, 0) > time.time():
                return redirect("/", {"Set-Cookie": self._new_session()[1]})
            return html(pages.login("That sign-in link has expired or was used already. Type 'panel' again."), 403)
        if req.method == "GET":
            return html(pages.login())
        if hmac.compare_digest(form_of(req).get("token", "").strip().encode(), self.token.encode()):
            self.failures = 0
            log.info("web admin: signed in from %s", req.peer)
            return redirect("/", {"Set-Cookie": self._new_session()[1]})
        self.failures += 1
        log.warning("web admin: wrong token from %s", req.peer)
        await asyncio.sleep(min(5.0, 0.5 * self.failures))
        return html(pages.login("Wrong token."), 403)

    async def run(self, argv: list[str]) -> tuple[bool, str]:
        log.info("web admin: %r", argv[0] if argv else "")
        return await execute(self.con, argv)

    def view(self, session: Session) -> pages.View:
        ring = logring.RING
        flash, session.flash = session.flash, []
        return pages.View(csrf=session.csrf, line=status_line(self.con), info=status_info(self.con),
                          online=online_players(self.con), rooms=rooms(self.con),
                          log=ring.since(0, logging.INFO, 40) if ring else [], seq=ring.seq if ring else 0,
                          flash=flash, nonce=secrets.token_urlsafe(16))

    async def page(self, req: Request, sid: str, session: Session, form: dict) -> Response:
        path, q = req.path.rstrip("/") or "/", {k: v[-1] for k, v in req.query.items()}
        if req.method == "POST":
            return await self.post(path, sid, session, form)
        if path == "/api/status":
            return self.api_status(int(q.get("since", "0") or 0))
        if path == "/api/items":
            return self.api_items(q.get("kind", ""))
        v = self.view(session)

        def show(title: str, active: str, body: str, status: int = 200, side: bool = True) -> Response:
            return html(pages.layout(v, title, active, body, side), status,
                        {"Content-Security-Policy": csp_header(v.nonce)})

        if path == "/":
            return show("Overview", "/", pages.overview(v, gamedata.events(self.con)))
        game = self.con.game
        if path == "/reports":
            try:
                return show("Reports", path, moderation.queue(v, game, q))
            except ValueError as exc:
                return show("Reports", path, pages.missing(v, str(exc)), 400)
        if path == "/workshop":
            return show("Workshop", path, workshop.browse(game, q))
        owner = re.fullmatch(r"/player/([1-9][0-9]{0,17})/workshop", path)
        if owner:
            uid = int(owner[1])
            return show(f"Workshop - Player {uid}", "/workshop",
                        f'<p>{pages.player_link(uid, "Back to player")}</p>' + workshop.browse(game, q, uid))
        creation = re.fullmatch(CREATION + "(/preview)?", path)
        if creation:
            key = tuple(map(int, creation.groups()[:3]))
            if creation[4]:
                image = workshop.preview(game, key)
                return Response(200, *image) if image else Response.text(404, "No preview")
            row = workshop_admin.get(game, key)
            if not row:
                return show("Workshop", "/workshop", pages.missing(v, "Creation not found"), 404)
            return show("Workshop creation", "/workshop", workshop.detail(v, game, row))
        if path == "/players":
            search, only, sort = q.get("q", ""), bool(q.get("online")), q.get("sort", "newest")
            if sort not in pages.PLAYER_SORT_KEYS:
                sort = "newest"
            return show("Players", "/players", pages.players(v, find_players(self.con, search, only, sort=sort),
                                                             search, only, sort))
        friends = re.fullmatch(r"/player/([0-9]{1,19})/friends(?:/([0-9]{1,19}))?", path)
        if friends:
            uid, peer = map(int, friends.groups("0"))
            before = q.get("before", str(2**63 - 1))
            if not re.fullmatch(r"[0-9]{1,19}", before) or not 0 < int(before) < 2**63:
                return show("Messages", "/players", pages.missing(v, "Invalid message cursor"), 400)
            try:
                if max(uid, peer) >= 2**63:
                    raise CommandError("Invalid user ID")
                player = self.con.player(uid)
                ids = player.record.extra.get("friends", [])
                if friends.group(2):
                    if peer not in ids:
                        raise CommandError("This player is not on the friend list.")
                    other = self.con.player(peer)
                    rows = self.con.game.avatars.messages(uid, peer, int(before), 51)
                    return show("Friend messages", "/players", pages.conversation(player, other, rows))
                roster = []
                for friend_id in ids:
                    try:
                        roster.append(self.con.player(friend_id))
                    except CommandError:
                        continue
                return show(f"Friends - {player.props['name']}", "/players", pages.friends(player, roster))
            except CommandError as exc:
                return show("Friends", "/players", pages.missing(v, str(exc)), 404)
        log_m = re.fullmatch(r"/player/([0-9]{1,19})/log", path)
        if log_m:
            uid = int(log_m.group(1))
            try:
                if uid >= 2 ** 63:
                    raise CommandError("Invalid user ID")
                player = self.con.player(uid)
                level, levelno, logger, text = log_options(q)
                ring = logring.RING
                entries = ring.query(level=levelno, logger=logger, text=text,
                                     account_id=player.record.account_id, avatar_id=uid, limit=1000) if ring else []
                loggers = ring.logger_names() if ring else []
                return show(f"Activity log - {player.props['name']} ({uid})", "/players",
                            pages.player_log(v, uid, player.record.account_id, entries, level, levelno,
                                             logger, text, loggers))
            except CommandError as exc:
                return show("Activity log", "/players", pages.missing(v, str(exc)), 404)
        m = re.fullmatch(r"/player/(\d+)(/inventory)?", path)
        if m:
            uid = int(m.group(1))
            try:
                if m.group(2):
                    kind = q.get("kind", "weapon")
                    kind = kind if kind in gamedata.TABS else "weapon"
                    search, filt = q.get("q", ""), q.get("show", "all")
                    inv = gamedata.inventory(self.con, uid, kind, search, filt)
                    tabs = [(k, gamedata.kind_name(k)) for k in gamedata.TABS]
                    return show(f"Inventory editor - {inv['name']} ({uid})", "/players",
                                pages.inventory(v, uid, inv, tabs, search, filt), side=False)
                d = gamedata.player_view(self.con, uid)
            except CommandError as exc:
                if not m.group(2) and self.con.storage is not None:
                    account = self.con.storage.get_account(uid)
                    if account:
                        summary = pages.box("Account", [("Player ID", uid),
                            ("Username", account.account_name if account.idp == 1 else "(guest)"),
                            ("State", "Awaiting first game login")])
                        return show(f"Player {uid}", "/players", summary)
                return show("Player", "/players", pages.missing(v, str(exc)), 404)
            return show(f"{d['name']} (Lv.{d['level']})", "/players", pages.player(v, d) + workshop.browse(game, {}, uid, compact=True))
        if path == "/rooms":
            return show("Rooms", "/rooms", pages.rooms_page(v))
        if path == "/bans":
            store = bans.of(self.con.storage)
            rows = store.all(include_expired=True) if store is not None else None
            return show("Bans", "/bans", pages.bans(v, rows))
        if path == "/mail":
            return show("Mail", "/mail", pages.mail(v, gamedata.mail_rows(self.con)))
        if path == "/mail/new":
            return show("New mail", "/mail", pages.mail_compose(v, named_kinds(), {"to": q.get("to", "")}))
        m = re.fullmatch(r"/mail/(\d+)", path)
        if m:
            d = gamedata.mail_detail(self.con, int(m.group(1)))
            if d is None:
                return show("Mail", "/mail", pages.missing(v, "No such mail."), 404)
            return show(f"Mail {d['id']}: {d['title']}", "/mail", pages.mail_detail(v, d))
        if path == "/console":
            from ..console import COMMANDS
            cmds = sorted(COMMANDS.values(), key=lambda c: c.name)
            return show("Console", "/console", pages.console_page(v, session.history, cmds))
        if path == "/log":
            level, levelno, logger, text = log_options(q)
            user = q.get("user", "").strip()
            uid = int(user) if user.isdigit() and int(user) < 2 ** 63 else (2 ** 63 - 1 if user else None)
            ring = logring.RING
            entries = ring.query(level=levelno, logger=logger, text=text,
                                 account_id=uid, avatar_id=uid, limit=1000) if ring else []
            loggers = ring.logger_names() if ring else []
            return show("Log", "/log", pages.log_page(v, entries, level, levelno, logger, text, loggers, user=user))
        prize_page = re.fullmatch(r"/config/(season|contest)/prizes", path)
        if prize_page:
            title, body = prizes.render(v, self.con, prize_page[1])
            return show(title, "/config", body)
        if path == "/config/offers":
            title, body = offers_admin.render(v, self.con)
            return show(title, "/config", body)
        if path == "/config":
            return show("Config", "/config", schedules.render(v, game) + offers_admin.summary(v, self.con)
                        + pages.config(v, masked(self.con_config())))
        return show("Not found", "", pages.missing(v, "No such page."), 404)

    async def post(self, path: str, sid: str, session: Session, form: dict) -> Response:
        creation = re.fullmatch(CREATION, path)
        report = re.fullmatch(r"/reports/([1-9][0-9]{0,17})", path)
        config = re.fullmatch(r"/config/(events|season|contest)", path)
        prize_page = re.fullmatch(r"/config/(season|contest)/prizes", path)
        offer_page = path == "/config/offers"
        if creation or report or config or prize_page or offer_page:
            game = self.con.game
            back = "/reports" if report else "/config" if config else path
            try:
                if creation:
                    key = tuple(map(int, creation.groups()))
                    result = workshop_admin.change(game, key, form)
                    if form["action"] == "delete":
                        back = f"/player/{key[0]}/workshop"
                elif prize_page:
                    result = prizes.update(game, prize_page[1], form)
                elif offer_page:
                    result = offers_admin.update(game, form)
                elif report:
                    result = reports.review(game, int(report[1]), form.get("action"))
                else:
                    result = schedules.update(game, config[1], form)
                session.flash.append((True, result))
            except (ValueError, KeyError, OverflowError) as exc:
                session.flash.append((False, str(exc) if isinstance(exc, ValueError) else "Check the form fields."))
            return redirect(back)
        if path == "/logout":
            self.sessions.pop(sid, None)
            return redirect("/login", {"Set-Cookie": f"{COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"})
        if path == "/console":
            line = form.get("line", "").strip()
            try:
                argv = shlex.split(line)
            except ValueError as exc:
                argv, result = [], (False, f"error: {exc}")
            if argv:
                result = await self.run(argv)
            if line:
                from ..console import lookup
                from ..console.terminal import PRIVATE
                cmd = lookup(argv[0]) if argv else None
                if not argv or (cmd and cmd.name in PRIVATE):
                    line = (cmd.name if cmd else "command") + " [hidden]"
                session.history = (session.history + [(line, *result)])[-30:]
            return redirect("/console")
        m = re.fullmatch(r"/player/(\d+)(/inventory)?", path)
        if m and form.get("action") == "set":
            session.flash.append(await self.set_amount(int(m.group(1)), form))
            back = form.get("back", "")
            return redirect(back if back.startswith(f"/player/{m.group(1)}/inventory") else path)
        if m and form.get("action") in ACTIONS:
            action = form["action"]
            argv = [action, m.group(1)] + [form[f].strip() for f in ACTIONS[action] if form.get(f, "").strip()]
            session.flash.append(await self.run(argv))
            back = form.get("back", "")
            return redirect(back if back.startswith(f"/player/{m.group(1)}/inventory") else path)
        if path == "/bans":
            uid = form.get("id", "").strip()
            if form.get("action") == "unban":
                argv = ["unban", uid]
            else:
                argv = ["ban", uid] + [form[f].strip() for f in ("duration", "reason") if form.get(f, "").strip()]
            session.flash.append(await self.run(argv))
            return redirect("/bans")
        if path == "/mail/new":
            argv = ["mail", form.get("to", "").strip(), form.get("title", ""), form.get("text", "")]
            for i in range(10):
                kind = form.get(f"att_kind_{i}", "").strip()
                if kind:
                    argv += [kind] + [form[f"att_{f}_{i}"].strip() for f in ("item", "count")
                                      if form.get(f"att_{f}_{i}", "").strip()]
            for opt in ("expires", "header", "from"):
                if form.get(opt, "").strip():
                    argv += [f"--{opt}", form[opt].strip()]
            ok, out = await self.run(argv)
            if not ok:
                v = self.view(session)
                v.flash.append((ok, out))
                return html(pages.layout(v, "New mail", "/mail", pages.mail_compose(v, named_kinds(), form)), 200,
                            {"Content-Security-Policy": csp_header(v.nonce)})
            session.flash.append((ok, out))
            sent = re.match(r"mail (\d+) sent", out)
            return redirect(f"/mail/{sent.group(1)}" if sent else "/mail")
        m = re.fullmatch(r"/mail/(\d+)", path)
        if m and form.get("action") == "withdraw":
            session.flash.append(await self.run(["unmail", m.group(1)]))
            return redirect(path)
        return Response.text(404, "not found")

    async def set_amount(self, uid: int, form: dict) -> tuple[bool, str]:
        kind, item = form.get("kind", ""), form.get("item", "").strip()
        try:
            target = int(form.get("count", "").strip())
            if target < 0:
                raise ValueError
            have = gamedata.current_amount(self.con, uid, kind, gamedata.item_number(item))
        except (ValueError, CommandError) as exc:
            return False, str(exc) if isinstance(exc, CommandError) else "enter a whole number, 0 or more"
        if target == have:
            return True, f"{kind} already {have:,}"
        argv = ["give" if target > have else "take", str(uid), kind] + ([item] if item else []) + [str(abs(target - have))]
        return await self.run(argv)

    def api_status(self, since: int) -> Response:
        ring = logring.RING
        entries = ring.since(since, logging.DEBUG, 200) if ring else []
        body = {"line": status_line(self.con), "info": status_info(self.con), "online": online_players(self.con),
                "rooms": rooms(self.con), "seq": ring.seq if ring else 0,
                "log": [{"seq": e.seq, "time": time.strftime("%H:%M:%S", time.localtime(e.time)), "level": e.level,
                         "levelno": e.levelno, "name": e.name, "message": e.message, "ip": e.ip,
                         "account_id": e.account_id, "avatar_id": e.avatar_id} for e in entries]}
        return Response(200, json.dumps(body, default=str).encode(), "application/json")

    def api_items(self, kind: str) -> Response:
        from ..console.builtin import KINDS
        k = KINDS.get(kind)
        rows = []
        if k is not None and k.needs_id:
            if k.grades:
                ids = sorted(gamedata.GRADE_ITEMS)
            else:
                from ..game import catalog
                ids = sorted(getattr(catalog.load(self.con.game), k.table)) if k.table else []
            rows = [{"id": i, "name": gamedata.item_name(self.con, kind, i)} for i in ids]
        return Response(200, json.dumps(rows).encode(), "application/json")

    def con_config(self) -> dict:
        return getattr(self.con.running, "config", None) or {}


def named_kinds() -> list[tuple[str, str]]:
    from ..console.builtin import KINDS
    return [(k, gamedata.kind_name(k)) for k in KINDS]


def online_players(con) -> list[dict]:
    lobby, in_rooms = con.lobby_online(), con.room_players()
    rows = []
    for uid in sorted(lobby | set(in_rooms)):
        entity = con.game.online.get(uid)
        rec = None if entity is not None else con.game.avatars.get(uid)
        props = getattr(entity, "props", None) or (rec.props if rec is not None else {})
        rows.append({"id": uid, "name": str(props.get("name", "")), "level": props.get("level", 0),
                     "room": in_rooms.get(uid, ""), "lobby": uid in lobby})
    return rows


def find_players(con, search: str = "", online_only: bool = False, limit: int = 200,
                 sort: str = "newest") -> list[dict]:
    game, search = con.game, search.strip().lower()
    online = {r["id"]: r for r in online_players(con)}
    ids = sorted(online) if online_only else game.avatars.recommendations(set(), 10 ** 9)
    rows = []
    usernames = con.storage.player_usernames() if hasattr(con.storage, "player_usernames") else {}
    if not online_only and hasattr(con.storage, "unlogged_users"):
        existing = set(ids)
        for uid, name in con.storage.unlogged_users():
            if uid in existing or (search and search not in name.lower() and search != str(uid)):
                continue
            rows.append({"id": uid, "name": name, "level": "-", "online": False,
                         "username": name, "pending": True, "state": "Awaiting first login"})
    for uid in ids:
        entity = game.online.get(uid)
        if entity is not None:
            props = entity.props
        else:
            rec = game.avatars.get(uid)
            if rec is None:
                continue
            props = rec.props
        name = str(props.get("name", ""))
        username = usernames.get(uid, "-")
        if search and search not in name.lower() and search not in (username or "").lower() and search != str(uid):
            continue
        o = online.get(uid)
        state = "" if o is None else ", ".join(
            x for x in ("online" if o["lobby"] else "", f"room {o['room']}" if o["room"] else "",
                        "" if o["lobby"] else "no lobby") if x)
        rows.append({"id": uid, "name": name, "level": props.get("level", 0), "online": o is not None,
                     "username": username or "(guest)", "state": state})

    def level(row: dict) -> int:
        try:
            return int(row["level"])
        except (TypeError, ValueError):
            return 0

    if sort == "oldest":
        rows.sort(key=lambda r: r["id"])
    elif sort == "name":
        rows.sort(key=lambda r: (r["name"].casefold(), r["id"]))
    elif sort == "level_high":
        rows.sort(key=lambda r: (bool(r.get("pending")), -level(r), -r["id"]))
    elif sort == "level_low":
        rows.sort(key=lambda r: (bool(r.get("pending")), level(r), r["id"]))
    else:
        rows.sort(key=lambda r: -r["id"])
    return rows[:limit]


def rooms(con) -> list[dict]:
    photon = con.photon
    if photon is None:
        return []
    now, out = time.monotonic(), []
    for room in list(photon.world.rooms.values()):
        humans = [a for a in room.actors.values() if not a.virtual]
        kind = type(room.plugin).__name__ if room.plugin is not None else (", ".join(room.plugin_names) or "relay")
        kind = kind.removesuffix("Plugin")
        out.append({"name": room.name, "type": kind, "mode": gamedata.ROOM_MODES.get(kind, kind),
                    "map": str(room.props.get("map") or ""),
                    "players": [str(a.name or a.user_id) for a in humans],
                    "player_ids": [str(a.user_id) if str(a.user_id).isdigit() else "" for a in humans],
                    "bots": len(room.actors) - len(humans), "max": room.max_players, "open": room.is_open,
                    "age": now - room.created_at})
    return out


SECRET = re.compile(r"token|password|secret|key", re.I)


def masked(value, key: str = ""):
    if isinstance(value, dict):
        return {k: masked(v, k) for k, v in value.items()}
    if SECRET.search(key) and isinstance(value, str) and value and not key.endswith("_file"):
        return "********"
    return value
