"""Stop the server before running offline commands or it may overwrite your changes."""

from __future__ import annotations

import argparse
import asyncio
import shlex
import sys

from ..app import DEFAULT_CONFIG, configure_modern, load_config
from . import Console, execute, load_commands
from .startup import settings


def open_offline(raw) -> Console:
    configure_modern(raw)
    from ..core.storage import SQLiteStorage
    from ..game.context import GameContext, load_seeds
    from ..game.store import AvatarStore
    srv = raw["server"]
    storage = SQLiteStorage(srv["storage"])
    game = GameContext(storage, AvatarStore(srv["storage"]), load_seeds(srv["seeds"]), raw.get("game", {}))
    load_commands(settings(raw).get("modules", ()))
    return Console(game, storage, live=False)


class Local:
    def __init__(self, raw) -> None:
        self.con = open_offline(raw)
        self.loop = asyncio.new_event_loop()

    def run(self, argv: list[str]) -> tuple[bool, str]:
        self.con.dry_run = False
        return self.loop.run_until_complete(execute(self.con, argv))

    def close(self) -> None:
        self.loop.close()
        self.con.game.avatars.close()
        self.con.storage.close()


def repl(target, prompt: str) -> int:
    print("type 'help' for commands, 'quit' to leave")
    while True:
        try:
            line = input(prompt)
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        try:
            argv = shlex.split(line)
        except ValueError as exc:
            print(f"error: {exc}")
            continue
        if not argv:
            continue
        if argv[0].lower() in ("quit", "exit", "q"):
            return 0
        _, out = target.run(argv)
        print(out)


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="python -m cnrserver.console", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(DEFAULT_CONFIG), help="server config (default server/config/cnrserver.toml)")
    ap.add_argument("--offline", action="store_true", help="edit the database directly (server must be stopped)")
    ap.add_argument("command", nargs=argparse.REMAINDER, help="command and arguments; none = interactive")
    args = ap.parse_args(argv)
    if not args.offline:
        print("This tool edits the database directly, so the server must be stopped. Pass --offline to confirm.\n"
              "While the server runs, type commands in the server window or on the web panel's console page.",
              file=sys.stderr)
        return 2
    target, prompt = Local(load_config(args.config)), "cnr(offline)> "
    try:
        if args.command:
            ok, out = target.run(list(args.command))
            print(out)
            return 0 if ok else 1
        return repl(target, prompt)
    finally:
        target.close()


if __name__ == "__main__":
    sys.exit(main())
