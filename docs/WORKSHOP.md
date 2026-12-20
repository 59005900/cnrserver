# Workshop

Players can use the Workshop to create weapons, skins, armor, maps, suits and icons. [UGC over HTTP](HTTP_SERVICES.md#ugc) stores this user-generated content and makes published copies available for download. [KBEngine](KBENGINE.md), the main game connection, handles inventory slots, activation, weapon points and upgrades.

## Message index

| Service | Request | Reference |
|---|---|---|
| UGC | `getUserFile`, `addUserFile`, `modUserFile`, `delUserFile` | [Editable files](#editable-files) |
| KBE | `reqExtendUgcItemLimit` | [Slots](#slots) |
| KBE | `reqActiveCustomMapBlock` | [Map blocks](#map-blocks) |
| KBE | `reqResetCustomWeaponAttribute`, `reqUpgradeCustomWeaponNew` | [Custom weapons](#custom-weapons) |
| KBE | `reqActiveCustomSkinNew`, `reqActiveCustomArmorNew` | [Skins and armor](#skins-and-armor) |
| UGC | `addOrUpdateShareFile`, `cancelShareFile` | [Publishing](#publishing) |
| UGC | `makeSuit`, `dropSuit`, `buySuit` | [Suits](#suits) |
| UGC | `setUserIcon`, `setGuildIcon` | [Player and legion icons](#player-and-legion-icons) |
| S3 | `GET /ugc/...` | [Downloads and thumbnails](#downloads-and-thumbnails) |

## Editable files

The client sends these requests in a [WebRequest](HTTP_SERVICES.md#ugc-webrequest) to `POST {UGC}/Process`. The server keeps the file contents in the `user_files` table of its SQLite database. The player's slot limit and item properties are kept in `AvatarData.ugcItems`.

| Field | Request | What it does |
|---|---|---|
| 1 | [getUserFile](HTTP_SERVICES.md#get-user-file) | Lists the player's files of one type. |
| 2 | [addUserFile](HTTP_SERVICES.md#add-user-file) | Creates a file and its inventory entry. |
| 3 | [modUserFile](HTTP_SERVICES.md#mod-user-file) | Saves changes to the file. |
| 4 | [delUserFile](HTTP_SERVICES.md#del-user-file) | Deletes the file and its inventory entry. |

At login, the server creates any missing inventory groups, including locked groups with zero slots. The client needs all groups in place before it can apply updates. It then [fetches the file list](HTTP_SERVICES.md#login-sequence) and downloads any file whose MD5 checksum differs from the local copy.

## Slots

The client sends [reqExtendUgcItemLimit](../protocol/kbe/README.md#extend-ugc-item-limit). The server answers with [onExtendUgcItemLimit](../protocol/kbe/README.md#extend-ugc-item-limit-clientbound).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | Type | INT32 | The [UserFileType](HTTP_SERVICES.md#userfiletype) to unlock or expand. |
| Response | Success | INT32 | [Result code](../protocol/kbe/README.md#result-codes). |
| | Type | INT32 | The requested file type. |
| | Limit | INT32 | The new slot count. It stays the same if the request fails. |

The defaults below come from `[ugc]` in [bonuses.toml](../server/seeds/bonuses.toml). An unlock gives `default_limit` slots. Types without an unlock button start with that many slots.

| Type | Item | Starting slots | Unlock cost | VIP slots |
|---|---|---|---|---|
| 1 | Weapon | 0 | 75 gems | 100 |
| 2 | Skin | 10 | Free | 100 |
| 3 | Map | 0 | 75 gems | 100 |
| 5 | Player icon | 10 | Free | Stored limit |
| 6 | Legion icon | 10 | Free | Stored limit |
| 7 | Armor | 10 | Free | 100 |
| 8 | Suit | 10 | Free | Stored limit |
| 9 | Map prefab | 0 | 50 gems | 300 |
| 10 | Weapon prefab | 10 | Free | 300 |

Each expansion adds `step` slots (10), up to `max_limit` (100). The price depends on the slot count before the expansion, as set in `expand_coins`. VIP players can upload more files, but VIP does not change their stored limit.

| Current slots | Expansion cost |
|---|---|
| 1-10 | 500 coins |
| 11-20 | 1,000 coins |
| 21-30 | 1,500 coins |
| 31-90 | 2,000 coins |

### Map blocks

The client sends [reqActiveCustomMapBlock](../protocol/kbe/README.md#active-custom-map-block).

| Field Name | Field Type | Notes |
|---|---|---|
| Block ID | UINT32 | The map editor block to unlock. |

You set the coin or gem price of each block under `[map_block] prices` in [bonuses.toml](../server/seeds/bonuses.toml). A locked block that is not listed costs `cost_gems` (20 gems).

## Custom weapons

### Allocate or reset attributes

The client sends [reqResetCustomWeaponAttribute](../protocol/kbe/README.md#reset-custom-weapon-attribute). The server answers with [onResetCustomWeaponAttributeResult](../protocol/kbe/README.md#reset-custom-weapon-attribute-result).

| Field Name | Field Type | Notes |
|---|---|---|
| Weapon ID | UINT32 | The weapon's index in the player's Workshop. |
| Is Add | INT8 | `1` saves all the points. `0` clears them and adds one to the reset counter. |
| Datas | BLOB | The saved [WeaponProperty](../protocol/kbe/README.md#weaponproperty). |

The editor gives 25 points before activation. After activation it gives 24 plus the weapon level. On success the answer holds the new `WeaponProperty`.

### Activate or upgrade

The client sends [reqUpgradeCustomWeaponNew](../protocol/kbe/README.md#upgrade-custom-weapon-new). The server answers with [onUpgradeCustomWeaponNewResult](../protocol/kbe/README.md#upgrade-custom-weapon-new-result).

| Field Name | Field Type | Notes |
|---|---|---|
| Weapon ID | UINT32 | The weapon's index in the player's Workshop. |
| Level | INT32 | Level 1 activates the weapon. Each later request raises it one level. |
| Type | INT32 | The currency. Coins are `1`, gems are `2` and weapon debris is `17`. The weapon's price table must list that currency. |

[arsenal.toml](../server/seeds/arsenal.toml) sets activation prices in `[custom_activation]`. It sets upgrade prices in `[custom_upgrade.<type>]`. Type 3 weapons with `aimRate > 2` use the `3_high_zoom` activation price. By default VIP players pay 0.9 times the activation price. The highest level is 5.

## Skins and armor

Activation prices are in [armor.toml](../server/seeds/armor.toml). The player pays in one currency per activation.

| Request | Item | Price | Or |
|---|---|---|---|
| [reqActiveCustomSkinNew](../protocol/kbe/README.md#active-custom-skin-new) | Skin | 2,000 coins | 200 skin debris |
| [reqActiveCustomArmorNew](../protocol/kbe/README.md#active-custom-armor-new) | Armor except capes | 45 gems | 300 armor debris |
| [reqActiveCustomArmorNew](../protocol/kbe/README.md#active-custom-armor-new) | Cape | 60 gems | 400 armor debris |

[onActiveCustomSkinNewResult](../protocol/kbe/README.md#active-custom-skin-new-result) returns the result code and skin ID. [onActiveCustomArmorNewResult](../protocol/kbe/README.md#active-custom-armor-new-result) also returns the armor's stats. Activation and reforging give one to three stat lines, chosen by `attribute_line_weights`. Defense is always the first line. The other lines come from `pool`.

> [!NOTE]
> The client shows a timeout whenever the server rejects an activation. Before you look at the connection, check the player's balance. Also check whether the item is already active.

## Publishing

[addOrUpdateShareFile](HTTP_SERVICES.md#add-or-update-share-file) publishes a copy of a file for other players. Later edits stay private until the owner publishes again. The server keeps published files and shadow files apart from the editable files. It also keeps [version notes](HTTP_SERVICES.md#get-share-file-version-info), followers, ratings and votes.

| Action | Requests |
|---|---|
| Browse | [getShareFile](HTTP_SERVICES.md#get-share-file), [searchShareFile](HTTP_SERVICES.md#search-share-file), [getShareFileRank](HTTP_SERVICES.md#get-share-file-rank) |
| Interact | [viewShareFile](HTTP_SERVICES.md#view-share-file), [rateShareFile](HTTP_SERVICES.md#rate-share-file), [getUserFollow](HTTP_SERVICES.md#get-user-follow) |
| Copy | [copyShareFile](HTTP_SERVICES.md#copy-share-file), [copyShadowFile](HTTP_SERVICES.md#copy-shadow-file) |
| Unpublish | [cancelShareFile](HTTP_SERVICES.md#cancel-share-file) |

Search and rankings use only this server's data, one page at a time. The sort order is close to the original, not exact. Copies and suit purchases are free. They give the player an editable file that is not yet activated. Both prefab types show `ugc.free_prefab_copies` (99) copies left. These features do not exist on this server: paid copies, recommendations, creator rewards, ad limits and general moderation.

## Workshop contests

In the 8.2.0 client protocol a Workshop contest is called an `Election`. Players see **Join Event** in the upload screen and the suit selection screen. The voting buttons appear in the creation preview and the suit preview.

The client reads `ConfigNotify.electionInfo` from a server notice. It checks the event dates and allowed file types before it shows the event. A creation can enter only if its creation date fits, the deadline has not passed and the creator has no entry yet in that category.

| Action | HTTP message |
|---|---|
| Enter or withdraw a published creation | [Join Election](HTTP_SERVICES.md#join-election), [Quit Election](HTTP_SERVICES.md#quit-election) |
| Browse contest entries | [Get Share File Rank](HTTP_SERVICES.md#get-share-file-rank) with `Rank_Election` |
| Check or change a vote | [Get Election Likes](HTTP_SERVICES.md#get-election-likes), [Like Election Item](HTTP_SERVICES.md#like-election-item), [Unlike Election Item](HTTP_SERVICES.md#unlike-election-item) |
| List entries the player voted for | [Get Election Like List](HTTP_SERVICES.md#get-election-like-list) |

### Running a contest

To change dates while the server runs, use [Config in the web panel](WEB_ADMIN.md#events-and-schedules) or the [schedule contest](ADMIN_CONSOLE.md#event-settings) command. Saved settings win over the seed file.

[contest.toml](../server/seeds/contest.toml) turns on the Easter Crafting Event. It does not depend on the home-screen event. With `start = "auto"`, the clock starts the first time the server starts with that contest ID. SQLite keeps that start time across restarts. To pick the start yourself, set `start` to a Unix timestamp in seconds. After you edit the seed, restart the server. Then, sign in again so the client loads the new schedule.

The 8.2.0 client shows the original Easter dates in its event text. The server ignores them and uses the offsets in `[times]`. Each offset is in seconds from `start`. Players get an in-game announcement for each phase. It disappears when the next phase starts.

| Default days | Phase | What players can do |
|---|---|---|
| 1-13 | Entry and first voting | Each creator publishes one original weapon (1), map (3) and suit (8). Each needs a title and description. Custom weapons must be activated first. The default `valid_time` accepts creations made up to nine days before opening. |
| 14-16 | Review | Look at entries. Voting is closed. Entries can no longer be updated after the entry deadline. |
| 17-22 | Final voting | Vote again on the top ten entries in each category. First-round votes do not count here. |
| 23-25 | Results | See the standings and report problems before prizes go out. |
| After day 25 | Closed | Collect prizes from in-game mail. If the server was off at closing, it sends prizes when it starts. |

`open_time` starts entries. Voting runs from `first_pick_time` to `official_filter_time`, and from `second_pick_time` to `bulletin_time`. Both start and end times count. Entries close at `official_filter_time`. Results stay visible until `close_time`.

Players need level 4 or higher to vote. They get one vote per entry per round and can take it back during that round. Each voter sees the first-round list in a random order. When a creator withdraws or unpublishes a creation, its votes are removed.

### Reviewing entries

Run `contest` in the server or web console. It shows the phase, share IDs, player IDs and both vote totals. The original game had a judging panel. This server ranks each category by first-round votes instead. Finalists rank by final votes, then by first-round votes. If still tied, the lower share ID wins.

Run `contest reports` to see Workshop complaints about entries (reasons 1-3). Player reports (reasons 4-7) stay separate even if a player and a share have the same ID.

To disqualify an entry, run `contest disqualify <share ID>` before the contest closes. The next entry moves up, and the creator cannot enter that category again during this contest.

### Prizes

| Place in each category | Prize |
|---|---|
| 1-3 | Bunny Heart (132) and 90, 60 or 30 VIP days |
| 4-10 | Bridget's Snacks (133) |
| 11-50 | Talking Chicken (134) |

Crafting Master VIP is the server's normal VIP subscription. The client calls the entry prize a small gift. By default every allowed entry gets one gift box, winners included. You change the amounts and weapon IDs in `[prizes]`.

Let the server send prizes before you start a new contest. Give each contest a new `id`, so entries, votes and prizes stay separate. Set `enabled = false` to turn contests off.

## Suits

A suit is a set of published parts. Publish the parts first. The server accepts only the creator's own published weapons, skins and armor. A part already used in another suit cannot be used again. Suits cost nothing to activate.

The client sends [makeSuit](HTTP_SERVICES.md#make-suit) (field 34) to `POST {UGC}/Process`.

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `index` | uint32 | The suit's index in the player's Workshop. |
| | `shareIds` | Array of uint64 | Share IDs of the published parts. A repeated ID counts once. |
| | `preview` | bytes | Suit thumbnail. |
| | `name` | string | Display name. |
| | `editVersion` | string | Editor version. |
| | `detail` | string | Description. |
| | `versionInfo` | string | Notes for this publication. |
| Response | `isSuccess` | bool | Whether the server published the suit. |
| | `file` | [UserFileData](HTTP_SERVICES.md#userfiledata) | The editable suit file. |
| | `property` | `SuitProperty` | Always empty for now. |

[dropSuit](HTTP_SERVICES.md#drop-suit) removes the suit. [buySuit](HTTP_SERVICES.md#buy-suit) copies the chosen parts into the buyer's Workshop. An empty `itemIds` list means every part. If one copy fails, the server removes the parts that request already copied.

## Player and legion icons

[setUserIcon](HTTP_SERVICES.md#set-user-icon) changes the player's icon. [setGuildIcon](HTTP_SERVICES.md#set-guild-icon) changes the legion icon. Only the legion captain or vice captain can do this.

| `iconId` | Meaning |
|---|---|
| Positive | A built-in icon ID. |
| Negative | Minus the index of the player's uploaded `UserFile_UserIcon` or `UserFile_GuildIcon`. |

The server saves the custom icon's MD5 checksum with the player or legion. Friend lists, legion lists and `GUILD_INFO` include the icon ID and MD5. Online legion members get `GuildNotify.guildIconChanged`, so their client reloads the legion icon.

## Downloads and thumbnails

The client downloads files from the [S3 address](HTTP_SERVICES.md#files) it receives at login.

| Kind | GET path | Contents |
|---|---|---|
| Editable file | `/ugc/User/{avatarId}/{secret}/{type}/{index}` | The latest saved file. |
| Published file | `/ugc/Share/{type}/{shareId}/Data` | The published copy. |
| Thumbnail | `/ugc/Share/Preview/{type}/{shareId}` | The published preview. Suits included. |
| Shadow file | `/ugc/Shadow/{type}/{shadowId}/Data` | The shadow copy. |
| Player icon | `/ugc/Show/UserFile_UserIcon/{avatarId}` | The equipped PNG. |
| Legion icon | `/ugc/Show/UserFile_GuildIcon/{guildId}` | The equipped PNG. |

The client reads icons as plain PNG files, not gzip-compressed. Some skins are published without a screenshot. For these, the server takes the 64x32 PNG texture from field 2 of the skin file and sets `previewMd5`. The client draws the front view from that texture. For a weapon without a screenshot, the server uses the PNG in field 3 of `UGCWeaponFile`. At startup the server fills in missing previews for weapons and skins published earlier.
