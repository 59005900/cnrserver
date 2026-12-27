from __future__ import annotations

import argparse
import asyncio
import logging

from .versions import list_versions
from .app import DEFAULT_CONFIG, load_config, start


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m cnrserver")
    ap.add_argument("--version", help="game version (overrides [server].version)")
    ap.add_argument("--list-versions", action="store_true", help="show installed definitions and exit")
    ap.add_argument("--config", default=str(DEFAULT_CONFIG), help="TOML config (default server/config/cnrserver.toml)")
    ap.add_argument("--public-host", help="IPv4 address or DNS name advertised to clients (overrides [server].public_host)")
    ap.add_argument("-v", "--verbose", action="store_true", help="debug logging (every KBE message)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        if args.list_versions:
            for version in list_versions():
                print(version.id, version.profile, version.status)
            return
        raw = load_config(args.config, args.public_host, args.version)
    except (ValueError, OSError) as exc:
        ap.error(str(exc))

    async def run() -> None:
        running = await start(raw)
        try:
            await running.stopped.wait()
        finally:
            await running.close()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
