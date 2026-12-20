# Treasure

Treasure has four chests. The Primary Chest is a 12-slot wheel. Two chests award weapon skins and one awards enchanted cards. This guide covers the default costs and rewards and where to change them. The [limited event chests](#limited-event-chests) section covers Christmas 2017 and 2018, Easter 2019 and Spring 2019. See [Events](SERVER.md#events) for the other parts of each event.

> [!WARNING]
> Some treasure values are guesses made for this server. They are not data from the original game:
>
> - Wheel prize amounts. This covers coins, gems, grade stones, debris, weapon effects and armor inlay cards. The original rate screen shows prize types only. The 8.2.0 client does not hold the amounts.
> - Which debris a wheel debris prize pays. The server picks weapon, armor or skin debris with equal chance.
> - Wheel fallbacks when a player owns every item of a grade. Only one fact is known: coin, debris and grade-stone slots replace the C, B and A weapon slots. Which grade gets which is a guess. The S and armor fallbacks are unknown. The fallback slot keeps its draw chance and pays the fallback prize. This is this server's choice, not known original behavior.
> - The mix of trial and discount cards. The server gives every card type the same weight.
> - The wheel slot layout, and the equal split of a prize type's chance between its slots. Weapons have a 2% chance in total. The split between the four weapon slots is unknown, so the server uses 0.5% per weapon grade.
> - Weapon debris paid for a weapon skin the player already owns. The server pays a fixed amount per grade. The original game paid an amount within a range.
> - Christmas 2017 machines. This covers every rate (epic share and filler prizes), the armor sets in the epic lists, how the star counter reads the rule text, and candy per match (equal to the coin reward).
> - Christmas 2018 Carnival Chest. The item amounts, weights and candy costs copy the Easter 2019 layout. Task candy rewards are also guesses.
> - Spring 2019 Spring Chest. This covers the S grade of ShiningClouds, the core and stone amounts, the duplicate payouts, the paid-draw price and the item ids starting at 1. The price is unknown, so paid draws are off.

## General rules

- In the wheel, the skin chests and the enchanted-card chest, each table's weights add up to 100. So each weight is also the percent chance. Event chest tables show weights already turned into percent.
- The enchanted-card chest promises at least one Quality A card in a ten-draw. Christmas 2017 candy machines use a separate star counter.
- Item pools come from the client's `config.zip` tables at startup. The seeds change them where noted. The path is set by `[game] catalog_path`. The default is `game/8.2.0/obb/assets/ConfigData/config.zip`. Counts and names below are for the stock 8.2.0 file.

## Gift-box wheel

The client sends `reqNewSlots`. The code is in `game/treasure.py`.

| Draw | Cost | Limit |
|---|---|---|
| `reqNewSlots(0)` | 1 gift box | none |
| `reqNewSlots(0)` with the Easter 2019 Carnival VIP | free | one per day (`free_prop_slot` hook) |
| `reqNewSlots(1)` | free | one per UTC day, needs an active VIP subscription |

Before each draw, `wheel()` replaces any weapon or armor the player already owns. The server picks a prize type using the rates below, then gives each slot of that type an equal chance. The player receives the prize in the chosen slot and the server refills it. The code keeps `duplicate_weapon_coins` and `duplicate_armor_debris` as fallbacks.

### Prize types

| Type key | Icon | Chance | Prize (PropsType) | Amount |
|---|---|---|---|---|
| `weapon` | rifle | 2% (0.5% per grade slot) | the weapon in the slot (4), at its lowest level and default grade | 1 |
| `armor` | character outline | 6% | the armor piece in the slot (16) | 1 |
| `activity` | multicolour cards | 25% | one activity card, see below | 1 |
| `debris` | pink pieces | 10% | weapon debris (17), armor debris (18) or skin debris (19) | 5, 10 or 15 |
| `grade` | orange cards | 15% | weapon grade stones (28) | 1, 2 or 3 |
| `weapon_effect` | Weapon effect | 1% | Stream Gold, Stream Silver or Stream Red (21) | 1 |
| `armor_inlay_card` | "?" frame | 1% | one random armor inlay card (23) out of 10 | 1 |
| `gem` | gem logo | 15% | gems (2) | 2, 3, 5 or 10 |
| `coin` | coin logo | 25% | coins (1) | 100, 150, 200, 250, 300, 400 or 500 |

Each amount in a list has an equal chance. If the server cannot load the item catalog, every prize turns into coins.

### Weapon effects

The wheel picks Stream Gold (225), Stream Silver (206) or Stream Red (203) with equal chance. The English client calls Stream Gold "Stream Golden". These effects change the body of a custom weapon. The wheel has its own list because the store marks Gold and Red as limited.

### Slot layout

| Slot | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Type | weapon C | activity | gem | weapon B | debris | grade | weapon A | coin | armor | weapon S | weapon_effect | armor_inlay_card |

### Weapon and armor pools

Weapon and armor slots show a random item the player does not own. The wheel weapon pool starts with every weapon in `system_weapon.data` that passes all of these checks:

- It has `isTryCardSlots` and `isShowStore`.
- It is not limited.
- It has no `activityFlag`.
- It has level data.

Then, the server adds the weapons named in `[wheel] extra_weapons` and removes those in `[wheel] exclude_weapons`. It groups the pool by default grade. The pool includes the Christmas 2017 and Gingerbread weapons listed below. It leaves out the Christmas Tesla weapons, HawkSniper and RailgunGX6.

The regular TeslaP1 is a separate store weapon and stays in grade B. The Christmas 2016 weapons already pass the store checks.

| Grade | Count | Weapons | Added by `extra_weapons` |
|---|---|---|---|
| C | 14 | DesertEagle, AK47, M4, M87T, AWP, UZI, M3, M1Carbine, BreakZero, Snowball, M4Xmas17, AK47Xmas17, MP7, M9Bayonet | Snowball, M4Xmas17, AK47Xmas17 |
| B | 28 | G36K, MilkBomb, AUG, M134, G36K1, RAZER, MiniCannon, TeslaP1, Predator, Blink, Assault, BrokenCity, LoveForYou, Rose, SweetHeart, Despot, M134Xmas17, G36KXmas17, AUGXmas17, CandyPistol, CandyHammer, CandyM17, SantaGun17, SCARH, SVD, P90, HK416, Silent | M134Xmas17, G36KXmas17, AUGXmas17, CandyPistol, CandyHammer, CandyM17, SantaGun17 |
| A | 24 | RPG, M249, CandyRifle, ChristmasSniper, GingerbreadBomb, GingerbreadKnife, SantaGun, ProSoul, Candycane, Phantom, TracingShadow, SnowFlake, Rudolph, Shadow, Defender, BluePhantom, LuckyElf, StarSpero, BunnyBomb, Katana, DualDaggers, OrangeStorm, DrinkBomb, ColorfulGun | ChristmasSniper, GingerbreadBomb, GingerbreadKnife, LuckyElf |
| S | 11 | RedDevil, G36KGingerbread, AUGGingerbread, DualUZIGingerbread, FireDragonSniper, ThorsHammer, GoldenBarrettM82A1, DualGoldenPistols, StarShineSL, StarShineML, StarShineSG | G36KGingerbread, AUGGingerbread, DualUZIGingerbread |

The armor pool is the 55 pieces in `system_armor.data` that have `isShowStore`, are not limited and have no `activityFlag`.

### Fallbacks

When a player owns every weapon of a slot's grade, that slot shows another prize type. The same happens to the armor slot when the player owns every armor piece.

| Slot | Fallback type | Status |
|---|---|---|
| weapon C | `coin` | guess: which grade gets which type |
| weapon B | `debris` | guess: which grade gets which type |
| weapon A | `grade` | guess: which grade gets which type |
| weapon S | `gem` | unknown |
| armor | `debris` | unknown |

A player screenshot shows C, B and A all owned. It proves only that coin, debris and grade-stone slots replace the C, B and A weapon slots. On this server a fallback slot keeps its own draw chance: 0.5% per weapon slot, 6% for armor. It pays the fallback type's prize. This is this server's choice, not known original behavior.

### Activity cards

| Card | PropsType | Weight | Contents |
|---|---|---|---|
| `trial` | weapon trial card (6) | 1 | A random card-pool weapon the player does not own, at its lowest level, for 86400 seconds. |
| `discount` | weapon discount card (7) | 1 | A random card-pool weapon the player does not own, with `isCutCardSlots` (32 in 8.2.0). Half price (multiplier 0.5) for 86400 seconds. |
| `double_reward` | double reward card (8) | 1 | One card. |
| `nickname` | nickname card (9) | 1 | One card. |

Each card is 6.25% of all draws. When the player owns every weapon a card could give, `trial` or `discount` is removed. The other cards then share the 25%.

Trial and discount cards do not use the wheel weapon pool. Their card pool uses the same store checks, minus `exclude_weapons`, without `extra_weapons`. That gives 60 weapons in 8.2.0. RailgunGX6 is left out there too.

## Weapon-skin chests

The client sends `reqSlotSystemWeaponSkinOrDebris(chest)`. The code is in `game/treasure.py`. Chest `0` is chest #1 and chest `1` is chest #2.

| Chest | Pool | Cost per draw | Draws |
|---|---|---|---|
| #1 | skins with `activityFlag` `ChestOnly#1` (14) | 3 gift boxes | 1 skin |
| #2 | skins with `activityFlag` `ChestOnly#2` (14) | 3 gift boxes | 1 skin |

Each skin's chance depends on its grade. A new skin is given as WeaponSkin (31). Players who already own the skin get weapon debris (17) instead. They receive 100 for grade C, 200 for B, 500 for A and 1,000 for S.

### Chest #1

| Skin ID | Skin | Grade | Chance |
|---|---|---|---|
| 62 | AWP_Lightbringer | S | 1% |
| 552 | RedDevil_Ruin | S | 1% |
| 34 | AK47_Wizard | A | 2% |
| 44 | M4_Future | A | 2% |
| 814 | MP7_Wizard | A | 2% |
| 864 | P90_Future | A | 2% |
| 33 | AK47_3 | B | 5.5% |
| 43 | M4_3 | B | 5.5% |
| 813 | MP7_3 | B | 5.5% |
| 863 | P90_3 | B | 5.5% |
| 32 | AK47_2 | C | 17% |
| 42 | M4_2 | C | 17% |
| 812 | MP7_2 | C | 17% |
| 862 | P90_2 | C | 17% |

### Chest #2

| Skin ID | Skin | Grade | Chance |
|---|---|---|---|
| 114 | UZI_Ghost | S | 1% |
| 224 | M134_Devour | S | 1% |
| 442 | Defender_Flame | A | 2% |
| 514 | Despot_Flame | A | 2% |
| 804 | SCARH_Frozen | A | 2% |
| 822 | SVD_Frozen | A | 2% |
| 113 | UZI_3 | B | 5.5% |
| 123 | G36K_3 | B | 5.5% |
| 513 | Despot_3 | B | 5.5% |
| 803 | SCARH_3 | B | 5.5% |
| 112 | UZI_2 | C | 17% |
| 122 | G36K_2 | C | 17% |
| 512 | Despot_2 | C | 17% |
| 802 | SCARH_2 | C | 17% |

## Enchanted-card chest

The client sends `reqSlotWeaponInlayCardOrDebris(kind, count)`. The code is in `game/enchant.py`.

| `kind`, `count` | Cost | Cards |
|---|---|---|
| 1, 1 | 1000 coins | 1 |
| 3, 1 | 3 gift boxes | 1 |
| 3, 10 | 30 gift boxes | 10 |

Each card is a weapon inlay card (30). The server first picks a grade. Then, it picks a card of that grade with equal chance. Cards come from `weapon_inlay.data` entries that have `isSlots`, are not limited and have no `activityFlag`. SS cards (grade 6) never drop.

**Unbox x10** costs 30 gift boxes and gives ten cards. If no A card drops, the server swaps the lowest card below A for a random A card. The client confirms that an A card is promised. How the swap works is this server's choice.

In a multi-draw answer, the client hides the first reward. The server puts an empty entry with quantity zero there, so all ten cards show. Players get no extra debris.

The odds for a single draw are:

| Grade | Chance | Cards in pool | Chance per card (rounded) |
|---|---|---|---|
| S (5) | 2% | 19 | 0.11% |
| A (4) | 6% | 16 | 0.375% |
| B (3) | 45% | 16 | 2.81% |
| C (2) | 35% | 9 | 3.89% |
| D (1) | 12% | 8 | 1.5% |

### Warehouse exchange

Players can break down unwanted enchanted cards in the Warehouse. The exchange button unlocks at 1,000 weapon enchanted debris. Each exchange spends 1,000 debris for one random card (`reqExchangeWeaponInlayDebrisForCards`). The exchange has the same odds as a single chest draw. The ten-draw guarantee does not apply.

## Limited event chests

An event chest answers -12 while its event is not running. Easter 2019 and Christmas 2018 share the home-screen slot with the Sakura Festival. Only the event picked by `home_event` runs. `home_event` is set in `seeds/events.toml`. `[game] home_event` in the server config overrides it. The bundled `server/config/cnrserver.toml` picks `easter_2019`. See [Home-slot events](SERVER.md#home-slot-events). Each event also needs its own `enabled` flag. Its `start`/`end` window must include the current time. The seeds ship a window from 1970 to 2100.

| Chest | Event code and seed | Request | Runs when | Works in the stock client |
|---|---|---|---|---|
| Christmas 2017 candy machines | `game/event_xmas2017.py`, `seeds/event_xmas2017.toml` | `reqXmasSlots(lv, isFree)` | `[event] enabled`. Off by default. Does not use the home slot. | No. The Christmas windows are not in the build. The free spin comes from the ad window, which is stubbed out. |
| Christmas 2018 Carnival Chest | `game/event_xmas2018.py`, `seeds/event_xmas2018.toml` | `reqSlot2018XmasChest` | `home_event = "xmas_2018"` and `[event] enabled` | No. No client code sends the request. |
| Easter 2019 Carnival Chest | `game/event_easter2019.py`, `seeds/event_easter2019.toml` | `reqSlot2019EasterChest` | `home_event = "easter_2019"` and `[event] enabled` | Yes. Easter tab of the chest window. |
| Spring 2019 Spring Chest | `game/event_spring2019.py`, `seeds/event_spring2019.toml` | `reqSlotSF2019Chest(useFree)` | `[spring_festival_2019] enabled`. `[game] spring_festival_2019` in the server config overrides it. | No. No client code opens the Spring windows or sends the request. It needs a client patch. |

### Christmas 2017 candy machines

You pay with Christmas 2017 candy. Players get candy from matches, daily login rewards and the machines' own candy prizes. A match gives candy equal to its coin reward.

| Machine | `lv` | Price | Free spins | Star counter |
|---|---|---|---|---|
| Primary | 1 | 200 candy | 3 a day (`reqXmasSlots(1, 1)`) | none |
| Medium | 2 | 1000 candy | none | yes |
| Super | 3 | 5000 candy | none | yes |

Each spin gives either one epic item or one filler prize, by weight. The epic is picked with equal chance from the machine's epic items the player does not own. Once the player owns all of them, the epic share is removed. The filler weights then add up to 100.

The star counter works like this. Each Medium or Super spin without a weapon or armor prize adds a star. At 4 stars, the next spin gives an epic if one is still unowned. That resets the counter.

| Prize | Kind (PropsType) | Primary | Medium | Super |
|---|---|---|---|---|
| epic item, see below | weapon (4) or armor (16) | 4% | 10.71% | 20% |
| coins | coins (1) | 300: 30%, 800: 20% | 2000: 26.79% | 8000: 24% |
| candy | candy (24) | 100: 16% | 400: 14.29% | 2000: 12% |
| gems | gems (2) | 5: 10% | 20: 12.5% | 80: 16% |
| weapon debris | weapon debris (17) | 10: 10% | 40: 12.5% | 150: 9.6% |
| armor debris | armor debris (18) | none | 40: 12.5% | 150: 9.6% |
| skin debris | skin debris (19) | 10: 10% | 40: 10.71% | 150: 8.8% |

The Medium weights add up to 112 and the Super weights to 125. So the percents above are weight divided by total. Weapons are given at level 1.

| Machine | Epic weapons | Epic armor |
|---|---|---|
| Primary (16) | SantaGun17, M4Xmas17, AK47Xmas17, ChristmasSniper, GingerbreadBomb, GingerbreadKnife, Snowball | PilotGoggles, FieldVest, RainbowBoots, SkylineCape, GiftBox, SnowKidMask, BrownPants, CaptainCape, SkullCape |
| Medium (34) | SantaGun17, CandyPistol, CandyHammer, CandyM17, M4Xmas17, AK47Xmas17, M134Xmas17, G36KXmas17, AUGXmas17, LuckyMaker, LuckyElf, LuckyShield, LuckyTransfer | SantaClaus set (31-35), CandyBoy set (11-15), CandyGirl set (16-20), Pharaoh set (46-50), all guessed. RoyalCrown (57). |
| Super (22) | TeslaStormP17, TeslaSwordofStorm, TeslaRollingThunder, G36KGingerbread, AUGGingerbread, DualUZIGingerbread, HawkSniper | Tesla set (36-40), Gingerbread set (21-25), Hawk set (26-30), all guessed. |

Known from the client: the three prices, the epic weapon lists, the named armor pieces, 3 free Primary spins a day and the 5-star rule text. Guesses: every rate, the guessed armor sets, how the star counter reads the rule and candy per match.

### Christmas 2018 Carnival Chest

> [!WARNING]
> The server copies the drop rates from the Easter 2019 Carnival Chest. To confirm the real Christmas 2018 rates, you need a dump of an older game client that still has the Christmas 2018 rate screen or reward table.

You pay with Christmas 2018 candy. Players get it from EventVIP tasks 21 (50 a day) and 22 (25/25/50/50). The tasks pay `candy_per_egg` = 1 candy for each egg the Easter task would give.

Each draw costs 50 + 100 x (items already drawn) candy. That is 50, 150, ... 1150, and 7200 candy for all twelve. Each draw picks from the items not yet drawn. Their weights are re-scaled so they still add up to 100%. After 12 draws the chest answers -1. The server keeps each player's drawn list and never resets it.

| Id | Item | Kind (PropsType) | Amount | First-draw chance |
|---|---|---|---|---|
| 0 | IceRifle debris | weapon-specific debris (29), weapon 124 | 200 | 4.5% |
| 1 | IceRifle debris | weapon-specific debris (29), weapon 124 | 150 | 4.5% |
| 2 | IceRifle debris | weapon-specific debris (29), weapon 124 | 100 | 4.5% |
| 3 | IceRifle debris | weapon-specific debris (29), weapon 124 | 50 | 4.5% |
| 4 | Ice helmet | armor (16), 122 | 1 | 6% |
| 5 | Ice chestplate | armor (16), 123 | 1 | 6% |
| 6 | Ice leggings | armor (16), 124 | 1 | 6% |
| 7 | Ice boots | armor (16), 125 | 1 | 6% |
| 8 | grade A cores | grade cores (32), 4 | 100 | 10% |
| 9 | quality-up stones | weapon grade stones (28) | 1000 | 20% |
| 10 | Ice cape | armor (16), 126 | 1 | 2% |
| 11 | coins | coins (1) | 1000 | 26% |

500 IceRifle debris unlock the weapon through `reqExchangeSystemWeapon`. The 8.2.0 client knows the IceRifle and Ice suit. Its Christmas 2018 rate screen is missing, and `Get2018ChristmasSlotsTableInfo` returns an empty list.

### Easter 2019 Carnival Chest

You pay with Easter eggs. Players get them from EventVIP tasks 21 (50 a day) and 22 (25/25/50/50).

Each draw costs 50 + 100 x (items already drawn) eggs. That is 50, 150, ... 1150, and 7200 eggs for all twelve. Items never repeat. After each draw, the server adjusts the remaining chances proportionally so they add up to 100%. The client hides the button after 12 draws. The server keeps each player's drawn list and never resets it.

| Id | Item | Kind (PropsType) | Amount | First-draw chance |
|---|---|---|---|---|
| 0 | ColorfulE9 debris | weapon-specific debris (29), weapon 130 | 200 | 4.5% |
| 1 | ColorfulE9 debris | weapon-specific debris (29), weapon 130 | 150 | 4.5% |
| 2 | ColorfulE9 debris | weapon-specific debris (29), weapon 130 | 100 | 4.5% |
| 3 | ColorfulE9 debris | weapon-specific debris (29), weapon 130 | 50 | 4.5% |
| 4 | Colorful helmet | armor (16), 128 | 1 | 6% |
| 5 | Colorful breastplate | armor (16), 129 | 1 | 6% |
| 6 | Colorful leggings | armor (16), 130 | 1 | 6% |
| 7 | Colorful boots | armor (16), 131 | 1 | 6% |
| 8 | grade A cores | grade cores (32), 4 | 100 | 10% |
| 9 | quality-up stones | weapon grade stones (28) | 1000 | 20% |
| 10 | Colorful cape | armor (16), 132 | 1 | 2% |
| 11 | coins | coins (1) | 1000 | 26% |

500 ColorfulE9 debris unlock the S weapon through `reqExchangeSystemWeapon`.

On the first draw, the four ColorfulE9 debris prizes each have a 4.5% chance, for a total of 18%. Each armor piece has a 6% chance, the cape 2%, cores 10%, stones 20% and coins 26%.

### Spring 2019 Spring Chest

This event has no currency. Players get one free draw per UTC day with `reqSlotSF2019Chest(1)`. Each draw is independent, so prizes can repeat. Paid draws (`reqSlotSF2019Chest(0)`) cost `paid_gems`. The default of 0 disables paid draws and returns 201. The original client never requests a paid draw, and the original price is unknown.

| Id | Item | Kind (PropsType) | Amount | Chance |
|---|---|---|---|---|
| 1 | ShiningClouds | weapon (4), 128, grade S | 1 | 1.5% |
| 2 | AWP_ShiningClouds | weapon skin (31), 63 | 1 | 3% |
| 3 | DualDaggers_ShiningClouds | weapon skin (31), 1072 | 1 | 4% |
| 4 | PandaJixiang | armor inlay card (23), 12 | 1 | 3% |
| 5 | RuyiHat_Helmet | armor (16), 127 | 1 | 5% |
| 6 | SCARHSpring | weapon (4), 83 | 1 | 1.5% |
| 7 | MP7Spring | weapon (4), 84 | 1 | 1.5% |
| 8 | SVDSpring | weapon (4), 85 | 1 | 1.5% |
| 9 | Nian_Helmet | armor (16), 58 | 1 | 5% |
| 10 | Nian_Breastplate | armor (16), 59 | 1 | 6% |
| 11 | Nian_Leggings | armor (16), 60 | 1 | 6% |
| 12 | Nian_Boot | armor (16), 61 | 1 | 6% |
| 13 | Nian_Cape | armor (16), 62 | 1 | 6% |
| 14 | S weapon grade cores | grade cores (32), 5 | 10 | 10% |
| 15 | A weapon grade cores | grade cores (32), 4 | 20 | 15% |
| 16 | weapon ascending (grade up) stones | weapon grade stones (28) | 100 | 25% |

If the player already owns a drawn weapon, armor piece or weapon skin, they get this instead:

| Owned item | Pays |
|---|---|
| weapon (4) | 30 weapon-specific debris (29) for that weapon |
| armor (16) | 10 armor debris (18) |
| weapon skin (31) | 30 weapon debris (17) |

Known from the client: the 16 items, their rates from the rate screen, and the item ids. Guesses: the S grade of ShiningClouds (read from its badge), the core and stone amounts and the duplicate payouts. The server reports the ids as `slotedItem` starting at 1. That is also a guess.

## Changing treasure settings

The server reads the seed files only at startup. You need to restart the server after you edit them. The server refuses to start unless `treasure.toml` meets all of these rules:

- The wheel has 12 slots that cover all nine prize types.
- Exactly four slots are `weapon` slots.
- `weapon_grades` is set to C, B, A and S.
- Each prize type has one rate.

| Setting | File and key |
|---|---|
| Wheel prize type chances | `server/seeds/treasure.toml`, `[wheel] rates` |
| Wheel slot order and weapon slot grades | `[wheel] layout`, `weapon_grades` |
| Weapon effect IDs | `[wheel] weapon_effect_ids` |
| Wheel prize amounts | `[wheel] coins`, `gems`, `grade_stones`, `debris`, `weapon_effects`, `armor_inlay_cards` |
| Weapons added to or removed from the wheel (by weapon name) | `[wheel] extra_weapons` (wheel only), `exclude_weapons` (wheel and trial/discount cards) |
| Backup payout for an owned wheel item | `[wheel] duplicate_weapon_coins`, `duplicate_armor_debris` |
| Wheel fallbacks | `[wheel.fallback] weapon` (one prize type per grade), `armor` |
| Activity cards | `[wheel.activity] weights`, `duration_seconds`, `discount_multiplier` |
| Skin chest price | `[skin_chest] cost_gift_boxes` |
| Skin chest odds | `[skin_chest] rates_1`, `rates_2` (percent per skin, by grade) |
| Debris for an owned skin | `[skin_chest] duplicate_debris` |
| Enchanted-card odds | `server/seeds/enchant.toml`, `[chest_odds]` (grade 1 to 5) |
| Enchanted-card prices | `[[chest_draws]]` entries: `kind`, `count`, `balance` (`coins`, `gems` or `giftBoxes`), `cost` |
| Card exchange price | `exchange_debris` |
| Christmas 2017 machines | `server/seeds/event_xmas2017.toml`, `[[machine]]` (`candy`, `epic_rate`, `epic`, `pool`), `[free_spins]`, `[battle]` |
| Christmas 2018 Carnival Chest | `server/seeds/event_xmas2018.toml`, `[chest]` (`base_candy`, `step_candy`, `items`), `[tasks] candy_per_egg` |
| Easter 2019 Carnival Chest | `server/seeds/event_easter2019.toml`, `[chest]` (`base_eggs`, `step_eggs`, `items`) |
| Spring 2019 Spring Chest | `server/seeds/event_spring2019.toml`, `[spring_festival_2019]` (`paid_gems`, `duplicate`, `[[spring_festival_2019.pool]]`) |
| Which event runs | `home_event` in `server/seeds/events.toml` or `[game] home_event`. Each event seed's `enabled`, `start`, `end`. |

The wheel draw price (1 gift box) is set in code, in the `reqNewSlots` handler in `server/cnrserver/game/treasure.py`. The base item pools are not in the seeds. They come from `config.zip` through the checks described above. Each `[[chest_draws]]` entry must match a `kind` and `count` pair the client sends.

The server saves each player's wheel as `slot_wheel`. After you change the layout or a pool, old slots may no longer fit. The server replaces them at the player's next login or draw.

Players get gift boxes from tasks, such as the two-hour online reward and several daily and rookie tasks. They also get them from newbie packs in `server/seeds/bonuses.toml`. You can give gift boxes with the `giftboxes` command in the [admin console](ADMIN_CONSOLE.md).
