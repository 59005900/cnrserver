from __future__ import annotations

import argparse
import asyncio
import logging

from .config import KBEConfig
from .server import start


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m cnrserver.kbe")
    ap.add_argument("--config", help="JSON file with KBEConfig fields")
    ap.add_argument("--public-host", help="address sent to clients for the baseapp")
    ap.add_argument("-v", "--verbose", action="store_true", help="log every message")
    args = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = KBEConfig.from_file(args.config) if args.config else KBEConfig()
    if args.public_host:
        config.public_host = args.public_host

    async def run() -> None:
        await start(config)
        await asyncio.Event().wait()

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
