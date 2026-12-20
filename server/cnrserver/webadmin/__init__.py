from __future__ import annotations

import logging

from .. import console
from ..console.startup import read_token, settings as console_settings
from .panel import DEFAULTS, Panel

log = logging.getLogger("cnrserver.webadmin")


async def setup(host) -> Panel:
    if host.console is None:
        raise RuntimeError("the web admin panel needs the unified server (python -m cnrserver)")
    cfg = {**DEFAULTS, **(host.config.get("webadmin") or {})}
    ccfg = console_settings(host.config)
    panel = await Panel(host.console, cfg, read_token(ccfg)).start()

    @console.command("panel", "panel", "Print a sign-in link for the web panel. It works for 2 minutes.",
                     live_only=True)
    def panel_cmd(con, args):
        return [f"open this within 2 minutes: {panel.login_url()}",
                f"or sign in at {panel.base_url()}/login with the token in {ccfg['token_file']}"]

    if cfg["bind"] not in ("127.0.0.1", "localhost", "::1"):
        log.warning("web admin panel listens on %s: anyone who reaches port %d can try the token, over plain HTTP",
                    cfg["bind"], panel.port)
    log.info("web admin panel on %s (type 'panel' here for a sign-in link)", panel.base_url())
    return panel
