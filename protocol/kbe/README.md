# KBEngine Avatar entity

This page documents the `Avatar` entity that Cops N Robbers 8.2.0 uses on the KBEngine baseapp: its properties, its methods and their arguments, and the calls that take a client from login to the main menu.

The wire protocol is in [KBENGINE.md](../../docs/KBENGINE.md). The machine-readable definition is [avatar.json](avatar.json).

## Definitions

### Data types

Arguments and properties use the KBE types defined in [KBENGINE.md, Data types](../../docs/KBENGINE.md#data-types). The entity also defines these custom types:

<!-- types:begin -->
| Name | Encodes | Notes |
|---|---|---|
| `UINT32_ARRAY` | Array of UINT32 |  |
| `INT32_ARRAY` | Array of INT32 |  |
| `BLOB_ARRAY` | Array of BLOB |  |
| `GUILD_INFO` | [FIXED_DICT](#guild_info) | Guild summary, read into protobuf `GuildData`. The client ignores missing keys. |
| `GUILD_MEMBER` | [FIXED_DICT](#guild_member) | One guild member. |
| `GUILD_MEMBER_LIST` | [FIXED_DICT](#guild_member_list) | List of guild members. |

#### GUILD_INFO

| Key | Field Type | Notes |
|---|---|---|
| `dbid` | UINT64 | GuildData `id`. |
| `name` | UNICODE |  |
| `lv` | INT32 | GuildData `level`. |
| `avatarNum` | INT32 |  |
| `iconId` | INT32 |  |
| `icon` | UNICODE | GuildData `iconMd5`. |
| `declaration` | UNICODE |  |
| `bulletin` | UNICODE |  |
| `regtime` | UINT64 | GuildData `regTime`. |
| `atp` | INT32 | GuildData `activityPoint`. |
| `coins` | INT32 |  |
| `captain` | UNICODE |  |
| `state` | INT32 | Enum `GuildStateType`; see [common_enum.proto](../proto/common_enum.proto). |
| `last` | UINT64 |  |
| `extraId` | UINT64 |  |
| `extraId2` | UINT64 |  |

#### GUILD_MEMBER

| Key | Field Type | Notes |
|---|---|---|
| `dbid` | UINT64 |  |
| `type` | INT32 | Enum. 0: Captain, 1: Vice captain, 9: Member. |
| `atp` | INT32 | Activity points. |

#### GUILD_MEMBER_LIST

| Key | Field Type | Notes |
|---|---|---|
| `values` | Array of [GUILD_MEMBER](#guild_member) |  |
<!-- types:end -->

### Booleans

Boolean flags are `INT8` in requests and `UINT8` in callbacks. 1 is true and 0 is false.

### Result codes

Most callbacks start with a `success` or `errorCode` field holding one of these codes. Most callbacks change client state only when the code is 200.

| Value | Name |
|---:|---|
| 200 | `SUCCESS` |
| 201 | `PARAM_ERROR` |
| 202 | `SERVER_ERROR` |
| 500 | `NETWORK_ERROR` |
| -1 | `STATE_INVAILD_REQ` |
| -2 | `STATE_ALREADY_HAVE` |
| -3 | `STATE_COIN_NOT_ENOUGH` |
| -4 | `STATE_GEM_NOT_ENOUGH` |
| -5 | `STATE_GIFTBOX_NOT_ENOUGH` |
| -6 | `STATE_CUTCARD_NOT_EXIST` |
| -7 | `STATE_REWARD_ALREADY_RECEIVED` |
| -8 | `STATE_TASK_UNFINISH` |
| -9 | `STATE_PROPS_NOT_EXIST` |
| -10 | `STATE_UPLIMIT` |
| -11 | `STATE_PROPS_NOT_ENOUGH` |
| -12 | `STATE_NOT_IN_TIME` |
| -13 | `STATE_TIME_OUT` |
| -101 | `GUILD_STATE_INVAILD` |
| -102 | `GUILD_STATE_NAME_LENGTH_LIMIT` |
| -103 | `GUILD_STATE_NAME_UNIQUE` |
| -104 | `GUILD_STATE_ALREADY_IN` |
| -105 | `GUILD_STATE_NOT_IN` |
| -106 | `GUILD_STATE_INIT` |
| -107 | `GUILD_STATE_FULL` |
| -108 | `GUILD_STATE_INVAILD_REQ` |
| -109 | `GUILD_STATE_POSTION_NUM_LIMIT` |
| -110 | `GUILD_STATE_POSTION_LIMIT` |
| -111 | `GUILD_STATE_ALREADY_IN_OTHER` |
| -112 | `GUILD_STATE_UPGRADE_COND_NOT_SATISFIED` |
| -113 | `GUILD_STATE_REQ_LIMIT` |
| -114 | `GUILD_STATE_REQ_FULL` |
| -115 | `GUILD_STATE_PUNISHMENT` |
| -116 | `GUILD_STATE_NOTLOAD` |
| -117 | `GUILD_STATE_IMPEACH` |
| -201 | `FRIEND_STATE_NOT_EXIST` |
| -301 | `STATE_IN_MATCHING_OR_GAMING` |
| -302 | `STATE_MATCH_TIME_LIMIT` |

Names are the client's constant names, spelling included.

### Reading the tables

- Method names are wire names. The client finds a request's method ID by its name in the entity definition, and the callback to invoke by its name, so both must match exactly.
- Fields are listed in wire order. Field names are descriptive only: the wire carries the values, not the names.
- Method IDs are not fixed. The server assigns them in the entity definition it sends with `Client_onImportClientEntityDef`, and the client uses them from then on.
- Protobuf payloads travel as `BLOB` fields. Their messages are listed under [Protobuf payloads](#protobuf-payloads).

## Method call format

Requests travel in `Base_onRemoteMethodCall` and callbacks in `Client_onRemoteMethodCall`, as described in KBENGINE.md under [Base Remote Method Call](../../docs/KBENGINE.md#base-remote-method-call) and [Client Remote Method Call](../../docs/KBENGINE.md#client-remote-method-call). Both carry the entity ID, the method ID and the fields in order.

The client checks every request argument against the declared type before sending it, and invokes callbacks with the decoded values. Each callback value must decode to the exact type given in the KBENGINE.md data type table (`INT32` to `int`, `UINT8` to `byte`, `ARRAY` to `List<object>`, and so on); a mismatch throws in the client.

## Properties

| Name | Field Type | Notes |
|---|---|---|
| `secret` | UNICODE | Part of the player's UGC file URLs. |
| `name` | UNICODE | Nickname. |
| `level` | INT32 | |
| `exp` | INT32 | |
| `coins` | INT32 | |
| `gems` | INT32 | |
| `giftBoxes` | INT32 | |
| `guildCoin` | INT32 | |
| `iconId` | INT32 | |
| `icon` | UNICODE | Custom avatar icon (MD5 or UGC ID). Empty for none. |
| `introduction` | UNICODE | |
| `subscriptionExpiryTime` | INT32 | VIP expiry, Unix seconds. |
| `subscriptionLevel` | INT32 | |
| `modelID` | Any | Optional. The client never reads its value. |

All properties use flag `BASE_AND_CLIENT` and must be sent in the initial property update. The client unboxes each one to its exact type, so a missing property or a wrong type makes it throw.

## Login and init

After `Baseapp_loginBaseapp`, the server must send, in this order:

1. `Client_onCreatedProxies(rndUUID, eid, "Avatar")`. The `Avatar` is a base-only proxy; no `Client_onEntityEnterWorld` is needed.
2. `Client_onUpdatePropertys` with every [property](#properties), including `secret`.
3. [Connect Init Success New](#connect-init-success-new) (`onConnectInitSuccessNew`). Login stalls until this callback arrives.

`LoginExtraData.token` in that callback replaces the HTTP session token. Every HTTP service receives the new token from then on, so it must be valid there.

Before showing the main menu, the client starts its HTTP service clients (`DATA`, `SOCIAL`, `MSG`, `PUSH`, `UGC`, `ACCOUNT`) and waits for the UGC service to answer. If UGC fails, the client shows a network error instead of the menu. See [HTTP_SERVICES.md](../../docs/HTTP_SERVICES.md).

The KBE login itself uses the account and password `"Riovox"`; the credential is the token in the login `datas` (see [KBENGINE.md, Login rules](../../docs/KBENGINE.md#login-rules)).

### Optional state after login

These callbacks can follow `onConnectInitSuccessNew`. The original server's order is unknown. With an empty or default message the client falls back to defaults, unless [Unknowns](#unknowns) says otherwise.

- `onSyncSakuraFestival2019` enables the Sakura event window. The other `onSync*` callbacks are for older events.
- `onSyncNewbieGiftPacks`, `onDailyContent`, `onTaskUpdate`, `onServerNotifyList`, `onWeaponEquippedSlotLimitChanged`, `onServerActivityData`.

## Season matchmaking

The client sends [reqMatch](#match) to join the Season queue. The server replies with [onReqMatchResult](#req-match-result). Once the server finds a match, [onMatchResult](#match-result) supplies the region and game ID for the [Photon room](../../docs/PHOTON.md#matchbattle).

| Result | Next Match Time | Client behaviour |
|---|---|---|
| 200 | 0 | Wait for a match. |
| -301 | 0 | The player is already queued or assigned to a match. |
| -302 | Unix timestamp in seconds | Show the penalty countdown until the player can queue again. |

When a player quits during a match, the client sends [notifyLeaveMatchBattle](#notify-leave-match-battle). From the first countdown until a team wins the deciding round, quitting starts a [10-minute cooldown by default](../../docs/SERVER.md#matchbattle). The server returns `-302` on subsequent queue attempts until the cooldown expires. Cancelling a search with [reqCancelMatch](#cancel-match) or losing the Photon connection alone carries no penalty.

## List of messages


<!-- index:begin -->
The entity has 77 serverbound requests and 92 clientbound callbacks.

| Name | Bound To | Wire Name |
|---|---|---|
| [Modify Avatar Nick Name](#modify-avatar-nick-name) | Server | `reqModifyAvatarNickName` |
| [Modify Introduction](#modify-introduction) | Server | `reqModifyIntroduction` |
| [Buy System Weapon](#buy-system-weapon) | Server | `reqBuySystemWeapon` |
| [Buy System Skin](#buy-system-skin) | Server | `reqBuySystemSkin` |
| [Buy System Armor](#buy-system-armor) | Server | `reqBuySystemArmor` |
| [Buy System Item Group](#buy-system-item-group) | Server | `reqBuySystemItemGroup` |
| [Reforge Armor](#reforge-armor) | Server | `reqReforgeArmor` |
| [Replace Armor Reforge](#replace-armor-reforge) | Server | `reqReplaceArmorReforge` |
| [Armor Inlay](#armor-inlay) | Server | `reqArmorInlay` |
| [Buy Weapon Effect](#buy-weapon-effect) | Server | `reqBuyWeaponEffect` |
| [Use Weapon Effect](#use-weapon-effect) | Server | `reqUseWeaponEffect` |
| [Active Custom Map Block](#active-custom-map-block) | Server | `reqActiveCustomMapBlock` |
| [New Slots](#new-slots) | Server | `reqNewSlots` |
| [Notify Props Expired](#notify-props-expired) | Server | `notifyPropsExpired` |
| [Notify Custom Action New](#notify-custom-action-new) | Server | `notifyCustomActionNew` |
| [Equipped Weapon](#equipped-weapon) | Server | `reqEquippedWeapon` |
| [Equipped Skin](#equipped-skin) | Server | `reqEquippedSkin` |
| [Equipped Armor](#equipped-armor) | Server | `reqEquippedArmor` |
| [Buy Texture Pkg](#buy-texture-pkg) | Server | `reqBuyTexturePkg` |
| [Equipped Texture Pkg](#equipped-texture-pkg) | Server | `reqEquippedTexturePkg` |
| [Unlock Weapon Slots](#unlock-weapon-slots) | Server | `reqUnlockWeaponSlots` |
| [Receive Task Reward](#receive-task-reward) | Server | `reqReceiveTaskReward` |
| [Receive Achievement Reward](#receive-achievement-reward) | Server | `reqReceiveAchievementReward` |
| [Competition Result](#competition-result) | Server | `reqCompetitionResult` |
| [Share Competition Result](#share-competition-result) | Server | `reqShareCompetitionResult` |
| [Send Message](#send-message) | Server | `reqSendMessage` |
| [Update Avatar State New](#update-avatar-state-new) | Server | `updateAvatarStateNew` |
| [Upgrade Weapon Grade](#upgrade-weapon-grade) | Server | `reqUpgradeWeaponGrade` |
| [Exchange Weapon Inlay Debris for Cards](#exchange-weapon-inlay-debris-for-cards) | Server | `reqExchangeWeaponInlayDebrisForCards` |
| [Destroy Weapon Inlay Cards for Debris](#destroy-weapon-inlay-cards-for-debris) | Server | `reqDestroyWeaponInlayCardsForDebris` |
| [Slot Weapon Inlay Card or Debris](#slot-weapon-inlay-card-or-debris) | Server | `reqSlotWeaponInlayCardOrDebris` |
| [Slot System Weapon Skin or Debris](#slot-system-weapon-skin-or-debris) | Server | `reqSlotSystemWeaponSkinOrDebris` |
| [Slot 2018 Xmas Chest](#slot-2018-xmas-chest) | Server | `reqSlot2018XmasChest` |
| [Exchange 2018 Xmas Candy for Weapon Skin](#exchange-2018-xmas-candy-for-weapon-skin) | Server | `reqExchange2018XmasCandyForWeaponSkin` |
| [Slot SF 2019 Chest](#slot-sf-2019-chest) | Server | `reqSlotSF2019Chest` |
| [Slot 2019 Easter Chest](#slot-2019-easter-chest) | Server | `reqSlot2019EasterChest` |
| [Exchange 2019 Easter Eggs](#exchange-2019-easter-eggs) | Server | `reqExchange2019EasterEggs` |
| [Buy Sakura Festival 2019 Items](#buy-sakura-festival-2019-items) | Server | `reqBuySakuraFestival2019Items` |
| [Receive First Recharge Rewards](#receive-first-recharge-rewards) | Server | `reqReceiveFirstRechargeRewards` |
| [Equipped Weapon Inlay Card](#equipped-weapon-inlay-card) | Server | `reqEquippedWeaponInlayCard` |
| [Active System Weapon Skin](#active-system-weapon-skin) | Server | `reqActiveSystemWeaponSkin` |
| [Equipped System Weapon Skin](#equipped-system-weapon-skin) | Server | `reqEquippedSystemWeaponSkin` |
| [Exchange System Weapon](#exchange-system-weapon) | Server | `reqExchangeSystemWeapon` |
| [Exchange System Weapon Component](#exchange-system-weapon-component) | Server | `reqExchangeSystemWeaponComponent` |
| [Create Guild](#create-guild) | Server | `reqCreateGuild` |
| [Quit Guild](#quit-guild) | Server | `reqQuitGuild` |
| [Kick Guild](#kick-guild) | Server | `reqKickGuild` |
| [Disband Guild](#disband-guild) | Server | `reqDisbandGuild` |
| [Appoint Guild Avatar](#appoint-guild-avatar) | Server | `reqAppointGuildAvatar` |
| [Update Guild Bulletin](#update-guild-bulletin) | Server | `reqUpdateGuildBulletin` |
| [Update Guild Declaration](#update-guild-declaration) | Server | `reqUpdateGuildDeclaration` |
| [Add Guild Funds](#add-guild-funds) | Server | `reqAddGuildFunds` |
| [Upgrade Guild](#upgrade-guild) | Server | `reqUpgradeGuild` |
| [Guild Donate](#guild-donate) | Server | `reqGuildDonate` |
| [Guild Sign in](#guild-sign-in) | Server | `reqGuildSignIn` |
| [Buy Guild Item](#buy-guild-item) | Server | `reqBuyGuildItem` |
| [Extend UGC Item Limit](#extend-ugc-item-limit) | Server | `reqExtendUgcItemLimit` |
| [Reset Custom Weapon Attribute](#reset-custom-weapon-attribute) | Server | `reqResetCustomWeaponAttribute` |
| [Upgrade Custom Weapon New](#upgrade-custom-weapon-new) | Server | `reqUpgradeCustomWeaponNew` |
| [Active Custom Skin New](#active-custom-skin-new) | Server | `reqActiveCustomSkinNew` |
| [Active Custom Armor New](#active-custom-armor-new) | Server | `reqActiveCustomArmorNew` |
| [Active System Mould](#active-system-mould) | Server | `reqActiveSystemMould` |
| [Buy Limited Purchase](#buy-limited-purchase) | Server | `reqBuyLimitedPurchase` |
| [Take Recharge Encourage Rewards](#take-recharge-encourage-rewards) | Server | `reqTakeRechargeEncourageRewards` |
| [Take Share Encourage Rewards](#take-share-encourage-rewards) | Server | `reqTakeShareEncourageRewards` |
| [Receive Newbit Rewards](#receive-newbit-rewards) | Server | `reqReceiveNewbitRewards` |
| [Buy Newbit Purchase](#buy-newbit-purchase) | Server | `reqBuyNewbitPurchase` |
| [Match](#match) | Server | `reqMatch` |
| [Cancel Match](#cancel-match) | Server | `reqCancelMatch` |
| [Notify Leave Match Battle](#notify-leave-match-battle) | Server | `notifyLeaveMatchBattle` |
| [Load Single Game](#load-single-game) | Server | `reqLoadSingleGame` |
| [Notify Single Mode Action](#notify-single-mode-action) | Server | `notifySingleModeAction` |
| [Single Mode Cash Giftbox](#single-mode-cash-giftbox) | Server | `reqSingleModeCashGiftbox` |
| [Abyss Slot](#abyss-slot) | Server | `reqAbyssSlot` |
| [Get Xmas Login Reward](#get-xmas-login-reward) | Server | `reqGetXmasLoginReward` |
| [Xmas Slots](#xmas-slots) | Server | `reqXmasSlots` |
| [Add Props](#add-props) | Server | `reqAddProps` |
| [Connect Init Success New](#connect-init-success-new) | Client | `onConnectInitSuccessNew` |
| [Sync Xmas 2018 Specials](#sync-xmas-2018-specials) | Client | `onSyncXmas2018Specials` |
| [Sync Spring Festival 2019](#sync-spring-festival-2019) | Client | `onSyncSpringFestival2019` |
| [Sync Easter 2019 Specials](#sync-easter-2019-specials) | Client | `onSyncEaster2019Specials` |
| [Sync Sakura Festival 2019](#sync-sakura-festival-2019) | Client | `onSyncSakuraFestival2019` |
| [Modify Avatar Nick Name Result](#modify-avatar-nick-name-result) | Client | `onModifyAvatarNickNameResult` |
| [Buy System Weapon Result](#buy-system-weapon-result) | Client | `onBuySystemWeaponResult` |
| [Buy System Skin Result](#buy-system-skin-result) | Client | `onBuySystemSkinResult` |
| [Buy System Armor Result](#buy-system-armor-result) | Client | `onBuySystemArmorResult` |
| [Buy System Item Group Result](#buy-system-item-group-result) | Client | `onBuySystemItemGroupResult` |
| [Reforge Armor Result](#reforge-armor-result) | Client | `onReforgeArmorResult` |
| [Replace Armor Reforge Result](#replace-armor-reforge-result) | Client | `onReplaceArmorReforgeResult` |
| [Armor Inlay Result](#armor-inlay-result) | Client | `onArmorInlayResult` |
| [Buy Weapon Effect Result](#buy-weapon-effect-result) | Client | `onBuyWeaponEffectResult` |
| [Use Weapon Effect Result](#use-weapon-effect-result) | Client | `onUseWeaponEffectResult` |
| [Active Custom Map Block Result](#active-custom-map-block-result) | Client | `onActiveCustomMapBlockResult` |
| [New Slots Result](#new-slots-result) | Client | `onNewSlotsResult` |
| [Weapon Try Card Expired](#weapon-try-card-expired) | Client | `onWeaponTryCardExpired` |
| [Custom Action Result New](#custom-action-result-new) | Client | `onCustomActionResultNew` |
| [Equipped List Changed](#equipped-list-changed) | Client | `onEquippedListChanged` |
| [Buy Texture Pkg Result](#buy-texture-pkg-result) | Client | `onBuyTexturePkgResult` |
| [Equipped Texture Pkg Result](#equipped-texture-pkg-result) | Client | `onEquippedTexturePkgResult` |
| [Unlock Weapon Slots Result](#unlock-weapon-slots-result) | Client | `onUnlockWeaponSlotsResult` |
| [Weapon Equipped Slot Limit Changed](#weapon-equipped-slot-limit-changed) | Client | `onWeaponEquippedSlotLimitChanged` |
| [Daily Content](#daily-content) | Client | `onDailyContent` |
| [Task Update](#task-update) | Client | `onTaskUpdate` |
| [Receive Task Reward Result](#receive-task-reward-result) | Client | `onReceiveTaskRewardResult` |
| [Receive Achievement Reward Result](#receive-achievement-reward-result) | Client | `onReceiveAchievementRewardResult` |
| [Achievement Update](#achievement-update) | Client | `onAchievementUpdate` |
| [Mode Achievement Update](#mode-achievement-update) | Client | `onModeAchievementUpdate` |
| [Competition Result (Clientbound)](#competition-result-clientbound) | Client | `onCompetitionResult` |
| [Share Competition Result (Clientbound)](#share-competition-result-clientbound) | Client | `onShareCompetitionResult` |
| [Promotion Pkg Getted](#promotion-pkg-getted) | Client | `onPromotionPkgGetted` |
| [Send Message Result](#send-message-result) | Client | `onSendMessageResult` |
| [Avatar Info Update](#avatar-info-update) | Client | `onAvatarInfoUpdate` |
| [Avatar Icon Update](#avatar-icon-update) | Client | `onAvatarIconUpdate` |
| [Notify Receive Reward](#notify-receive-reward) | Client | `notifyReceiveReward` |
| [Notify Avatar Record](#notify-avatar-record) | Client | `notifyAvatarRecord` |
| [Req Upgrade Weapon Grade](#req-upgrade-weapon-grade) | Client | `onReqUpgradeWeaponGrade` |
| [Req Exchange Weapon Inlay Debris for Cards](#req-exchange-weapon-inlay-debris-for-cards) | Client | `onReqExchangeWeaponInlayDebrisForCards` |
| [Req Destroy Weapon Inlay Cards for Debris](#req-destroy-weapon-inlay-cards-for-debris) | Client | `onReqDestroyWeaponInlayCardsForDebris` |
| [Req Slot Weapon Inlay Card or Debris](#req-slot-weapon-inlay-card-or-debris) | Client | `onReqSlotWeaponInlayCardOrDebris` |
| [Req Slot System Weapon Skin or Debris](#req-slot-system-weapon-skin-or-debris) | Client | `onReqSlotSystemWeaponSkinOrDebris` |
| [Req Slot 2018 Xmas Chest](#req-slot-2018-xmas-chest) | Client | `onReqSlot2018XmasChest` |
| [Req Exchange 2018 Xmas Candy for Weapon Skin](#req-exchange-2018-xmas-candy-for-weapon-skin) | Client | `onReqExchange2018XmasCandyForWeaponSkin` |
| [Req Slot SF 2019 Chest](#req-slot-sf-2019-chest) | Client | `onReqSlotSF2019Chest` |
| [Req Slot 2019 Easter Chest](#req-slot-2019-easter-chest) | Client | `onReqSlot2019EasterChest` |
| [Req Exchange 2019 Easter Eggs](#req-exchange-2019-easter-eggs) | Client | `onReqExchange2019EasterEggs` |
| [Req Buy Sakura Festival 2019 Items](#req-buy-sakura-festival-2019-items) | Client | `onReqBuySakuraFestival2019Items` |
| [Req Receive First Recharge Rewards](#req-receive-first-recharge-rewards) | Client | `onReqReceiveFirstRechargeRewards` |
| [Req Equipped Weapon Inlay Card](#req-equipped-weapon-inlay-card) | Client | `onReqEquippedWeaponInlayCard` |
| [Req Active System Weapon Skin](#req-active-system-weapon-skin) | Client | `onReqActiveSystemWeaponSkin` |
| [Req Equipped System Weapon Skin](#req-equipped-system-weapon-skin) | Client | `onReqEquippedSystemWeaponSkin` |
| [Req Exchange System Weapon](#req-exchange-system-weapon) | Client | `onReqExchangeSystemWeapon` |
| [Req Exchange System Weapon Component](#req-exchange-system-weapon-component) | Client | `onReqExchangeSystemWeaponComponent` |
| [Enter Guild Result](#enter-guild-result) | Client | `onEnterGuildResult` |
| [Guild Avatar List](#guild-avatar-list) | Client | `onGuildAvatarList` |
| [Create Guild Result](#create-guild-result) | Client | `onCreateGuildResult` |
| [Quit Guild Result](#quit-guild-result) | Client | `onQuitGuildResult` |
| [Kick Guild Result](#kick-guild-result) | Client | `onKickGuildResult` |
| [Disband Guild Result](#disband-guild-result) | Client | `onDisbandGuildResult` |
| [Appoint Guild Avatar Result](#appoint-guild-avatar-result) | Client | `onAppointGuildAvatarResult` |
| [Add Guild Funds Result](#add-guild-funds-result) | Client | `onAddGuildFundsResult` |
| [Upgrade Guild Result](#upgrade-guild-result) | Client | `onUpgradeGuildResult` |
| [Guild Donate Result](#guild-donate-result) | Client | `onGuildDonateResult` |
| [Guild Sign in Result](#guild-sign-in-result) | Client | `onGuildSignInResult` |
| [Buy Guild Item Result](#buy-guild-item-result) | Client | `onBuyGuildItemResult` |
| [Props Changed](#props-changed) | Client | `onPropsChanged` |
| [Extend UGC Item Limit (Clientbound)](#extend-ugc-item-limit-clientbound) | Client | `onExtendUgcItemLimit` |
| [Reset Custom Weapon Attribute Result](#reset-custom-weapon-attribute-result) | Client | `onResetCustomWeaponAttributeResult` |
| [Upgrade Custom Weapon New Result](#upgrade-custom-weapon-new-result) | Client | `onUpgradeCustomWeaponNewResult` |
| [Active Custom Skin New Result](#active-custom-skin-new-result) | Client | `onActiveCustomSkinNewResult` |
| [Active Custom Armor New Result](#active-custom-armor-new-result) | Client | `onActiveCustomArmorNewResult` |
| [Active System Mould Result](#active-system-mould-result) | Client | `onActiveSystemMouldResult` |
| [Server Notify List](#server-notify-list) | Client | `onServerNotifyList` |
| [Buy Limited Purchase (Clientbound)](#buy-limited-purchase-clientbound) | Client | `onBuyLimitedPurchase` |
| [Take Recharge Encourage Rewards (Clientbound)](#take-recharge-encourage-rewards-clientbound) | Client | `onTakeRechargeEncourageRewards` |
| [Take Share Encourage Rewards (Clientbound)](#take-share-encourage-rewards-clientbound) | Client | `onTakeShareEncourageRewards` |
| [Sync Newbie Gift Packs](#sync-newbie-gift-packs) | Client | `onSyncNewbieGiftPacks` |
| [Req Receive Newbit Rewards](#req-receive-newbit-rewards) | Client | `onReqReceiveNewbitRewards` |
| [Req Buy Newbit Purchase](#req-buy-newbit-purchase) | Client | `onReqBuyNewbitPurchase` |
| [Req Match Result](#req-match-result) | Client | `onReqMatchResult` |
| [Cancel Match Result](#cancel-match-result) | Client | `onCancelMatchResult` |
| [Match Result](#match-result) | Client | `onMatchResult` |
| [Match Battle Result](#match-battle-result) | Client | `onMatchBattleResult` |
| [Load Single Game Result](#load-single-game-result) | Client | `onLoadSingleGameResult` |
| [Single Mode Action Result](#single-mode-action-result) | Client | `onSingleModeActionResult` |
| [Single Mode Cash Giftbox Result](#single-mode-cash-giftbox-result) | Client | `onSingleModeCashGiftboxResult` |
| [Req Abyss Slot](#req-abyss-slot) | Client | `onReqAbyssSlot` |
| [Server Activity Data](#server-activity-data) | Client | `onServerActivityData` |
| [Get Xmas Login Reward Result](#get-xmas-login-reward-result) | Client | `onGetXmasLoginRewardResult` |
| [Xmas Slots Result](#xmas-slots-result) | Client | `onXmasSlotsResult` |
<!-- index:end -->

<!-- methods:begin -->
## Serverbound

### Modify Avatar Nick Name

Serverbound `reqModifyAvatarNickName`.

| Field Name | Field Type | Notes |
|---|---|---|
| New Name | UNICODE |  |
| Use Card | INT8 | 1: spend a nickname card. |

### Modify Introduction

Serverbound `reqModifyIntroduction`.

| Field Name | Field Type | Notes |
|---|---|---|
| Introduction | UNICODE |  |

### Buy System Weapon

Serverbound `reqBuySystemWeapon`.

| Field Name | Field Type | Notes |
|---|---|---|
| Weapon ID | UINT32 |  |
| Level | INT32 |  |
| Use Cut Card | INT8 | 1: spend a weapon discount card. |
| Is Promotion | INT8 |  |

### Buy System Skin

Serverbound `reqBuySystemSkin`.

| Field Name | Field Type | Notes |
|---|---|---|
| Skin ID | UINT32 |  |

### Buy System Armor

Serverbound `reqBuySystemArmor`.

| Field Name | Field Type | Notes |
|---|---|---|
| Armor ID | UINT32 |  |

### Buy System Item Group

Serverbound `reqBuySystemItemGroup`.

| Field Name | Field Type | Notes |
|---|---|---|
| Weapon Ids | [UINT32_ARRAY](#data-types) |  |
| Skin Ids | [UINT32_ARRAY](#data-types) |  |
| Armor Ids | [UINT32_ARRAY](#data-types) |  |
| System Weapon Skin Ids | [UINT32_ARRAY](#data-types) |  |

### Reforge Armor

Serverbound `reqReforgeArmor`.

| Field Name | Field Type | Notes |
|---|---|---|
| Armor ID | UINT32 |  |
| Is System | INT8 | 1: official item, 0: player-made custom item. |
| Is Free | INT8 | 1: use the free daily attempt, 0: pay. |
| Locked Items | [INT32_ARRAY](#data-types) |  |

### Replace Armor Reforge

Serverbound `reqReplaceArmorReforge`.

| Field Name | Field Type | Notes |
|---|---|---|
| Armor ID | UINT32 |  |
| Is System | INT8 | 1: official item, 0: player-made custom item. |
| Is Replace | INT8 |  |

### Armor Inlay

Serverbound `reqArmorInlay`.

| Field Name | Field Type | Notes |
|---|---|---|
| Armor ID | UINT32 |  |
| Is System | INT8 | 1: official item, 0: player-made custom item. |
| Card ID | UINT32 |  |
| Buy | INT8 | 1: buy the item as part of the request. |

### Buy Weapon Effect

Serverbound `reqBuyWeaponEffect`.

| Field Name | Field Type | Notes |
|---|---|---|
| Effect ID | UINT32 |  |
| Num | INT32 |  |

### Use Weapon Effect

Serverbound `reqUseWeaponEffect`.

| Field Name | Field Type | Notes |
|---|---|---|
| Weapon ID | UINT32 |  |
| Is System | INT8 | 1: official item, 0: player-made custom item. |
| Effect ID | UINT32 |  |
| Buy | INT8 | 1: buy the item as part of the request. |

### Active Custom Map Block

Serverbound `reqActiveCustomMapBlock`.

| Field Name | Field Type | Notes |
|---|---|---|
| Block ID | UINT32 |  |

### New Slots

Serverbound `reqNewSlots`.

| Field Name | Field Type | Notes |
|---|---|---|
| Is Free | INT8 | 1: use the free daily attempt, 0: pay. |

### Notify Props Expired

Serverbound `notifyPropsExpired`.

| Field Name | Field Type | Notes |
|---|---|---|
| Type | INT32 | Enum `PropsType`; see [common_enum.proto](../proto/common_enum.proto). |
| Item ID | UINT32 |  |

### Notify Custom Action New

Serverbound `notifyCustomActionNew`.

| Field Name | Field Type | Notes |
|---|---|---|
| Action | INT32 | Enum `CustomAction`; see [common_enum.proto](../proto/common_enum.proto). |
| Extra | INT32 |  |
| Reason | UNICODE |  |

The client shows a waiting screen until [Custom Action Result New](#custom-action-result-new) arrives, so every action needs a reply. cnrserver's replies are listed in [SERVER.md](../../docs/SERVER.md#settings-follows-and-other-custom-actions).

### Equipped Weapon

Serverbound `reqEquippedWeapon`.

| Field Name | Field Type | Notes |
|---|---|---|
| Weapon ID | UINT32 |  |
| Is Equipped | INT8 |  |
| Is System | INT8 | 1: official item, 0: player-made custom item. |

### Equipped Skin

Serverbound `reqEquippedSkin`.

| Field Name | Field Type | Notes |
|---|---|---|
| Skin ID | UINT32 |  |
| Is System | INT8 | 1: official item, 0: player-made custom item. |

### Equipped Armor

Serverbound `reqEquippedArmor`.

| Field Name | Field Type | Notes |
|---|---|---|
| Armor ID | UINT32 |  |
| Is Equipped | INT8 |  |
| Is System | INT8 | 1: official item, 0: player-made custom item. |

### Buy Texture Pkg

Serverbound `reqBuyTexturePkg`.

| Field Name | Field Type | Notes |
|---|---|---|
| Pkg ID | UINT32 |  |

### Equipped Texture Pkg

Serverbound `reqEquippedTexturePkg`.

| Field Name | Field Type | Notes |
|---|---|---|
| Pkg ID | UINT32 |  |

### Unlock Weapon Slots

Serverbound `reqUnlockWeaponSlots`.

This message has no fields.

### Receive Task Reward

Serverbound `reqReceiveTaskReward`.

| Field Name | Field Type | Notes |
|---|---|---|
| Task ID | UINT32 |  |

### Receive Achievement Reward

Serverbound `reqReceiveAchievementReward`.

| Field Name | Field Type | Notes |
|---|---|---|
| Achievement ID | UINT32 |  |

### Competition Result

Serverbound `reqCompetitionResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Result | BLOB | Protobuf [`CompetitionResult`](#competitionresult). |

### Share Competition Result

Serverbound `reqShareCompetitionResult`.

This message has no fields.

### Send Message

Serverbound `reqSendMessage`.

| Field Name | Field Type | Notes |
|---|---|---|
| Type | INT32 | Enum. 0: None, 1: System, 2: World chat, 3: Private chat, 4: Guild chat, 5: Friend request, 6: Mail, 7: Online custom. |
| Avatar ID | UINT64 |  |
| Message | UNICODE |  |

### Update Avatar State New

Serverbound `updateAvatarStateNew`.

| Field Name | Field Type | Notes |
|---|---|---|
| State | BLOB | Protobuf [`AvatarState`](#avatarstate). |

### Upgrade Weapon Grade

Serverbound `reqUpgradeWeaponGrade`.

| Field Name | Field Type | Notes |
|---|---|---|
| Is System | INT8 | 1: official item, 0: player-made custom item. |
| Weapon ID | UINT32 |  |

### Exchange Weapon Inlay Debris for Cards

Serverbound `reqExchangeWeaponInlayDebrisForCards`.

This message has no fields.

### Destroy Weapon Inlay Cards for Debris

Serverbound `reqDestroyWeaponInlayCardsForDebris`.

| Field Name | Field Type | Notes |
|---|---|---|
| Card ID | UINT32 |  |

### Slot Weapon Inlay Card or Debris

Serverbound `reqSlotWeaponInlayCardOrDebris`.

| Field Name | Field Type | Notes |
|---|---|---|
| Type | INT32 | Enum `PropsType`; see [common_enum.proto](../proto/common_enum.proto). |
| Count | UINT32 |  |

### Slot System Weapon Skin or Debris

Serverbound `reqSlotSystemWeaponSkinOrDebris`.

| Field Name | Field Type | Notes |
|---|---|---|
| Chest Num | INT32 |  |

### Slot 2018 Xmas Chest

Serverbound `reqSlot2018XmasChest`.

This message has no fields.

### Exchange 2018 Xmas Candy for Weapon Skin

Serverbound `reqExchange2018XmasCandyForWeaponSkin`.

| Field Name | Field Type | Notes |
|---|---|---|
| Index | INT32 |  |

### Slot SF 2019 Chest

Serverbound `reqSlotSF2019Chest`.

| Field Name | Field Type | Notes |
|---|---|---|
| Use Free | INT8 |  |

### Slot 2019 Easter Chest

Serverbound `reqSlot2019EasterChest`.

This message has no fields.

### Exchange 2019 Easter Eggs

Serverbound `reqExchange2019EasterEggs`.

| Field Name | Field Type | Notes |
|---|---|---|
| Index | INT32 |  |

### Buy Sakura Festival 2019 Items

Serverbound `reqBuySakuraFestival2019Items`.

| Field Name | Field Type | Notes |
|---|---|---|
| Index | INT32 |  |

### Receive First Recharge Rewards

Serverbound `reqReceiveFirstRechargeRewards`.

This message has no fields.

### Equipped Weapon Inlay Card

Serverbound `reqEquippedWeaponInlayCard`.

| Field Name | Field Type | Notes |
|---|---|---|
| Is System | INT8 | 1: official item, 0: player-made custom item. |
| Weapon ID | UINT32 |  |
| Card ID | UINT32 |  |
| Card Index | INT32 |  |

### Active System Weapon Skin

Serverbound `reqActiveSystemWeaponSkin`.

| Field Name | Field Type | Notes |
|---|---|---|
| Skin ID | UINT32 |  |
| Is Debris Exchange | INT8 |  |

### Equipped System Weapon Skin

Serverbound `reqEquippedSystemWeaponSkin`.

| Field Name | Field Type | Notes |
|---|---|---|
| Skin ID | UINT32 |  |

### Exchange System Weapon

Serverbound `reqExchangeSystemWeapon`.

| Field Name | Field Type | Notes |
|---|---|---|
| Weapon ID | UINT32 |  |

### Exchange System Weapon Component

Serverbound `reqExchangeSystemWeaponComponent`.

| Field Name | Field Type | Notes |
|---|---|---|
| Component Grade | UINT32 | Enum `GradeType`; see [common_enum.proto](../proto/common_enum.proto). |
| Component Num | INT32 |  |
| Target Type | UINT32 | Enum `PropsType`; see [common_enum.proto](../proto/common_enum.proto). |
| Target Grade Type | UINT32 | Enum `GradeType`; see [common_enum.proto](../proto/common_enum.proto). |

### Create Guild

Serverbound `reqCreateGuild`.

| Field Name | Field Type | Notes |
|---|---|---|
| Guild Name | UNICODE |  |
| Declaration | UNICODE |  |

### Quit Guild

Serverbound `reqQuitGuild`.

This message has no fields.

### Kick Guild

Serverbound `reqKickGuild`.

| Field Name | Field Type | Notes |
|---|---|---|
| Avatar ID | UINT64 |  |

### Disband Guild

Serverbound `reqDisbandGuild`.

| Field Name | Field Type | Notes |
|---|---|---|
| Is Disband | INT8 |  |

### Appoint Guild Avatar

Serverbound `reqAppointGuildAvatar`.

| Field Name | Field Type | Notes |
|---|---|---|
| Avatar ID | UINT64 |  |
| Pos | INT32 | Enum. 0: Captain, 1: Vice captain, 9: Member. |

### Update Guild Bulletin

Serverbound `reqUpdateGuildBulletin`.

| Field Name | Field Type | Notes |
|---|---|---|
| Value | UNICODE |  |

### Update Guild Declaration

Serverbound `reqUpdateGuildDeclaration`.

| Field Name | Field Type | Notes |
|---|---|---|
| Value | UNICODE |  |

### Add Guild Funds

Serverbound `reqAddGuildFunds`.

| Field Name | Field Type | Notes |
|---|---|---|
| Coins | INT32 |  |
| Gems | INT32 |  |

### Upgrade Guild

Serverbound `reqUpgradeGuild`.

This message has no fields.

### Guild Donate

Serverbound `reqGuildDonate`.

| Field Name | Field Type | Notes |
|---|---|---|
| Coin Times | INT32 |  |
| Gem Times | INT32 |  |

### Guild Sign in

Serverbound `reqGuildSignIn`.

This message has no fields.

### Buy Guild Item

Serverbound `reqBuyGuildItem`.

| Field Name | Field Type | Notes |
|---|---|---|
| Item ID | UINT32 |  |

### Extend UGC Item Limit

Serverbound `reqExtendUgcItemLimit`.

| Field Name | Field Type | Notes |
|---|---|---|
| Type | INT32 |  |

### Reset Custom Weapon Attribute

Serverbound `reqResetCustomWeaponAttribute`.

| Field Name | Field Type | Notes |
|---|---|---|
| Weapon ID | UINT32 |  |
| Is Add | INT8 |  |
| Datas | BLOB | Protobuf [`WeaponProperty`](#weaponproperty). |

### Upgrade Custom Weapon New

Serverbound `reqUpgradeCustomWeaponNew`.

| Field Name | Field Type | Notes |
|---|---|---|
| Weapon ID | UINT32 |  |
| Level | INT32 |  |
| Type | INT32 |  |

### Active Custom Skin New

Serverbound `reqActiveCustomSkinNew`.

| Field Name | Field Type | Notes |
|---|---|---|
| Skin ID | UINT32 |  |
| Type | INT32 |  |

### Active Custom Armor New

Serverbound `reqActiveCustomArmorNew`.

| Field Name | Field Type | Notes |
|---|---|---|
| Armor ID | UINT32 |  |
| Type | INT32 |  |

### Active System Mould

Serverbound `reqActiveSystemMould`.

| Field Name | Field Type | Notes |
|---|---|---|
| Mould ID | UINT32 |  |

### Buy Limited Purchase

Serverbound `reqBuyLimitedPurchase`.

| Field Name | Field Type | Notes |
|---|---|---|
| Item Index | UINT32 |  |

### Take Recharge Encourage Rewards

Serverbound `reqTakeRechargeEncourageRewards`.

| Field Name | Field Type | Notes |
|---|---|---|
| Market ID | UINT32 |  |
| Index | UINT32 |  |

### Take Share Encourage Rewards

Serverbound `reqTakeShareEncourageRewards`.

| Field Name | Field Type | Notes |
|---|---|---|
| Market ID | UINT32 |  |
| Index | UINT32 |  |

### Receive Newbit Rewards

Serverbound `reqReceiveNewbitRewards`.

| Field Name | Field Type | Notes |
|---|---|---|
| Level | INT32 |  |
| List of Reward Indices | [INT32_ARRAY](#data-types) |  |

### Buy Newbit Purchase

Serverbound `reqBuyNewbitPurchase`.

| Field Name | Field Type | Notes |
|---|---|---|
| Level | INT32 |  |
| Index | INT32 |  |

### Match

Serverbound `reqMatch`.

| Field Name | Field Type | Notes |
|---|---|---|
| Region | INT32 | Enum. 0: eu, 1: us, 2: asia, 3: jp, 4: none, 5: au, 6: usw, 7: sa, 8: cae, 11: cn. |
| Rank | UINT32 |  |

### Cancel Match

Serverbound `reqCancelMatch`.

This message has no fields.

### Notify Leave Match Battle

Serverbound `notifyLeaveMatchBattle`. Reports a voluntary exit from a Season match. See [Season matchmaking](#season-matchmaking).

This message has no fields.

### Load Single Game

Serverbound `reqLoadSingleGame`.

| Field Name | Field Type | Notes |
|---|---|---|
| Use Record | INT8 |  |
| Difficulty | INT32 |  |

### Notify Single Mode Action

Serverbound `notifySingleModeAction`.

| Field Name | Field Type | Notes |
|---|---|---|
| Action | INT32 |  |
| Extra Value | INT32 |  |

### Single Mode Cash Giftbox

Serverbound `reqSingleModeCashGiftbox`.

This message has no fields.

### Abyss Slot

Serverbound `reqAbyssSlot`.

| Field Name | Field Type | Notes |
|---|---|---|
| Game ID | UNICODE |  |
| Cost | INT32 |  |

### Get Xmas Login Reward

Serverbound `reqGetXmasLoginReward`.

This message has no fields.

### Xmas Slots

Serverbound `reqXmasSlots`.

| Field Name | Field Type | Notes |
|---|---|---|
| Level | INT32 |  |
| Is Free | INT8 | 1: use the free daily attempt, 0: pay. |

### Add Props

Serverbound `reqAddProps`. Debug request.

| Field Name | Field Type | Notes |
|---|---|---|
| Unused 0 | INT32 | Always 0. |
| Unused 1 | INT32 | Always 0. |
| Props Type | INT32 |  |
| Value | INT32 |  |

## Clientbound

### Connect Init Success New

Clientbound `onConnectInitSuccessNew`. Completes login; see [Login and init](#login-and-init).

| Field Name | Field Type | Notes |
|---|---|---|
| Avatar ID | UINT64 | The player's avatar ID. |
| Now | UINT64 | Server time in seconds. Sets the client clock. |
| Datas | BLOB | Protobuf [`AvatarData`](#avatardata). |
| Extra | BLOB | Protobuf [`LoginExtraData`](#loginextradata). Its `token` replaces the HTTP session token. |

### Sync Xmas 2018 Specials

Clientbound `onSyncXmas2018Specials`.

| Field Name | Field Type | Notes |
|---|---|---|
| Start Time | UINT32 |  |
| End Time | UINT32 |  |
| Data | BLOB | Protobuf [`Xmas2018Specials`](#xmas2018specials). |

### Sync Spring Festival 2019

Clientbound `onSyncSpringFestival2019`.

| Field Name | Field Type | Notes |
|---|---|---|
| iOS Start Time | UINT32 |  |
| iOS End Time | UINT32 |  |
| Android Start Time | UINT32 |  |
| Android End Time | UINT32 |  |
| Data | BLOB | Protobuf [`SpringFestival2019`](#springfestival2019). |

### Sync Easter 2019 Specials

Clientbound `onSyncEaster2019Specials`.

| Field Name | Field Type | Notes |
|---|---|---|
| iOS Start Time | UINT32 |  |
| iOS End Time | UINT32 |  |
| Android Start Time | UINT32 |  |
| Android End Time | UINT32 |  |
| Data | BLOB | Protobuf [`Easter2019Specials`](#easter2019specials). |

### Sync Sakura Festival 2019

Clientbound `onSyncSakuraFestival2019`. Enables the Sakura event when the current time is inside the window.

| Field Name | Field Type | Notes |
|---|---|---|
| iOS Start Time | UINT32 |  |
| iOS End Time | UINT32 |  |
| Android Start Time | UINT32 |  |
| Android End Time | UINT32 |  |

### Modify Avatar Nick Name Result

Clientbound `onModifyAvatarNickNameResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Name | UNICODE |  |
| Use Card | UINT8 | 1: spend a nickname card. |

### Buy System Weapon Result

Clientbound `onBuySystemWeaponResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Weapon ID | UINT32 |  |
| Level | INT32 |  |

### Buy System Skin Result

Clientbound `onBuySystemSkinResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Skin ID | UINT32 |  |

### Buy System Armor Result

Clientbound `onBuySystemArmorResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Armor ID | UINT32 |  |
| Data | BLOB | Protobuf [`SystemArmorExtraData`](#systemarmorextradata). |

### Buy System Item Group Result

Clientbound `onBuySystemItemGroupResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Weapon ID Objs | [UINT32_ARRAY](#data-types) |  |
| Skin ID Objs | [UINT32_ARRAY](#data-types) |  |
| Armor ID Objs | [UINT32_ARRAY](#data-types) |  |
| System Weapon Skin ID Objs | [UINT32_ARRAY](#data-types) |  |
| Armor Data Objs | [BLOB_ARRAY](#data-types) | Each element is protobuf [`SystemArmorExtraData`](#systemarmorextradata). |

### Reforge Armor Result

Clientbound `onReforgeArmorResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Armor ID | UINT32 |  |
| Is System | UINT8 | 1: official item, 0: player-made custom item. |
| Is Free | UINT8 | 1: use the free daily attempt, 0: pay. |
| Data | BLOB | Protobuf [`SystemArmorExtraData`](#systemarmorextradata) if Is System is not 0, else [`ArmorProperty`](#armorproperty). Only parsed if Success is 200. |

### Replace Armor Reforge Result

Clientbound `onReplaceArmorReforgeResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Armor ID | UINT32 |  |
| Is System | UINT8 | 1: official item, 0: player-made custom item. |
| Data | BLOB | Protobuf [`SystemArmorExtraData`](#systemarmorextradata) if Is System is not 0, else [`ArmorProperty`](#armorproperty). Only parsed if Success is 200. |

### Armor Inlay Result

Clientbound `onArmorInlayResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Armor ID | UINT32 |  |
| Is System | UINT8 | 1: official item, 0: player-made custom item. |
| Card ID | UINT32 |  |
| Buy | UINT8 | 1: buy the item as part of the request. |

### Buy Weapon Effect Result

Clientbound `onBuyWeaponEffectResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Effect ID | UINT32 |  |
| Num | INT32 |  |

### Use Weapon Effect Result

Clientbound `onUseWeaponEffectResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Weapon ID | UINT32 |  |
| Is System | UINT8 | 1: official item, 0: player-made custom item. |
| Effect ID | UINT32 |  |
| Buy | UINT8 | 1: buy the item as part of the request. |

### Active Custom Map Block Result

Clientbound `onActiveCustomMapBlockResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Block ID | UINT32 |  |

### New Slots Result

Clientbound `onNewSlotsResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Is Free | UINT8 | 1: use the free daily attempt, 0: pay. |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |
| Index | INT32 |  |
| Next Data | BLOB | Protobuf [`SlotShowItem`](#slotshowitem). Optional; parsed only if not empty. |

### Weapon Try Card Expired

Clientbound `onWeaponTryCardExpired`.

| Field Name | Field Type | Notes |
|---|---|---|
| Weapon ID | UINT32 |  |
| Level | UINT32 |  |
| Cut | FLOAT |  |

### Custom Action Result New

Clientbound `onCustomActionResultNew`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Action | INT32 |  |
| Extra | INT32 |  |
| Datas | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Equipped List Changed

Clientbound `onEquippedListChanged`.

| Field Name | Field Type | Notes |
|---|---|---|
| Item Type | INT32 | Enum `PropsType`. 4: Weapon, 5: Skin, 16: Armor. |
| Data | BLOB | Protobuf [`EquippedList`](#equippedlist) if Item Type is 4 or 5, [`EquippedMap`](#equippedmap) if 16. |

### Buy Texture Pkg Result

Clientbound `onBuyTexturePkgResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Pkg ID | UINT32 |  |

### Equipped Texture Pkg Result

Clientbound `onEquippedTexturePkgResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Pkg ID | UINT32 |  |

### Unlock Weapon Slots Result

Clientbound `onUnlockWeaponSlotsResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Count | UINT32 |  |

### Weapon Equipped Slot Limit Changed

Clientbound `onWeaponEquippedSlotLimitChanged`.

| Field Name | Field Type | Notes |
|---|---|---|
| Count | UINT32 |  |

### Daily Content

Clientbound `onDailyContent`.

| Field Name | Field Type | Notes |
|---|---|---|
| Datas | BLOB | Protobuf [`DailyContent`](#dailycontent). |

### Task Update

Clientbound `onTaskUpdate`.

| Field Name | Field Type | Notes |
|---|---|---|
| Datas | BLOB | Protobuf [`TaskList`](#tasklist). |

### Receive Task Reward Result

Clientbound `onReceiveTaskRewardResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Task ID | UINT32 |  |
| Datas | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Receive Achievement Reward Result

Clientbound `onReceiveAchievementRewardResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Achievement ID | UINT32 |  |
| Level | UINT32 |  |
| Datas | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Achievement Update

Clientbound `onAchievementUpdate`.

| Field Name | Field Type | Notes |
|---|---|---|
| Achievement ID | UINT32 |  |
| Value | UINT32 |  |

### Mode Achievement Update

Clientbound `onModeAchievementUpdate`.

| Field Name | Field Type | Notes |
|---|---|---|
| Mode | INT32 |  |
| Datas | BLOB | Protobuf [`ModeAchievementData`](#modeachievementdata). |

### Competition Result (Clientbound)

Clientbound `onCompetitionResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Rating | INT32 |  |
| Coins | INT32 |  |
| Exp | INT32 |  |
| Use Double Reward Card | UINT8 |  |
| Can Share | UINT8 |  |

### Share Competition Result (Clientbound)

Clientbound `onShareCompetitionResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Datas | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Promotion Pkg Getted

Clientbound `onPromotionPkgGetted`.

| Field Name | Field Type | Notes |
|---|---|---|
| Promotion ID | UINT32 |  |
| Datas | BLOB | Protobuf [`PromotionPkg`](#promotionpkg). |

### Send Message Result

Clientbound `onSendMessageResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Type | INT32 |  |
| Avatar ID | UINT64 |  |
| Message | UNICODE |  |
| Msg ID | UINT64 |  |

### Avatar Info Update

Clientbound `onAvatarInfoUpdate`.

| Field Name | Field Type | Notes |
|---|---|---|
| Avatar ID | UINT64 |  |
| Name | UNICODE |  |
| Level | INT32 |  |

### Avatar Icon Update

Clientbound `onAvatarIconUpdate`.

| Field Name | Field Type | Notes |
|---|---|---|
| Avatar ID | UINT64 |  |
| Icon ID | INT32 |  |
| Icon | UNICODE |  |

### Notify Receive Reward

Clientbound `notifyReceiveReward`.

| Field Name | Field Type | Notes |
|---|---|---|
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Notify Avatar Record

Clientbound `notifyAvatarRecord`. Sets one entry of `AvatarData.records`.

| Field Name | Field Type | Notes |
|---|---|---|
| Key | UINT32 | Key in `AvatarData.records`. |
| Num | UINT32 | New value for the key. |

### Req Upgrade Weapon Grade

Clientbound `onReqUpgradeWeaponGrade`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Is System | UINT8 | 1: official item, 0: player-made custom item. |
| Weapon ID | UINT32 |  |
| Grade | UINT32 |  |

### Req Exchange Weapon Inlay Debris for Cards

Clientbound `onReqExchangeWeaponInlayDebrisForCards`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Card ID | UINT32 |  |
| Cost Debris | UINT32 |  |

### Req Destroy Weapon Inlay Cards for Debris

Clientbound `onReqDestroyWeaponInlayCardsForDebris`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Debris Count | UINT32 |  |
| Card ID | UINT32 |  |

### Req Slot Weapon Inlay Card or Debris

Clientbound `onReqSlotWeaponInlayCardOrDebris`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Type | INT32 |  |
| Count | UINT32 |  |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Req Slot System Weapon Skin or Debris

Clientbound `onReqSlotSystemWeaponSkinOrDebris`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Chest Num | INT32 |  |
| Skin ID | UINT32 |  |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Req Slot 2018 Xmas Chest

Clientbound `onReqSlot2018XmasChest`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Candy | UINT32 |  |
| Sloted Item | UINT32 |  |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Req Exchange 2018 Xmas Candy for Weapon Skin

Clientbound `onReqExchange2018XmasCandyForWeaponSkin`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Index | INT32 |  |
| Candy | UINT32 |  |
| Skin ID | UINT32 |  |

### Req Slot SF 2019 Chest

Clientbound `onReqSlotSF2019Chest`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Last Free Slot Day | UINT32 |  |
| Should Add Into Sloted Items | UINT8 |  |
| Sloted Item | UINT32 |  |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Req Slot 2019 Easter Chest

Clientbound `onReqSlot2019EasterChest`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Eggs | UINT32 |  |
| Sloted Item | UINT32 |  |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Req Exchange 2019 Easter Eggs

Clientbound `onReqExchange2019EasterEggs`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Index | INT32 |  |
| Eggs | UINT32 |  |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Req Buy Sakura Festival 2019 Items

Clientbound `onReqBuySakuraFestival2019Items`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Index | INT32 |  |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Req Receive First Recharge Rewards

Clientbound `onReqReceiveFirstRechargeRewards`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Req Equipped Weapon Inlay Card

Clientbound `onReqEquippedWeaponInlayCard`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Is System | UINT8 | 1: official item, 0: player-made custom item. |
| Weapon ID | UINT32 |  |
| Card ID | UINT32 |  |
| Card Index | INT32 |  |

### Req Active System Weapon Skin

Clientbound `onReqActiveSystemWeaponSkin`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Skin ID | UINT32 |  |
| Is Debris Exchange | UINT8 |  |

### Req Equipped System Weapon Skin

Clientbound `onReqEquippedSystemWeaponSkin`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Skin ID | UINT32 |  |

### Req Exchange System Weapon

Clientbound `onReqExchangeSystemWeapon`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Weapon ID | UINT32 |  |

### Req Exchange System Weapon Component

Clientbound `onReqExchangeSystemWeaponComponent`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Component Grade N | UINT32 |  |
| Component Num | INT32 |  |
| Target Type N | UINT32 |  |
| Target Grade Type N | UINT32 |  |
| Target Num | INT32 |  |

### Enter Guild Result

Clientbound `onEnterGuildResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Guild Info | [GUILD_INFO](#guild_info) |  |
| Last Left Guild Time | UINT64 |  |

### Guild Avatar List

Clientbound `onGuildAvatarList`.

| Field Name | Field Type | Notes |
|---|---|---|
| Guild Avatar Info | [GUILD_MEMBER_LIST](#guild_member_list) |  |

### Create Guild Result

Clientbound `onCreateGuildResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |

### Quit Guild Result

Clientbound `onQuitGuildResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Type | INT32 |  |

### Kick Guild Result

Clientbound `onKickGuildResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Avatar ID | UINT64 |  |

### Disband Guild Result

Clientbound `onDisbandGuildResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Is Disband | UINT8 |  |

### Appoint Guild Avatar Result

Clientbound `onAppointGuildAvatarResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |

### Add Guild Funds Result

Clientbound `onAddGuildFundsResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Coins | INT32 |  |
| Gems | INT32 |  |

### Upgrade Guild Result

Clientbound `onUpgradeGuildResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Level | INT32 |  |

### Guild Donate Result

Clientbound `onGuildDonateResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Coin Times | INT32 |  |
| Gem Times | INT32 |  |

### Guild Sign in Result

Clientbound `onGuildSignInResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |

### Buy Guild Item Result

Clientbound `onBuyGuildItemResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Item ID | UINT32 |  |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Props Changed

Clientbound `onPropsChanged`.

| Field Name | Field Type | Notes |
|---|---|---|
| Props Type | INT32 |  |
| Num | INT32 |  |

### Extend UGC Item Limit (Clientbound)

Clientbound `onExtendUgcItemLimit`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Type | INT32 |  |
| Limit | INT32 |  |

### Reset Custom Weapon Attribute Result

Clientbound `onResetCustomWeaponAttributeResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Weapon ID | UINT32 |  |
| Datas | BLOB | Protobuf [`WeaponProperty`](#weaponproperty). |

### Upgrade Custom Weapon New Result

Clientbound `onUpgradeCustomWeaponNewResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Weapon ID | UINT32 |  |
| Level | INT32 |  |

### Active Custom Skin New Result

Clientbound `onActiveCustomSkinNewResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Skin ID | UINT32 |  |

### Active Custom Armor New Result

Clientbound `onActiveCustomArmorNewResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Armor ID | UINT32 |  |
| Datas | BLOB | Protobuf [`ArmorProperty`](#armorproperty). |

### Active System Mould Result

Clientbound `onActiveSystemMouldResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Mould ID | UINT32 |  |

### Server Notify List

Clientbound `onServerNotifyList`.

| Field Name | Field Type | Notes |
|---|---|---|
| Data | BLOB | Protobuf [`ServerNotifyList`](#servernotifylist). |

### Buy Limited Purchase (Clientbound)

Clientbound `onBuyLimitedPurchase`.

| Field Name | Field Type | Notes |
|---|---|---|
| Error Code | INT32 | Result code; see [Result codes](#result-codes). |
| Item Index | UINT32 |  |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Take Recharge Encourage Rewards (Clientbound)

Clientbound `onTakeRechargeEncourageRewards`.

| Field Name | Field Type | Notes |
|---|---|---|
| Error Code | INT32 | Result code; see [Result codes](#result-codes). |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Take Share Encourage Rewards (Clientbound)

Clientbound `onTakeShareEncourageRewards`.

| Field Name | Field Type | Notes |
|---|---|---|
| Error Code | INT32 | Result code; see [Result codes](#result-codes). |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Sync Newbie Gift Packs

Clientbound `onSyncNewbieGiftPacks`.

| Field Name | Field Type | Notes |
|---|---|---|
| Data | BLOB | Protobuf [`NewbieGiftPacks`](#newbiegiftpacks). |

### Req Receive Newbit Rewards

Clientbound `onReqReceiveNewbitRewards`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Level | INT32 |  |
| List of Reward Indices | [INT32_ARRAY](#data-types) |  |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Req Buy Newbit Purchase

Clientbound `onReqBuyNewbitPurchase`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Level | INT32 |  |
| Index | INT32 |  |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Req Match Result

Clientbound `onReqMatchResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Next Match Time | UINT64 | Unix timestamp in seconds when [Season matchmaking](#season-matchmaking) becomes available again for result `-302`. Otherwise 0. |

### Cancel Match Result

Clientbound `onCancelMatchResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |

### Match Result

Clientbound `onMatchResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Region | INT32 |  |
| Game ID | UINT64 |  |

### Match Battle Result

Clientbound `onMatchBattleResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Game ID | UINT64 |  |
| Coins | INT32 |  |
| Exp | INT32 |  |
| Rank | UINT32 |  |
| Score | INT32 |  |
| Double Reward State | UINT8 |  |

### Load Single Game Result

Clientbound `onLoadSingleGameResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Use Record | UINT8 |  |
| Difficulty | INT32 |  |

### Single Mode Action Result

Clientbound `onSingleModeActionResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Action | INT32 |  |
| Extra Value | INT32 |  |

### Single Mode Cash Giftbox Result

Clientbound `onSingleModeCashGiftboxResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |

### Req Abyss Slot

Clientbound `onReqAbyssSlot`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Game ID | UNICODE |  |
| Cost | INT32 |  |
| Player Num | INT32 |  |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Server Activity Data

Clientbound `onServerActivityData`.

| Field Name | Field Type | Notes |
|---|---|---|
| Flag | INT32 | Unknown. The client treats only 1 differently. |
| Begin Time | UINT64 |  |
| End Time | UINT64 |  |
| Datas | BLOB | Protobuf [`Xmas2017`](#xmas2017). |

### Get Xmas Login Reward Result

Clientbound `onGetXmasLoginRewardResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |

### Xmas Slots Result

Clientbound `onXmasSlotsResult`.

| Field Name | Field Type | Notes |
|---|---|---|
| Success | INT32 | Result code; see [Result codes](#result-codes). |
| Level | INT32 |  |
| Is Free | UINT8 | 1: use the free daily attempt, 0: pay. |
| Data | BLOB | Protobuf [`RewardList`](#rewardlist). |
<!-- methods:end -->

## Protobuf payloads

<!-- protos:begin -->
Messages in package `riovox.protocol.common.client`, defined in [common_client.proto](../proto/common_client.proto) with their field numbers and nested types. Fields are listed in declaration order, using the type notation of [HTTP_SERVICES.md](../../docs/HTTP_SERVICES.md#data-types).

### ArmorProperty

| Field Name | Field Type |
|---|---|
| `level` | int32 |
| `type` | ArmorType |
| `properties` | Array of ArmorPropertyItem |
| `tempProperties` | Array of ArmorPropertyItem |
| `maxItemNum` | uint32 |

### AvatarData

| Field Name | Field Type |
|---|---|
| `systemWeapons` | Map of uint32 to WeaponExtraData |
| `systemSkins` | Array of uint32 |
| `props` | AvatarPropsData |
| `records` | Map of uint32 to uint32 |
| `achievements` | AchievementData |
| `equippeds` | EquippedData |
| `texturePkgs` | Array of uint32 |
| `ugcItems` | Map of uint32 to UgcItemData |
| `promotionPkgs` | Map of uint32 to [PromotionPkg](#promotionpkg) |
| `systemArmors` | Map of uint32 to [SystemArmorExtraData](#systemarmorextradata) |
| `activedSystemMoulds` | Array of uint32 |
| `singleData` | SingleModeData |
| `customMapBlocks` | Array of uint32 |
| `systemWeaponSkins` | Array of uint32 |
| `abyssData` | AbyssData |

### AvatarState

| Field Name | Field Type |
|---|---|
| `state` | [AvatarState](#avatarstate) |
| `stateExtra` | int32 |
| `photonVersion` | string |
| `photonRegion` | int32 |
| `photonRoomName` | string |
| `isIgnoreInvite` | bool |
| `isMatch` | bool |

### CompetitionResult

| Field Name | Field Type |
|---|---|
| `mode` | GameMode |
| `isCustomMap` | bool |
| `mapName` | string |
| `isWin` | bool |
| `killedNum` | uint32 |
| `headShotNum` | uint32 |
| `assistNum` | uint32 |
| `maxKillNum` | uint32 |
| `killNumNoDie` | uint32 |
| `deathNum` | uint32 |
| `damageOutput` | uint32 |
| `hurt` | uint32 |
| `strongholdNum` | uint32 |
| `weaponKillNum` | Map of int32 to uint32 |
| `multiKillNum` | Map of uint32 to uint32 |
| `specialKillNum` | Map of int32 to uint32 |
| `customWeaponKillNum` | Map of uint32 to uint32 |
| `hideTime` | uint32 |
| `createTime` | uint64 |
| `rank` | int32 |
| `lastTime` | uint32 |

### DailyContent

| Field Name | Field Type |
|---|---|
| `createTime` | uint64 |
| `tasks` | [TaskList](#tasklist) |
| `adsReward` | MarketAdsReward |
| `dailyLimit` | Map of uint32 to int32 |

### Easter2019Specials

| Field Name | Field Type |
|---|---|
| `eggs` | uint32 |
| `slotedItems` | Array of uint32 |
| `vipEndTime` | int32 |
| `lastFreeSlotDay` | int32 |

### EquippedList

| Field Name | Field Type |
|---|---|
| `equippeds` | Array of EquippedItem |

### EquippedMap

| Field Name | Field Type |
|---|---|
| `equippeds` | Map of int32 to EquippedItem |

### LoginExtraData

| Field Name | Field Type |
|---|---|
| `matchRegion` | int32 |
| `matchGameId` | uint64 |
| `token` | string |
| `slotItems` | Array of [SlotShowItem](#slotshowitem) |

### ModeAchievementData

| Field Name | Field Type |
|---|---|
| `totalNum` | uint32 |
| `winNum` | uint32 |
| `killedNum` | uint32 |
| `goldLikeNum` | uint32 |
| `deathNum` | uint32 |
| `time` | uint32 |

### NewbieGiftPacks

| Field Name | Field Type |
|---|---|
| `packs` | Map of int32 to NewbieGiftPack |

### PromotionPkg

| Field Name | Field Type |
|---|---|
| `type` | PromotionType |
| `productId` | string |
| `rewardList` | [RewardList](#rewardlist) |
| `expire` | uint64 |

### RewardList

| Field Name | Field Type |
|---|---|
| `rewards` | Array of Reward |

### ServerNotifyList

| Field Name | Field Type |
|---|---|
| `list` | Array of ServerNotify |

### SlotShowItem

| Field Name | Field Type |
|---|---|
| `type` | SlotRstType |
| `itemId` | uint32 |

### SpringFestival2019

| Field Name | Field Type |
|---|---|
| `lastFreeSlotDay` | uint32 |
| `slotedItems` | Array of uint32 |

### SystemArmorExtraData

| Field Name | Field Type |
|---|---|
| `properties` | Array of ArmorPropertyItem |
| `tempProperties` | Array of ArmorPropertyItem |
| `maxItemNum` | uint32 |

### TaskList

| Field Name | Field Type |
|---|---|
| `list` | Array of TaskInfo |

### WeaponProperty

| Field Name | Field Type |
|---|---|
| `type` | WeaponType |
| `resetTime` | uint32 |
| `powerPoint` | uint32 |
| `fireRatePoint` | uint32 |
| `accuracyPoint` | uint32 |
| `clipPoint` | uint32 |
| `reloadTimePoint` | uint32 |
| `validRangePoint` | uint32 |
| `arpPoint` | uint32 |
| `moveSpeedPoint` | uint32 |
| `aimRate` | int32 |
| `attackRangePoint` | uint32 |
| `muzzleFlashEffectId` | int32 |
| `bulletHoleEffectId` | int32 |
| `gunbodyEffectId` | int32 |
| `extraData` | WeaponExtraData |

### Xmas2017

| Field Name | Field Type |
|---|---|
| `candy` | uint32 |
| `loginDays` | uint32 |
| `loginRewardGot` | uint32 |
| `dailyWatchAdsTimes` | uint32 |
| `lastLoginTime` | uint64 |
| `luckyLv2` | uint32 |
| `luckyLv3` | uint32 |

### Xmas2018Specials

| Field Name | Field Type |
|---|---|
| `candy` | uint32 |
| `slotedItems` | Array of uint32 |
| `iceSpecialEndTime` | int32 |
| `lastFreeSlotDay` | int32 |
<!-- protos:end -->

## Unknowns

- Whether the original server sent any optional callback before `onConnectInitSuccessNew`, and whether a missing one breaks a menu screen (for example the task list before `onTaskUpdate`).
- `onServerActivityData(flag, beginTime, endTime, datas)`: `datas` is always `Xmas2017`; what `flag` selects is unknown (only `flag == 1` behaves differently).
- `onNewSlotsResult.nextData` (`SlotShowItem`) is read only when non-empty. It probably holds the items shown for the next spin.
- Which result codes each method returns. The meanings in [Result codes](#result-codes) come from the client's constant names, not from each handler.
