# Web admin panel

The optional web admin panel lets you manage a running cnrserver from your browser. You can check server status, see who's online, inspect rooms and follow the live log. You can also manage bans, mail, Workshop files, reports and event settings.

The panel's console runs the same commands as the server window. See the [admin console](ADMIN_CONSOLE.md) guide for details on commands, mail and bans.

The panel shows [built-in English names](../server/cnrserver/webadmin/english.json). If a name is missing, it shows the game's internal name or the item ID.

## Enable the panel

If you have no local config yet, copy [cnrserver.example.toml](../server/config/cnrserver.example.toml) to `server/config/cnrserver.toml`. In your copy, find the `[plugins]` section. Add `"cnrserver.webadmin"` to `modules`. Keep any plugins already in the list. With the default bot plugin, it looks like this:

```toml
[plugins]
modules = ["cnrbots.serverplugin", "cnrserver.webadmin"]
```

Restart the server.

## Sign in

Type `panel` in the server window to get a sign-in link for `http://127.0.0.1:20021`. You can use the link once within 2 minutes. You can also open that address and paste the sign-in token.

The panel uses `[console] token` if you set it. Otherwise, it reads the token from `[console] token_file`. The default path is `server/data/console.token`, which Git ignores. If the file is missing or empty at startup, the panel writes a random token to it.

Your session lasts 12 hours by default. Change `[webadmin] session_hours` to adjust the duration, or select **lock** to sign out early.

Do not share the sign-in link or the token.

## Pages

### Overview

The overview shows uptime, player counts, ports and active rooms. Recent warnings and errors appear below the rooms.

![Overview with four online players and one active room](images/panel-overview.png)

### Players

This page lists all players. Search by display name, username or player ID. You can sort by newest (the default), oldest, name, or level up or down. Accounts made with the console that have never signed in to the game show as Awaiting first login. They sort last by level.

![Player search with names, levels and connection status](images/panel-players.png)

A player's page shows Personal Info, Currency, Equipped (skin, weapons, armor), Props, Inventory counts, Moderation and their mailbox. The account buttons reset a password, or turn a guest into an account with a username.

![Player page for Juniper with account buttons, Personal Info, Currency, Equipped, Props, Inventory, Moderation, Mailbox and Workshop sections](images/panel-player.png)

The inventory editor opens in its own window from the player's page. It can change almost everything the player owns.

### Workshop

The Workshop page lists creations saved on the server. Search by title, player ID or share ID (the number of a published creation). Filter by type or status to see published creations, unpublished files, downloaded copies or contest entries. Each player's page shows their five newest files and links to the full list. Files that were never uploaded from the player's device are not available.

The list shows downloads and average rating for each published creation. Select one to see its preview, account slot and publishing details. Published creations also have a Statistics section. It shows downloads, views, the star ratings, and who rated, downloaded and follows it. Downloads from before the server began recording them are counted without names. For those, only players who still have a copy are listed.

**Save listing** changes the public title and description. **Unpublish** keeps the file on the account and removes its contest entry. **Delete from account** deletes the file and its listing. You cannot undo this. Deleting one part of a suit also unpublishes the suit. Players who already downloaded a copy keep it.

![Workshop list with preview, creation, type, share ID, downloads, rating, player ID, status and saved time for each creation](images/panel-workshop.png)

![Workshop creation page with preview, listing editor, statistics, ratings, downloads and the unpublish and delete buttons](images/panel-workshop-detail.png)

### Reports

Open **Reports** to see reports waiting for review. The server quietly drops reports against bots. A player's page links to reports they sent and reports against them. Choose **Resolved** or **All** to see past decisions. Resolving a report does not change the account or the creation. You can reopen it later.

![Reports queue with filters and a resolve button for each open report](images/panel-reports.png)

The panel uses the report reason to tell players and Workshop shares apart. Reasons 1-3 identify a share reported in the Workshop. Reasons 4-7 identify a player reported during a match. Even when the IDs match, the panel links to the correct target and counts only player reports on the profile. The [console commands](ADMIN_CONSOLE.md#workshop-and-reports) use the same reports.

### Events and schedules

On **Config**, select one home event or **None**. Easter Carnival 2019, Ice Carnival 2018 and Sakura Festival 2019 share the home slot, so only one can run. Ice Carnival has no home button in the 8.2.0 game. Spring Festival and Christmas 2017 have their own on/off switches. Both need a client patch or mod to fully work in 8.2.0. The dates in each event's seed file still apply.

The Season form sets the dates, weekdays and daily hours of the current season. The [Workshop contest](WORKSHOP.md#workshop-contests) form sets the contest ID, entry dates, voting rounds, results period, the level needed to vote and the number of finalists. Use UTC for all dates. Pick a new contest ID after prizes have gone out.

Each form saves on its own in the server database. Saved values replace the config file settings, even after a restart. **Use file settings** goes back to the config file. Players need to sign in again to see a new schedule. The other tables on the page show the settings loaded from disk.

![Config page with the Events, Season and Workshop contest forms](images/panel-config.png)

Select **Edit prizes** next to the Season or Workshop contest form. For each tier from Bronze to Master, use **Add prize** to add a row or **Remove** to delete one. You can leave a tier empty. Players receive only the prizes for their highest tier.

For Workshop contests, you can set the VIP days for each place, the three weapon prizes, the last place eligible for a keepsake prize and the number of gift boxes per entry. Select **Use file settings** to restore the prizes from the seed file.

![Season prize editor with a row of prize type, item and Remove button for each prize in every tier](images/panel-season-prizes.png)

### Limited offers

The **Store** box on **Config** lists the [limited offers](SERVER.md#limited-offers) shown in the home Activity "Limited" panel. It shows each offer's sale price and sales. Select **Edit offers** to change them.

Each offer has an item, a currency (coins or gems), the original and sale prices, the stock shared by all players, and how many each player may buy. The sale price cannot be higher than the original price, because the game shows the difference as a discount.

**Reset sales** sets an offer's sales back to 0. **Remove offer** deletes it. To add an offer, choose an item in the **New offer** box. **Use file settings** goes back to `seeds/store.toml`. Players see changes after they sign in again.

![Limited offers editor with the FR-F2 offer and an empty New offer box](images/panel-offers.png)

### Friends and messages

On a player's page, select **Friends & messages** to see their friends, with levels and online status. Select **View messages** to read the latest 50 messages between two players. Select **Older messages** to go further back. Reading a conversation does not change either player's unread count.

![Friends list with levels, online status and a View messages link for each friend](images/panel-friends.png)

![Conversation between Juniper and Finch, showing sender and sent time for each message](images/panel-messages.png)

Anyone signed in to the panel can read these private messages. Give panel access only to admins you trust. Tell players who can see their chats.

### Log and player activity

The log page filters by lowest level, logger name, user ID and message text. New lines that arrive follow the same filters. On a player's page, select **Activity log** to see only that player's log lines.

![Log page with level, logger and message filters and a user and IP address column](images/panel-log.png)

![A player's activity log with only that player's log lines](images/panel-activity.png)

The IP address column shows the address the connection came from, for HTTP and KBE activity. A dash means no address was recorded for that line.

A log line belongs to a player only when the server tags it with their account or avatar ID. An IP address alone cannot tell you who a player is, because of VPNs and shared networks.

The ID comes from a signed-in session, a KBE entity or an action on the player's avatar. Photon lines, public UGC downloads and match lines with several players have no single known player. So they appear in no player's activity log.

### Mail

The mail page lists all server mail and shows each mail the way the game shows it. You can also take a mail back. The new mail form has recipients, a title and heading, a toolbar for the game's text codes (`[FF0000]red[-]`, `[b]`, `[i]`, `[u]`, `[s]`, `[sub]`, `[sup]`), up to 6 attached items with name suggestions, an expiry date and a live preview. See [Mail](ADMIN_CONSOLE.md#mail) for how the game delivers and shows mail.

![Mail list with a sent Weekend bonus mail to one player](images/panel-mail.png)

![New mail composer with recipients, formatting toolbar, one attachment, expiry and a live preview](images/panel-mail-compose.png)

## Game names

Items, currencies, weapon types and armor slots use the names the game uses.

## Settings and security

You can set these options:

| `[webadmin]` key | Default | What it does |
|---|---|---|
| `bind` | `127.0.0.1` | Address the panel listens on. Keep it local. |
| `port` | `20021` | Panel port. Do not forward it. |
| `allowed_hosts` | `[]` | Extra `Host` headers to accept, like `["admin.lan:20021"]`. Only needed if you bind the panel to another address on purpose. |
| `session_hours` | `12` | How long you stay signed in. |

Most of these settings are experimental and have no real use yet.

Any web page open in the same browser can send requests to `127.0.0.1`. So the panel refuses requests that another page could fake:

- requests whose `Host` is not the panel's own local address (DNS rebinding)
- form posts without the session's CSRF token, a secret code tied to your sign-in
- posts from another site, including another port on localhost (`Origin`, `Sec-Fetch-Site`)

The session cookie is `HttpOnly` and `SameSite=Strict`, so other pages cannot read or send it. Other sites cannot embed the panel in a frame. The panel loads nothing from other sites. A wrong token is logged and makes the next try slower.

Every panel response has this `Content-Security-Policy` header. The nonce is a random value, new for each page:

```http
Content-Security-Policy: default-src 'self'; style-src 'self' 'nonce-<random>'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'; base-uri 'none'
```
