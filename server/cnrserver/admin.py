"""Stop the server before running python -m cnrserver.admin list or python -m cnrserver.admin max <id> [--dry-run]."""

from __future__ import annotations

import sys


def max_account(game, avatar_id: int) -> dict:
    from .console import Console, CommandError
    from .console.builtin import max_player
    try:
        con = Console(game, game.storage)
        return max_player(con, con.player(avatar_id))
    except CommandError as exc:
        raise SystemExit(str(exc)) from None


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    config = []
    if "--config" in argv:
        i = argv.index("--config")
        config, argv[i:i + 2] = ["--config", argv[i + 1]], []
    if argv and argv[0] == "list":
        argv[0] = "players"
    if not argv or argv[0] not in ("players", "max"):
        print(__doc__)
        return 2
    from .console.__main__ import main as console_main
    return console_main([*config, "--offline", *argv])


if __name__ == "__main__":
    sys.exit(main())
