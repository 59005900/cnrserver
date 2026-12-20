from __future__ import annotations

import asyncio
import logging
import sys

from ..app import DEFAULT_CONFIG, load_http_config
from .app import build


def main() -> None:
    """Run only the HTTP services, with the settings from cnrserver.toml (or the file given), for debugging."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = load_http_config(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CONFIG)
    server, _ = build(config)
    for route in server.router.routes():
        logging.getLogger("cnrserver.http").info("route %s", route)
    try:
        asyncio.run(server.serve_forever())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
