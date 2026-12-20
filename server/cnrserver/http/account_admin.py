from __future__ import annotations

import logging

from .. import console
from ..core import passwords
from ..core.storage import AccountRecord

log = logging.getLogger("cnrserver.http.account")

VISITOR, RIOVOX = 0, 1
IDP_NAMES = {VISITOR: "guest", RIOVOX: "username"}


def find(storage, ref) -> AccountRecord:
    text = str(ref).strip()
    rec = storage.get_account(int(text)) if text.isdigit() else None
    if rec is None:
        rec = storage.find_account(RIOVOX, text)
    if rec is None:
        raise ValueError(f"no account {text!r}")
    return rec


def _check(name: str | None, password: str, policy: passwords.Policy | None, force: bool) -> None:
    rules = policy or passwords.Policy()
    if not password:
        raise ValueError("empty password")
    if force:
        return
    if name is not None and not rules.name_ok(name):
        raise ValueError(f"username must be {rules.name_min}-{rules.name_max} characters matching "
                         f"{rules.name_pattern} (--force to override)")
    if not rules.password_ok(password):
        raise ValueError(f"password must be {rules.password_min}-{rules.password_max} characters matching "
                         f"{rules.password_pattern} (--force to override)")


def set_password(storage, ref, new_password: str, *, policy=None, force: bool = False) -> AccountRecord:
    rec = find(storage, ref)
    _check(None, new_password, policy, force)
    if rec.idp == VISITOR and not force:
        raise ValueError(f"account {rec.id} is a guest (its password is its device id); "
                         "bind a username first (--force to override)")
    storage.set_password(rec.id, passwords.hash_password(new_password))
    log.info("admin: password reset for account %d", rec.id, extra={"account_id": rec.id})
    return rec


def create_user(storage, name: str, password: str, *, account_id=None, policy=None, force: bool = False) -> AccountRecord:
    _check(name, password, policy, force)
    if storage.account_name_exists(name):
        raise ValueError(f"name {name!r} is taken")
    rec = storage.create_account(RIOVOX, name, passwords.hash_password(password), account_id=account_id)
    log.info("admin: created account %d (%s)", rec.id, name, extra={"account_id": rec.id})
    return rec


def bind_username(storage, ref, name: str, password: str, *, policy=None, force: bool = False) -> AccountRecord:
    rec = find(storage, ref)
    if rec.idp != VISITOR:
        raise ValueError(f"account {rec.id} already has the username {rec.account_name!r}")
    _check(name, password, policy, force)
    if storage.account_name_exists(name):
        raise ValueError(f"name {name!r} is taken")
    rec.idp, rec.account_name = RIOVOX, name
    storage.update_account(rec)
    storage.set_password(rec.id, passwords.hash_password(password))
    log.info("admin: bound account %d to username %r", rec.id, name, extra={"account_id": rec.id})
    return rec


def login_name(storage, avatar_id: int) -> str:
    rec = storage.get_account(int(avatar_id))
    if rec is None:
        raise ValueError(f"no account for user {avatar_id}")
    return describe(rec)


def describe(rec: AccountRecord) -> str:
    kind = IDP_NAMES.get(rec.idp, f"idp {rec.idp}")
    parts = [f"account {rec.id}: {kind} {rec.account_name!r}"]
    if rec.email:
        parts.append(f"email {rec.email}")
    parts.append(f"last login {console.when(rec.last_login_time)}")
    if rec.status:
        parts.append({1: "LOCKED", 2: "DELETING"}.get(rec.status, f"status {rec.status}"))
    return ", ".join(parts)


def _storage(con):
    if con.storage is None:
        raise console.CommandError("no account storage")
    return con.storage


def _run(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except ValueError as exc:
        raise console.CommandError(str(exc)) from None


@console.command("passwd", "passwd <player ID|username> <new password> [--force]",
                 "Change a player's password.",
                 aliases=("resetpw",))
def _cmd_passwd(con, args):
    args, opts = console.options(args, flags=("force",))
    ref, pw = console.arg(args, 0, "player ID or registered username"), console.arg(args, 1, "new password")
    if con.dry_run:
        return describe(_run(find, _storage(con), ref)) + " (dry run, unchanged)"
    rec = _run(set_password, _storage(con), ref, pw, force="force" in opts)
    return f"password set for {describe(rec)}"


@console.command("adduser", "adduser <username> <password> [--id ID] [--force]",
                 "Create a new login. If the ID is taken, the next free one is used.",
                 aliases=("createuser",))
def _cmd_adduser(con, args):
    args, opts = console.options(args, "id", flags=("force",))
    name, pw = console.arg(args, 0, "username"), console.arg(args, 1, "password")
    if len(args) > 2:
        raise console.CommandError("use --id ID to request an account ID")
    requested = None
    if "id" in opts:
        requested = _run(int, opts["id"])
        if not 1 <= requested <= 2147483647:
            raise console.CommandError("account ID must be between 1 and 2147483647")
    if con.dry_run:
        return f"would create {name!r} (dry run)"
    rec = _run(create_user, _storage(con), name, pw, account_id=requested, force="force" in opts)
    note = f"ID {requested} taken, " if requested and requested != rec.id else ""
    return f"{note}created {describe(rec)}. User profile created on first game login."


@console.command("bindname", "bindname <id> <username> <password> [--force]",
                 "Give a guest account a username and password so they can sign in on any device.")
def _cmd_bindname(con, args):
    args, opts = console.options(args, flags=("force",))
    ref = console.arg(args, 0, "account id")
    name, pw = console.arg(args, 1, "username"), console.arg(args, 2, "password")
    if con.dry_run:
        return describe(_run(find, _storage(con), ref)) + " (dry run, unchanged)"
    return f"bound {describe(_run(bind_username, _storage(con), ref, name, pw, force='force' in opts))}"


@console.command("whois", "whois <player ID|username>", "Show how a player signs in.",
                 aliases=("loginname",))
def _cmd_whois(con, args):
    return describe(_run(find, _storage(con), console.arg(args, 0, "player ID or registered username")))
