# Server reference

This page lists the cnrserver settings, seed files and game features. To install, start and host the server, or to build a client, see the [server README](../README.md).

## Services and ports

One process runs every service. All services share one SQLite database file.

| Subsystem | Package | Default ports | Docs |
|---|---|---|---|
| Riovox HTTP services (front `/startCheck`, ACCOUNT, DATA, MSG, PUSH, SOCIAL, UGC, PAY) | `cnrserver.http` | 8080 | [HTTP_SERVICES.md](HTTP_SERVICES.md) |
| KBEngine loginapp + baseapp (lobby, economy, matchmaking) | `cnrserver.kbe` | 20013, 20015 | [KBENGINE.md](KBENGINE.md) |
| Game logic behind the KBE `Avatar` | `cnrserver.game` | | [Gameplay features](#gameplay-features) |
| Photon name server, master and game server (matches) | `cnrserver.photon` | TCP 4533/4530/4531, UDP 5058/5055/5056 | [PHOTON.md](PHOTON.md) |

For debugging, run individual services with `python -m cnrserver.http`, `python -m cnrserver.kbe` or `python -m cnrserver.photon`. The standalone HTTP service reads the same sections of `cnrserver.toml` as the combined server. To use a different file, pass its path as the first argument.

To run only the Photon server, use `cd server && python -m cnrserver.photon -v --public-host <LAN or WAN IP>`. It listens on the Photon ports in the table. `--config` takes a JSON file, which is merged over `cnrserver/photon/photon_defaults.json`. When the Photon server runs alone, the MatchBattle room balances teams as players join. It keeps results in memory only.

### Photon over TCP or UDP

The client uses the connection type listed for `Photon` in `/startCheck`. By default, the combined server advertises TCP on the master port, 4530. TCP handles retransmission and generally works better through NAT routers and firewalls. It also delivers messages in order. On an unreliable mobile connection, a lost packet can delay newer position updates even when Photon could skip the missing update. Only the project's test client has been tested with UDP. To try UDP with the 8.2.0 client, set `protocol = "udp"` and `port = 5055` under `[servers.Photon]`.

## Configuration

The server reads `server/config/cnrserver.toml` if that file exists. If not, it uses the [example config](../server/config/cnrserver.example.toml). To use another file, pass `--config <file.toml>`.

### `[server]`

| Setting | Default | Purpose |
|---|---|---|
| `public_host` | `127.0.0.1` | Address that clients use for HTTP, KBE and Photon. Use an IPv4 address or a DNS name. The game always gets an IPv4 address, because the client rewrites Photon host names. A DNS name is looked up at startup and then every minute (`core/publichost.py`). When the address changes, the server updates every address it gives out. If the first lookup fails, the server does not start. If a later lookup fails, the server keeps the last address. `--public-host` on the command line overrides this setting. |
| `storage` | `server/data/cnr.sqlite` | The shared SQLite database file. Use `":memory:"` to throw away all changes when the server stops. |
| `seeds` | `server/seeds` | Folder with the [game data](#seed-data). |
| `require_session` | `true` | Players need a token from `/reqLogin` to enter the KBE lobby. |

### `[kbe]`

KBE (KBEngine) is the lobby server.

| Setting | Default | Purpose |
|---|---|---|
| `bind_host` | `0.0.0.0` | Network interface for both TCP listeners. |
| `loginapp_port` | `20013` | Port for the first connection after HTTP login. |
| `baseapp_port` | `20015` | Port for the lobby connection after KBE login. |
| `require_loginapp` | `true` | A client must log in through the loginapp before it connects to the baseapp. |
| `pending_login_ttl` | `60` | Seconds before an unused loginapp login expires. |
| `strict_versions` | `false` | Reject clients whose engine or script version does not match. |
| `server_version`, `server_script_version` | Unset | Override the engine and script versions. |
| `first_entity_id` | `1` | First entity ID given out at runtime. |
| `props_before_proxies` | `false` | Send all properties before creating the client proxy. By default only fixed-size numeric Avatar properties go first. |
| `proxy_entity_type` | `Avatar` | Entity type the client controls. |
| `message_table`, `entity_defs` | [Bundled definitions](../server/cnrserver/kbe/config.py) | Files that define the KBE messages and entities. |

### `[photon]`

`listen_host` defaults to `0.0.0.0`. Each role has an `enabled` switch and its own `tcp` and `udp` ports.

| Section | `enabled` | `tcp` | `udp` |
|---|---|---|---|
| `[photon.roles.nameserver]` | `true` | 4533 | 5058 |
| `[photon.roles.master]` | `true` | 4530 | 5055 |
| `[photon.roles.gameserver]` | `true` | 4531 | 5056 |

Your settings are merged over the [Photon defaults](../server/cnrserver/photon/photon_defaults.json). See [Photon](PHOTON.md) for the match protocol.

### `[game]`

| Setting | Default | Purpose |
|---|---|---|
| `home_event` | `"easter_2019"` | Picks the [home-screen event](#home-slot-events). An empty string turns the slot off. |
| `spring_festival_2019` | From the event seed | Overrides the separate Spring Festival switch. |

### `[plugins]` and `[plugins.cnrbots]`

| Setting | Default | Purpose |
|---|---|---|
| `path` | `["bots"]` | Extra folders to search for modules, relative to the repository root. |
| `modules` | `["cnrbots.serverplugin"]` | [Plugins](#plugins) to load at startup. Add `"cnrserver.webadmin"` to turn on the web panel. |
| `[plugins.cnrbots] enabled` | From [bots.toml](../bots/seeds/bots.toml) | Set to `false` to stop automatic Season Mode bots. The `bots add` command still works. |

### `[http]`

| Setting | Default | Purpose |
|---|---|---|
| `bind_host` | `0.0.0.0` | Network interface for HTTP requests. |
| `ports` | `[8080]` | Ports to listen on. All services can share one port. |
| `strict_tokens` | `false` | Reject unknown [session tokens](#session-tokens). With `false`, these requests run as anonymous. |
| `log_requests` | `true` | Write HTTP requests to the log. |

### `[public]`

| Setting | Default | Purpose |
|---|---|---|
| `protocol` | `"http"` | Protocol given to clients. |
| `host` | `[server] public_host` | Address of the web services. Leave it unset to use `public_host`. Set a DNS name to serve the web services under that name, for example over HTTPS behind a proxy. See [Using HTTPS](../README.md#using-https-for-the-http-service). KBE and Photon always use `public_host`. |
| `port` | `8080` | Port that clients connect to. |

### `[servers.<service>]`

Use `protocol`, `host` and `port` to change the address that `/startCheck` gives for one service. These settings do not open any ports.

| Section | Default address |
|---|---|
| `[servers.ACCOUNT]`, `[servers.DATA]`, `[servers.MSG]`, `[servers.PUSH]`, `[servers.SOCIAL]`, `[servers.UGC]`, `[servers.PAY]` | Inherit `[public]`. See [HTTP services](HTTP_SERVICES.md). |
| `[servers.S3]` | Inherits `[public]` with `address_includes_port = true`, because the download client uses the address exactly as given. |
| `[servers.KBE]` | TCP on `loginapp_port`. |
| `[servers.Photon]` | TCP on the Photon master port. |

### `[front]`

| Setting | Default | Purpose |
|---|---|---|
| `code` | `"Success"` | Response code for `/startCheck`. |
| `group_id` | `"1"` | Server group ID. |
| `group_name` | `"cnrserver"` | Group name that clients show. |
| `required_game_version` | `""` | Empty accepts any version. Set a version to show the update screen to clients with a different version. |
| `platform_config` | `{ state = 0 }` | Platform settings sent at startup. |

Maintenance is not a config setting. Use the `groupstate`, `bulletin` and `maintenance` [console commands](ADMIN_CONSOLE.md#maintenance) instead. The server always starts in the normal state with no bulletin. Old `group_state` and `bulletin` keys are ignored, and the server logs a warning.

### `[front.agreement]`

| Setting | Default | Purpose |
|---|---|---|
| `enabled` | `false` | Show the agreement when its version differs from the version the client saved. |
| `version` | `"v1.0.0"` | Change this when you publish new terms. |
| `title`, `content` | `""` | Heading and text of the dialog. |
| `privacy_url`, `use_agreement_url` | `""` | Links to the privacy policy and the user agreement. |

### `[account]`

| Setting | Default | Purpose |
|---|---|---|
| `allow_guest_login` | `true` | Allow Quick Start and automatic guest login. `false` also blocks existing guests. |
| `visitor_auto_create` | `true` | Create an unknown guest when the client asks for it (`LoginReq.autoCreate`). |
| `allow_registration` | `true` | Allow **Account Login > Register**. |
| `allow_binding` | `true` | Allow **Settings > Account > Bind**, which links a guest to a username and password. |
| `allow_password_change` | `true` | Allow **Sign in > Change Password**. |
| `disabled_code` | `"Server_Error"` | State code that a turned-off feature returns. |
| `retrieve_password_code` | `"Server_Error"` | State code returned for every Forgot Password request. |
| `name_min`, `name_max`, `name_pattern` | `6`, `18`, `"^[A-Za-z0-9]+$"` | Rules for new usernames. |
| `password_min`, `password_max`, `password_pattern` | `6`, `18`, `"^[A-Za-z0-9]+$"` | Rules for new passwords. |

See [account rules](#account-rules) for the checks and error codes.

### `[pay]`

| Setting | Default | Purpose |
|---|---|---|
| `treat_as_purchaser` | `true` | [Get IAP Count](HTTP_SERVICES.md#get-iap-count) reports one purchase and a claimed first purchase for every player. The client then shows no ads and no Hero Rifle first-purchase offer. `false` reports no purchases. |

### `[data.switches]`

| Setting | Default | Purpose |
|---|---|---|
| `IOSEvaluation` | `false` | iOS evaluation flag that the data service returns. |

### `[console]`

| Setting | Default | Purpose |
|---|---|---|
| `enabled` | `true` | Turn on the [admin console](#admin-console). |
| `stdin` | `true` | Accept commands typed in the server terminal. |
| `history_file` | `server/data/console.history` | Keeps command history between runs. |
| `token` | `""` | Sign-in token for the web panel. Leave it empty to use `token_file`. |
| `token_file` | `server/data/console.token` | File that stores the token. The server creates it on first use. |
| `modules` | `[]` | More modules that add commands. |

### `[webadmin]`

These settings apply only when the [web panel](WEB_ADMIN.md) plugin is loaded.

| Setting | Default | Purpose |
|---|---|---|
| `bind` | `127.0.0.1` | Network interface for the panel. |
| `port` | `20021` | HTTP port of the panel. |
| `allowed_hosts` | `[]` | Extra HTTP Host header values to accept. |
| `session_hours` | `12` | Hours a panel sign-in lasts. |

## Seed data

`server/seeds/` holds most of the data that players receive, including rates and the server economy. The server loads every `*.json` and `*.toml` file there into `GameContext.seeds[<file stem>]`. Values marked as estimates in the files are not known from the original game.

| File | Used by | Contents |
|---|---|---|
| `new_player.json` | `game/profile.py` | KBE properties of a new player, such as name template, level, coins and gems. Also the starting `AvatarData` in protobuf JSON, with field names from `protocol/proto/common_client.proto`. |
| `events.toml` | `game/events.py` | `home_event`, which picks the home-slot event. The Sakura Festival 2019 window and its shop. Times are unix seconds between 1970 and 2100. |
| `event_easter2019.toml` | `game/event_easter2019.py` | Easter Carnival 2019 window, chest, egg exchange and Carnival VIP. |
| `event_xmas2017.toml` | `game/event_xmas2017.py` | [Christmas 2017](TREASURE.md#christmas-2017-candy-machines) switch and schedule. |
| `event_xmas2018.toml` | `game/event_xmas2018.py` | Ice Carnival window, candy skin exchange, task candy, and VIP daily list and gift from the client text. Chest layout and price are estimates based on Easter. |
| `event_spring2019.toml` | `game/event_spring2019.py` | Spring Festival 2019 window, Spring Chest pool and rates from the rate screen. Duplicate and paid-draw values are estimates. |
| `treasure.toml` | `game/treasure.py` | [Wheel and chest rewards](TREASURE.md). |
| `tasks.toml` | `game/tasks.py` | Event mapping for client tasks and achievements, rookie stages and the daily reset. |
| `bonuses.toml` | `game/bonuses.py`, `game/profile.py` | Estimated level gifts, the **Settings > Follow** reward, UGC limits and map block prices. |
| `store.toml` | `game/store_items.py` | [Limited offers](#limited-offers) for the home Activity panel. |
| `guild.toml` | `game/legion.py` | Legion creation, sign-in, donations, upgrades, shop limits and disband delay. |
| `match.toml` | `game/matchmaking.py`, `game/battle.py` | Queue timing, round rules, rank and rewards. |
| [`contest.toml`](../server/seeds/contest.toml) | `game/contest.py` | [Workshop contest](WORKSHOP.md#workshop-contests) schedule, categories, voting and prizes. |
| `season.toml` | `game/season.py` | Season index, date range, weekdays, opening hours and item rewards by tier. |
| `match_modes.toml` | `game/modes_single.py`, `game/modes_abyss.py`, Photon plugins | Story economy, Zombie waves and loot, Survival flight and circles. |
| `arsenal.toml` | `game/arsenal.py`, `game/custom.py` | Weapon grade-up costs, component rates and custom weapon prices. |
| `enchant.toml` | `game/enchant.py` | Enchanted card chest odds, which are confirmed, and prices. Debris for decompose and exchange. |
| `armor.toml` | `game/armor.py`, `game/custom.py` | Reforge prices, attribute lines, the reforge attribute pool, and custom armor and skin prices. |
| `mail.toml` | `game/mail.py` | `display_expiry_days` (90), the expiry shown for mail that has none. Also `page_max` and `default_sender`. |

### Saved players and seed changes

The server saves each player as JSON in the `avatars` table. At login, `profile.repair` adds any seed keys that a saved player is missing. It also fixes a missing or zero texture pack. Changing an existing seed value, such as the starting balance, does not change players that are already saved.

### Home-slot events

`SakuraNode(Btn)` and `EasterVipNode(Btn)` sit in the same spot of `Panel(HomeNode).prefab` (TopBarNode/Anchor(TopLeft), 524,-30). So only one of these events can be active at a time. Christmas 2018 has no home button in 8.2.0. It still belongs to this group, because it shares EventVIP tasks 20-22, the carnival window and its exchange items with Easter.

Easter Carnival 2019 is the default in both the server config and `seeds/events.toml`. To change it, set `home_event` under `[game]` to one of these values:

- `"sakura_festival_2019"`
- `"easter_2019"`
- `"xmas_2018"`
- `""` to turn the slot off

The server config overrides the seed. Saved [event settings](WEB_ADMIN.md#events-and-schedules) take precedence over both until you reset them. At login, the server sends closed time windows for inactive events to clear any dates the client cached. Requests for inactive events return `-12`.

Christmas 2017 and Spring Festival 2019 have their own separate switches.

## Login sequence

The HTTP session token connects the HTTP services to KBE. For a guest on a new database, login happens in this order:

1. `POST /startCheck` (front) returns the service addresses. These are the HTTP services, KBE on TCP 20013 and Photon on TCP 4530.
2. `POST /reqLogin` creates the guest account and a session, and returns the session token. The first account gets ID 100000.
3. The KBE loginapp receives `Loginapp_login` with the account name `Riovox` and `datas` = `LoginReq{token}`. `SessionAuthenticator` looks up the token with `Storage.resolve_session` and finds the session and the account (`a100000`). It keeps the datas in the grant. It answers with `Client_onLoginSuccessfully` and the baseapp address.
4. On `loginBaseapp`, the baseapp creates the `Avatar` entity. It runs the entity's `on_prepare` hooks before anything reaches the client. In these hooks, `game/profile.py` loads the player, or creates it from `seeds/new_player.json`. It fills the 13 properties that the player record holds, including `secret`. The optional `modelID` keeps its default.
5. The baseapp sends all numeric properties, including coins, gems, gift boxes, guild coins and progress, before `Client_onCreatedProxies` so the client initializes its balances before reward callbacks become active. The remaining Avatar properties follow immediately.
6. The `on_created` hook in `game/profile.py` binds the player to the session with `Storage.bind_avatar(token, avatarId, secret)`. It then sends `onConnectInitSuccessNew(avatarId, now, AvatarData, LoginExtraData{token})`. From then on, the client uses `LoginExtraData.token` for every HTTP kit.
7. `game/events.py` sends the sync for the selected home-slot event.
8. The client calls the HTTP services. These include the `/Process` data switch, unread friend and message counts, `/GetIAPCount`, and UGC login hints and files.
9. The client sends `Avatar.updateAvatarStateNew` with state Idle and `photonVersion` `"v8.2.0"` (`game/presence.py`). Then it shows the main menu.

The avatar ID is the account ID, so each account has exactly one player. [HTTP_SERVICES.md](HTTP_SERVICES.md#login-chain) and [KBENGINE.md](KBENGINE.md) describe the client side of this chain.

### Session tokens

KBE accepts only tokens that `/reqLogin` issued. This is the default, `[server] require_session = true`. Sessions are saved in the database, and KBE returns the same token in `LoginExtraData`. So every token the stock client sends to the HTTP services is a known session.

`[http] strict_tokens` decides what the HTTP services do with an unknown token. With `false`, the default and the bundled setting, the request runs as an anonymous session. With `true`, the request gets `TOKEN_INVALID`. The stock client works with both settings.

## Usernames and passwords

Players can use guest accounts (Quick Start) or username accounts. In the client:

- **Account Login > Register** creates a username account.
- **Home > Settings > Account > Bind** turns the current guest into a username account. The player stays the same and can then sign in on another device.
- **Sign in > Change Password** changes the password. The player needs the current password.
- **Forgot Password** does not work. The server has no email service, so it cannot send or receive mail. As the admin, you can set a new password with `passwd`. See [Accounts](ADMIN_CONSOLE.md#accounts).
- Email binding is not supported. The server rejects every Bind Email request and saves nothing. Players should leave the optional email field empty when they register.

The server never saves passwords or guest device IDs as plain text. It saves scrypt hashes (`N = 16384`, `r = 8`, `p = 1`), each with a random 16-byte salt. If scrypt is not available, it uses PBKDF2-HMAC-SHA256 with 600,000 iterations instead. See [passwords.py](../server/cnrserver/core/passwords.py).

Binding keeps the account ID, so the player, its items and its Workshop files stay. A username login from any device reaches the same account. The next Quick Start on the old device creates a new guest.

### Account rules

The default rules match the client's own input checks. They apply only to new names and passwords. That means Register, Bind, Change Password and the console account commands without `--force`. Usernames must be unique, and case does not matter.

The client shows a message for each state code. See [HTTP_SERVICES.md](HTTP_SERVICES.md#account-state-codes). The server returns:

- `Param_Error` (2) for an empty login name, a new name or password that breaks the rules, or a bind from an account that is not a guest.
- `UserName_Password_Error` (3) for a wrong password at login, bind or password change.
- `Server_Error` (4) for every Bind Email request. By default, also for turned-off features and Forgot Password.
- `Account_Lock` (5) for a locked or [banned](ADMIN_CONSOLE.md#bans) account.
- `UserName_Exist` (8) when Register or Bind uses a username that is taken.
- `Account_NotExist` (9) for an unknown username, or an unknown guest that is not auto-created.

## Gameplay features

Each feature is one module in `server/cnrserver/game/`. You can edit prices, rates and amounts marked as estimates in the seed files.

### New players and the tutorial

New accounts start with the balances, items and settings in `seeds/new_player.json`. Their default name is a random adjective plus a first name from `cnrserver/game/names.py`. Bots use the same name pool. The starting coins and gems are placeholders. New players own the MP5KA5, Glock 21 and Flick Knife. They start with skin 48 equipped and use texture pack 1.

The client reports tutorial progress with `notifyCustomActionNew`, for example `notifyCustomActionNew(0, 2, '')`. The server saves progress in `records[3]`. At step 2, it gives 180 XP and an AK47 try card, once. Step 1 completes the guide. The trial lasts 24 hours by default. This is an estimate. The guide asks the player to equip skin 48 or 49 while that skin is not equipped. Skin 48 starts equipped, so selecting 49 completes this step.

### Loadout

The warehouse handles `reqEquippedWeapon` and saves the change. The server keeps at least one item equipped and enforces the slot limit. These limits are not confirmed against the original server. Skin and texture selection switches between owned items. The server rejects IDs the player does not own.

### Shop and store items

Normal purchases read prices from the extracted config.zip. The server charges what the client computes, `(int)(price * offRate * cut)` (`WeaponPropertyToolClass.CalculateWeaponPurchasePrice`). A weapon bought with a cut card uses up the card. Without a valid card, the reply is -6. Promotion purchases are rejected.

Texture packs cost 45 gems, the table price. The buy-all cart checks every item and currency before it charges anything. The first rename is free. After that, a rename costs a card or 30 gems. Introductions update the `introduction` property. Expired try and cut cards are removed. The server ignores `reqAddProps`, which is a client cheat.

Newbie offers would come from a `[[newbie]]` list in `seeds/store.toml`. That list ships empty, and nothing sends the offers, so the client never shows them.

#### Limited offers

The server sends limited offers at login in `ConfigNotify.limitedPurchase`. The offers come from one of these:

- Each `[[limited]]` entry in `seeds/store.toml`.
- The list you edit with the `offers` [console command](ADMIN_CONSOLE.md#limited-offers) or the [web panel](WEB_ADMIN.md#limited-offers). The server saves it in the `limited_offers` game setting.

The client lists the offers in the home Activity "Limited" panel and in the promotion window. It shows the original and current price, the discount and the stock left. The **Buy** button sends `reqBuyLimitedPurchase(itemIndex)`. The server charges `currentPrice` in `propsType` (1 coins, 2 gems), gives `reward` and answers with `onBuyLimitedPurchase`.

Each purchase counts towards two limits:

- `perPlayer`, saved for each player.
- `totalCount`, the shared stock, saved in the `limited_sold` game setting.

The server refuses an offer with -10 when it is sold out, or when the player already bought it `perPlayer` times. It refuses a weapon the player already owns with -2. The panel also hides an offer whose weapon, skin or armor the player owns.

Use limited offers to sell items missing from the store without patching the client. The weapon store checks `isShowStore` and `activityFlag` before listing a weapon. FR-F2 has neither flag, so the default seed offers FR-F2 (weapon 25) in the Limited panel for 2500 coins. Its usual price is 5000 coins. Each player can buy one, with 1000 in stock. The weapon store also has a separate limited sale (`propsType` 4) for weapons marked `NumLimit`.

### Settings, follows and other custom actions

`notifyCustomActionNew(action, extra, reason)` opens a waiting screen on the client. Only `onCustomActionResultNew` closes it. So the server answers every action:

| Action | Sent by | Reply |
|---|---|---|
| 0 `RookieGuideFinished` | Tutorial | See [New players and the tutorial](#new-players-and-the-tutorial). |
| 1 `WatchAdsForGem`, 2 `WatchAdsForDoubleRewardCard` | Free ads window after a video | 201. Ads are stubbed, so the server pays nothing. |
| 3 `FollowTw`, 4 `FollowFb` | **Settings > Follow**, Twitter and Facebook | 200 with the `[follow] reward` from `seeds/bonuses.toml`. That is 200 coins, as the panel shows. Paid once per network per player. Later claims get 201. The client saves the "Followed!" state on the device. After a reinstall, the buttons show again but pay nothing. |
| 5 `FaceBookShare`, 6 `EveryPlayShare`, 7 `Lv10Finished` | Client test menu only | 201. |
| 8 `HideNseekItemSelected` | Hide and Seek item choice | 200. The server records nothing. |
| 9 `CustomGemCost`, 10 `CustomCoinCost` | Abyss Challenge respawns and entry | Takes `extra` gems or coins. 201 if the player has too few. |

Any other action gets 201 and an info line in the log.

See [Workshop](WORKSHOP.md) for slot limits, activation prices, publishing and downloads.

### Weapon grade, slots and exchanges

`game/arsenal.py` reads grade-up costs, inlay slots per grade and component rates from `seeds/arsenal.toml`. These values come from the client code:

- B costs 1000 stones. A costs 1000 stones and 100 A cores. S costs 2000 stones and 100 S cores.
- Component rates are S: 300/30/15 and A: 120/12/6.

Slot unlocks, debris and component weapon exchanges, weapon skins (`offRate` or skin debris), moulds and weapon effects use the config tables. Each handler changes the state the same way as the client's matching `on*` callback.

### Armor

`game/armor.py` handles buying, equipping, inlays, reforges, and saving or discarding a reforge. Each piece rolls 1, 2 or 3 attributes when the player gets or activates it. The ranges come from the client's `ArmorAttributeToolClass` table. A reforge keeps the attribute count and the inlay. At least one line must stay unlocked. A reforge costs 500 coins with no locks, 2000 with 1 lock and 5000 with 2 locks.

These values are estimates:

- Equal odds for each attribute count (`attribute_line_weights` in `armor.toml`).
- One free reforge per day.

### Tasks, achievements and gifts

Login sends daily content and newbie packs. Progress and claims use the client's task and achievement tables. The two-hour online reward includes a gift box. Recharge, ads and external sharing are not available.

These values are estimates:

- The daily reset at UTC midnight.
- Rookie stage timing.
- Newbie gifts and UGC prices.

Weapon level upgrades, armor reforges and custom skin activation advance the matching rookie stage. Existing friends and grades above B count when their stages open. If the player claims the final reward late, the next stage refreshes at once when the player qualifies. By default, daily tasks skip Facebook sharing through `daily.excluded_ids` in `tasks.toml`.

### Matches and game modes

`seeds/match.toml` holds the rules, timings and rewards for MatchBattle. `seeds/match_modes.toml` holds them for Story, Zombie and Survival. `match.toml` marks which values are guesses. Values in `match_modes.toml` are estimates unless a comment marks them as client values.

#### MatchBattle

`game/matchmaking.py` runs the queue. `photon/matchbattle.py` runs the room. `game/battle.py` pays out the results.

- Every region choice joins one queue on region 11 (`[matchmaking] region`). Set `region = -1` to keep a separate queue for each region.
- The first `reqMatch` opens a gathering window of `gather_seconds` (4). The queue forms one game when the window ends or when 12 players (`max_players`) are waiting. It then snake-drafts the teams by rank, so both teams get a similar mix of ranks. A player can enter alone. The [bots](#plugins) add-on can fill the teams.
- The room waits up to `wait_seconds` (20) for all players. Once everyone has joined, it waits `start_delay` (5). Then it counts down and plays rounds of `round_seconds` (120).
- A round with players on both sides ends when one side is eliminated. If both sides are eliminated at once, `tie_winner` (cops) wins. When the timer runs out, the side with more players alive wins (`timeout_winner = "more_alive"`). A tie goes to `tie_winner`. A round with only one side, such as a solo match, ends only when the timer runs out.
- The first team to win `target_wins` (4) rounds wins the match. A player who leaves early counts as escaped.
- Quitting a Season match after the first countdown starts blocks Season matchmaking for 10 minutes. Set `[matchmaking] leave_cooldown_seconds` in `match.toml` to change the delay or use `0` to disable it. Cancelling a search, losing the connection or leaving after the deciding round carries no penalty.
- Each kill adds 10 coins and 5 XP. Each assist adds 5 coins and 2 XP. Players who escaped get neither.
- The rating is S, A or B, based on kills plus assists per round (`rating`). The battle level follows the score thresholds in `[rank]`.
- Coins, XP and battle level are saved. Online players get `onMatchBattleResult`. The last 256 scoreboards for the result screen are kept in memory only. A server restart loses them.
- `assignment_ttl` (1800 seconds) throws away a match assignment that never finished. It must be longer than a full match.
- The room trusts the player IDs and statistics that clients report. Play only with clients you trust.

The match rewards are estimates in `[rewards]`:

| Result | Coins | XP | Score |
|---|---|---|---|
| Win | 200 | 120 | 20 |
| Loss | 80 | 60 | -10 |
| Tie | 120 | 80 | 0 |
| Escape | 0 | 0 | -20 |

#### Zombie Mode

To configure Zombie Mode, edit [match_modes.toml](../server/seeds/match_modes.toml).

| Section | Setting | Purpose |
|---|---|---|
| `[abyss]` | `player.lives` | Lives each player starts with. |
| `[abyss]` | `time_limit` | Time limit for a floor, in seconds. |
| `[abyss]` | `all_dead_seconds`, `final_respawn_seconds` | Server timeouts for downed players and for the final revive. |
| `[abyss]` | `rounds`, `rounds_per_10_floors` | Starting number of rounds, and how many more every ten floors. |
| `[abyss]` | `wave_size`, `wave_size_per_floor`, `wave_size_per_player` | Base wave size, and how it grows with floor and player count. |
| `[abyss]` | `max_alive`, `spawn_interval` | Most monsters alive at once, and seconds between spawns. |
| `[slots]` | `items` | Reward pool for lucky cards. |

#### Survival

Survival (`photon/survival.py`) runs on map 20 with the plane, loot and shrinking circles. The flight path, loot placement, timings and the timeout tiebreak are estimates in `[survival]`. The tiebreak uses actor order. Survival has no bots. The client handles movement, combat and death reports. Results pay like a Classic match, because a separate Survival payout is not confirmed.

#### Season Mode

Season 3 is open every day by default. The [Season 3 rewards](https://cnr.wiki/season/3/) are set under `[rewards.3]` in [season.toml](../server/seeds/season.toml).

| Highest tier reached | Reward |
|---|---|
| Bronze or Silver | None |
| Gold | Asura Blade |
| Platinum | Asura Suit (helmet, chestplate, leggings and boots) |
| Diamond | Asura Cape |
| Master | Asura Crossbow |

To start a new season, add a reward table for the new season number. Then increase `index` and restart the server. Keep the old table for returning players.

When a player first logs in after the change, the server archives their old standings and resets their score. It mails them the reward for the highest tier they reached. The player claims the items with **Collect** or **Collect All**.

The [SOCIAL HTTP service](HTTP_SERVICES.md) provides current and archived rankings. It also provides the match history on a player's profile. The server keeps the latest 100 Classic and MatchBattle results together. It returns the requested number and can filter by mode.

See [bots](../bots/README.md) to set up bots for Classic and Season Mode.

#### Story Mode

To change Story Mode prices and payouts, edit [match_modes.toml](../server/seeds/match_modes.toml). The payouts are estimates.

### Legion and friends

Each legion has its own ID, starting at 1 (table `counters`). Older saves used the captain's player ID. At startup, the server renumbers those legions by age. Legions support membership, leadership transfer, sign-in, donations, supply, disband and shop purchases.

SOCIAL supports friend requests, recommendations, presence and private chat history. Private messages are saved as plain text in SQLite. Invitations and guild chat reach online players only.

These are not confirmed: pagination, message limits, membership prices and disband timing.

### Mail

Players get season rewards by mail automatically. They also get messages you send from the admin console (`mail`) or the web panel. The mailbox list, read state, unread badge, **Collect**, **Collect All** and **Delete** work as in the client code. Mail sent without an expiry never expires. The client always shows a time left, so the server reports an expiry of now + `display_expiry_days`. That is 90 days, an estimate. See [Mail](ADMIN_CONSOLE.md#mail).

### Events

To change the event, pick one [home-screen event](#home-slot-events). Then restart the server and sign in again. See [Treasure](TREASURE.md) for chest contents, prices and drop rates.

#### Easter Carnival 2019

With `home_event = "easter_2019"`, the client shows the Carnival button on the home screen and an Easter tab in the chest window. If they are missing, check `[event] enabled` and the `start` and `end` timestamps in [event_easter2019.toml](../server/seeds/event_easter2019.toml).

At login, the server sends the event dates and the player's progress. With `[vip] free = true`, the first login during the event also gives Carnival VIP without an in-app purchase.

#### Sakura Festival 2019

Set `home_event = "sakura_festival_2019"` to open the Sakura shop. Players upgrade weapons they bought there in the normal shop.

#### Christmas 2018 Ice Carnival

You can set `home_event = "xmas_2018"` to turn on the event. The 8.2.0 client has no home button for it, so this setting is for developers only.

The optional VIP grant in [event_xmas2018.toml](../server/seeds/event_xmas2018.toml) hides the purchase popup. The 8.2.0 client ignores the VIP chest and Zombie Mode bonuses.

#### Christmas 2017

This switch is also for developers only for now. It is off by default because the 8.2.0 client lacks the event windows. For a client that has them, set `enabled = true` under `[event]` in [event_xmas2017.toml](../server/seeds/event_xmas2017.toml).

#### Spring Festival 2019

This is also a developer feature. In the 8.2.0 store, the "Go get" button opens the normal treasure window instead. Opening the Spring Chest needs a client patch. The feature is kept so future client versions can be supported quickly. This is still a todo.

## Plugins

The bundled config loads the optional bot plugin. To install its dependencies, run `python -m pip install -r bots/requirements.txt` from the repository root. To run without the plugin, remove `cnrbots.serverplugin` from `[plugins].modules`. See the [bot guide](../bots/README.md) for bot settings and [server development](SERVER_DEVELOPMENT.md#plugins) for plugin hooks.

## Admin console

See the [admin console guide](ADMIN_CONSOLE.md) for commands, accounts, mail and bans. See the [web admin panel guide](WEB_ADMIN.md) for the browser interface.
