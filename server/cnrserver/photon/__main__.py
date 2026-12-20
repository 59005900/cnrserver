import argparse
import asyncio
import logging

from .config import load_config
from .server import run


def main() -> None:
    ap = argparse.ArgumentParser(prog="cnrserver.photon", description="Photon LoadBalancing relay for CnR 8.2.0")
    ap.add_argument("--config", help="JSON file merged over photon_defaults.json")
    ap.add_argument("--public-host", help="address handed to clients for the game server")
    ap.add_argument("-v", "--verbose", action="count", default=0)
    a = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if a.verbose > 1 else logging.INFO if a.verbose else logging.WARNING,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    cfg = load_config(a.config, {"public_host": a.public_host} if a.public_host else None)
    try:
        asyncio.run(run(cfg))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
