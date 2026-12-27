# Server development

The server runs HTTP, KBEngine and Photon in one process. This guide covers adding game request handlers, running tests and writing plugins. See the [server README](../README.md) for setup and the [server reference](SERVER.md) for configuration, seed data and the login sequence.

## Version definitions

Run `python -m cnrserver --list-versions` from the server directory to see installed definitions.
The CLI option `--version 8.2.0` overrides `[server].version`. Both default to 8.2.0 when omitted.

The [8.2.0 definition](../versions/8.2.0/version.toml) selects the modern profile and supplies paths relative to the repository root. Explicit server settings override the seed, catalogue and KBE defaults. Keep one definition per process. The Photon application version in the definition identifies the build. The existing `[photon.auth].app_versions` setting controls admission so both MatchBattle and LobbyMatch still work by default.

## Adding a game handler

Find the request under [Serverbound](../protocol/kbe/README.md#serverbound) in protocol/kbe/README.md. The table gives the name the client sends and the type of each argument. Look under [Clientbound](../protocol/kbe/README.md#clientbound) for the callback that returns the result. Protobuf messages arrive as `bytes`.

Create `server/cnrserver/game/<feature>.py`. The example below assumes you added a `prices` seed file at `server/seeds/prices.toml`.

```python
from . import profile

def register(registry, game):
    @registry.req("Avatar", "reqBuySystemSkin")
    def buy_skin(entity, skin_id):
        price = game.seeds["prices"]["skins"].get(str(skin_id), 0)      # data, not code
        if entity.props["gems"] < price:
            entity.client.onBuySystemSkinResult(-4, skin_id)
            return
        entity.set(gems=entity.props["gems"] - price)                   # Client_onUpdatePropertys
        rec = profile.avatar_record(entity)
        rec.avatar_data.setdefault("systemSkins", []).append(skin_id)   # AvatarData as protobuf JSON
        profile.save(game, entity)
        entity.client.onBuySystemSkinResult(200, skin_id)                 # Client_onRemoteMethodCall
```

Add the module to `FEATURES` in `game/__init__.py` before `unhandled`. You can use a regular or `async` function as a handler. Match each value you send to the KBE type the client expects. For INT32, use a Python integer within range. For a UINT8 flag, use 0 or 1. For a BLOB, use bytes.

Run the [game tests](#tests), then check the server log for `UNHANDLED Avatar(...)`. Each line identifies a request with no handler.

The 8.2.0 `ConstCode` result codes include 200 for success, 201 for an invalid parameter, -4 for not enough gems and -9 for a missing item. Check what the client's callback expects before you pick a code. Some callbacks carry only state and no code.

## Tests

The gameplay and bot tests need the item catalogue and maps from your [extracted 8.2.0 XAPK](../README.md). After extracting the XAPK, run the following commands from the repository root to install the requirements and run the tests.

```sh
python -m pip install -r server/requirements.txt
python -m unittest discover -s server/tests/game -p "test_*.py"
python -m unittest discover -s server/tests/http -p "test_*.py"
python -m unittest discover -s server/tests/kbe -p "test_*.py"
python -m unittest discover -s server/tests/photon -p "test_*.py"
```

## Plugins

Plugins add features such as bots to the original 8.2.0 game. They run in the server process through `cnrserver/plugins.py`. You can start the server and run its tests without installing any plugins.

Declare supported versions with `server_versions = ["8.2.0"]` in `plugin.toml` inside a package or in `example.plugin.toml` beside a single module named `example.py`. The loader skips incompatible plugins before importing them. Plugins without a manifest default to 8.2.0 only. Read the selected version from `host.version`.

You set up plugins in the `[plugins]` table:

```toml
[plugins]
path = ["bots"]                     # folders put on sys.path, relative to the repository root
modules = ["cnrbots.serverplugin"]  # imported in order at startup; remove an entry to switch it off
[plugins.cnrbots]                   # optional settings, handed to the module as host.options
```

Each module defines a regular or `async` function called `setup(host)`. The server calls it after creating the HTTP, KBE and Photon objects and before Photon accepts rooms. If the import or setup fails, the server logs the error and skips the module. It stores the return value of `setup` in `Running.plugins[module]` and calls the object's `close()` method at shutdown.

`host` is a `PluginHost` with these members:

| Member | Use |
|---|---|
| `options`, `config`, `root` | The module's `[plugins.<first name part>]` table, the whole config, and the repository root. |
| `game`, `http`, `registry`, `photon`, `world`, `match_hub` | The GameContext, the HTTP handler tables, the KBE request registry, the PhotonServer, its World, and the MatchBattle hub. |
| `console` | The live server's `console.Console`. Run commands with `await console.execute(host.console, argv)`. Its `running` field (ports, uptime, config) is set once the server is listening. |
| `add_room_extension(factory)` | Calls `factory(room_plugin)` for every new Photon room. The factory returns an observer or None. |
| `on_match_result(fn)`, `on_close(fn)` | Calls `fn` with every published MatchBattle result dict, or at shutdown. |

### Room observers

An observer is an object that a room calls when something happens in it. MatchBattle rooms call these observer methods, and each one is optional: `on_create(actor)`, `after_join(actor)`, `on_leave(actor)`, `on_raise_event(actor, code, data, params)`, `on_tick(now)`, `on_round_starting()`, `on_state(state)` and `on_close()`. Other room plugins can offer their own hooks with `self.notify(...)`.

An observer can add a player that has no network connection. First, add the actor with `room.add_virtual_actor(props, user_id)`. The room never sends data to this actor and never makes it the master client. Next, put it in the match with `match.add_virtual_player(actor, team, name, level)` and `match.refresh_player_list()`. Report its deaths with `match.player_over(...)`.

Results mark these players as `virtual`. They show on the scoreboard. Only players with a saved profile get rewards, rank and records.

### Console commands

Plugins add console commands with `console.command`. See [Adding commands](ADMIN_CONSOLE.md#adding-commands).
