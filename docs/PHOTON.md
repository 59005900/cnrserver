# Photon protocol

This page documents the Photon protocol used inside rooms by Cops N Robbers 8.2.0: lobbies, matchmaking, player sync and the game-mode logic.

Implementation: `server/cnrserver/photon/`, described in [SERVER.md](SERVER.md) and [SERVER_DEVELOPMENT.md](SERVER_DEVELOPMENT.md).

## Definitions

The client is PUN Classic 1.78 on Photon3Unity3D 4.1.1.4 (LoadBalancing API). It connects straight to a master server, with no name server and no region ping. The master handles authentication, lobbies and matchmaking, then sends the client to a game server that hosts the room.

| Item | Value |
|---|---|
| Transports | UDP (ENet) or TCP. No WebSocket. |
| Serialization | Protocol16 only |
| AppId | `48afcb98-1b5d-402b-8b7d-6390326ee4b7`; only the first 32 characters are sent |
| AppVersion (parameter 220) | `gameVersion + "_1.78"` |
| gameVersion | `v8.2.0_MB` for MatchBattle; `CNRFPS_v8.2.0_LobbyMatch` for lobby matching |
| UserId (parameter 225) | The player's avatar ID in decimal |

### Conventions

- All numbers are big-endian, except inside game protobufs and the [entity stream](#entity-stream).
- Clientbound means server to client; serverbound means client to server.
- Operations are identified by an operation code, events by an event code, and entries of a [parameter table](#parameter-table) by a one-byte parameter key. Each heading below names one operation or event.
- Inline layouts are written `name:type`, where `u8` is an unsigned byte and `i16`, `i32`, `i64`, `f32`, `f64` are big-endian integers and floats of that width.
- Field types in the message tables refer to the [data types](#data-types). "Data element N" means element N (0-based) of an array sent in parameter 245 (Data).

### Data types

Each typed value starts with a one-byte type code, followed by the value. Lengths and counts are big-endian. Sizes below exclude the type code.

| Name | Code | Size (bytes) | Encodes | Notes |
|---|---|---|---|---|
| Null | `*` (42) | 0 | Null | |
| Boolean | `o` | 1 | true or false | |
| Byte | `b` | 1 | An integer between 0 and 255 | |
| Short | `k` | 2 | A signed 16-bit integer | |
| Int | `i` | 4 | A signed 32-bit integer | |
| Long | `l` | 8 | A signed 64-bit integer | |
| Float | `f` | 4 | A single-precision IEEE 754 float | |
| Double | `d` | 8 | A double-precision IEEE 754 float | |
| String | `s` | 2 + n | A UTF-8 string | `len:i16`, then the UTF-8 bytes |
| Byte Array | `x` | 4 + n | Raw bytes | `len:i32`, then the bytes |
| Int Array | `n` | 4 + 4n | Array of Int | `len:i32`, then i32 elements |
| String Array | `a` | Varies | Array of String | `count:i16`, then strings without type codes |
| Object Array | `z` | Varies | Array of any type | `count:i16`, then typed elements |
| Array | `y` | Varies | Array of one type | `count:i16 elemType:u8`, then untyped elements. A nested `y` repeats the header; `c` elements share the code byte and each has `len:i16`; `D` elements share one header |
| Hashtable | `h` | Varies | Key/value map | `count:i16`, then typed key/value pairs |
| Dictionary | `D` | Varies | Key/value map with declared types | `keyType:u8 valueType:u8` (0 = object: each item is typed), a nested header if the value type is `D`, then `count:i16` and the items |
| Custom | `c` | 3 + n | A registered custom type | `code:u8 len:i16`, then the bytes. See the custom types below |
| Operation Request / Operation Response / Event Data | `q` / `p` / `e` | Varies | A nested message | |
| Vector2 | Custom `W` (87) | 8 | A 2D vector | x, y (f32) |
| Vector3 | Custom `V` (86) | 12 | A 3D vector | x, y, z (f32) |
| Quaternion | Custom `Q` (81) | 16 | A rotation | w, x, y, z (f32) |
| PhotonPlayer | Custom `P` (80) | 4 | A player | Actor number (i32) |

Game payloads are mostly protobuf Byte Array values (package `riovox.protocol.photon.client`, in [photon_client.proto](../protocol/proto/photon_client.proto)) inside RPC arguments and player properties. A relay does not need to parse them.

### Parameter keys

| Key | Name |
|---|---|
| 255 | RoomName |
| 254 | ActorNr |
| 253 | TargetActorNr |
| 252 | ActorList |
| 251 | Properties |
| 250 | Broadcast |
| 249 | PlayerProperties |
| 248 | GameProperties |
| 247 | Cache |
| 246 | ReceiverGroup |
| 245 | Data |
| 244 | Code |
| 241 | CleanupCacheOnLeave |
| 240 | Group |
| 239 | Remove / PublishUserId |
| 238 | Add |
| 237 | SuppressRoomEvents |
| 236 | EmptyRoomTTL |
| 235 | PlayerTTL |
| 233 | IsInactive |
| 231 | ExpectedValues |
| 230 | Address |
| 225 | UserId |
| 224 | ApplicationId |
| 223 | MatchMakingType |
| 222 | GameList |
| 221 | Secret |
| 220 | AppVersion |
| 215 | JoinMode |
| 213 | LobbyName |
| 212 | LobbyType |
| 211 | LobbyStats |
| 204 | Plugins |
| 203 | MasterClientId |

### Property keys

Game properties (room properties with Byte keys):

| Key | Name |
|---|---|
| 255 | MaxPlayers |
| 254 | IsVisible |
| 253 | IsOpen |
| 252 | PlayerCount |
| 251 | Removed |
| 250 | PropsListedInLobby |
| 249 | CleanupCacheOnLeave |
| 248 | MasterClientId |
| 247 | ExpectedUsers |

Actor properties with Byte keys:

| Key | Name |
|---|---|
| 255 | Name |
| 254 | IsInactive |
| 253 | UserId |

Custom properties use String keys; see [Game modes](#game-modes).

### Enums

EventCaching (parameter 247):

| Value | Name |
|---|---|
| 0 | DoNotCache |
| 1 | MergeCache |
| 2 | ReplaceCache |
| 3 | RemoveCache |
| 4 | AddToRoomCache |
| 5 | AddToRoomCacheGlobal |
| 6 | RemoveFromRoomCache |
| 7 | RemoveFromRoomCacheForActorsLeft |
| 10-13 | Slice options |

ReceiverGroup (parameter 246): 0: Others, 1: All, 2: MasterClient.

JoinMode (parameter 215): 0: Default, 1: CreateIfNotExists, 2: JoinOrRejoin, 3: RejoinOnly.

MatchmakingMode (parameter 223): 0: FillRoom, 1: SerialMatching, 2: RandomMatching.

### Return codes

| Value | Name |
|---|---|
| 0 | Ok |
| -3 | OperationNotAllowedInCurrentState |
| -2 | InvalidOperation |
| -1 | InternalServerError |
| 32767 | InvalidAuthentication |
| 32766 | GameIdAlreadyExists |
| 32765 | GameFull |
| 32764 | GameClosed |
| 32762 | ServerFull |
| 32761 | UserBlocked |
| 32760 | NoRandomMatchFound |
| 32758 | GameDoesNotExist |
| 32757 | MaxCcuReached |
| 32756 | InvalidRegion |
| 32755 | CustomAuthenticationFailed |
| 32753 | AuthenticationTicketExpired |
| 32752 | PluginReportedError |
| 32751 | PluginMismatch |
| 32750 | JoinFailedPeerAlreadyJoined |

## Message format

### Envelope

Every message is `F3 <type>` followed by a body. Bit 0x80 of the type byte marks an encrypted body (see [Payload encryption](#payload-encryption)).

| Type | Message | Body |
|---|---|---|
| 0 | Init | See [Init](#init) |
| 1 | InitResponse | `F3 01 00`; the client ignores anything after the type byte |
| 2 | OperationRequest | See [Operation Request](#operation-request) |
| 3 | OperationResponse | See [Operation Response](#operation-response) |
| 4 | Event | See [Event](#event) |
| 6 / 7 | InternalOperation request / response | Op 0 InitEncryption, op 1 ping |
| 8 | Message | |
| 9 | RawMessage | |

### Init

Serverbound, message type 0. The first message on every connection. 41 bytes.

| Field Name | Field Type | Notes |
|---|---|---|
| Magic | Byte | 0xF3 |
| Message Type | Byte | 0 |
| Version | 7 bytes | Bytes 2-8: version and SDK bytes. Bit 0x80 of byte 5 means IPv6 |
| AppId | 32 bytes | Bytes 9-40: the AppId in ASCII |

PUN sends no custom init data.

### Operation Request

| Field Name | Field Type | Notes |
|---|---|---|
| Magic | Byte | 0xF3 |
| Message Type | Byte | 2 |
| Operation Code | Byte | See [List of messages](#list-of-messages) |
| Parameters | [Parameter table](#parameter-table) | |

### Operation Response

| Field Name | Field Type | Notes |
|---|---|---|
| Magic | Byte | 0xF3 |
| Message Type | Byte | 3 |
| Operation Code | Byte | Code of the request being answered |
| Return Code | i16 | See [Return codes](#return-codes) |
| Debug Message | String or Null | Typed value: type code `s` or `*` |
| Parameters | [Parameter table](#parameter-table) | |

### Event

| Field Name | Field Type | Notes |
|---|---|---|
| Magic | Byte | 0xF3 |
| Message Type | Byte | 4 |
| Event Code | Byte | See [List of messages](#list-of-messages) |
| Parameters | [Parameter table](#parameter-table) | |

### Parameter table

| Field Name | Field Type | Notes |
|---|---|---|
| Count | i16 | Number of entries |
| Key | u8 | Repeated Count times. See [Parameter keys](#parameter-keys) |
| Value | Typed value | Repeated Count times. Any [data type](#data-types), with its type code |

### Payload encryption

The Android client requests payload encryption on the master connection before it authenticates.

#### Init Encryption

Serverbound internal operation `InitEncryption`, code 0 (message type 6).

| Field Name | Field Type | Notes |
|---|---|---|
| Client Public Key | Byte Array | Parameter 1 |

The server answers with an internal operation response (message type 7), sent in the clear:

| Field Name | Field Type | Notes |
|---|---|---|
| Server Public Key | Byte Array | Parameter 1 |

- Key exchange: Diffie-Hellman over the Oakley 768-bit prime with generator 22.
- Key: SHA-256 of the shared secret as unsigned big-endian bytes. Each connection has its own key.
- Cipher: AES-256-CBC, zero IV, PKCS#7 padding, applied to everything after the 2-byte `F3 <type>` header.

After the exchange, either side may send clear or encrypted messages. Encrypted messages are not authenticated, so run the server on a trusted network.

### TCP framing

| Field Name | Field Type | Notes |
|---|---|---|
| Magic | Byte | 0xFB |
| Length | i32 | Length of the whole frame, header included |
| Channel | u8 | |
| Reliable | u8 | |
| Message | Bytes | One envelope message |

The client reads a 9-byte header and then `len - 9` bytes, so every frame sent to it must be at least 9 bytes. The client's first frame carries Init (`FB ... 00 01 F3 00 ...`). The client checks the first byte of every incoming frame for 0xF0, 0xF3 or 0xF4.

Ping: the client sends `F0 clientTime:i32` (5 bytes). The server answers `F0 serverTime:i32 clientTime:i32` (9 bytes); the client uses it for round-trip time and server time.

### UDP framing

Datagram header, 12 bytes:

| Field Name | Field Type | Notes |
|---|---|---|
| Peer ID | i16 | |
| CRC Flag | u8 | 0 or 0xCC |
| Command Count | u8 | |
| Sent Time | i32 | |
| Challenge | i32 | Every server datagram must echo the client's challenge |
| CRC | i32 | Only present if CRC Flag is 0xCC |

The CRC is computed over the whole datagram with the CRC field zeroed: reflected polynomial 0xEDB88320, initial value ~0, no final XOR (equal to `zlib.crc32 ^ 0xFFFFFFFF`).

Command header, followed by the body:

| Field Name | Field Type | Notes |
|---|---|---|
| Type | u8 | See the command table below |
| Channel | u8 | |
| Flags | u8 | 1: reliable, 2: unsequenced |
| Reserved | u8 | Disconnect reason for DISCONNECT |
| Length | i32 | |
| Reliable Sequence | i32 | |

| Type | Command | Body |
|---|---|---|
| 1 | ACK | `ackedSeq:i32 ackedSentTime:i32` (20 bytes total) |
| 2 | CONNECT | 32 bytes, MTU at offset 2 (44 bytes total) |
| 3 | VERIFYCONNECT | 32 bytes, peer ID at offset 0 |
| 4 | DISCONNECT | Reason in `reserved`: 1 user limit, 3 logic |
| 5 | PING | None |
| 6 | SENDRELIABLE | Envelope message |
| 7 | SENDUNRELIABLE | `unreliableSeq:i32` + envelope message (16-byte header) |
| 8 | SENDFRAGMENT | `start count number totalLength offset` (i32 each, 32-byte header) + fragment |
| 12 | EG_SERVERTIME | None |

Connection: the client sends CONNECT on channel 0xFF with sequence 1 and peer ID -1. The server ACKs it and sends VERIFYCONNECT on channel 0xFF. The client then sends Init reliably on channel 0.

- Reliable sequence numbers are per channel. Every reliable command gets an ACK carrying the sentTime of the datagram that held it.
- The client reads server time from the header sentTime of the datagram that ACKs its EG_SERVERTIME or PING.

## List of messages

Operations are serverbound requests; each gets an Operation Response with the same code unless noted. Events are clientbound.

| Code | Name | Kind | Server | Section |
|---|---|---|---|---|
| 230 | Authenticate | Operation | Master, game server | [Authenticate](#authenticate), [Authenticate (Game Server)](#authenticate-game-server) |
| 231 | AuthenticateOnce | Operation | | |
| 229 | JoinLobby | Operation | Master | [Join Lobby](#join-lobby) |
| 228 | LeaveLobby | Operation | Master | |
| 227 | CreateGame | Operation | Master, game server | [Create Game](#create-game), [Create Game or Join Game](#create-game-or-join-game) |
| 226 | JoinGame | Operation | Master, game server | [Join Game](#join-game), [Create Game or Join Game](#create-game-or-join-game) |
| 225 | JoinRandomGame | Operation | Master | [Join Random Game](#join-random-game) |
| 254 | Leave | Operation | Game server | [Leave (Operation)](#leave-operation) |
| 253 | RaiseEvent | Operation | Game server | [Raise Event](#raise-event) |
| 252 | SetProperties | Operation | Game server | [Set Properties](#set-properties) |
| 251 | GetProperties | Operation | Game server | [Get Properties](#get-properties) |
| 248 | ChangeGroups | Operation | Game server | [Change Groups](#change-groups) |
| 222 | FindFriends | Operation | Master | [Find Friends](#find-friends) |
| 221 | GetLobbyStats | Operation | Master | [Get Lobby Stats](#get-lobby-stats) |
| 220 | GetRegions | Operation | | |
| 219 | WebRpc | Operation | | |
| 218 | ServerSettings | Operation | | |
| 250 | ExchangeKeysForEncryption | Operation | | |
| 255 | Join | Event | Game server | [Join](#join) |
| 254 | Leave | Event | Game server | [Leave (Event)](#leave-event) |
| 253 | PropertiesChanged | Event | Game server | [Properties Changed](#properties-changed) |
| 251 | ErrorInfo | Event | | |
| 250 | CacheSliceChanged | Event | | |
| 230 | GameList | Event | Master | [Game List](#game-list) |
| 229 | GameListUpdate | Event | Master | [Game List Update](#game-list-update) |
| 228 | QueueState | Event | | |
| 226 | AppStats | Event | Master | [App Stats](#app-stats) |
| 224 | LobbyStats | Event | | |
| 200-211 | PUN events | Event (relayed) | Game server | [PUN events](#pun-events) |
| 1-22 | Game-mode events | Event (relayed or server) | Game server | [MatchBattle](#matchbattle), [Abyss](#abyss), [SurvivalGame](#survivalgame) |

## Server address

The KBE front service gives the client the master address. Its StartCheck response must contain:

```
servers["Photon"] = {protocol: Tcp(3) or Udp(4), address: "<public IP>", port: <master port>}
```

- Protocol `Udp(4)` selects UDP; any other value selects TCP.
- If `address` is an IPv4 literal, the client uses it for every region. If it is a hostname, the client prepends the region code (`cn`, `eu`, `us`, `jp`): `.photon.example` becomes `eu.photon.example`.
- With no `Photon` entry, lobby connections fall back to `116.62.17.166:5055` over UDP, and matchmaking fails with error -1.
- The unpatched client uses this path only for lobby region 11 (CN) and sends other regions to Photon Cloud. The patched client uses it for every region; see [CLIENT_PATCH.md](CLIENT_PATCH.md#lobby-routing-patch).

## Connection sequence

1. Master: Init, then [Authenticate](#authenticate). The response carries 221 Secret.
2. The client sends [Join Lobby](#join-lobby) (`autoJoinLobby`) and requests lobby statistics. After the Join Lobby response the server sends a [Game List](#game-list) event, then periodic [Game List Update](#game-list-update) and [App Stats](#app-stats) events.
3. Matchmaking ([Create Game](#create-game), [Join Game](#join-game) or [Join Random Game](#join-random-game)) on the master returns 230 Address and 255 RoomName.
4. Game server: the client opens a new connection on the same transport, sends [Authenticate](#authenticate-game-server) with the Secret, then repeats CreateGame or JoinGame with all parameters ([Create Game or Join Game](#create-game-or-join-game)).
5. The server answers, then sends a [Join](#join) event to every actor, including the joiner. PUN raises OnJoinedRoom when it receives its own Join event. Cached events follow.
6. Leave: the server sends the [Leave](#leave-operation) response, then a [Leave](#leave-event) event to the remaining actors. The client returns to the master.

## Master server

### Serverbound

#### Authenticate

Serverbound operation `Authenticate`, code 230.

| Field Name | Field Type | Notes |
|---|---|---|
| ApplicationId (224) | String | The AppId |
| AppVersion (220) | String | `gameVersion + "_1.78"` |
| UserId (225) | String | The player's avatar ID in decimal |
| LobbyStats (211) | Boolean | true |

Response:

| Field Name | Field Type | Notes |
|---|---|---|
| Secret (221) | String | Token the client presents to the game server |

#### Join Lobby

Serverbound operation `JoinLobby`, code 229.

In Classic Mode, players can switch lobbies and filter by game mode. **Switch to room** opens the room list, where players can join a specific room or create one. Quick match can select a matching room or request a random one. Season Mode uses KBE matchmaking to assign a game ID before the client joins a Photon room with the `MatchBattle` plugin.

| Field Name | Field Type | Notes |
|---|---|---|
| LobbyName (213) | String | Optional |
| LobbyType (212) | Byte | Optional |

The response has no parameters. The server then sends a [Game List](#game-list) event.

#### Get Lobby Stats

Serverbound operation `GetLobbyStats`, code 221. This message has no fields.

Response (one element per lobby):

| Field Name | Field Type | Notes |
|---|---|---|
| LobbyName (213) | String Array | |
| LobbyType (212) | Byte Array | |
| PeerCount (229) | Int Array | |
| GameCount (228) | Int Array | |

#### Create Game

Serverbound operation `CreateGame`, code 227.

| Field Name | Field Type | Notes |
|---|---|---|
| RoomName (255) | String | |

Response:

| Field Name | Field Type | Notes |
|---|---|---|
| RoomName (255) | String | |
| Address (230) | String | Game server `host:port` on the same transport |

Returns GameIdAlreadyExists if the room exists.

#### Join Game

Serverbound operation `JoinGame`, code 226.

| Field Name | Field Type | Notes |
|---|---|---|
| RoomName (255) | String | |
| JoinMode (215) | Byte | Enum. See [JoinMode](#enums). With CreateIfNotExists, a missing room is created |

The response is the same as for [Create Game](#create-game). Returns GameDoesNotExist, GameClosed or GameFull on failure.

#### Join Random Game

Serverbound operation `JoinRandomGame`, code 225.

| Field Name | Field Type | Notes |
|---|---|---|
| GameProperties (248) | Hashtable | Expected room properties. Only rooms whose properties match are candidates |
| MatchMakingType (223) | Byte | Enum. 0: FillRoom, 1: SerialMatching, 2: RandomMatching |
| LobbyName (213) | String | Optional |
| LobbyType (212) | Byte | Optional |

The response is the same as for [Create Game](#create-game). Returns NoRandomMatchFound if no open, visible room matches.

#### Find Friends

Serverbound operation `FindFriends`, code 222.

| Field Name | Field Type | Notes |
|---|---|---|
| User IDs (1) | String Array | |

Response:

| Field Name | Field Type | Notes |
|---|---|---|
| Online (1) | Array of Boolean | One per requested user |
| Room IDs (2) | String Array | One per requested user |

### Clientbound

#### Game List

Clientbound event `GameList`, code 230. Sent after the Join Lobby response.

| Field Name | Field Type | Notes |
|---|---|---|
| GameList (222) | Hashtable | Room name -> lobby properties. Only visible rooms are listed |

Lobby properties of a room:

| Field Name | Field Type | Notes |
|---|---|---|
| MaxPlayers (255) | Byte | |
| IsOpen (253) | Boolean | |
| IsVisible (254) | Boolean | |
| PlayerCount (252) | Byte | |
| Removed (251) | Boolean | Only present if the room was removed |
| PropsListedInLobby keys | Depends on context | The room's custom properties named in PropsListedInLobby |

#### Game List Update

Clientbound event `GameListUpdate`, code 229. Sent periodically with the rooms that changed. Same fields as [Game List](#game-list); a removed or hidden room carries Removed (251) = true.

#### App Stats

Clientbound event `AppStats`, code 226. Sent periodically.

| Field Name | Field Type | Notes |
|---|---|---|
| PeerCount (229) | Int | Players in rooms |
| MasterPeerCount (227) | Int | Players on the master |
| GameCount (228) | Int | Number of rooms |

## Game server

### Serverbound

#### Authenticate (Game Server)

Serverbound operation `Authenticate`, code 230, sent on the game server connection.

| Field Name | Field Type | Notes |
|---|---|---|
| Secret (221) | String | The Secret from the master's Authenticate response |

The response has no parameters.

#### Create Game or Join Game

Serverbound operation `CreateGame`, code 227, or `JoinGame`, code 226. The client repeats the request it made on the master, with all parameters.

| Field Name | Field Type | Notes |
|---|---|---|
| RoomName (255) | String | |
| PlayerProperties (249) | Hashtable | The joining actor's properties |
| GameProperties (248) | Hashtable | Initial room properties |
| CleanupCacheOnLeave (241) | Boolean | |
| Broadcast (250) | Boolean | |
| Plugins (204) | String Array | Selects the [game mode](#game-modes) |
| PublishUserId (239) | Boolean | Publishes the UserId as actor property 253 |
| JoinMode (215) | Byte | Enum. See [JoinMode](#enums) |

Response:

| Field Name | Field Type | Notes |
|---|---|---|
| ActorNr (254) | Int | The joiner's actor number |
| GameProperties (248) | Hashtable | Room properties, including 248 MasterClientId |
| PlayerProperties (249) | Hashtable | actorNr (Int) -> properties, for the other actors |
| ActorList (252) | Int Array | |

#### Leave (Operation)

Serverbound operation `Leave`, code 254.

| Field Name | Field Type | Notes |
|---|---|---|
| IsInactive (233) | Boolean | Optional |

The server sends the response, then a [Leave](#leave-event) event to the remaining actors.

#### Raise Event

Serverbound operation `RaiseEvent`, code 253. A successful RaiseEvent gets no response.

| Field Name | Field Type | Notes |
|---|---|---|
| Code (244) | Byte | Event code to send |
| Data (245) | Any | Copied byte-for-byte into the event |
| Cache (247) | Byte | Enum. See [EventCaching](#enums) |
| ReceiverGroup (246) | Byte | Enum. 0: Others, 1: All, 2: MasterClient |
| ActorList (252) | Int Array | Target actors. Overrides ReceiverGroup |
| Group (240) | Byte | Interest group |

The server sends a [Custom Event](#custom-event) to the recipients.

#### Set Properties

Serverbound operation `SetProperties`, code 252.

| Field Name | Field Type | Notes |
|---|---|---|
| ActorNr (254) | Int | Target actor; 0 or absent = room |
| Properties (251) | Hashtable | Keys to merge |
| ExpectedValues (231) | Hashtable | Optional. Makes the operation a compare-and-set |
| Broadcast (250) | Boolean | Send a [Properties Changed](#properties-changed) event |

#### Get Properties

Serverbound operation `GetProperties`, code 251.

Response:

| Field Name | Field Type | Notes |
|---|---|---|
| GameProperties (248) | Hashtable | |
| PlayerProperties (249) | Hashtable | actorNr -> properties |

#### Change Groups

Serverbound operation `ChangeGroups`, code 248.

| Field Name | Field Type | Notes |
|---|---|---|
| Remove (239) | Byte Array | Groups to leave. An empty array leaves all groups |
| Add (238) | Byte Array | Groups to join. An empty array joins all groups |

### Clientbound

#### Join

Clientbound event `Join`, code 255. Sent to every actor, including the joiner.

| Field Name | Field Type | Notes |
|---|---|---|
| ActorNr (254) | Int | The joining actor |
| PlayerProperties (249) | Hashtable | The joining actor's properties |
| ActorList (252) | Int Array | |

#### Leave (Event)

Clientbound event `Leave`, code 254. Sent to the remaining actors.

| Field Name | Field Type | Notes |
|---|---|---|
| ActorNr (254) | Int | The leaving actor |
| ActorList (252) | Int Array | Remaining actors |
| IsInactive (233) | Boolean | |
| MasterClientId (203) | Int | New master client. Only present if the master left |

#### Properties Changed

Clientbound event `PropertiesChanged`, code 253.

| Field Name | Field Type | Notes |
|---|---|---|
| TargetActorNr (253) | Int | 0 = room |
| Properties (251) | Hashtable | The applied changes |
| ActorNr (254) | Int | Sender |

#### Custom Event

Clientbound event with the code given in a [Raise Event](#raise-event) request.

| Field Name | Field Type | Notes |
|---|---|---|
| Data (245) | Any | Copied byte-for-byte from the request |
| ActorNr (254) | Int | Sender. 0 for events the server raises itself |

### Relay semantics

- Actor numbers start at 1 and increase within a room.
- The server chooses the master client. When the master leaves, game property 248 becomes the lowest remaining actor number and is sent as 203 in the Leave event. A client changes it with SetProperties {248: new} and expected values {248: old}.
- RaiseEvent recipients are 252 TargetActors if present, otherwise 246 ReceiverGroup, then filtered by the 240 interest group (set with ChangeGroups 238/239; an empty array means all groups). The event uses the request's channel and reliability.
- Caching: AddToRoomCache (4) and AddToRoomCacheGlobal (5) store the event and replay it to later joiners. RemoveFromRoomCache (6) removes entries that match the event code (0 = any), the 252 sender list and a Hashtable subset of the data; PUN uses it to remove instantiations ({7: id}) and RPCs ({0: viewId}). RemoveFromRoomCacheForActorsLeft (7) and the legacy Merge/Replace/RemoveCache (1-3), per actor and code, also apply. With CleanupCacheOnLeave, a leaving actor's non-global entries are dropped. Remove options are never delivered as events. PUN 1.78 does not use the slice options (10-13).
- SetProperties merges the given keys; a null value deletes a string key. 231 ExpectedValues makes it a compare-and-set. With 250 Broadcast, the server sends event 253 to the other actors, or to every actor when ExpectedValues was given (PUN has already applied a plain change locally).
- Lobby: each visible room appears in GameList and GameListUpdate with its lobby properties. JoinRandomGame filters on expected properties and supports FillRoom, SerialMatching and RandomMatching.
- PublishUserId publishes the UserId as actor property 253.
- Not covered: PlayerTTL and rejoin, WebRPC and webhooks, whole-datagram encryption, Protocol18, WebSocket.

## PUN events

PUN sends these with RaiseEvent; the server relays them.

| Code | Name |
|---|---|
| 200 | RPC |
| 201 | SendSerialize |
| 202 | Instantiation |
| 203 | CloseConnection |
| 204 | Destroy |
| 205 | RemoveCachedRPCs |
| 206 | SendSerializeReliable |
| 207 | DestroyPlayer |
| 208 | AssignMaster |
| 209 | OwnershipRequest |
| 210 | OwnershipTransfer |
| 211 | VacantViewIds |

The RPC event (200) identifies the method by its index in the client's RPC list, sent in RPC key 5:

| Index | Method |
|---|---|
| 0 | ArmorDataSync |
| 1 | BeComplainted |
| 2 | Chat |
| 3 | CustomRPC |
| 4 | DestroyRpc |
| 5 | FireStatusSync |
| 6 | FireworkShoot |
| 7 | GameOver |
| 8 | InstantiateRpc |
| 9 | MsgAddBlock |
| 10 | MsgDeleteBlock |
| 11 | MsgRemoveBlock |
| 12 | OnAddOneChatMessage |
| 13 | OnAddStrongHoldMessage |
| 14 | OnAwakeRPC |
| 15 | OnBeatBack |
| 16 | OnMsgReceiveCustomMapRequest |
| 17 | OnMsgReceiveTerrainData |
| 18 | OnMsgStartGame |
| 19 | OnMsgUpdatePlayer |
| 20 | OnMsgUpdatePlayers |
| 21 | OnShootArrow |
| 22 | OnThrowSnowball |
| 23 | PickupItemInit |
| 24 | PickUpObject |
| 25 | PunPickup |
| 26 | PunPickupSimple |
| 27 | PunRespawn |
| 28 | RequestForPickupItems |
| 29 | RequestForPickupTimes |
| 30 | StrongholdChanged |
| 31 | SurvivalModeArmorSync |
| 32 | SurvivalModeWeaponListSync |
| 33 | WeaponDataSync |
| 34 | OnChangeObserveObj |
| 35 | OnChangeTeamObserveObj |
| 36 | BeKicked |
| 37 | PlayerStatusSync |

## Game modes

A room created with a Plugins entry (204) of `MatchBattle`, `Abyss` or `SurvivalGame` is driven by server-side logic. Other rooms, including custom rooms, use the plain relay. Events the server sends itself carry sender (254) 0.

Game rules, timings, balance values and rewards are in [SERVER.md](SERVER.md#matches-and-game-modes).

Common custom property keys:

- Player properties: `a` Level, `x` Team, `5` ReadyState, `a7` PlayerJoinData, `a9` FireStatus; the full list is `PlayerPropertyType` in the client.
- Room properties: `map` is the map name. `a0` State through `aa` WINER_ID (`RoomPropertyType`) are shared by several modes.

## MatchBattle

Season Mode matches, started from the Battle window. Matchmaking happens on KBE: the client receives `onMatchResult(success, region, gameId)` ([KBE messages](../protocol/kbe/README.md)), and every player in the match then joins the same Photon room. Message bodies are in [photon_client.proto](../protocol/proto/photon_client.proto).

### Room creation

The client connects with gameVersion `v8.2.0_MB` and calls JoinOrCreateRoom with the room name `gameId` in decimal. The first player creates the room.

| Option | Value |
|---|---|
| MaxPlayers | 12 |
| IsVisible | false |
| IsOpen | true |
| Custom properties | MAP_NAME `"21"`, `"22"` or `"29"`; MAP_MODE 9 (MatchBattle) |
| Plugins | `["MatchBattle"]` |
| PublishUserId | true |

### Room properties

Only the server writes them.

| Key | Field Name | Field Type | Notes |
|---|---|---|---|
| `c1` | State | Int | Enum. 0: WaitingForGame, 1: Countdown, 2: InGame, 3: WaitingForNextRound, 4: WaitingForResult, 5: Finished (opens the result window) |
| `c2` | Time | Float | Seconds left in the current state (HUD timer) |
| `c3` | Round | Int | 0 until play starts, then 1-based. A change shows the "Round N" banner and unlocks movement. |
| `c4` | ScoreCops | Int | Rounds won by cops |
| `c5` | ScoreRobbers | Int | Rounds won by robbers |
| `c6` | PlayerList | Byte Array | `MatchBattlePlayerMap` |
| `c7` | LastWinTeam | Byte | Team of the last round winner |

`MatchBattlePlayerMap`:

| Field Name | Field Type | Notes |
|---|---|---|
| players | map<uint64, int32> | avatarId -> team |

### Actor properties

| Key | Field Name | Field Type | Notes |
|---|---|---|---|
| `x` | Team | Byte | Enum. 2: Cop, 3: Robber. The server sets it when the player joins |

### Player Over

Serverbound and relayed event `PlayerOver`, code 1. A client sends it to the other actors on each death. The server reads it and relays it.

Data (245) is a Byte Array holding a `BattleKillRecord`:

| Field Name | Field Type | Notes |
|---|---|---|
| killerId | uint64 | |
| KilledId | uint64 | |
| isHeadShot | bool | |
| damages | repeated DamageSource | sourceId (uint64), damage (int32), isAssist (bool) |

### Round start

The server sends the countdown state and timer without changing `c3`. When the countdown ends, it sends the InGame state and timer first, then the new round number in a separate update. This lets the client switch to the game timer before it resets the previous round's result labels and enables movement.

### Round end

The server sends the winner's score key (`c4` or `c5`) and `c7` in one PropertiesChanged event, then `c1 = 3` in a separate one. The client announces a winner for every score key present in an update, and it shows the banner when `c1` becomes 3. Sending both score keys announces both teams. Sending the scores together with the state change makes the banner depend on Hashtable iteration order.

The match result reaches the player through KBE `onMatchBattleResult`.

While the result banner and the next countdown are on screen, the server drops player movement updates from events 201 and 206. It still relays the final death state. Surviving bots stop moving and eliminated bots stay down until the server sends the next round number.

### Leaving a Season match

Photon tracks whether the match is still active when a player leaves. A disconnect alone does not trigger a penalty. KBEngine handles the client's `notifyLeaveMatchBattle` message and checks the cooldown on the next [Season matchmaking request](../protocol/kbe/README.md#season-matchmaking).

## Abyss

Zombie Mode (GameMode 12). The server owns the monsters; the client renders entities it receives, reports its own player and its hits, and reads room properties.

### Room creation

The room name is `{avatarId}{seconds}`, Plugins `["Abyss"]`. Creation properties: `map` `"23"`, `"24"` or `"25"`, `mode` 12, `n` floor level, `LV`, `o` and `p` (limits), `mapShadowID`.

### Room properties

The client casts each value directly, so the types must match exactly.

| Key | Field Name | Field Type | Notes |
|---|---|---|---|
| `a0` | State | Byte | Enum. 0: Waiting, 1: Countdown, 2: InGame (the first time it enables the HUD), 3: WaitingForNextRound, 4: WaitForResult (destroys every entity), 5: Finish (opens the result window) |
| `a1` | Time | Float | Seconds left of the 600-second challenge; the result window shows 600 - `a1` |
| `a2` | Round | Int | 0-based wave; the HUD shows wave `a2 + 1` |
| `a3` | Time2 | Float | Seconds until the next wave |
| `a4` | Result | Boolean | true = floor cleared |

### Actor properties

| Key | Field Name | Field Type | Notes |
|---|---|---|---|
| `5` | ReadyState | Unknown | 1: Ready, 2: Not ready. The game starts when every player is ready, and the room closes to new players |

### Events

Events 1-22 are addressed to the server and are not relayed to other clients; events above 22 (PUN RPCs and view sync) are relayed normally. The tables describe Data (245).

#### Clientbound

##### Entity Create

Clientbound event `EntityCreate`, code 1.

| Field Name | Field Type | Notes |
|---|---|---|
| Records | Byte Array | Create records. See [Entity stream](#entity-stream) |

##### Entity Update

Clientbound event `EntityUpdate`, code 2.

| Field Name | Field Type | Notes |
|---|---|---|
| Records | Byte Array | Update records. See [Entity stream](#entity-stream) |

##### Entity Destroy

Clientbound event `EntityDestroy`, code 3.

| Field Name | Field Type | Notes |
|---|---|---|
| Entity IDs | Int Array | |

When a supply is picked up, every client receives EntityDestroy for the box.

##### Player Init

Clientbound event `PlayerInit`, code 4. Sent only to the player being initialized.

| Field Name | Field Type | Notes |
|---|---|---|
| Record | Byte Array | One create record for the receiver's own Player |

##### Pick And Use Item (Clientbound)

Clientbound event `PickAndUseItem`, code 12. Sent only to the collector.

| Field Name | Field Type | Notes |
|---|---|---|
| Prop ID | Int | Data element 0. Enum. 0: Health (the client adds 60 HP per unit), 1: Ammo |
| Num | Int | Data element 1 |

#### Serverbound

##### Entity Update (Serverbound)

Serverbound event `EntityUpdate`, code 2. Data takes one of two forms:

| Field Name | Field Type | Notes |
|---|---|---|
| Position | Array of Float (3) | Solo rooms |
| Changes | Byte Array | `count`, then (serial, value) pairs for the sender's own Player, encoded as in an update record |

##### Attack

Serverbound event `Attack`, code 8.

| Field Name | Field Type | Notes |
|---|---|---|
| Monster Entity ID | Int | Data element 0 |
| Player Entity ID | Int | Data element 1 |
| Damage | Int | Data element 2. Armor already applied |
| Slow Flag | Int | Data element 3 |
| Armor Reduction | Int | Data element 4 |

##### Client Ready

Serverbound event `ClientReady`, code 9. Asks for player initialization. The server answers with [Player Init](#player-init), then [Entity Create](#entity-create) for the existing entities.

This message has no fields.

##### Player On Attack

Serverbound event `PlayerOnAttack`, code 10.

| Field Name | Field Type | Notes |
|---|---|---|
| Player ID | Unconfirmed | Data element 0 |
| Remaining HP | Unconfirmed | Data element 1. 0 or less means the player is down |
| Armor | Unconfirmed | Data element 2 |

##### Pick And Use Item (Serverbound)

Serverbound event `PickAndUseItem`, code 12.

| Field Name | Field Type | Notes |
|---|---|---|
| Supply Entity ID | Int | |

##### Player Recover HP

Serverbound event `PlayerRecoverHP`, code 13.

| Field Name | Field Type | Notes |
|---|---|---|
| HP | Float | HP after a heal |

##### Player Respawn

Serverbound event `PlayerRespawn`, code 15.

| Field Name | Field Type | Notes |
|---|---|---|
| Max HP | Unconfirmed | Data element 0 |
| Armor | Unconfirmed | Data element 1 |

### Entity stream

Records are concatenated without separators. Values use protobuf encoding without field tags:

| Kind | Encodes | Notes |
|---|---|---|
| i | int32 | Varint. A negative int32 takes 10 bytes |
| u | uint32 | Varint |
| f | float | 4 bytes, little-endian |
| v | vector3 | Three floats |
| b | bytes | Length-prefixed |

Create record:

| Field Name | Field Type | Notes |
|---|---|---|
| ID | Varint | |
| Type | Varint | Enum. 1: Player, 2: Prop, 3: Monster |
| Position | vector3 | |
| Rotation | vector3 | |
| Fields | Depends on Type | The type's fields in table order, without serials |

Update record:

| Field Name | Field Type | Notes |
|---|---|---|
| ID | Varint | |
| Type | Varint | |
| Count | Varint | Number of pairs that follow |
| Serial | Varint | Repeated Count times |
| Value | Depends on Serial | Repeated Count times |

Update serials 1 and 2 are read as int32 and ignored; 3 is position and 4 is rotation.

| Type | Fields (serial name kind), in create order |
|---|---|
| 1 Player | 10 yaw f, 11 hp f, 12 status i, 13 team i, 14 lives i, 16 totalHp f, 15 armor i, 18 damageOutput f, 19 score i, 20 actorId i, 22 bag b, 21 buffs b. Update only: 17 respawnTime i |
| 2 Prop | 11 propId u, 12 num u, 13 extra1 i, 14 extra2 i |
| 3 Monster | 11 hp i, 22 armor i, 12 attack i, 13 attackFreq f, 14 speed f, 15 type i, 16 size i, 17 attribute i, 18 state i, 19 totalHp i, 20 targetID i, 21 nextPos v |

## SurvivalGame

Survival (GameMode 8), created by the client on map 20 with Plugins `["SurvivalGame"]`. The client handles movement, combat and death; the server drives the plane, the circles, loot ownership and ranking. Loot messages are protobufs from [photon_client.proto](../protocol/proto/photon_client.proto).

### Room properties

| Key | Field Name | Field Type | Notes |
|---|---|---|---|
| `c0` | CircleState | Int | Enum. 0: Wait, 1: Decrease, 2: Finish |
| `c1` | State | Int | Enum. 0: Waiting, 1: Countdown, 2: Fly, 3: InGame, 4: Finish |
| `c2` | Time | Float | Seconds left in the current phase |
| `c3` | FlyLine | Array of Float (4) | Plane route |
| `c4` | SignalCircle | Array of Float (3) | Next circle: x, z, radius |
| `c5` | PotionCircle | Array of Float (3) | Current circle: x, z, radius |
| `c6` | PlanePostion | Array of Float (3) | Plane position |
| `c7` | AlivePlayerCount | Int | |
| `c8` | CircleStep | Int | |
| `c9` | PlayerInPlaneCount | Int | |
| `ca` | StartPlayerNum | Int | |

The server sets IsOpen to false when the countdown starts.

### Loot messages

`SurvivalSceneProps`:

| Field Name | Field Type | Notes |
|---|---|---|
| props | map<int32, SurvivalGoodPkg> | index -> package |

`SurvivalGoodPkg`:

| Field Name | Field Type | Notes |
|---|---|---|
| type | GoodType | Enum. 0: Single, 1: AirDrop, 2: DeathDrop |
| goods | map<int32, SurvivalGood> | item -> good |
| postion | Vector3f | |

`SurvivalGood`:

| Field Name | Field Type | Notes |
|---|---|---|
| id | uint32 | |
| num | uint32 | |
| attachGoods | repeated SurvivalGood | |

### Events

Events 1-6 are addressed to the server and are not relayed; other events are relayed normally. The tables describe Data (245).

#### Clientbound

##### Props Init

Clientbound event `PropsInit`, code 1. Sent to all players when the plane takes off.

| Field Name | Field Type | Notes |
|---|---|---|
| Scene Props | Byte Array | `SurvivalSceneProps` |

##### Props Add (Clientbound)

Clientbound event `PropsAdd`, code 2. Sent to all players.

| Field Name | Field Type | Notes |
|---|---|---|
| Index | Int | Data element 0 |
| Package | Byte Array | Data element 1. `SurvivalGoodPkg` |

##### Props Remove

Clientbound event `PropsRemove`, code 3. Sent to all players.

| Field Name | Field Type | Notes |
|---|---|---|
| Index | Int | Data element 0 |
| Item | Int | Data element 1 |

##### Props Pick (Clientbound)

Clientbound event `PropsPick`, code 4. Sent only to the picker.

| Field Name | Field Type | Notes |
|---|---|---|
| Good | Byte Array | The `SurvivalGood` that was picked |

##### Player Over (Clientbound)

Clientbound event `PlayerOver`, code 5. Sent to one player.

| Field Name | Field Type | Notes |
|---|---|---|
| Rank | Int | Final rank |

#### Serverbound

##### Props Add (Serverbound)

Serverbound event `PropsAdd`, code 2.

| Field Name | Field Type | Notes |
|---|---|---|
| Package | Byte Array | `SurvivalGoodPkg` dropped by the player |

##### Props Pick (Serverbound)

Serverbound event `PropsPick`, code 4.

| Field Name | Field Type | Notes |
|---|---|---|
| Index | Int | Data element 0 |
| Item | Int | Data element 1 |

##### Player Over (Serverbound)

Serverbound event `PlayerOver`, code 5. Death report.

| Field Name | Field Type | Notes |
|---|---|---|
| Inventory | Byte Array | Optional. `SurvivalGoodPkg` with the dropped inventory |

##### Player Jump

Serverbound event `PlayerJump`, code 6. The player left the plane.

This message has no fields.

## Unknowns

- UDP has been tested only against the project's own client, not the 8.2.0 client.
- The hostname prefix for regions other than cn, eu, us and jp.
- Whether a real Photon 4 server sends the SetProperties broadcast to the same recipients as described above.
