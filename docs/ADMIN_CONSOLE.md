# Admin console

Use the admin console to manage players, accounts, rewards, mail and bans. You can run the same commands in your browser from the [web admin panel](WEB_ADMIN.md). This guide also covers how to add your own commands.

Commands change the running game. The server saves the changes in its SQLite database. Online players see changes to balances, level, experience and VIP right away.

## Where to run commands

While the server runs, type commands in the server window or on the console page of the web panel. To run commands while the server is stopped, use offline mode.

### Server window

The server window accepts commands by default (`[console] stdin = true`).

Tab completes command names, item kinds for `give` and `take`, and logger names and levels for `log`. The Up and Down keys step through past commands. The history is saved in `[console] history_file` (default `server/data/console.history`). Commands that take a password (`passwd`, `adduser`, `createuser`, `bindname`) are never saved to the history.

A bar under the prompt shows uptime, players online, rooms and logged errors.

Without `prompt_toolkit`, you can still type commands. Their output appears between log lines. If the server runs as a service or you pipe its output, it has no terminal to read commands from.

### Web admin panel

See the [web admin panel](WEB_ADMIN.md) guide to enable the panel and sign in. Open **Console** to run commands while the server is running.

### Configuring the server when offline

Stop the server before making offline changes. It keeps online players' data in memory and will overwrite your changes the next time it saves.

Run these commands from the `server` directory:

```
python -m cnrserver.console --offline                   # interactive (type 'help'; 'quit' to leave)
python -m cnrserver.console --offline players           # one command, then exit (exit code 1 on error)
```

`--offline` edits the database with no server running. Without it, the tool tells you to stop the server and exits with code 2. `--config` picks a different server config.

Offline mode has no `kick` or `stop`, and it cannot push changes to players. It opens the database the same way the server does. So it also upgrades an old `accounts` table, like the server does (see [Usernames and passwords](SERVER.md#usernames-and-passwords)).

The older command `python -m cnrserver.admin list|max <id> [--dry-run]` still works. It runs the offline console.

## Stop the server

To shut the server down cleanly, run `stop` (or `shutdown`). You can also press Ctrl+C or Ctrl+D in the server window. The server closes client connections and saves every online player.

## Commands

`help` lists every command and how to use it. `help <command>` shows how to use one command.

"Live only" means the command works only while the server runs, not in offline mode.

| Command | What it does |
|---|---|
| `help [command]` | List all commands, or show how to use one. |
| `status` | Show uptime, players online and registered, rooms, bans, server state, the maintenance notice, errors and ports. |
| `groupstate [normal\|maintain]` | Show or set the server state. Live only. See [Maintenance](#maintenance). |
| `bulletin [text...\|clear]` | Show, set or clear the maintenance notice. Live only. See [Maintenance](#maintenance). |
| `maintenance [<minutes> <downtime>\|cancel]` | Warn players in the game that maintenance is coming. Live only. See [Maintenance](#maintenance). |
| `log [logger] [level]` | Show or change how much gets logged. Levels are `debug`, `info`, `warning`, `error`, `off` and `default`. A short logger name means `cnrserver.<name>`. |
| `stop` | Shut the server down cleanly. Live only. Also `shutdown`. |
| `panel` | Print a sign-in link for the web panel. It works once. Only there when the panel plugin is on. |
| `players [search] [--online] [--limit N]` | List players with their ID, name, level and whether they are online. Also `list` and `who`. |
| `info <id>` | Show a player's level, balances, VIP, item counts, ban and unread mail. |
| `kinds`, `items <kind> [search]` | List the item kinds you can give and take. Search the game for item IDs and names of one kind. |
| `give <id> <kind> [item] [count]` | Give a player items or currency. Online players see it at once, with no popup. |
| `take <id> <kind> [item] [count]` | Take items or currency from a player. Balances stop at 0. Equipped weapons and armor get unequipped, but one weapon always stays equipped. |
| `setlevel <id> <level>` | Set a player's level. Their experience is set to match. |
| `max <id> [--dry-run]` | Give a player everything at the top level. See [Grant everything](#grant-everything). |
| `reports` | [Review player and creation reports](#workshop-and-reports). |
| `workshop` | [Browse and moderate creations](#workshop-and-reports). |
| `events` | [Pick the home event and turn other events on or off](#event-settings). |
| `schedule` | [Show or change the season and Workshop schedules](#event-settings). |
| `offers` | [List or change the limited store offers](#limited-offers). |
| `contest` | Show the current [Workshop contest](WORKSHOP.md#workshop-contests) phase and the standings in each category. Live only. |
| `contest reports` | List open reports against contest entries. Live only. |
| `contest disqualify <share ID>` | Remove an entry. It cannot enter that category again until this contest ends. Live only. |
| `kick <id>` | Disconnect a player who is online. Live only. |
| `ban <id> [duration] [reason...]`, `unban <id>`, `bans [--all]` | Ban a player, lift a ban, or list bans. See [Bans](#bans). |
| `mail <id[,id...]\|all> <title> <text> [kind [item] [count]]... [--expires 7d] [--header H] [--from S]` | Send mail to players, with items if you want. See [Mail](#mail). |
| `mails [mail id] [--all]`, `unmail <mail id>`, `inbox <id>` | List sent mail, take a mail back, or show a player's mailbox. |
| `adduser`, `createuser`, `bindname`, `passwd`, `whois` | Manage logins. See [Accounts](#accounts). |

### Item kinds, items and durations

Kinds: `coins`, `gems`, `giftboxes`, `guildcoin`, `exp`, `vip` (days), `weapon`, `armor`, `skin`, `weaponskin`, `texture`, `mould`, `mapblock`, `effect`, `armoreffect`, `card`, `armorcard`, `trycard` (hours), `debris` (system weapon debris), `weapondebris`, `armordebris`, `skindebris`, `weaponskindebris`, `inlaydebris`, `stones`, `cores`/`components` (item = grade d/c/b/a/s), `doublecards`, `nickcards`.

An item can be a number ID, a name from the game's tables (`AK47`, `Cop_Helmet`) or its display key. Survival and custom copies above ID 1000 reuse the same names. So a name always picks the lowest ID.

Durations look like this: `30m`, `12h`, `7d`, `2w`, `1y`, `perm`.

More examples:

```
give 100001 weapon AK47
give 100001 card 12 5               # 5 inlay cards with id 12
give 100001 cores s 500
take 100001 gems 1000
mail all "Maintenance" "Back at 18:00.\nThanks!" gems 100 --expires 14d
mail 100001,100002 "Sorry" "Lost match refund" coins 5000 giftboxes 3
ban 100002 7d cheating
```

The game has no way to remove an item from an online player's screen. After `take`, the item stays visible to them until they sign in again.

### Grant everything

`max` gives a player everything. Use it for testing or as a gift. It gives:

- every weapon in `system_weapon.data`, at its top level and `maxGrade`
- every armor, skin, weapon skin, mould and texture pack in the game's tables
- 999 of each weapon effect and armor inlay card
- 999 of each weapon inlay card except SS
- 99,999 debris, stones, cores and components
- 9,999,999 coins, 999,999 gems and at least 9,999 gift boxes
- 365 days of VIP

## Workshop and reports

These commands work in the live console and on the [web panel](WEB_ADMIN.md#workshop). Each line says whether the target is a player or a share (a published creation). The report reason decides which.

| Command | What it does |
|---|---|
| `reports` | Show up to 50 open reports, newest first. Add `before 42` to see older ones. |
| `reports 100001 all` | Show open and resolved reports against ID 100001. |
| `reports by 100001 resolved` | Show resolved reports sent by player 100001. |
| `reports resolve 42`, `reports reopen 42` | Close or reopen report 42. The player is not punished. |
| `workshop list 100001 1` | List a player's files, one page at a time. Leave out the player and page to see the newest files from everyone. |
| `workshop info 12` | Show details of share 12. |
| `workshop edit 12 "Island" "Two team arena"` | Replace the public title and description. |
| `workshop unpublish 12` | Take the listing down and remove any contest entry. The player keeps the file. |
| `workshop delete 100001 3 2 --confirm` | Delete map slot 2 of player 100001. You cannot undo this. Check the player, file type and slot with `workshop list` first. |

## Event settings

Run `events` to see which events are on. To set the home event, use `events home easter_2019`, `events home xmas_2018`, `events home sakura_festival_2019` or `events home off`. Only one home event can run at a time. Use `events spring on` and `events xmas2017 off` to turn the other two events on or off.

Run `schedule season` or `schedule contest` to see the fields you can set. Set dates that belong together in one command. Times are in UTC. Weekdays go from Monday (1) to Sunday (7).

For example:

```text
schedule season weekdays=1,2,3,4,5 open_second=09:00 close_second=22:00
schedule contest minimum_level=4 finalists=10
schedule contest enabled=off
```

The server saves your changes in SQLite. To go back to the config file settings, use `events reset`, `schedule season reset` or `schedule contest reset`. Players see new schedules after they sign in again.

## Limited offers

`offers` lists the [limited offers](SERVER.md#limited-offers) shown in the home Activity "Limited" panel. It shows each offer's number, item, prices and sales. The web panel edits the same list (see [Limited offers](WEB_ADMIN.md#limited-offers)).

Examples:

```text
offers add weapon FRF2 price=2500 original=5000
offers add armor 1 price=300 original=600 currency=gems stock=50 perplayer=1
offers set 1 price=2000 stock=500
offers remove 2
offers resetsales 1
offers reset
```

`add` takes an item the same way `give` does, then options. You need `price`, the sale price. `original` defaults to the sale price. `currency` defaults to coins. `stock` is shared by all players and defaults to 1000. `perplayer` defaults to 1. The sale price cannot be higher than the original price.

`set` changes an existing offer. `remove` deletes an offer. New offers never reuse an old number, so old purchases do not count toward them. `resetsales` sets an offer's sales back to 0. `reset` goes back to `seeds/store.toml`. Players see changes after they sign in again.

## Accounts

These commands manage logins. For the account types players can create in the game and the `[account]` settings, see [Usernames and passwords](SERVER.md#usernames-and-passwords).

| Command | What it does |
|---|---|
| `adduser <username> <password> [--id ID] [--force]` | Create an account with a username. `createuser` does the same. |
| `bindname <id> <username> <password> [--force]` | Give a guest account a username and password. The player keeps their ID and progress. |
| `passwd <player ID\|username> <new password> [--force]` | Set a new password, for example when a player forgot theirs. Also `resetpw`. |
| `whois <player ID\|username>` | Show how a player signs in (guest device ID or username) and when they last did. Also `loginname`. |

`passwd`, `whois` and `bindname` take a player ID or a username. A number is tried as a player ID first. If a username is a number, use that account's player ID instead. Usernames and passwords must follow the `[account]` rules. `--force` skips those rules. `passwd` does not work on guest accounts, because a guest's password is its device ID.

### Create an account with a specific ID

Add `--id` to `adduser` or `createuser`. Replace the password placeholder before you run this:

```text
createuser UGCMAP <password> --id 1
```

IDs go from 1 to 2147483647. If the ID is taken, the server uses the next free ID above it and tells you. Check the ID in the reply. Existing accounts are never overwritten. A username that is already taken is refused. Guest and username accounts share the same IDs. On a new server, automatic sign-up starts at 100000 and skips IDs already in use.

A new account has no player profile until it first signs in to the game. That first sign-in creates the profile with the server's default display name. The login name and the in-game name are separate. Run `whois UGCMAP` to check the login. The web panel shows these accounts as Awaiting first login.

## Mail

`mail` saves one row in the `mails` table. The row holds who gets it (`all` or `one`), the title, the text, the attached items and the expiry. Mail to `all` reaches every player, including players who join later. It stays until it expires or you take it back with `unmail`. Each player gets their own copy in the `mailbox` table the next time the game asks for mail. Online players get an `onServerNotifyList` message (`mail`, type OFFICIAL), which lights up the mail icon. Other players see the icon when they next sign in (`getUnReadMessageCount`).

The game shows mail newest first, 12 per page. The list shows the date and title. Opening a mail shows the header and the text. The header is the title unless you set `--header`. `\n` in the text starts a new line. Opening a mail with no items marks it read.

Players select **Collect** to claim items attached to a message. The server grants the items with `game.rewards.grant` and sends `notifyReceiveReward` so the game can display them in the reward window. **Collect All** claims the items in every unread message. **Delete** removes all read messages at once. Players cannot delete individual messages. For mail that never expires, the game displays the number of days set by `display_expiry_days` in `seeds/mail.toml` (90 by default, an estimate).

## Maintenance

The 8.2.0 game cannot show your own text to players who are already playing. It has no world chat or system message. It does have two maintenance notices, and the server controls both.

`maintenance <minutes until start> <downtime minutes>` warns everyone in the game. It also warns anyone who signs in before the start. The game shows its own bubble when 10, 5 and 1 minutes are left: "The server will be shut down for maintenance in N mins, downtime: M mins." Start the warning at least 10 minutes ahead to get all three. You cannot change the text. `maintenance` shows the planned warning. `maintenance cancel` takes it back.

The warning does nothing when the time comes. Run `groupstate maintain` or `stop` yourself.

```text
maintenance 15 30
maintenance cancel
```

`groupstate maintain` puts the server into maintenance. The game checks this only when it starts. Anyone who opens the game sees the maintenance notice and cannot get in. Players already in the game stay. `bulletin <text>` sets the notice text. With no bulletin, the game shows its own maintenance text. The bulletin never shows while the state is normal. `groupstate normal` opens the server again.

Neither setting is saved. The server always starts in normal state with no bulletin.

```text
groupstate maintain
bulletin Back at 21:00 UTC with the new season.
groupstate normal
```

## Bans

`ban` saves a row in the `bans` table. The row holds the account ID, reason, start, end (0 means forever) and who banned them. If the player is online, they get kicked. The kick sends `Client_onKicked` with `SERVER_ERR_ACCOUNT_LOGIN_ANOTHER`, so the game stops trying to reconnect. It also replaces the session ID, so `reloginBaseapp` fails.

While the ban lasts, `/reqLogin` answers `Account_Lock` (5) with `account.statusTime` set to the ban's end. The game then shows "We have found that this account use to have irregularities. You won't be able to login game for {0} days." A permanent ban sends 2100-01-01, about 26,000 days. A KBE login with an older token gets `SERVER_ERR_ACCOUNT_LOCK`. Bans end on their own. `unban` lifts one early.

## Adding commands

Any module can add commands. The list of commands lives in `cnrserver/console/__init__.py`:

```python
from cnrserver import console

@console.command("hello", "hello <id>", "Say hello.", aliases=("hi",), live_only=False)
async def hello(con: console.Console, args: list[str]) -> str:   # sync functions work too
    p = con.player(console.user_id(args))      # online entity or offline DB record
    p.set(coins=p.props["coins"] + 1)            # pushed to the client when online
    p.save()
    return f"hello {p.describe()}"               # raise console.CommandError("...") on bad input
```

`Console` gives you `game` (GameContext), `storage`, `live`, `dry_run`, `running`, `photon`, `kbe`, `player(id)` and `kick(id)`. `Player` has `props`, `record`, `connected`, `set`, `save`, `notify(method, *args)` and `push_rewards(RewardList)`. To read arguments, use `arg`, `user_id`, `integer`, `duration`, `options` and `when`. To add lines to `info`, append to `console.INFO_LINES`.

A module's commands load when `cnrserver.app` imports the module. They also load when the module is in `console.MODULES` or in `[console] modules`. The new command then shows in `help`, in Tab completion and on the web panel's console page.

To make Tab complete a command's arguments in the server window, register a function that returns the choices: `terminal.ARGUMENTS[("hello", 1)] = lambda: [...]`. Import `terminal` from `cnrserver.console`. Position 1 is the first word after the command.
