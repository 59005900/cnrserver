# Optional PvP bots

The `cnrbots.serverplugin` plugin adds bots to Season Mode and custom rooms. You control them from the server console or the web panel.

## Install and enable

From the repository root, install the server and bot dependencies:

```sh
python -m pip install -r bots/requirements.txt
```

This installs the server requirements and NumPy. The bots use NumPy for movement and decisions. Then, start the server as described in the [server README](../README.md#start-the-server).

The [example config](../server/config/cnrserver.example.toml) loads the plugin at startup. To add bots manually and keep Season Mode rooms from filling automatically, use these settings in `server/config/cnrserver.toml`.

```toml
[plugins]
path = ["bots"]
modules = ["cnrbots.serverplugin"]

[plugins.cnrbots]
enabled = false
```

With `enabled = false`, you can still add bots from the console. If you omit `enabled`, the plugin uses the default in [bots.toml](seeds/bots.toml), which fills Season Mode rooms automatically.

To run the server without bots or their dependencies, remove `"cnrbots.serverplugin"` from `modules`. If you have no other plugins, leave `modules = []`. Restart the server after editing the file.

## Configuration

| File | Contents |
|---|---|
| [`seeds/bots.toml`](seeds/bots.toml) | Automatic filling (`enabled`), update interval, names and default `difficulty`. Skill for each difficulty, for bots without a tier. Roaming, weapon range, movement and look settings. `[matchbattle]` overrides keys for Season Mode. `team_size` (default 4, at most 6) is the team size that bots fill up to. |
| [`seeds/bot_tiers.toml`](seeds/bot_tiers.toml) | The tiers. Each tier sets an in-game level range, weapon pools, cards, armour and AI skill. `default_mix` sets the tier odds for random difficulty. |
| [`seeds/bots_brain.toml`](seeds/bots_brain.toml) | Weights for the bot brain's choices (`[weights]`) and brain settings for each tier. |
| `[plugins.cnrbots]` in `server/config/cnrserver.toml` | Overrides any `bots.toml` key for the server plugin. |

Difficulties are `easy`, `normal`, `hard`, `elite`, `pro` and `random`. `random` picks a tier for each bot. The odds come from `mix` in `bots.toml`, or from `default_mix` in `bot_tiers.toml` if there is no `mix`. Set `brain = "legacy"` in the bot config to use the older rule-based AI instead of the bot brain.

To keep your changes across restarts, edit the files below and restart the server. Console changes last only until the server restarts. A running `botclient` keeps the settings it loaded at startup.

## Console commands

Type these commands in the server window, or on the console page of the web panel. Use the room name or game ID that `bots list` shows. Put quotes around names that contain spaces:

```text
bots list
bots fill off
bots difficulty hard
bots add "Arena 1" 2 hard robber
bots remove "Arena 1" 1
bots remove "Arena 1" all
bots fill on
```

| Command | Effect |
|---|---|
| `bots list` | Lists live rooms with their players and bots. Also shows the auto-fill state, team size and default difficulty. |
| `bots fill [on\|off]` | Shows or sets automatic filling. A change affects Season Mode rooms that are not full yet. Bots already in rooms stay. |
| `bots difficulty [tier\|random]` | Shows or sets the default difficulty for bots you add from now on. |
| `bots add <room> [count] [difficulty] [cop\|robber]` | Adds 1 to 12 bots (default 1). The arguments after the room can come in any order. |
| `bots remove <room> [count\|all]` | Removes bots (default all). |

Each room type works differently:

- Season Mode (MatchBattle) rooms get virtual players that live inside the server. These bots earn no lasting rewards or rank. They leave when the last human leaves.
- Custom relay rooms get network clients that the server starts. They join through the local Photon master server. These bots join the team against the humans, so the team argument is ignored. A room can hold only one group of network bots at a time. `bots remove` disconnects the whole group, even if you give a count. Join errors happen in the background and show up in the server log.
- You cannot add bots to Abyss (Zombie) or SurvivalGame rooms.
