# Riovox HTTP protocol

This page documents the Riovox HTTP protocol used by Cops N Robbers 8.2.0 for service discovery, accounts, mail, social features, user-generated content (UGC) and payments.

Implementation: [SERVER.md](SERVER.md).

## Definitions

### Data types

Message bodies are Protocol Buffers (proto3). The message definitions are in [protocol/proto](../protocol/proto); field numbers are defined there, and the tables on this page list fields in declaration order.

| Name | Size (bytes) | Encodes | Notes |
|---|---|---|---|
| bool | 1 | `false` or `true` | Varint 0 or 1. |
| int32 | 1 to 10 | Signed 32-bit integer | Varint. Negative values take 10 bytes. |
| uint32 | 1 to 5 | Unsigned 32-bit integer | Varint. |
| int64 | 1 to 10 | Signed 64-bit integer | Varint. |
| uint64 | 1 to 10 | Unsigned 64-bit integer | Varint. |
| float | 4 | Single-precision float | IEEE 754, little-endian. |
| string | Varies | UTF-8 text | Varint length, then the bytes. |
| bytes | Varies | Raw bytes | Varint length, then the bytes. |
| Enum | 1 to 10 | An int32 from a fixed set | Varint. Values are listed in the field's Notes or under [Enums](#enums). |
| Message | Varies | A nested message | Varint length, then the encoded message. Written as the message name, for example [ServerUrl](#serverurl). |
| Optional X | 0 or the size of X | X, or nothing | A message field that may be absent. |
| Array of X | Varies | Zero or more X | proto3 `repeated`. |
| Map of K to V | Varies | Key-value pairs | proto3 `map<K, V>`: repeated entries with the key as field 1 and the value as field 2. |
| Any | Varies | A message of any type | `google.protobuf.Any`: `type_url` (string, field 1) and `value` (bytes, field 2). See [Envelopes](#envelopes). |

proto3 rules apply: a field holding its default value (0, `false`, empty string, empty array) is not sent, and an absent field reads as its default.

### Reading the tables

Each message heading names one operation. The line under it gives the ID: the HTTP path, plus the sub-request name and its oneof field number for services that share one path. Request rows describe the body the client sends (serverbound); Response rows describe the body the server returns (clientbound). Field names are the protobuf field names.

### Enums

Enums used by more than one message. An enum used by one message only is listed in that message's table. [StateCode](#account-state-codes) is listed with the ACCOUNT service.

#### CountryCode

0: `CC_UnKnow`, 1: `US`, 2: `CN`, 3: `JP`, 4: `GE`, 5: `FR`, 6: `RU`, 7: `KR`

#### Platform

0: `P_UnKnow`, 1: `iOS`, 2: `GooglePlay`, 3: `Amazon`, 4: `TapTap`, 5: `_4399`

#### IdentityProvider

0: `Visitor`, 1: `Riovox`. `Visitor` is a guest account, `Riovox` a username account.

#### Protocol

0: `Proto_Empty`, 1: `Http`, 2: `Https`, 3: `Tcp`, 4: `Udp`

#### UserFileType

0: `UserFile_Unknown`, 1: `UserFile_Weapon`, 2: `UserFile_Skin`, 3: `UserFile_Map`, 4: `UserFile_WeaponModel`, 5: `UserFile_UserIcon`, 6: `UserFile_GuildIcon`, 7: `UserFile_Armor`, 8: `UserFile_Suit`, 9: `UserFile_MapPrefab`, 10: `UserFile_WeaponPrefab`

#### FriendReqType

0: `Sent`, 1: `Received`

#### GuildMemberType

0: `Guild_Captain`, 1: `Guild_ViceCaptain`, 9: `Guild_Member`

#### GuildLogType

0: `Guild_Create`, 1: `Guild_Join`, 2: `Guild_Quit`, 3: `Guild_Appoint`, 4: `Guild_LevelUp`, 5: `Guild_Disband`, 6: `Guild_Impeach`

#### GameMode

0: `AllMode`, 1: `Stronghold`, 2: `KillingCompetition`, 3: `PersonalKillingCompetition`, 4: `Peace`, 5: `Ghost`, 6: `Single`, 7: `HideNSeek`, 8: `Survival`, 9: `MatchBattle`, 10: `Parkour`, 11: `Custom`, 12: `Abyss`

### Common types

Message types used by more than one service. Types from `common_client.proto` that are not listed here (for example `AvatarShareData` and `GuildData`) are shared with the KBEngine protocol; see the proto file.

#### AvatarInfo

| Field Name | Field Type | Notes |
|---|---|---|
| `id` | uint64 | |
| `name` | string | |
| `level` | int32 | |
| `iconId` | int32 | |
| `iconMD5` | string | |
| `introduction` | string | |
| `lastLoginTime` | uint64 | |
| `vipLevel` | int32 | |

#### RewardList

| Field Name | Field Type | Notes |
|---|---|---|
| `rewards` | Array of [Reward](#reward) | |

#### Reward

| Field Name | Field Type | Notes |
|---|---|---|
| `type` | `PropsType` | Defined in `common_enum.proto`. |
| `num` | uint32 | |
| `itemId` | uint32 | |
| `limit` | uint32 | |
| `level` | uint32 | |
| `cut` | float | |
| `extraData` | bytes | |

## Message format

### Transport

- HTTP/1.1. Requests carry no custom headers, signing, encryption or compression.
- API calls are `POST` requests. The request body is the serialized request message; the response body is the serialized reply message.
- The client treats any non-2xx status, a socket error or an empty body as a failure. Servers must answer every API request with status 200 and a non-empty body, and report errors in the reply's error code.
- On a transport failure the ACCOUNT requests report `Network_Error` (7) to the UI, and `Server_Error` (4) when the body does not parse. The other services report `NETWORK_ERROR` (2) and `INTERNAL_ERROR` (1).
- File downloads (UGC files, mail images and links) are plain `GET` requests.

### Plain HTTP and TLS

The stock client's front URL is `https://cnrfps.joydogames.com:80` (TLS on port 80). All other URLs come from the server list returned by [Start Check](#start-check), using the scheme in each entry's `protocol`.

A self-signed certificate fails the client's certificate validation, so a private server uses plain HTTP: the patched client points the front URL at `http://<host>:<port>`, and the server returns `Http` for every key. On Android 9 and later the app must also allow cleartext traffic (`android:usesCleartextTraffic="true"`).

To use TLS anyway, put a reverse proxy with a publicly trusted certificate in front of the server and advertise `Https` with the proxy's DNS name. The README explains the setup under [Using HTTPS](../README.md#using-https-for-the-http-service).

### Envelopes

| Service | Request body | Response body |
|---|---|---|
| front, ACCOUNT | The bare request message (`*Req`) | The bare reply message (`*Res`), with `code` of type [StateCode](#account-state-codes) |
| DATA, MSG, PUSH, SOCIAL | `componentset.client.RiovoxWebRequest` | `componentset.client.RiovoxWebResponse` |
| UGC | `ugc.client.WebRequest` | `ugc.client.WebResponse` |
| PAY | `voxpay_web_proto.WebRequest` | `voxpay_web_proto.WebResponse` |

Package names are abbreviated: the full names start with `riovox.protocol.` (for example `riovox.protocol.componentset.client.RiovoxWebRequest`). Voxpay uses the package `voxpay_web_proto`.

#### RiovoxWebRequest

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `token` | string | Session token. |
| | `request` | Any | Holds the service's `SubRequest`. |
| Response | `errorCode` | Enum | See [Error codes](#error-codes). |
| | `response` | Any | Holds the matching `SubResponse`. The client rejects any other type. |

`Any` uses the standard packing: `type_url = "type.googleapis.com/<full message name>"`.

#### UGC WebRequest

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `token` | string | Session token. |
| | `request` | `ugc.client.SubRequest` | |
| Response | `errorCode` | Enum | See [Error codes](#error-codes). |
| | `response` | `ugc.client.SubResponse` | |

The PAY envelope is described under [PAY](#pay).

Every `SubRequest` is a single `oneof`. The reply sets the `SubResponse` field with the same name. This holds for every service.

`token` is the session token from KBE's `LoginExtraData.token` (see [Login chain](#login-chain)). The client sends no envelope requests before it has one.

### Error codes

| Code | Riovox and UGC `ErrorCode` | Voxpay `ErrorCode` |
|---:|---|---|
| 0 | `SUCCESS` | `SUCCESS` |
| 1 | `INTERNAL_ERROR` | `INTERNAL_ERROR` |
| 2 | `NETWORK_ERROR` | `NETWORK_ERROR` |
| 3 | `PARAMETER_ERROR` | `PARAMETER_ERROR` |
| 4 | `SERVER_ERROR` | `SERVER_ERROR` |
| 5 | `TOKEN_INVALID` | `TOKEN_INVALID` |
| 6 | `SERVICE_INVALID` | `PLATFORM_INVALID` |
| 7 | `OPERATION_IGNORED` | |

On a non-zero code the client passes the code to the caller and ignores the response body. The front and ACCOUNT services use [StateCode](#account-state-codes) instead.

## List of messages

| Service | ID | Message |
|---|---|---|
| front | `/startCheck` | [Start Check](#start-check) |
| ACCOUNT | `/reqLogin` | [Login](#login) |
| ACCOUNT | `/reqCreateAccount` | [Create Account](#create-account) |
| ACCOUNT | `/reqRebindAccount` | [Rebind Account](#rebind-account) |
| ACCOUNT | `/reqResetPassword` | [Reset Password](#reset-password) |
| ACCOUNT | `/isAccountNameExist` | [Check Account Name](#check-account-name) |
| ACCOUNT | `/reqAccountData` | [Request Account Data](#request-account-data) |
| ACCOUNT | `/reqBindVaildate` | [Bind Validate](#bind-validate) |
| ACCOUNT | `/reqRetrievePassword` | [Retrieve Password](#retrieve-password) |
| ACCOUNT | `/reqBindIdentityCode` | [Bind Identity Code](#bind-identity-code) |
| DATA | `/Process` `punch` | [Punch](#punch) |
| DATA | `/Process` `switch` | [Switch](#switch) |
| MSG | `/Process` `getUnReadMessageCount` | [Get Unread Message Count](#get-unread-message-count) |
| MSG | `/Process` `getMessages` | [Get Messages](#get-messages) |
| MSG | `/Process` `readMessage` | [Read Message](#read-message) |
| MSG | `/Process` `takeAllRewards` | [Take All Rewards](#take-all-rewards) |
| MSG | `/Process` `clearMessages` | [Clear Messages](#clear-messages) |
| PUSH | `/Process` `uploadDeviceToken` | [Upload Device Token](#upload-device-token) |
| SOCIAL | `/friend/process` `getFriendList` | [Get Friend List](#get-friend-list) |
| SOCIAL | `/friend/process` `getFriendReqList` | [Get Friend Request List](#get-friend-request-list) |
| SOCIAL | `/friend/process` `addFriendReq` | [Add Friend Request](#add-friend-request) |
| SOCIAL | `/friend/process` `agreeFriendReq` | [Agree Friend Request](#agree-friend-request) |
| SOCIAL | `/friend/process` `removeFriendReq` | [Remove Friend Request](#remove-friend-request) |
| SOCIAL | `/friend/process` `deleteFriend` | [Delete Friend](#delete-friend) |
| SOCIAL | `/friend/process` `getFriendRecommendList` | [Get Friend Recommend List](#get-friend-recommend-list) |
| SOCIAL | `/friend/process` `getUnReadMsgCount` | [Get Unread Friend Message Count](#get-unread-friend-message-count) |
| SOCIAL | `/friend/process` `getMsgs` | [Get Friend Messages](#get-friend-messages) |
| SOCIAL | `/friend/process` `setMsgReaded` | [Set Friend Messages Read](#set-friend-messages-read) |
| SOCIAL | `/friend/process` `getFriendReqCount` | [Get Friend Request Count](#get-friend-request-count) |
| SOCIAL | `/public/process` `getAvatarsShareData` | [Get Avatars Share Data](#get-avatars-share-data) |
| SOCIAL | `/public/process` `getAvatarsState` | [Get Avatars State](#get-avatars-state) |
| SOCIAL | `/public/process` `getGuildInfos` | [Get Guild Infos](#get-guild-infos) |
| SOCIAL | `/public/process` `getGuildRankList` | [Get Guild Rank List](#get-guild-rank-list) |
| SOCIAL | `/public/process` `getBattleResult` | [Get Battle Result](#get-battle-result) |
| SOCIAL | `/public/process` `getAvatarsBattleLevel` | [Get Avatars Battle Level](#get-avatars-battle-level) |
| SOCIAL | `/public/process` `getBattleLevelRankList` | [Get Battle Level Rank List](#get-battle-level-rank-list) |
| SOCIAL | `/public/process` `getAvatarBattleRank` | [Get Avatar Battle Rank](#get-avatar-battle-rank) |
| SOCIAL | `/public/process` `getAvatarsAllData` | [Get Avatars All Data](#get-avatars-all-data) |
| SOCIAL | `/public/process` `getAvatarLastCompetitionList` | [Get Avatar Last Competition List](#get-avatar-last-competition-list) |
| SOCIAL | `/public/process` `getAbyssRankList` | [Get Abyss Rank List](#get-abyss-rank-list) |
| SOCIAL | `/public/process` `getAvatarAbyssRank` | [Get Avatar Abyss Rank](#get-avatar-abyss-rank) |
| SOCIAL | `/public/process` `getAvatarLevelRankList` | [Get Avatar Level Rank List](#get-avatar-level-rank-list) |
| SOCIAL | `/public/process` `getAvatarLevelRank` | [Get Avatar Level Rank](#get-avatar-level-rank) |
| SOCIAL | `/guild/process` `getGuildReqList` | [Get Guild Request List](#get-guild-request-list) |
| SOCIAL | `/guild/process` `addGuildReq` | [Add Guild Request](#add-guild-request) |
| SOCIAL | `/guild/process` `agreeGuildReq` | [Agree Guild Request](#agree-guild-request) |
| SOCIAL | `/guild/process` `removeGuildReq` | [Remove Guild Request](#remove-guild-request) |
| SOCIAL | `/guild/process` `setGuildJoinLimit` | [Set Guild Join Limit](#set-guild-join-limit) |
| SOCIAL | `/guild/process` `getGuildLogList` | [Get Guild Log List](#get-guild-log-list) |
| SOCIAL | `/guild/process` `getGuildRecommendList` | [Get Guild Recommend List](#get-guild-recommend-list) |
| SOCIAL | `/guild/process` `getGuildJoinLimit` | [Get Guild Join Limit](#get-guild-join-limit) |
| SOCIAL | `/guild/process` `initiateGuildImpeach` | [Initiate Guild Impeach](#initiate-guild-impeach) |
| SOCIAL | `/guild/process` `getGuildImpeachInfo` | [Get Guild Impeach Info](#get-guild-impeach-info) |
| SOCIAL | `/guild/process` `voteGuildImpeach` | [Vote Guild Impeach](#vote-guild-impeach) |
| SOCIAL | `/guild/process` `getGuildMembersInfo` | [Get Guild Members Info](#get-guild-members-info) |
| UGC | `/Process` `getUserFile` | [Get User File](#get-user-file) |
| UGC | `/Process` `addUserFile` | [Add User File](#add-user-file) |
| UGC | `/Process` `modUserFile` | [Mod User File](#mod-user-file) |
| UGC | `/Process` `delUserFile` | [Del User File](#del-user-file) |
| UGC | `/Process` `suspectUserFile` | [Suspect User File](#suspect-user-file) |
| UGC | `/Process` `getUserFollow` | [Get User Follow](#get-user-follow) |
| UGC | `/Process` `addUserFollow` | [Add User Follow](#add-user-follow) |
| UGC | `/Process` `delUserFollow` | [Del User Follow](#del-user-follow) |
| UGC | `/Process` `addOrUpdateShareFile` | [Add Or Update Share File](#add-or-update-share-file) |
| UGC | `/Process` `cancelShareFile` | [Cancel Share File](#cancel-share-file) |
| UGC | `/Process` `copyShareFile` | [Copy Share File](#copy-share-file) |
| UGC | `/Process` `getShareFileVersionInfo` | [Get Share File Version Info](#get-share-file-version-info) |
| UGC | `/Process` `getShareFile` | [Get Share File](#get-share-file) |
| UGC | `/Process` `searchShareFile` | [Search Share File](#search-share-file) |
| UGC | `/Process` `rateShareFile` | [Rate Share File](#rate-share-file) |
| UGC | `/Process` `viewShareFile` | [View Share File](#view-share-file) |
| UGC | `/Process` `getShareFileRank` | [Get Share File Rank](#get-share-file-rank) |
| UGC | `/Process` `getUserFollowRank` | [Get User Follow Rank](#get-user-follow-rank) |
| UGC | `/Process` `getUserInfoByIds` | [Get User Info By Ids](#get-user-info-by-ids) |
| UGC | `/Process` `searchUserInfo` | [Search User Info](#search-user-info) |
| UGC | `/Process` `getShadowFile` | [Get Shadow File](#get-shadow-file) |
| UGC | `/Process` `addShadowFile` | [Add Shadow File](#add-shadow-file) |
| UGC | `/Process` `copyShadowFile` | [Copy Shadow File](#copy-shadow-file) |
| UGC | `/Process` `complaint` | [Complaint](#complaint) |
| UGC | `/Process` `setUserIcon` | [Set User Icon](#set-user-icon) |
| UGC | `/Process` `setGuildIcon` | [Set Guild Icon](#set-guild-icon) |
| UGC | `/Process` `confess` | [Confess](#confess) |
| UGC | `/Process` `joinElection` | [Join Election](#join-election) |
| UGC | `/Process` `quitElection` | [Quit Election](#quit-election) |
| UGC | `/Process` `getElectionLikes` | [Get Election Likes](#get-election-likes) |
| UGC | `/Process` `likeElectionItem` | [Like Election Item](#like-election-item) |
| UGC | `/Process` `unlikeElectionItem` | [Unlike Election Item](#unlike-election-item) |
| UGC | `/Process` `batchDownloadShareFiles` | [Batch Download Share Files](#batch-download-share-files) |
| UGC | `/Process` `makeSuit` | [Make Suit](#make-suit) |
| UGC | `/Process` `dropSuit` | [Drop Suit](#drop-suit) |
| UGC | `/Process` `buySuit` | [Buy Suit](#buy-suit) |
| UGC | `/Process` `getRewardScore` | [Get Reward Score](#get-reward-score) |
| UGC | `/Process` `takeReward` | [Take Reward](#take-reward) |
| UGC | `/Process` `hintLogin` | [Hint Login](#hint-login) |
| UGC | `/Process` `getFreePrefabs` | [Get Free Prefabs](#get-free-prefabs) |
| UGC | `/Process` `watchAdsForFreePrefab` | [Watch Ads For Free Prefab](#watch-ads-for-free-prefab) |
| UGC | `/Process` `getUserRank` | [Get User Rank](#get-user-rank) |
| UGC | `/Process` `getElectionLikeList` | [Get Election Like List](#get-election-like-list) |
| PAY | `/ProcessPayment` `generateOrder` | [Generate Order](#generate-order) |
| PAY | `/ProcessPayment` `uploadReceipt` | [Upload Receipt](#upload-receipt) |
| PAY | `/GetIAPCount` `getIapCount` | [Get IAP Count](#get-iap-count) |
| PAY | `/UploadIAPAvatar` `uploadIsIapAvatar` | [Upload Is IAP Avatar](#upload-is-iap-avatar) |

## Service discovery

### Start Check

Before login, the client asks the front server which services to connect to and whether it needs an update or a new agreement.

`POST {front}/startCheck`.

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `platform` | string | Always `"GOOGLEPLAY"`. |
| | `gameVersion` | string | Always `"v8.2.0"`. |
| | `countryCode` | [CountryCode](#countrycode) | |
| | `lastAgreementVersion` | string | Version of the last agreement the user accepted. |
| Response | `code` | [StateCode](#account-state-codes) | See [Start Check codes](#start-check-codes). |
| | `serverGroup` | Array of [ServerGroup](#servergroup) | The client uses only the first entry. See [Server keys](#server-keys). |
| | `platformConfig` | string | JSON object. The client reads only `"state"`: `1` puts the client in store-review mode. Send `{"state": 0}`. |
| | `agreement` | Optional [Agreement](#agreement) | If set, the client shows the agreement dialog before sign-in. |

#### Start Check codes

| `code` | Client action |
|---|---|
| `Success` (1) | Stores the server list. If `agreement` is set, shows the agreement dialog first. Continues to sign-in. |
| `GameVersion_Old` (6) | Shows the forced-update screen. |
| `No_Service_Available` (16) | Shows the "no service available" message. |
| Other | Network error; the client retries. |

#### Agreement

| Field Name | Field Type | Notes |
|---|---|---|
| `title` | string | |
| `content` | string | |
| `privacyUrl` | string | |
| `useAgreementUrl` | string | |
| `version` | string | |

### Server keys

The client builds its service URLs from `serverGroup[0].servers`. `{proto}` is the lower-case [Protocol](#protocol) name (`http` or `https`).

| Key | URL the client builds | Used for |
|---|---|---|
| `ACCOUNT` | `{proto}://{address}:{port}/<path>` | Account service |
| `KBE` | `{address}:{port}` (`protocol` ignored) | KBEngine loginapp |
| `Photon` | `{address}`; if `address` is not an IPv4 literal, the client appends a region suffix | Photon master server |
| `DATA` | `{proto}://{address}:{port}/Process` | Switches, analytics |
| `MSG` | `{proto}://{address}:{port}/Process` | Mail |
| `PUSH` | `{proto}://{address}:{port}/Process` | Push device tokens |
| `SOCIAL` | `{proto}://{address}:{port}` + `/friend/process`, `/public/process`, `/guild/process` | Friends, rankings, guilds |
| `UGC` | `{proto}://{address}:{port}/Process` | UGC API |
| `S3` | `{proto}://{address}/ugc/` (no port; put `host:port` in `address`) | UGC files |
| `PAY` | `{proto}://{address}:{port}` + `/ProcessPayment`, `/GetIAPCount`, `/UploadIAPAvatar` | In-app purchases |

`DATA`, `MSG`, `PUSH` and `UGC` all post to `/Process`. A server that serves them on one port tells them apart by the envelope: DATA, MSG and PUSH by the `Any.type_url` inside `RiovoxWebRequest`; UGC uses its own `WebRequest`.

#### ServerGroup

| Field Name | Field Type | Notes |
|---|---|---|
| `state` | Enum | 0: `Normal`, 1: `Maintain`. The client checks it once, when the game starts (`ResourceCheckWindow.ResourceCheck`). `Maintain` shows the maintenance notice and stops there. Players already in the game are not affected. |
| `groupId` | string | |
| `name` | string | |
| `servers` | Map of string to [ServerUrl](#serverurl) | Service addresses by key. See [Server keys](#server-keys). |
| `bulletin` | string | The maintenance notice, shown only when `state` is `Maintain`. An empty bulletin shows the client's own maintenance text. |

#### ServerUrl

| Field Name | Field Type | Notes |
|---|---|---|
| `protocol` | [Protocol](#protocol) | `Http` or `Https`. Ignored for `KBE`. |
| `address` | string | Host name or IPv4 address. |
| `port` | uint32 | |

## ACCOUNT

Every request is `POST {ACCOUNT}/<path>` with a bare request message. Every reply has `code` ([StateCode](#account-state-codes)) as field 1.

Client input rules: user names and passwords are 6 to 18 characters, letters and digits only. The client enforces these before sending.

### Account state codes

The client shows each non-success `StateCode` as the localized text `Login_CallBack_<name without underscores>`.

| Code | Name | Client text | Meaning |
|---:|---|---|---|
| 0 | `SC_Empty` | | |
| 1 | `Success` | | |
| 2 | `Param_Error` | Parameter Error | Invalid name or password, or invalid rebind source. |
| 3 | `UserName_Password_Error` | Incorrect username or password. | Wrong password. |
| 4 | `Server_Error` | Server Error | Feature unavailable or server failure. |
| 5 | `Account_Lock` | "...won't be able to login game for {0} days." | Account locked. The reply must include `account`; the client computes the days from `account.statusTime` and shows "1" for less than a day. |
| 6 | `GameVersion_Old` | | [Start Check](#start-check) only. |
| 7 | `Network_Error` | | Reported by the client on a transport failure. |
| 8 | `UserName_Exist` | Sorry, that username is already taken! | Name in use. |
| 9 | `Account_NotExist` | That account does not exist. | Unknown name, or unknown guest without `autoCreate`. |
| 10 | `Email_AlreadyBind` | | |
| 11 | `Email_Used` | Sorry, that email address is already used! | |
| 12 | `IdentityCode_Wrong_Format` | | |
| 13 | `UGC_Init_Error` | | |
| 14 | `EmailInvalid` | Invalid Email Address | |
| 15 | `RequestDuplicated` | | Duplicate [Bind Validate](#bind-validate) request. |
| 16 | `No_Service_Available` | | [Start Check](#start-check) only. |
| 17 | `Account_Deleting` | Dialog with a "Go" button that sends [Request Account Data](#request-account-data) | Account is being deleted. |
| 18 | `Device_Lock` | | No client text. |

### Login

Quick Start and username sign-in both use this request to obtain the session token for the [login chain](#login-chain).

`POST {ACCOUNT}/reqLogin`.

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `idp` | [IdentityProvider](#identityprovider) | `Visitor` for a guest, `Riovox` for a username account. |
| | `accountName` | string | Guest: the device id. Username: the user name. |
| | `password` | string | Guest: the device id. Username: the password. |
| | `token` | string | |
| | `autoCreate` | bool | Guest only: `true`. |
| | `countryCode` | [CountryCode](#countrycode) | Guest only. |
| | `deviceId` | string | |
| | `platform` | [Platform](#platform) | Guest only: `GooglePlay` (2). |
| Response | `code` | [StateCode](#account-state-codes) | |
| | `account` | [Account](#account-commonclient) | Set on `Success`. Must also be set on `Account_Lock`. |
| | `token` | string | Session token. Set on `Success`. |

### Create Account

The registration screen creates a username and password. On success the client signs in with the new credentials.

`POST {ACCOUNT}/reqCreateAccount`.

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `accountName` | string | |
| | `password` | string | |
| | `countryCode` | [CountryCode](#countrycode) | |
| | `platform` | [Platform](#platform) | Always `GooglePlay` (2). |
| Response | `code` | [StateCode](#account-state-codes) | |
| | `account` | [Account](#account-commonclient) | |

### Rebind Account

Settings > Account > Bind gives a guest a username and password while keeping the same player ID and progress.

`POST {ACCOUNT}/reqRebindAccount`.

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `oldIdp` | [IdentityProvider](#identityprovider) | The guest account being converted. |
| | `oldAccountName` | string | |
| | `oldPassword` | string | |
| | `newIdp` | [IdentityProvider](#identityprovider) | Always `Riovox` (1). |
| | `newAccountName` | string | |
| | `newPassword` | string | |
| | `token` | string | Not sent. |
| Response | `code` | [StateCode](#account-state-codes) | |

### Reset Password

The Change Password screen verifies the current password before replacing it.

`POST {ACCOUNT}/reqResetPassword`.

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `idp` | [IdentityProvider](#identityprovider) | Always `Riovox` (1). |
| | `accountName` | string | |
| | `oldPassword` | string | |
| | `newPassword` | string | |
| Response | `code` | [StateCode](#account-state-codes) | |

### Check Account Name

The client checks whether a proposed username is already taken.

`POST {ACCOUNT}/isAccountNameExist`.

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `accountName` | string | |
| Response | `code` | [StateCode](#account-state-codes) | |
| | `isExist` | bool | |

### Request Account Data

The privacy screen requests a temporary download link for the player's account data. cnrserver returns an empty URL because it has no export portal.

`POST {ACCOUNT}/reqAccountData`.

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `idp` | [IdentityProvider](#identityprovider) | |
| | `accountName` | string | |
| | `password` | string | |
| Response | `code` | Enum | 0: `Empty`, 1: `ParamError`, 2: `AccountNotExist`, 3: `Success`, 4: `ServerError`, 5: `AccountLocked`. Uses its own enum: `Success` is 3. |
| | `url` | string | URL of the account's privacy data. |
| | `expire` | uint64 | |

### Bind Validate

The Bind Email screen requests a verification message. cnrserver rejects the request without storing the address.

`POST {ACCOUNT}/reqBindVaildate`.

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | Enum | 0: `Email`, 1: `Phone`. Always `Email`. |
| | `idp` | [IdentityProvider](#identityprovider) | |
| | `accountName` | string | |
| | `password` | string | |
| | `target` | string | |
| | `countryCode` | [CountryCode](#countrycode) | |
| Response | `code` | [StateCode](#account-state-codes) | `RequestDuplicated` (15) for a duplicate request. |

### Retrieve Password

Forgot Password requests account recovery by email or phone. On cnrserver an operator must reset the password.

`POST {ACCOUNT}/reqRetrievePassword`.

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | Enum | 0: `Email`, 1: `Phone`. Always `Email`. |
| | `emailOrPhone` | string | |
| | `countryCode` | [CountryCode](#countrycode) | |
| Response | `code` | [StateCode](#account-state-codes) | |

### Bind Identity Code

This message links a real name and identity number to an account. The 8.2.0 client does not send it.

`POST {ACCOUNT}/reqBindIdentityCode`.

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `countryCode` | [CountryCode](#countrycode) | |
| | `name` | string | |
| | `identityCode` | string | |
| | `idp` | [IdentityProvider](#identityprovider) | |
| | `accountName` | string | |
| | `password` | string | |
| Response | `code` | [StateCode](#account-state-codes) | |

### ACCOUNT structures

#### Account (common.client)

The account record returned by [Login](#login) and [Create Account](#create-account).

| Field Name | Field Type | Notes |
|---|---|---|
| `id` | uint64 | |
| `idp` | [IdentityProvider](#identityprovider) | |
| `accountName` | string | |
| `password` | string | The client never reads it. Send it empty. |
| `email` | string | |
| `phone` | string | |
| `createTime` | uint64 | The client sends it to KBE as `regTime`. |
| `lastLoginTime` | uint64 | |
| `statusTime` | uint64 | Unix seconds. For `Account_Lock`, the end of the lock. |
| `lockReason` | Enum | 0: `Empty`, 1: `Data_Exception`. |
| `countryCode` | [CountryCode](#countrycode) | |
| `name` | string | |
| `identityCode` | string | |
| `antiAddiction` | bool | |
| `lastDeviceId` | string | Kept by the client. |
| `platform` | [Platform](#platform) | |
| `status` | Enum | 0: `Normal`, 1: `Locked`, 2: `Deleting`. |

## Login chain

The HTTP login issues a session token. KBE accepts that token and returns it to the client, which then uses it for every HTTP service.

1. [Start Check](#start-check) returns the server list.
2. [Login](#login) (`/reqLogin`):
   - Guest: `idp = Visitor`, `accountName` = `password` = the device id (`SystemInfo.deviceUniqueIdentifier` with `-` removed, saved after first use), `autoCreate = true`, `countryCode`, `deviceId`, `platform = GooglePlay` (2).
   - Username: `idp = Riovox`, `accountName`, `password`, `deviceId` only.
   - The client logs in again with the saved credentials on startup and on reconnect, and automatically after a successful [Create Account](#create-account).
3. On `Success`, `LoginRes` carries `account` and `token`. The client keeps `account.createTime` and `account.lastDeviceId`. On any other code it shows the error (see [Account state codes](#account-state-codes)).
4. The client connects to `servers["KBE"]` and calls `Loginapp_login` with account name and password both the literal `"Riovox"`, and `datas` = `common.client.LoginReq {token = LoginRes.token, gameVersion = "v8.2.0", regTime = account.createTime, platform = 2}`. The token is the real credential; see [KBENGINE.md](KBENGINE.md).
5. The baseapp sends the `Avatar` properties, including the string property `secret`, then `onConnectInitSuccessNew(avatarId, now, AvatarData, LoginExtraData)`.
6. The client takes `LoginExtraData.token` as the token for all HTTP services, and `avatarId` and `secret` for [UGC file URLs](#files). `LoginExtraData.token` must be a token the HTTP services accept.
7. The DATA, MSG, PUSH, SOCIAL, UGC and PAY clients build their URLs and send their login requests: [Switch](#switch), [Get Unread Message Count](#get-unread-message-count), the UGC [login sequence](#login-sequence), [Get IAP Count](#get-iap-count), and others.

## DATA

`POST {DATA}/Process` with a `RiovoxWebRequest` holding a `data.client.SubRequest`. Messages are in [data_client.proto](../protocol/proto/data_client.proto).

### Punch

The client submits analytics events such as tutorial steps and ad interactions. cnrserver acknowledges the batch without storing it.

`POST {DATA}/Process`, sub-request `punch` (field 1).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `packages` | Array of [DataPackage](#datapackage) | Analytics events, for example `TouchTouristSignIn` with item `device_id`. |
| Response | `isSuccess` | bool | |

### Switch

At login the client asks which named feature switches are enabled.

`POST {DATA}/Process`, sub-request `switch` (field 2).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `name` | string | Always `""`. |
| Response | `states` | Map of string to bool | Switch states by name. The only key 8.2.0 reads is `"IOSEvaluation"`. |

### DATA structures

#### DataPackage

| Field Name | Field Type | Notes |
|---|---|---|
| `name` | string | |
| `items` | Map of string to [DataPackageValue](#datapackagevalue) | |

#### DataPackageValue

| Field Name | Field Type | Notes |
|---|---|---|
| `stringValue` | string | One of. |
| `int32Value` | int32 | One of. |
| `uint32Value` | uint32 | One of. |
| `int64Value` | int64 | One of. |
| `uint64Value` | uint64 | One of. |
| `floatValue` | float | One of. |

## MSG

`POST {MSG}/Process` with a `RiovoxWebRequest` holding a `message.client.SubRequest`. Messages are in [message_client.proto](../protocol/proto/message_client.proto); the mail types are in `common_client.proto`.

- The client sends [Get Unread Message Count](#get-unread-message-count) right after login. A KBE `ServerNotifyList` entry `mail` of type `OFFICIAL` (1) adds `max(1, alterCount)` to the count.
- The client never adds mail rewards to the player itself. The server must grant them over KBE with `Avatar.notifyReceiveReward(RewardList)`.
- There is no per-mail delete.

### Get Unread Message Count

The client checks how many unread messages to show on the mailbox badge.

`POST {MSG}/Process`, sub-request `getUnReadMessageCount` (field 1).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | | | No fields. |
| Response | `count` | int32 | The client shows the mail badge when `count > 0`. |

### Get Messages

The inbox loads one page of mail at a time, including the text and any attached rewards.

`POST {MSG}/Process`, sub-request `getMessages` (field 2).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `countryCode` | [CountryCode](#countrycode) | |
| | `cursorId` | uint64 | 0 for the first page, then the previous `nextCursorId`. |
| | `count` | int32 | Always 12. |
| Response | `hasMoreData` | bool | The client asks for the next page while `true`. |
| | `nextCursorId` | uint64 | |
| | `details` | Array of [MessageDetail](#messagedetail) | |

### Read Message

Opening a message marks it as read and collects any attachments. The client displays its cached attachments on success and removes missing messages from the inbox.

`POST {MSG}/Process`, sub-request `readMessage` (field 3).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `id` | uint64 | Mail id. |
| Response | `errorCode` | Enum | 0: `SUCCESS`, 1: `MESSAGE_NOT_EXISTS`, 2: `OPERATION_DUPLICATED`. |

### Take All Rewards

Collect All claims attachments from unread mail in one request. The client only sends it if it has cached at least one such message.

`POST {MSG}/Process`, sub-request `takeAllRewards` (field 4).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | | | No fields. |
| Response | `results` | Array of [MessageResult](#messageresult) | Each returned mail is marked read. |

### Clear Messages

The mailbox's bulk delete action removes read messages and leaves unread mail in place.

`POST {MSG}/Process`, sub-request `clearMessages` (field 5).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | | | No fields. |
| Response | `isSuccess` | bool | |

### MSG structures

#### MessageDetail

| Field Name | Field Type | Notes |
|---|---|---|
| `id` | uint64 | The client sorts mail by `id`, descending. `0xFFFFFFFFFFFFFFFE` is reserved for the client's local release notes. |
| `hasRead` | bool | Read and, if the mail has attachments, collected. |
| `createTime` | int32 | Unix seconds. |
| `expiryTime` | int32 | Absolute unix seconds. |
| `attachments` | [RewardList](#rewardlist) | |
| `content` | [MessageContent](#messagecontent) | |

#### MessageContent

| Field Name | Field Type | Notes |
|---|---|---|
| `title` | string | |
| `header` | string | |
| `body` | Array of [MessageItem](#messageitem) | |

#### MessageItem

| Field Name | Field Type | Notes |
|---|---|---|
| `text` | [MI_Text](#mi_text) | One of. |
| `image` | [MI_Image](#mi_image) | One of. |
| `linker` | [MI_Linker](#mi_linker) | One of. |

#### MI_Text

| Field Name | Field Type | Notes |
|---|---|---|
| `content` | string | |

#### MI_Image

| Field Name | Field Type | Notes |
|---|---|---|
| `md5` | string | |
| `url` | string | Fetched with `GET`. |
| `width` | float | |
| `height` | float | |

#### MI_Linker

| Field Name | Field Type | Notes |
|---|---|---|
| `name` | string | |
| `url` | string | Fetched with `GET`. |

#### MessageResult

| Field Name | Field Type | Notes |
|---|---|---|
| `id` | uint64 | |
| `attachments` | [RewardList](#rewardlist) | |

## PUSH

`POST {PUSH}/Process` with a `RiovoxWebRequest` holding a `push.client.SubRequest`. Messages are in [push_client.proto](../protocol/proto/push_client.proto).

### Upload Device Token

When Firebase supplies a device token, the client sends it to the push service to register for notifications.

`POST {PUSH}/Process`, sub-request `uploadDeviceToken` (field 1).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | Enum | 0: `UNKNOWN`, 1: `FIREBASE`, 2: `APPLE`. |
| | `deviceToken` | string | |
| | `countryCode` | [CountryCode](#countrycode) | |
| Response | `isSuccess` | bool | |

## SOCIAL

`RiovoxWebRequest` with one of three sub-request types, each on its own path. Messages are in [social_client.proto](../protocol/proto/social_client.proto). These types are not expanded here: `AvatarShareData`, `AvatarState`, `GuildData`, `BattleLevel`, `AvatarBattleLevelInfo`, `AvatarAllData`, `CompetitionRecord`, `AvatarAbyssInfo` and `AvatarGuildInfo` are in `common_client.proto`; `PhotonBattleResult` is in `photon_client.proto`.

| Path | Request / response |
|---|---|
| `POST {SOCIAL}/friend/process` | `FriendSubRequest` / `FriendSubResponse` |
| `POST {SOCIAL}/public/process` | `PublicSubRequest` / `PublicSubResponse` |
| `POST {SOCIAL}/guild/process` | `GuildSubRequest` / `GuildSubResponse` |

`AvatarSubRequest` exists in the proto but 8.2.0 never sends it. Guild membership changes are delivered over KBE (`onEnterGuildResult`, `onGuildAvatarList`, `onQuitGuildResult`).

### Friend

#### Get Friend List

The Friends screen and friend leaderboards use this list to identify the player's friends.

`POST {SOCIAL}/friend/process`, sub-request `getFriendList` (field 1).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | | | No fields. |
| Response | `avatars` | Array of `AvatarShareData` | |

#### Get Friend Request List

The Friends screen loads a page of incoming or outgoing requests for the selected tab.

`POST {SOCIAL}/friend/process`, sub-request `getFriendReqList` (field 2).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [FriendReqType](#friendreqtype) | |
| | `beginId` | uint64 | |
| | `count` | int32 | |
| Response | `reqs` | Array of [FriendReqInfo](#friendreqinfo) | |
| | `nextId` | uint64 | |

#### Add Friend Request

The Add Friend action sends a request and an optional introduction to another player.

`POST {SOCIAL}/friend/process`, sub-request `addFriendReq` (field 3).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `toId` | uint64 | |
| | `reqInfo` | string | |
| Response | `code` | Enum | 0: `Empty`, 1: `Success`, 2: `Invaild`, 3: `FriendFull`. |

#### Agree Friend Request

Accepting an incoming request adds each player to the other's friend list.

`POST {SOCIAL}/friend/process`, sub-request `agreeFriendReq` (field 4).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `fromId` | uint64 | |
| Response | `code` | Enum | 0: `Empty`, 1: `Success`, 2: `Expire`, 3: `Invaild`, 4: `TargetFriendFull`, 5: `SelfFriendFull`, 6: `AlreadyFriend`. |
| | `fromId` | uint64 | |

#### Remove Friend Request

The sender can cancel an outgoing request or the recipient can decline an incoming one.

`POST {SOCIAL}/friend/process`, sub-request `removeFriendReq` (field 5).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `reqType` | [FriendReqType](#friendreqtype) | |
| | `avatarId` | uint64 | |
| Response | `code` | Enum | 0: `Empty`, 1: `Success`, 2: `Expire`, 3: `Invaild`. |
| | `avatarId` | uint64 | |

#### Delete Friend

Remove Friend ends the friendship between the two players.

`POST {SOCIAL}/friend/process`, sub-request `deleteFriend` (field 6).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `friendId` | uint64 | |
| Response | `code` | Enum | 0: `Empty`, 1: `Success`, 2: `Invaild`, 3: `FriendNotExist`. |
| | `friendId` | uint64 | |

#### Get Friend Recommend List

The Friends screen requests a list of players to suggest as new friends.

`POST {SOCIAL}/friend/process`, sub-request `getFriendRecommendList` (field 7).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `count` | int32 | |
| Response | `avatars` | Array of `AvatarShareData` | |

#### Get Unread Friend Message Count

The chat screen loads the unread message count for each private conversation.

`POST {SOCIAL}/friend/process`, sub-request `getUnReadMsgCount` (field 8).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | | | No fields. |
| Response | `unReadCount` | Map of uint64 to int32 | |

#### Get Friend Messages

The chat screen loads a page of private messages exchanged with one friend.

`POST {SOCIAL}/friend/process`, sub-request `getMsgs` (field 9).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `avatarId` | uint64 | |
| | `beginId` | uint64 | |
| | `count` | int32 | |
| Response | `msgs` | Array of [FriendMessage](#friendmessage) | |
| | `nextId` | uint64 | |

#### Set Friend Messages Read

The chat screen marks messages through the last displayed message ID as read for that conversation.

`POST {SOCIAL}/friend/process`, sub-request `setMsgReaded` (field 10).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `avatarId` | uint64 | |
| | `readedMaxMsgId` | uint64 | |
| Response | | | No fields. |

#### Get Friend Request Count

The home screen checks how many incoming friend requests are pending for its notification badge.

`POST {SOCIAL}/friend/process`, sub-request `getFriendReqCount` (field 11).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | | | No fields. |
| Response | `count` | int32 | |

### Public

#### Get Avatars Share Data

Chat, friend lists and player cards fetch public profile details for several player IDs at once. They can also request online status.

`POST {SOCIAL}/public/process`, sub-request `getAvatarsShareData` (field 1).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `avatarIds` | Array of uint64 | |
| | `needState` | bool | |
| Response | `avatars` | Array of `AvatarShareData` | |

#### Get Avatars State

Friend and legion member lists refresh online status without reloading full profiles.

`POST {SOCIAL}/public/process`, sub-request `getAvatarsState` (field 2).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `avatarIds` | Array of uint64 | |
| Response | `states` | Map of uint64 to `AvatarState` | |

#### Get Guild Infos

The legion search screen looks up legions by ID or name.

`POST {SOCIAL}/public/process`, sub-request `getGuildInfos` (field 3).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `guildIds` | Array of uint64 | |
| | `guildNames` | Array of string | |
| Response | `guilds` | Array of `GuildData` | |

#### Get Guild Rank List

The legion leaderboard loads a page of standings and can include a specific legion's position outside that page.

`POST {SOCIAL}/public/process`, sub-request `getGuildRankList` (field 4).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `beginRank` | int32 | |
| | `count` | int32 | |
| | `extarId` | uint64 | |
| Response | `guilds` | Array of `GuildData` | |
| | `extraRank` | int64 | |

#### Get Battle Result

The MatchBattle results screen retrieves the outcome of a completed battle by its ID.

`POST {SOCIAL}/public/process`, sub-request `getBattleResult` (field 5).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `battleId` | uint64 | |
| Response | `battleId` | uint64 | |
| | `seasonIndex` | uint32 | |
| | `createTime` | uint64 | |
| | `result` | `PhotonBattleResult` | |

#### Get Avatars Battle Level

The matchmaking and battle screens look up the Season Mode tiers of the selected players.

`POST {SOCIAL}/public/process`, sub-request `getAvatarsBattleLevel` (field 6).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `avatarIds` | Array of uint64 | |
| | `seasonIndex` | uint32 | |
| Response | `avatarsBattleLevel` | Map of uint64 to `BattleLevel` | |
| | `seasonIndex` | uint32 | |

#### Get Battle Level Rank List

The Season Mode leaderboard loads a page of standings for the selected season.

`POST {SOCIAL}/public/process`, sub-request `getBattleLevelRankList` (field 7).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `seasonIndex` | uint32 | |
| | `beginIndex` | uint32 | |
| | `count` | int32 | |
| | `extraId` | uint64 | |
| Response | `rankInfos` | Array of `AvatarBattleLevelInfo` | |
| | `seasonIndex` | uint32 | |
| | `nextRefreshTime` | uint64 | |
| | `nextIndex` | uint32 | |
| | `extraRank` | uint32 | |

#### Get Avatar Battle Rank

The client requests Season Mode ranking details for specific players without paging through the leaderboard.

`POST {SOCIAL}/public/process`, sub-request `getAvatarBattleRank` (field 8).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `seasonIndex` | uint32 | |
| | `avatarIds` | Array of uint64 | |
| Response | `rankInfos` | Array of `AvatarBattleLevelInfo` | |
| | `seasonIndex` | uint32 | |

#### Get Avatars All Data

The client requests detailed player profiles and their data for the selected season in one batch.

`POST {SOCIAL}/public/process`, sub-request `getAvatarsAllData` (field 9).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `avatarIds` | Array of uint64 | |
| | `seasonIndex` | uint32 | |
| Response | `avatars` | Map of uint64 to `AvatarAllData` | |
| | `seasonIndex` | uint32 | |

#### Get Avatar Last Competition List

The match history on a player's profile shows recent results, optionally filtered by game mode.

`POST {SOCIAL}/public/process`, sub-request `getAvatarLastCompetitionList` (field 10).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `avatarId` | uint64 | |
| | `mode` | [GameMode](#gamemode) | |
| | `count` | uint32 | |
| Response | `records` | Array of `CompetitionRecord` | |

#### Get Abyss Rank List

The Zombie Mode leaderboard lists players by their best runs.

`POST {SOCIAL}/public/process`, sub-request `getAbyssRankList` (field 11).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `beginIndex` | uint32 | |
| | `count` | int32 | |
| | `extraId` | uint64 | |
| Response | `rankInfos` | Array of `AvatarAbyssInfo` | |
| | `nextRefreshTime` | uint64 | |
| | `nextIndex` | uint32 | |
| | `extraRank` | uint32 | |

#### Get Avatar Abyss Rank

The client looks up Zombie Mode ranking details for specific players.

`POST {SOCIAL}/public/process`, sub-request `getAvatarAbyssRank` (field 12).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `avatarIds` | Array of uint64 | |
| Response | `rankInfos` | Array of `AvatarAbyssInfo` | |

#### Get Avatar Level Rank List

The level leaderboard loads a page of players ranked by character level.

`POST {SOCIAL}/public/process`, sub-request `getAvatarLevelRankList` (field 13).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `beginIndex` | uint32 | |
| | `count` | int32 | |
| | `extraId` | uint64 | |
| Response | `rankInfos` | Array of `AvatarGuildInfo` | |
| | `nextRefreshTime` | uint64 | |
| | `nextIndex` | uint32 | |
| | `extraRank` | uint32 | |

#### Get Avatar Level Rank

The client looks up the level rankings of specific players without loading the entire leaderboard.

`POST {SOCIAL}/public/process`, sub-request `getAvatarLevelRank` (field 14).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `avatarIds` | Array of uint64 | |
| Response | `rankInfos` | Array of `AvatarGuildInfo` | |

### Guild

#### Get Guild Request List

The legion's applications screen lists players waiting for admission.

`POST {SOCIAL}/guild/process`, sub-request `getGuildReqList` (field 1).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `beginId` | uint64 | |
| | `count` | int32 | |
| Response | `reqs` | Array of [GuildReqInfo](#guildreqinfo) | |
| | `nextId` | uint64 | |

#### Add Guild Request

A player applies to join a legion from its listing. The legion's admission settings determine whether approval is required.

`POST {SOCIAL}/guild/process`, sub-request `addGuildReq` (field 2).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `guildId` | uint64 | |
| | `reqInfo` | string | |
| Response | `code` | Enum | 0: `Empty`, 1: `Success`, 2: `Invaild`, 3: `GuildLimit`, 4: `InGuild`, 5: `Punishment`, 6: `GuildFull`, 7: `GuildReqFull`. |

#### Agree Guild Request

A legion officer accepts a pending application and admits the player.

`POST {SOCIAL}/guild/process`, sub-request `agreeGuildReq` (field 3).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `avatarId` | uint64 | |
| Response | `code` | Enum | 0: `Empty`, 1: `Success`, 2: `Invaild`, 3: `Expire`, 4: `InGuild`, 5: `Punishment`, 6: `NoPermissions`, 7: `GuildFull`. |

#### Remove Guild Request

The legion's applications screen dismisses a pending request without admitting the applicant.

`POST {SOCIAL}/guild/process`, sub-request `removeGuildReq` (field 4).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `avatarId` | uint64 | |
| Response | `code` | Enum | 0: `Empty`, 1: `Success`, 2: `Invaild`, 3: `NoPermissions`. |
| | `avatarId` | uint64 | |

#### Set Guild Join Limit

The legion settings screen saves the minimum level for applicants and the rules for automatic admission.

`POST {SOCIAL}/guild/process`, sub-request `setGuildJoinLimit` (field 5).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `joinLvLimit` | int32 | |
| | `autoJoinEnable` | bool | |
| | `autoJoinLvLimit` | int32 | |
| Response | `code` | Enum | 0: `Empty`, 1: `Success`, 2: `Invild`, 3: `NoPermissions`. |

#### Get Guild Log List

The legion activity feed loads a page of events such as members joining or leaving.

`POST {SOCIAL}/guild/process`, sub-request `getGuildLogList` (field 6).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `beginId` | uint64 | |
| | `count` | int32 | |
| Response | `logs` | Array of [GuildLog](#guildlog) | |
| | `nextId` | uint64 | |

#### Get Guild Recommend List

Players without a legion get a list of suggested legions to join.

`POST {SOCIAL}/guild/process`, sub-request `getGuildRecommendList` (field 7).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `count` | int32 | |
| Response | `guilds` | Array of `GuildData` | |

#### Get Guild Join Limit

The legion settings screen loads the current level requirements and automatic admission rules.

`POST {SOCIAL}/guild/process`, sub-request `getGuildJoinLimit` (field 8).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | | | No fields. |
| Response | `joinLvLimit` | int32 | |
| | `autoJoinEnable` | bool | |
| | `autoJoinLvLimit` | int32 | |

#### Initiate Guild Impeach

A legion member starts a vote to remove the current captain.

`POST {SOCIAL}/guild/process`, sub-request `initiateGuildImpeach` (field 9).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | | | No fields. |
| Response | `code` | Enum | 0: `Empty`, 1: `Success`, 2: `Invaild`, 3: `CoolDown`, 4: `NoPermissions`, 5: `NotSatisfied`. |

#### Get Guild Impeach Info

The captain removal screen loads the status and votes for a particular proposal.

`POST {SOCIAL}/guild/process`, sub-request `getGuildImpeachInfo` (field 10).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `impeachId` | uint64 | |
| Response | `info` | [GuildImpeachInfo](#guildimpeachinfo) | |

#### Vote Guild Impeach

A legion member votes for or against removing the captain.

`POST {SOCIAL}/guild/process`, sub-request `voteGuildImpeach` (field 11).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `impeachId` | uint64 | |
| | `isSupport` | bool | |
| Response | `code` | Enum | 0: `Empty`, 1: `Success`, 2: `Invaild`, 3: `Unique`, 4: `NoPermissions`, 5: `Expire`. |

#### Get Guild Members Info

The legion roster and captain removal screen load membership details for selected players.

`POST {SOCIAL}/guild/process`, sub-request `getGuildMembersInfo` (field 12).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `memberIds` | Array of uint64 | |
| Response | `members` | Array of [GuildMemberInfo](#guildmemberinfo) | |

### SOCIAL structures

#### FriendReqInfo

| Field Name | Field Type | Notes |
|---|---|---|
| `id` | uint64 | |
| `avatarInfo` | [AvatarInfo](#avatarinfo) | |
| `reqInfo` | string | |
| `createTime` | uint64 | |

#### FriendMessage

| Field Name | Field Type | Notes |
|---|---|---|
| `id` | uint64 | |
| `fromId` | uint64 | |
| `toId` | uint64 | |
| `message` | string | |
| `createTime` | uint64 | |
| `isRead` | bool | |

#### GuildReqInfo

| Field Name | Field Type | Notes |
|---|---|---|
| `id` | uint64 | |
| `avatarInfo` | [AvatarInfo](#avatarinfo) | |
| `reqInfo` | string | |
| `createTime` | uint64 | |

#### GuildLog

| Field Name | Field Type | Notes |
|---|---|---|
| `id` | uint64 | |
| `type` | [GuildLogType](#guildlogtype) | |
| `targetName` | string | |
| `extraInfo` | int32 | |
| `createTime` | uint64 | |
| `operatorName` | string | |

#### GuildImpeachInfo

| Field Name | Field Type | Notes |
|---|---|---|
| `id` | uint64 | |
| `guildId` | uint64 | |
| `beginTime` | uint64 | |
| `endTime` | uint64 | |
| `expireTime` | uint64 | |
| `captainId` | uint64 | |
| `initiatorId` | uint64 | |
| `extraInfo` | [GuildImpeacgExtraInfo](#guildimpeacgextrainfo) | |
| `votes` | Array of [GuildImpeachVoteInfo](#guildimpeachvoteinfo) | |

#### GuildImpeacgExtraInfo

| Field Name | Field Type | Notes |
|---|---|---|
| `memberIds` | Array of uint64 | |

#### GuildImpeachVoteInfo

| Field Name | Field Type | Notes |
|---|---|---|
| `id` | uint64 | |
| `voterId` | uint64 | |
| `isSupport` | bool | |

#### GuildMemberInfo

| Field Name | Field Type | Notes |
|---|---|---|
| `shareData` | `AvatarShareData` | |
| `type` | [GuildMemberType](#guildmembertype) | |
| `activity` | int32 | |
| `recentlyActivity` | int32 | |

## UGC

See [Workshop](WORKSHOP.md) for file storage, activation costs, publishing and thumbnails.

`POST {UGC}/Process` with a `ugc.client.WebRequest`. Messages are in [ugc_client.proto](../protocol/proto/ugc_client.proto).

### Login sequence

1. After KBE login the client sends [Hint Login](#hint-login) once.
2. For every [UserFileType](#userfiletype) it sends [Get User File](#get-user-file) with `isFindAll = true`, repeating while `hasMore`, then [Get User Follow](#get-user-follow) with `isFindAll = true`.
3. It downloads every file whose `md5` differs from its local cache.

Both `getUserFile` and `getUserFollow` must answer `SUCCESS` with their own sub-response set. Any other answer fails UGC initialization, and the client stays on the loading screen.

### Files

Files are fetched with `GET` from the `S3` base URL. The client appends `?timestamp=<local time>`.

| Kind | URL |
|---|---|
| User file | `{S3}/ugc/User/{avatarId}/{secret}/{UserFileType}/{fileIndex}` |
| Show file | `{S3}/ugc/Show/{UserFileType}/{showId}` |
| Share file | `{S3}/ugc/Share/{UserFileType}/{shareId}/{Preview\|Data}` |
| Shadow file | `{S3}/ugc/Shadow/{UserFileType}/{shadowId}/{Preview\|Data}` |

- `{avatarId}` and `{secret}` are the KBE avatar id and the Avatar property `secret`.
- Thumbnail requests put the part before the type, as in `Share/Preview/UserFileSuit/{shareId}`. The server accepts both orders.
- Some client paths put `{secret}` before `{avatarId}` and drop the underscore from the type name, as in `User/{secret}/{avatarId}/UserFileSkin/1`. The server accepts both orders and both spellings.
- `{UserFileType}` is the enum name, for example `UserFile_Weapon`.
- For icons, `{showId}` is the owner: `Show/UserFile_UserIcon/{avatarId}` returns that player's equipped custom icon and `Show/UserFile_GuildIcon/{guildId}` returns the guild's. The client caches them by the MD5 it got from `iconId`/`icon`. It downloads icons in preview mode, which skips decompression, so these two paths return the raw image (PNG), not gzip.
- File bodies are gzip in both directions (except the icon Show paths above): the client compresses uploads ([Add User File](#add-user-file), [Mod User File](#mod-user-file)) and decompresses downloads.
- `md5` is the MD5 of the uncompressed content.

### Messages

#### Get User File

At login the Workshop lists a player's editable files by type and compares their checksums with the local cache.

`POST {UGC}/Process`, sub-request `getUserFile` (field 1).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `isFindAll` | bool | `true` at login. |
| | `type` | [UserFileType](#userfiletype) | |
| | `fileIndex` | uint32 | Paging semantics unknown. |
| | `count` | int32 | |
| Response | `hasMore` | bool | The client repeats the request while `true`. |
| | `files` | Array of [UserFileData](#userfiledata) | |

#### Add User File

Saving a new Workshop creation uploads its contents and registers it in the player's inventory.

`POST {UGC}/Process`, sub-request `addUserFile` (field 2).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| | `content` | bytes | Gzip-compressed file body. |
| | `initProperty` | bytes | |
| | `index` | uint32 | The meaning of 0 is unknown. |
| Response | `errorCode` | Enum | 0: `SUCCESS`, 1: `AVATAR_OFFLINE`, 2: `QUANTITY_LIMITED`, 3: `INVALID_TYPE`, 4: `RESOURCE_NOT_ENOUGH`, 5: `INVALID_PROPERTY`, 6: `INVALID_EXPECTED_INDEX`. |
| | `file` | [UserFileData](#userfiledata) | |
| | `property` | bytes | |

#### Mod User File

Saving changes replaces the editable file. A published copy stays unchanged until the creator publishes it again.

`POST {UGC}/Process`, sub-request `modUserFile` (field 3).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| | `index` | uint32 | |
| | `content` | bytes | Gzip-compressed file body. |
| Response | `isSuccess` | bool | |
| | `md5` | string | MD5 of the uncompressed content. |
| | `updateTime` | int32 | |

#### Del User File

The editor deletes an owned file and checks whether removing it also dissolved a suit.

`POST {UGC}/Process`, sub-request `delUserFile` (field 4).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| | `index` | uint32 | |
| | `screenShot` | bytes | |
| Response | `isSuccess` | bool | |
| | `isSuitDropped` | bool | |

#### Suspect User File

The client checks whether a file it expected to find is actually missing from the server.

`POST {UGC}/Process`, sub-request `suspectUserFile` (field 5).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| | `index` | uint32 | |
| Response | `isNotExists` | bool | |

#### Get User Follow

At login the Workshop restores the player's followed creations and creators.

`POST {UGC}/Process`, sub-request `getUserFollow` (field 6).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `isFindAll` | bool | `true` at login. |
| | `type` | Enum | 0: `UserFollow_Unknown`, 1: `UserFollow_Content`, 2: `UserFollow_Author`. |
| | `followId` | uint64 | |
| | `count` | int32 | |
| Response | `hasMore` | bool | The client repeats the request while `true`. |
| | `follows` | Array of [UserFollowData](#userfollowdata) | |

#### Add User Follow

The Follow action saves a creation or creator to the player's following list.

`POST {UGC}/Process`, sub-request `addUserFollow` (field 7).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | Enum | 0: `UserFollow_Unknown`, 1: `UserFollow_Content`, 2: `UserFollow_Author`. |
| | `followId` | uint64 | |
| Response | `errorCode` | Enum | 0: `SUCCESS`, 1: `NOT_PERMITTED`, 2: `TARGET_NOT_EXIST`. |
| | `follow` | [UserFollowData](#userfollowdata) | |

#### Del User Follow

The Unfollow action removes a creation or creator from that list.

`POST {UGC}/Process`, sub-request `delUserFollow` (field 8).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | Enum | 0: `UserFollow_Unknown`, 1: `UserFollow_Content`, 2: `UserFollow_Author`. |
| | `followId` | uint64 | |
| Response | `isSuccess` | bool | |

#### Add Or Update Share File

The Workshop upload screen publishes an editable creation or updates its public snapshot and version notes.

`POST {UGC}/Process`, sub-request `addOrUpdateShareFile` (field 9).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| | `index` | uint32 | |
| | `name` | string | |
| | `editVersion` | string | |
| | `detail` | string | |
| | `versionInfo` | string | |
| | `isShareMould` | bool | |
| | `screenShot` | bytes | |
| Response | `errorCode` | Enum | 0: `SUCCESS`, 1: `NOT_PERMITTED`, 2: `FILE_NOT_EXIST`, 3: `FILE_INVALID`. |
| | `shareId` | uint64 | |
| | `versionId` | uint32 | |

#### Cancel Share File

Unsharing a creation removes its public listing while keeping the owner's editable copy.

`POST {UGC}/Process`, sub-request `cancelShareFile` (field 10).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| | `index` | uint32 | |
| | `screenShot` | bytes | |
| Response | `errorCode` | Enum | 0: `SUCCESS`, 1: `FILE_NOT_EXIST`, 2: `FILE_NOT_SHARING`, 3: `NOT_PERMITTED`. |
| | `isSuitDropped` | bool | |

#### Copy Share File

The Workshop download action adds an editable copy of a published creation to the player's inventory.

`POST {UGC}/Process`, sub-request `copyShareFile` (field 11).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `shareId` | uint64 | |
| | `copyOption` | Enum | 0: `COPY_FILE`, 1: `COPY_MODEL`, 2: `COPY_ACTIVATE`. |
| | `payOption` | Enum | 0: `PAY_UNKNOWN`, 1: `PAY_COINS`, 2: `PAY_GEMS`, 3: `PAY_DEBRIS`, 4: `PAY_FREES`. |
| Response | `errorCode` | Enum | 0: `SUCCESS`, 1: `TARGET_FILE_INVALID`, 2: `RESOURCE_NOT_ENOUGH`, 3: `OPERATION_INVALID`, 4: `AVATAR_OFFLINE`, 5: `QUANTITY_LIMITED`, 6: `INVALID_TYPE`. |
| | `file` | [UserFileData](#userfiledata) | |
| | `property` | bytes | |

#### Get Share File Version Info

The creation preview shows the author's notes for each published version.

`POST {UGC}/Process`, sub-request `getShareFileVersionInfo` (field 12).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `shareId` | uint64 | |
| | `isIncreasing` | bool | |
| | `cursorId` | uint32 | |
| | `count` | int32 | |
| Response | `hasMore` | bool | |
| | `versionInfos` | Array of [ShareFileVersionInfoData](#sharefileversioninfodata) | |

#### Get Share File

Workshop pages fetch the listing details for a set of known share IDs.

`POST {UGC}/Process`, sub-request `getShareFile` (field 13).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `shareIds` | Array of uint64 | |
| Response | `files` | Array of [ShareFileData](#sharefiledata) | |

#### Search Share File

Workshop search finds published creations by keyword, category or creator.

`POST {UGC}/Process`, sub-request `searchShareFile` (field 14).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| | `subType` | int32 | |
| | `keyword` | string | |
| | `userId` | uint64 | |
| | `cursorId` | uint64 | |
| | `count` | int32 | |
| Response | `nextCursorId` | uint64 | |
| | `files` | Array of [ShareFileData](#sharefiledata) | |

#### Rate Share File

The preview screen submits a player's rating for a published creation.

`POST {UGC}/Process`, sub-request `rateShareFile` (field 15).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `shareId` | uint64 | |
| | `score` | int32 | |
| Response | `isSuccess` | bool | |

#### View Share File

The Workshop records which published creations the player viewed so the server can update view counts.

`POST {UGC}/Process`, sub-request `viewShareFile` (field 16).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `shareIds` | Array of uint64 | |
| Response | `isSuccess` | bool | |

#### Get Share File Rank

Workshop category pages request ranked creations, including popular, recent and contest entries.

`POST {UGC}/Process`, sub-request `getShareFileRank` (field 17).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `userfile` | [UserFileType](#userfiletype) | |
| | `rank` | Enum | 0: `Rank_Unknown`, 1: `Rank_Hot`, 2: `Rank_Rating`, 3: `Rank_New`, 4: `Rank_Election`, 5: `Rank_Download`, 6: `Rank_PlayerRecommendation`, 7: `Rank_OfficialRecommendation`, 8: `Rank_HistoryReserved`. |
| | `subType` | int32 | |
| | `cursorId` | int32 | |
| | `count` | int32 | |
| | `magicNumbers` | Array of uint64 | |
| Response | `nextCursorId` | int32 | |
| | `files` | Array of [ShareFileData](#sharefiledata) | |
| | `nextMagicNumbers` | Array of uint64 | |

#### Get User Follow Rank

The Workshop requests a creator leaderboard ordered by follower count.

`POST {UGC}/Process`, sub-request `getUserFollowRank` (field 18).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `cursorId` | int32 | |
| | `count` | int32 | |
| Response | `infos` | Array of [UserInfoData](#userinfodata) | |

#### Get User Info By Ids

Workshop previews and creator pages load author profiles for known user IDs.

`POST {UGC}/Process`, sub-request `getUserInfoByIds` (field 19).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `userIds` | Array of uint64 | |
| Response | `infos` | Array of [UserInfoData](#userinfodata) | |

#### Search User Info

The Workshop's author search finds creator profiles matching a keyword.

`POST {UGC}/Process`, sub-request `searchUserInfo` (field 20).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `keyword` | string | |
| | `cursorId` | int32 | |
| | `count` | int32 | |
| Response | `hasMore` | bool | |
| | `infos` | Array of [UserInfoData](#userinfodata) | |

#### Get Shadow File

The client looks up a multiplayer snapshot by its shadow ID to get the file details.

`POST {UGC}/Process`, sub-request `getShadowFile` (field 21).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `shadowId` | uint64 | |
| Response | `file` | [ShadowFileData](#shadowfiledata) | |

#### Add Shadow File

The multiplayer lobby creates a snapshot of an editable file for other players to access without a public Workshop listing.

`POST {UGC}/Process`, sub-request `addShadowFile` (field 22).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| | `index` | uint32 | |
| Response | `errorCode` | Enum | 0: `SUCCESS`, 1: `FILE_NOT_EXIST`, 2: `FILE_TYPE_LIMITED`, 3: `FILE_DATA_INVALID`. |
| | `shadowId` | uint64 | |
| | `isDownloadable` | bool | |
| | `previewMd5` | string | |
| | `property` | bytes | |
| | `contentMd5` | string | |

#### Copy Shadow File

The multiplayer pause and team screens let a player save a copy of a shared match creation to the Workshop.

`POST {UGC}/Process`, sub-request `copyShadowFile` (field 23).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `shadowId` | uint64 | |
| Response | `errorCode` | Enum | 0: `SUCCESS`, 1: `TARGET_FILE_INVALID`, 2: `RESOURCE_NOT_ENOUGH`, 3: `OPERATION_INVALID`, 4: `AVATAR_OFFLINE`, 5: `QUANTITY_LIMITED`, 6: `INVALID_TYPE`. |
| | `file` | [UserFileData](#userfiledata) | |
| | `property` | bytes | |

#### Complaint

The report screens submit a complaint about a creation or a player. The reason tells them apart, because players and shares use separate ID sequences. The [moderation queue](WEB_ADMIN.md#reports) shows the reporting player, target ID, reason and description even when no contest is active.

`POST {UGC}/Process`, sub-request `complaint` (field 24).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | Enum | 0: `UNSPECIFIC`, 1: `VIOLENCE_OR_EROTICISM`, 2: `IMPROPER_CONTENT`, 3: `USING_ILLEGAL_TOOLS`, 4: `USING_ILLEGAL_WEAPON`, 5: `UNCIVILIZED_SPEECH`, 6: `UNEXPECTED_STATE`, 7: `OTHER_REASON`. The Workshop report screen (`ReportWindow`) sends 1-3. The match report screen (`GameReportWindow`) sends 4-7, and the cheat-protection prompt sends 7. |
| | `targetId` | uint64 | Share ID for 1-3, from `ShareFileData.id`. Player ID for 4-7, from `GameReportCtrl.beReported`. |
| | `description` | string | |
| Response | `isSuccess` | bool | |
| | `complaintId` | uint64 | |

#### Set User Icon

The avatar selection screen sets a built-in profile icon or selects a custom image the player uploaded.

`POST {UGC}/Process`, sub-request `setUserIcon` (field 25).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `iconId` | int32 | Positive: built-in icon. Negative: `-index` of the player's `UserFile_UserIcon` file. |
| Response | `isSuccess` | bool | |

On success the KBE client gets `onAvatarIconUpdate(avatarId, iconId, icon)`, where `icon` is the file MD5 (empty for a built-in icon).

#### Set Guild Icon

A legion captain or vice captain changes the legion emblem using a built-in icon or an uploaded image.

`POST {UGC}/Process`, sub-request `setGuildIcon` (field 26).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `guildId` | uint64 | |
| | `iconId` | int32 | Positive: built-in icon. Negative: `-index` of the caller's `UserFile_GuildIcon` file. |
| Response | `isSuccess` | bool | Only the captain or vice captain of that guild can set it. |

#### Confess

After a complaint, the reported player's client sends additional details linked to the complaint ID. cnrserver does not process this follow-up.

`POST {UGC}/Process`, sub-request `confess` (field 27).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `id` | uint64 | |
| | `detail` | bytes | |
| Response | `isSuccess` | bool | |

#### Join Election

The Workshop's **Join Event** action enters a published creation in a themed contest from the upload or suit-selection screen. The client needs an active [contest schedule](WORKSHOP.md#workshop-contests) before it shows the action.

`POST {UGC}/Process`, sub-request `joinElection` (field 28).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| | `index` | uint32 | |
| Response | `errorCode` | Enum | 0: `SUCCESS`, 1: `NOT_EXISTS`, 2: `NOT_OWNED`, 3: `NOT_SHARING`, 4: `NOT_IN_ELECTION`, 5: `TYPE_NOT_IN_ELECTION`, 6: `TOO_OLD_FILE`, 7: `JOIN_WINDOW_CLOSED`, 8: `ALREADY_IN`, 9: `TYPE_COUNT_LIMITED`. |
| | `electionId` | uint32 | |

#### Quit Election

The creator withdraws an entry from the Workshop contest. cnrserver clears the votes for that entry.

`POST {UGC}/Process`, sub-request `quitElection` (field 29).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| | `index` | uint32 | |
| Response | `isSuccess` | bool | |

#### Get Election Likes

The creation and suit previews check the contest vote count and whether the current player has already voted.

`POST {UGC}/Process`, sub-request `getElectionLikes` (field 30).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `shareId` | uint64 | |
| Response | `errorCode` | Enum | 0: `SUCCESS`, 1: `NOT_IN_ELECTION`, 2: `QUITTED_ITEM`. |
| | `likeCount` | uint32 | |
| | `isLiked` | bool | |

#### Like Election Item

The vote button on a contest entry's preview adds the player's vote.

`POST {UGC}/Process`, sub-request `likeElectionItem` (field 31).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `shareId` | uint64 | |
| Response | `errorCode` | Enum | 0: `SUCCESS`, 1: `NOT_IN_ELECTION`, 2: `QUITTED_ITEM`, 3: `DUPLICATE_OPERATION`, 4: `NOT_IN_VOTING`, 5: `PLAYER_LEVEL_TOO_LOW`. |
| | `follow` | [UserFollowData](#userfollowdata) | |

#### Unlike Election Item

The player retracts a previously cast contest vote from the preview screen.

`POST {UGC}/Process`, sub-request `unlikeElectionItem` (field 32).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `shareId` | uint64 | |
| Response | `errorCode` | Enum | 0: `SUCCESS`, 1: `NOT_IN_ELECTION`, 2: `QUITTED_ITEM`, 3: `DUPLICATE_OPERATION`, 4: `NOT_IN_VOTING`. |

#### Batch Download Share Files

The client downloads the contents of several published creations in one request, keyed by share ID.

`POST {UGC}/Process`, sub-request `batchDownloadShareFiles` (field 33).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `shareIds` | Array of uint64 | |
| Response | `files` | Map of uint64 to bytes | |

#### Make Suit

The suit editor combines the creator's published items into a [Workshop suit](WORKSHOP.md#suits) and uploads its preview.

`POST {UGC}/Process`, sub-request `makeSuit` (field 34).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `index` | uint32 | |
| | `shareIds` | Array of uint64 | |
| | `preview` | bytes | |
| | `name` | string | |
| | `editVersion` | string | |
| | `detail` | string | |
| | `versionInfo` | string | |
| Response | `isSuccess` | bool | |
| | `file` | [UserFileData](#userfiledata) | |
| | `property` | `SuitProperty` | |

#### Drop Suit

The suit editor or preview screen removes a suit from the creator's Workshop.

`POST {UGC}/Process`, sub-request `dropSuit` (field 35).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `index` | uint32 | |
| Response | `isSuccess` | bool | |

#### Buy Suit

The suit download screen copies all or selected parts into the buyer's inventory. cnrserver grants the copies without charging for them.

`POST {UGC}/Process`, sub-request `buySuit` (field 36).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `suitId` | uint64 | |
| | `payOption` | Enum | 0: `PAY_UNKNOWN`, 1: `PAY_COINS`, 2: `PAY_GEMS`, 3: `PAY_DEBRIS`, 4: `PAY_FREES`. |
| | `copyOption` | Enum | 0: `COPY_FILE`, 1: `COPY_MODEL`, 2: `COPY_ACTIVATE`. |
| | `itemIds` | Array of uint64 | |
| Response | `errorCode` | Enum | 0: `SUCCESS`, 1: `TARGET_FILE_INVALID`, 2: `RESOURCE_NOT_ENOUGH`, 3: `OTHER_ERRORS`. |
| | `items` | Map of uint64 to [BuySuitItem](#buysuititem) | |

#### Get Reward Score

The Workshop home page checks the creator's reward progress for a file category. cnrserver returns no reward entries.

`POST {UGC}/Process`, sub-request `getRewardScore` (field 37).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| Response | `items` | Array of [RewardScoreItem](#rewardscoreitem) | |

#### Take Reward

The Workshop reward screen requests a creator reward for the selected category. cnrserver does not grant these rewards.

`POST {UGC}/Process`, sub-request `takeReward` (field 38).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| Response | `isSuccess` | bool | |
| | `item` | [RewardScoreItem](#rewardscoreitem) | |

#### Hint Login

The client signals the start of Workshop synchronization once after KBE login.

`POST {UGC}/Process`, sub-request `hintLogin` (field 39).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | | | No fields. |
| Response | | | No fields. |

#### Get Free Prefabs

The prefab download screen checks how many free copies the player has left. cnrserver reports a fixed allowance.

`POST {UGC}/Process`, sub-request `getFreePrefabs` (field 40).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| Response | `infos` | Array of [FreePrefabInfo](#freeprefabinfo) | |

#### Watch Ads For Free Prefab

The client requests another free prefab copy after an ad. cnrserver returns the configured allowance without verifying an ad view.

`POST {UGC}/Process`, sub-request `watchAdsForFreePrefab` (field 41).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| Response | `isSuccess` | bool | |
| | `info` | [FreePrefabInfo](#freeprefabinfo) | |

#### Get User Rank

The Workshop home page requests creator rankings by followers or reward score.

`POST {UGC}/Process`, sub-request `getUserRank` (field 42).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `rankType` | Enum | 0: `UserRank_Unknown`, 1: `UserRank_Follow`, 2: `UserRank_RewardScore`. |
| | `cursorId` | int32 | |
| | `count` | int32 | |
| Response | `infos` | Array of [UserInfoData](#userinfodata) | |
| | `nextCursorId` | int32 | |

#### Get Election Like List

Workshop category pages list the entries the player voted for in the current round.

`POST {UGC}/Process`, sub-request `getElectionLikeList` (field 43).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `type` | [UserFileType](#userfiletype) | |
| | `cursor` | uint64 | |
| | `count` | int32 | |
| Response | `serverDate` | int32 | |
| | `hasMoreData` | bool | |
| | `nextCursor` | uint64 | |
| | `files` | Array of [ShareFileData](#sharefiledata) | |

### UGC structures

#### UserFileData

| Field Name | Field Type | Notes |
|---|---|---|
| `type` | [UserFileType](#userfiletype) | |
| `index` | uint32 | |
| `creatorId` | uint64 | |
| `md5` | string | MD5 of the uncompressed content. The client downloads the file when it differs from its cache. |
| `createTime` | int32 | |
| `updateTime` | int32 | |
| `isDownloaded` | bool | |
| `shareId` | uint64 | |
| `shareVersion` | uint32 | |
| `isShareUpdatable` | bool | |
| `description` | string | |
| `electionId` | uint32 | |
| `suitId` | uint64 | |
| `name` | string | |

#### UserFollowData

| Field Name | Field Type | Notes |
|---|---|---|
| `type` | Enum | 0: `UserFollow_Unknown`, 1: `UserFollow_Content`, 2: `UserFollow_Author`. |
| `followId` | uint64 | |
| `subType` | uint32 | |

#### ShareFileData

| Field Name | Field Type | Notes |
|---|---|---|
| `id` | uint64 | |
| `creator` | [UserInfoData](#userinfodata) | |
| `createTime` | int32 | |
| `updateTime` | int32 | |
| `name` | string | |
| `type` | [UserFileType](#userfiletype) | |
| `subType` | int32 | |
| `isShareMould` | bool | |
| `version` | uint32 | |
| `editVersion` | string | |
| `size` | int32 | |
| `detail` | string | |
| `previewMd5` | string | |
| `downloads` | uint32 | |
| `reviews` | uint32 | |
| `score` | int32 | |
| `avgScore` | float | |
| `views` | uint32 | |
| `lastViews` | uint32 | |
| `currentViews` | uint32 | |
| `property` | bytes | |
| `config` | bytes | |
| `electionId` | uint32 | |
| `electionLikeCount` | uint32 | |
| `suitId` | uint64 | |
| `hotScore` | uint32 | |

#### ShareFileVersionInfoData

| Field Name | Field Type | Notes |
|---|---|---|
| `version` | uint32 | |
| `info` | string | |
| `createTime` | int32 | |

#### UserInfoData

| Field Name | Field Type | Notes |
|---|---|---|
| `follows` | uint32 | |
| `details` | [AvatarInfo](#avatarinfo) | |
| `ranks` | Map of uint32 to uint32 | |
| `scores` | Map of uint32 to uint32 | |
| `rewardScore` | uint32 | |

#### ShadowFileData

| Field Name | Field Type | Notes |
|---|---|---|
| `id` | uint64 | |
| `type` | [UserFileType](#userfiletype) | |
| `creatorId` | uint64 | |
| `createTime` | int32 | |
| `ownerId` | uint64 | |
| `shareId` | uint64 | |
| `shareVersion` | uint32 | |
| `previewMd5` | string | |
| `property` | bytes | |

#### RewardScoreItem

| Field Name | Field Type | Notes |
|---|---|---|
| `type` | [UserFileType](#userfiletype) | |
| `currentScore` | uint32 | |
| `targetScore` | uint32 | |
| `rewards` | [RewardList](#rewardlist) | |

#### FreePrefabInfo

| Field Name | Field Type | Notes |
|---|---|---|
| `type` | [UserFileType](#userfiletype) | |
| `updateTime` | uint32 | |
| `freeCount` | uint32 | |
| `watchAdsCount` | uint32 | |

#### BuySuitItem

| Field Name | Field Type | Notes |
|---|---|---|
| `file` | [UserFileData](#userfiledata) | |
| `property` | bytes | |

### Workshop weapon attributes (KBE)

See [Custom weapons](WORKSHOP.md#custom-weapons) for attribute allocation, activation and upgrades.

## PAY

In-app purchases are not available on a private server, but the client still sends these requests. Messages are in [VoxpayWeb.proto](../protocol/proto/VoxpayWeb.proto).

The request body is a `voxpay_web_proto.WebRequest` and the response body a `voxpay_web_proto.WebResponse`. Both carry the sub-message in a `oneof`; the request and response field numbers differ.

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `token` | string | Session token. |
| | `platform` | Enum | 0: `UNKNOWN`, 1: `ALIPAY`, 2: `APPLEPAY`, 3: `AMAZONPAY`, 4: `GOOGLEPLAY`, 5: `WxPay`. |
| | `generateOrder`, `uploadReceipt`, `getIapCount`, `uploadIsIapAvatar` | Sub-request | One of; fields 3 to 6. |
| Response | `errorCode` | Enum | See [Error codes](#error-codes). |
| | `generateOrder`, `uploadReceipt`, `getIapCount`, `uploadIsIapAvatar` | Sub-response | One of; fields 2 to 5. |

To disable purchases, answer [Generate Order](#generate-order) with `PLATFORM_INVALID` and the other requests with `SUCCESS` and empty data (`count = 0`, `hasFirstRecharged = false`).

### Generate Order

The purchase screen requests an order before starting payment. cnrserver returns `PLATFORM_INVALID` because no store is connected.

`POST {PAY}/ProcessPayment`, sub-request `generateOrder` (request field 3, response field 2).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `product` | string | |
| | `currency` | string | |
| | `developerInfo` | string | |
| Response | `payArgument` | string | |

### Upload Receipt

The client submits a transaction receipt for validation after payment. cnrserver does not validate purchases or credit items.

`POST {PAY}/ProcessPayment`, sub-request `uploadReceipt` (request field 4, response field 3).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | `transactionId` | string | |
| | `receipt` | string | |
| | `developerInfo` | string | |
| Response | `errorCode` | Enum | 0: `SUCCESS`, 1: `INVALID_RECEIPT`, 2: `DUPLICATED_RECEIPT`, 3: `EXPIRED_RECEIPT`, 4: `TRANSACTION_NOT_FOUND`. |

### Get IAP Count

At login the client checks the player's purchase count and first-purchase status. It retries until the service responds successfully. A count above 0 turns off the client's ads (`VoxpayServiceKit.HasIAP`), and `hasFirstRecharged` hides the first-purchase Hero Rifle offer (`GrowthManagerKit.CanShowFirstRechargeWindow`). cnrserver answers `count` 1 and `hasFirstRecharged` true for every player while `[pay] treat_as_purchaser` is on (the default).

`POST {PAY}/GetIAPCount`, sub-request `getIapCount` (request field 5, response field 4).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | | | No fields. |
| Response | `count` | uint32 | |
| | `hasFirstRecharged` | bool | |

### Upload Is IAP Avatar

The client flags the current player as a purchaser. cnrserver acknowledges the request without recording a purchase.

`POST {PAY}/UploadIAPAvatar`, sub-request `uploadIsIapAvatar` (request field 6, response field 5).

| Message | Field Name | Field Type | Notes |
|---|---|---|---|
| Request | | | No fields. |
| Response | | | No fields. |

## Unknowns

- Whether Unity's HTTP stack on Android is subject to the cleartext traffic policy.
- UGC: paging semantics of `fileIndex` and `count`; whether the client checks `md5` after download; whether the original server checked `{secret}` in file URLs; what `addUserFile.index = 0` meant; the original sharing, election and suit rules.
- Workshop: which inventory id a Workshop file index maps to.
- `Account.lastDeviceId`: whether the original server returned the current or the previous device.
- The original server's user name and password character set and case rules beyond the client's input filter.
- Data switch names other than `IOSEvaluation`.
- The original mail `header` content and page size.
