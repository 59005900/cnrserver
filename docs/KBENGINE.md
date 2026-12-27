# KBEngine protocol

This page documents the KBEngine protocol used by Cops N Robbers 8.2.0 for login, the lobby, the economy and matchmaking.

The [Avatar entity reference](../protocol/kbe/README.md) covers [Season matchmaking and early exit penalties](../protocol/kbe/README.md#season-matchmaking). See [SERVER.md](SERVER.md) for server settings.

## Definitions

### Versions

The client embeds kbengine_unity3d_plugins v1.0.x, from an upstream commit between `fb56c85` (2017-10-12) and `b1ccf6e` (2017-11-20) of [kbengine/kbengine_unity3d_plugins](https://github.com/kbengine/kbengine_unity3d_plugins), with small local edits that do not change the wire format. It speaks the protocol of KBEngine v1.0.0 ([kbengine/kbengine tag v1.0.0](https://github.com/kbengine/kbengine/tree/v1.0.0), `e599fda9`). Mailboxes are still called `Mailbox` (renamed `EntityCall` in v1.1.5).

Upstream sources that define this protocol: plugin files `KBEngine.cs`, `Message.cs`, `MemoryStream.cs`, `Bundle.cs`, `EntityDef.cs` and `DataTypes.cs` at `b1ccf6e`; server files `client_interface.h`, `loginapp_interface.h`, `baseapp_interface.h`, `messages_fixed.xml` and `server_errors.xml` at `v1.0.0`.

### Connections

The client opens two TCP connections in turn. The first goes to a loginapp, whose address (`{addr}:{port}`, normally port 20013) the client takes from the HTTP server key `KBE` after the HTTP login described in [HTTP_SERVICES.md](HTTP_SERVICES.md#login-chain). The loginapp returns a baseapp address in [Login Successfully](#login-successfully); the client closes the first connection and opens the second to the baseapp, which hosts the player's `Avatar` entity for the rest of the session.

Both connections are plain TCP: no encryption (the client sends an empty key), no KCP and no WebSocket.

### Data types

All values are little-endian. The Notes column gives the C# type the client decodes each value to; callback arguments and properties must decode to the exact type the client expects.

| Name | Size (bytes) | Encodes | Notes |
|---|---|---|---|
| INT8 | 1 | Signed integer, two's complement | `sbyte` |
| INT16 | 2 | Signed integer, two's complement | `short` |
| INT32 | 4 | Signed integer, two's complement | `int` |
| INT64 | 8 | Signed integer, two's complement | `long` |
| UINT8 | 1 | Unsigned integer | `byte`. There is no BOOL type; booleans travel as UINT8. |
| UINT16 | 2 | Unsigned integer | `ushort` |
| UINT32 | 4 | Unsigned integer | `uint` |
| UINT64 | 8 | Unsigned integer | `ulong` |
| FLOAT | 4 | IEEE 754 single precision | `float` |
| DOUBLE | 8 | IEEE 754 double precision | `double` |
| STRING | Varies | ASCII bytes followed by `0x00` | `string`. The client decodes as ASCII, so non-ASCII becomes `?`. |
| UNICODE | 4 + n | UINT32 length, then UTF-8 bytes | `string` |
| BLOB | 4 + n | UINT32 length, then the bytes | `byte[]` |
| PYTHON, PY_DICT, PY_TUPLE, PY_LIST, MAILBOX | 4 + n | Same as BLOB | `byte[]` |
| VECTOR2 | 8 | 2 FLOATs | `Vector2` |
| VECTOR3 | 12 | 3 FLOATs | `Vector3` |
| VECTOR4 | 16 | 4 FLOATs | `Vector4` |
| ARRAY (Array of X) | Varies | UINT32 count, then each X | `List<object>` |
| FIXED_DICT | Varies | Each key's value in declaration order; no key names, no count | `Dictionary<string, object>` |

### Message argument type IDs

[Import Client Messages](#import-client-messages) describes each message argument with one of these IDs.

| ID | Type |
|---:|---|
| 1 | STRING |
| 2 | UINT8 |
| 3 | UINT16 |
| 4 | UINT32 |
| 5 | UINT64 |
| 6 | INT8 |
| 7 | INT16 |
| 8 | INT32 |
| 9 | INT64 |
| 10 | PYTHON |
| 11 | BLOB |
| 12 | UNICODE |
| 13 | FLOAT |
| 14 | DOUBLE |
| 15 | VECTOR2 |
| 16 | VECTOR3 |
| 17 | VECTOR4 |
| 18 | FIXED_DICT |
| 19 | ARRAY |

### Entity type UIDs

[Import Client Entity Def](#import-client-entity-def) refers to types by UID. Built-in types come first, in upstream order:

| UID | Type |
|---:|---|
| 1 | UINT8 |
| 2 | UINT16 |
| 3 | UINT64 |
| 4 | UINT32 |
| 5 | INT8 |
| 6 | INT16 |
| 7 | INT32 |
| 8 | INT64 |
| 9 | STRING |
| 10 | UNICODE |
| 11 | FLOAT |
| 12 | DOUBLE |
| 13 | PYTHON |
| 14 | PY_DICT |
| 15 | PY_TUPLE |
| 16 | PY_LIST |
| 17 | MAILBOX |
| 18 | BLOB |
| 19 | VECTOR2 |
| 20 | VECTOR3 |
| 21 | VECTOR4 |

Aliases and anonymous types (alias `""`, named `Null_<uid>` by the client) follow.

### Property flags

| Hex Mask | Field |
|---|---|
| 0x01 | CELL_PUBLIC |
| 0x02 | CELL_PRIVATE |
| 0x04 | ALL_CLIENTS |
| 0x08 | CELL_PUBLIC_AND_OWN |
| 0x10 | OWN_CLIENT |
| 0x20 | BASE_AND_CLIENT |
| 0x40 | BASE |
| 0x80 | OTHER_CLIENTS |

For base properties (0x20 and 0x40) the client calls the property setter only once the entity is initialized.

### Server error codes

Error codes come from upstream `server_errors.xml`; the server sends the table in [Import Server Errors Descr](#import-server-errors-descr). The v1.0.0 table is in [server/cnrserver/kbe/data/server_errors_v1_0_0.json](../server/cnrserver/kbe/data/server_errors_v1_0_0.json). Codes this page refers to:

| Code | Name |
|---:|---|
| 4 | `SERVER_ERR_NAME_PASSWORD` |
| 15 | `SERVER_ERR_ACCOUNT_LOCK` |

## Message format

The transport is a TCP byte stream with no packet header, checksum or encryption. Messages are concatenated.

| Field Name | Field Type | Notes |
|---|---|---|
| Message ID | UINT16 | |
| Length | UINT16 | Only present if the message is variable-length (length -1 in the message table). 0xFFFF means an Extended Length follows. |
| Extended Length | UINT32 | Only present if Length is 0xFFFF. |
| Body | Byte array | Length bytes. For a fixed-length message, exactly the table's length (often 0). |

Whether a message is fixed or variable comes from the message table the server sends in [Import Client Messages](#import-client-messages). Both sides must use the same table.

Note: the client always writes a 16-bit length, so client-to-server messages larger than 65534 bytes are malformed.

## List of messages

The client hard-codes the IDs marked "Fixed" and learns every other ID, length and argument type from the server. The upstream v1.0.0 table (exposed messages only) is in [server/cnrserver/kbe/data/messages_v1_0_0.json](../server/cnrserver/kbe/data/messages_v1_0_0.json); the IDs below are taken from it.

| Name | Bound To | Wire Name | ID | Length | Notes |
|---|---|---|---:|---:|---|
| [Loginapp Hello](#loginapp-hello) | Server | `Loginapp_hello` | 4 | var | Fixed. Answer: Hello CB. |
| [Loginapp Import Client Messages](#loginapp-import-client-messages) | Server | `Loginapp_importClientMessages` | 5 | 0 | Fixed. Answer: Import Client Messages (client and loginapp tables). |
| [Loginapp Import Server Errors Descr](#loginapp-import-server-errors-descr) | Server | `Loginapp_importServerErrorsDescr` | 7 | 0 | Answer: Import Server Errors Descr. |
| [Login](#login) | Server | `Loginapp_login` | 3 | var | Answer: Login Successfully or Login Failed. |
| [Loginapp Client Active Tick](#loginapp-client-active-tick) | Server | `Loginapp_onClientActiveTick` | 10 | 0 | Answer: App Active Tick CB. |
| [Baseapp Hello](#baseapp-hello) | Server | `Baseapp_hello` | 200 | var | Fixed. Answer: Hello CB. |
| [Baseapp Import Client Messages](#baseapp-import-client-messages) | Server | `Baseapp_importClientMessages` | 207 | 0 | Fixed. Answer: Import Client Messages (baseapp table). |
| [Baseapp Import Client Entity Def](#baseapp-import-client-entity-def) | Server | `Baseapp_importClientEntityDef` | 208 | 0 | Fixed. Answer: Import Client Entity Def. |
| [Login Baseapp](#login-baseapp) | Server | `Baseapp_loginBaseapp` | 202 | var | Answer: Created Proxies, Update Propertys, then the game's init calls. |
| [Relogin Baseapp](#relogin-baseapp) | Server | `Baseapp_reloginBaseapp` | 204 | var | Answer: Relogin Baseapp Successfully or Relogin Baseapp Failed. |
| [Baseapp Client Active Tick](#baseapp-client-active-tick) | Server | `Baseapp_onClientActiveTick` | 206 | 0 | Answer: App Active Tick CB. |
| [Base Remote Method Call](#base-remote-method-call) | Server | `Base_onRemoteMethodCall` | 301 | var | Answer: the `Avatar` method's callbacks. |
| [Remote Call Cell Method From Client](#remote-call-cell-method-from-client) | Server | `Baseapp_onRemoteCallCellMethodFromClient` | 205 | var | |
| [Hello CB](#hello-cb) | Client | `Client_onHelloCB` | 521 | var | Fixed. |
| [Version Not Match](#version-not-match) | Client | `Client_onVersionNotMatch` | 523 | var | Fixed. |
| [Script Version Not Match](#script-version-not-match) | Client | `Client_onScriptVersionNotMatch` | 522 | var | Fixed. |
| [Import Client Messages](#import-client-messages) | Client | `Client_onImportClientMessages` | 518 | var | Fixed. |
| [Import Server Errors Descr](#import-server-errors-descr) | Client | `Client_onImportServerErrorsDescr` | 39 | var | |
| [Login Successfully](#login-successfully) | Client | `Client_onLoginSuccessfully` | 502 | var | |
| [Login Failed](#login-failed) | Client | `Client_onLoginFailed` | 503 | var | |
| [App Active Tick CB](#app-active-tick-cb) | Client | `Client_onAppActiveTickCB` | 47 | 0 | |
| [Import Client Entity Def](#import-client-entity-def) | Client | `Client_onImportClientEntityDef` | 519 | var | |
| [Created Proxies](#created-proxies) | Client | `Client_onCreatedProxies` | 504 | var | |
| [Login Baseapp Failed](#login-baseapp-failed) | Client | `Client_onLoginBaseappFailed` | 505 | 2 | |
| [Relogin Baseapp Successfully](#relogin-baseapp-successfully) | Client | `Client_onReloginBaseappSuccessfully` | 46 | var | |
| [Relogin Baseapp Failed](#relogin-baseapp-failed) | Client | `Client_onReloginBaseappFailed` | 7 | 2 | |
| [Client Remote Method Call](#client-remote-method-call) | Client | `Client_onRemoteMethodCall` | 506 | var | |
| [Update Propertys](#update-propertys) | Client | `Client_onUpdatePropertys` | 511 | var | |
| [Kicked](#kicked) | Client | `Client_onKicked` | 517 | 2 | |

Note: the client does not need account creation, password mail, space data, volatile position updates or stream downloads. The lobby needs no `Client_onEntityEnterWorld` or space messages: the `Avatar` is base-only.

## Login sequence

```
client                                   loginapp (20013)
 connect ------------------------------>
 Loginapp_hello(STRING "1.0.0", STRING "0.1.0", BLOB key="")
                              <-------- Client_onHelloCB(STRING serverVersion, STRING scriptVersion,
                                         STRING protocolMD5, STRING entitydefMD5, INT32 ctype=2)
 [if not cached] Loginapp_importClientMessages
                              <-------- Client_onImportClientMessages(uint16 n,
                                         n x {uint16 id, int16 len, STRING name, int8 argsType,
                                              uint8 argc, argc x uint8 argtype})
                                         = all Client_* messages, then exposed Loginapp_* messages
 Loginapp_importServerErrorsDescr       (once per process)
 Loginapp_login(INT8 clientType, BLOB datas, STRING account, STRING password)
                              <-------- Client_onImportServerErrorsDescr(uint16 n,
                                         n x {uint16 id, BLOB name, BLOB descr})
                              <-------- Client_onLoginSuccessfully(STRING account, STRING baseappIP,
                                         UINT16 baseappPort, BLOB datas)
                                    or Client_onLoginFailed(UINT16 code, BLOB datas)
 close; connect to baseappIP:port                 baseapp
 Baseapp_hello(...)                <---- Client_onHelloCB(..., ctype=6)
 [if not cached] Baseapp_importClientMessages
                              <-------- Client_onImportClientMessages (exposed Baseapp_*/Base_* only)
 [if not cached] Baseapp_importClientEntityDef
                              <-------- Client_onImportClientEntityDef (see Import Client Entity Def)
 Baseapp_loginBaseapp(STRING account, STRING password)
                              <-------- Client_onUpdatePropertys(INT32 eid, 10 numeric properties)
                              <-------- Client_onCreatedProxies(UINT64 rndUUID, INT32 eid, STRING "Avatar")
                              <-------- Client_onUpdatePropertys(INT32 eid, secret, name, icon, introduction)
                              <-------- Client_onRemoteMethodCall(Avatar.onConnectInitSuccessNew(
                                         avatarId, now, AvatarData, LoginExtraData))   = main-menu gate
```

### Login rules

- Versions: if the versions in a `*_hello` differ from the server's, the server may answer [Version Not Match](#version-not-match) or [Script Version Not Match](#script-version-not-match), and login stops. A server that accepts this client echoes the versions the client sent.
- Credentials: the account and password in [Login](#login) are always `"Riovox"`. The credential is `datas`, a protobuf `LoginReq` holding the session token returned by the HTTP `/reqLogin`.
- Account name: the client replaces its account name with the one returned in [Login Successfully](#login-successfully) and sends that name, with the original password, in [Login Baseapp](#login-baseapp). Because every client logs in as `"Riovox"`, the loginapp must return a per-player name. Reject an unknown token with [Login Failed](#login-failed) code `SERVER_ERR_NAME_PASSWORD` (4) and a banned account with `SERVER_ERR_ACCOUNT_LOCK` (15).
- Heartbeat: every 15 s the client sends [Loginapp Client Active Tick](#loginapp-client-active-tick) or [Baseapp Client Active Tick](#baseapp-client-active-tick), and the server answers [App Active Tick CB](#app-active-tick-cb). If no answer arrives within the next 15 s, the client closes the connection.
- Property order: upstream KBE sends the initial property update before [Created Proxies](#created-proxies). The client buffers such an early update in a 5840-byte stream, so one larger than about 5.8 KB makes it throw. By default cnrserver sends all fixed-size numeric Avatar properties in that buffer, before the client enables reward callbacks. It sends all remaining properties immediately after Created Proxies to avoid the buffer limit. Every property must be set before `onConnectInitSuccessNew`: the client unboxes each one to its exact type, and a missing property reads as null.

### Client-side cache

When its persistent cache is enabled, the client stores the imported message and entitydef tables under `<clientVersion>.<scriptVersion>.<ip>.<port>`, keyed by `protocolMD5 + entitydefMD5`. On start it loads the cache, treats everything as imported and skips the import requests. It checks the digests from [Hello CB](#hello-cb) and deletes a stale cache, but keeps using the stale tables for that session.

Servers should therefore keep message IDs and entity utypes stable across versions and only append new entries. The digests are MD5 hashes of the server's import payloads, so they change whenever a payload changes.

## Loginapp

### Serverbound

#### Loginapp Hello

Serverbound `Loginapp_hello`, ID 4.

| Field Name | Field Type | Notes |
|---|---|---|
| Client Version | STRING | Always `"1.0.0"`. |
| Client Script Version | STRING | Always `"0.1.0"`. |
| Encrypted Key | BLOB | Always empty. |

#### Loginapp Import Client Messages

Serverbound `Loginapp_importClientMessages`, ID 5. The client skips it when its cache is current; see [Client-side cache](#client-side-cache).

This message has no fields.

#### Loginapp Import Server Errors Descr

Serverbound `Loginapp_importServerErrorsDescr`, ID 7. Sent once per process.

This message has no fields.

#### Login

Serverbound `Loginapp_login`, ID 3.

| Field Name | Field Type | Notes |
|---|---|---|
| Client Type | INT8 | Enum (KBEngine client type). 1: Mobile, 2: Win, 3: Linux, 4: Mac, 5: Browser, 6: Bots, 7: Mini. |
| Datas | BLOB | Protobuf `LoginReq`; see below. |
| Account | STRING | Always `"Riovox"`. |
| Password | STRING | Always `"Riovox"`. |

`LoginReq` is in package `riovox.protocol.common.client` ([common_client.proto](../protocol/proto/common_client.proto)):

| Field Name | Field Type | Notes |
|---|---|---|
| `token` | string | Session token returned by the HTTP `/reqLogin`. This is the credential. |
| `gameVersion` | string | Always `"v8.2.0"`. |
| `regTime` | uint64 | Account creation time from the HTTP login. |
| `platform` | Platform | Always 2 (`GooglePlay`). |

#### Loginapp Client Active Tick

Serverbound `Loginapp_onClientActiveTick`, ID 10. Sent every 15 s; see [Login rules](#login-rules).

This message has no fields.

### Clientbound

#### Hello CB

Clientbound `Client_onHelloCB`, ID 521. Answers both [Loginapp Hello](#loginapp-hello) and [Baseapp Hello](#baseapp-hello).

| Field Name | Field Type | Notes |
|---|---|---|
| Server Version | STRING | Echo the client's version to accept it. |
| Server Script Version | STRING | Echo the client's script version to accept it. |
| Protocol MD5 | STRING | Digest of the message tables; see [Client-side cache](#client-side-cache). |
| Entitydef MD5 | STRING | Digest of the entity definition; see [Client-side cache](#client-side-cache). |
| Component Type | INT32 | 2: loginapp, 6: baseapp. The client only logs it. |

#### Version Not Match

Clientbound `Client_onVersionNotMatch`, ID 523. Login stops.

| Field Name | Field Type | Notes |
|---|---|---|
| Server Version | STRING | |

#### Script Version Not Match

Clientbound `Client_onScriptVersionNotMatch`, ID 522. Login stops.

| Field Name | Field Type | Notes |
|---|---|---|
| Server Script Version | STRING | |

#### Import Client Messages

Clientbound `Client_onImportClientMessages`, ID 518. The loginapp sends all `Client_*` messages, then its exposed `Loginapp_*` messages. The baseapp sends only its exposed `Baseapp_*` and `Base_*` messages.

| Field Name | Field Type | Notes |
|---|---|---|
| Count | UINT16 | Number of entries in Messages. |
| Messages | Array of Message Entry | Count entries, no length prefix. |

Message Entry:

| Field Name | Field Type | Notes |
|---|---|---|
| ID | UINT16 | |
| Length | INT16 | -1 for a variable-length message, else the fixed body size. |
| Name | STRING | Wire name, for example `Loginapp_login`. |
| Args Type | INT8 | -1: the handler reads the raw stream, 0: typed arguments. |
| Arg Count | UINT8 | |
| Arg Types | Array of UINT8 | Arg Count entries; see [Message argument type IDs](#message-argument-type-ids). |

#### Import Server Errors Descr

Clientbound `Client_onImportServerErrorsDescr`, ID 39.

| Field Name | Field Type | Notes |
|---|---|---|
| Count | UINT16 | Number of entries in Errors. |
| Errors | Array of Error Entry | Count entries, no length prefix. |

Error Entry:

| Field Name | Field Type | Notes |
|---|---|---|
| ID | UINT16 | See [Server error codes](#server-error-codes). |
| Name | BLOB | UTF-8. |
| Description | BLOB | UTF-8. |

#### Login Successfully

Clientbound `Client_onLoginSuccessfully`, ID 502.

| Field Name | Field Type | Notes |
|---|---|---|
| Account | STRING | Per-player account name. The client uses it in [Login Baseapp](#login-baseapp). |
| Baseapp IP | STRING | |
| Baseapp Port | UINT16 | |
| Datas | BLOB | Server data. |

#### Login Failed

Clientbound `Client_onLoginFailed`, ID 503.

| Field Name | Field Type | Notes |
|---|---|---|
| Failed Code | UINT16 | See [Server error codes](#server-error-codes). |
| Datas | BLOB | Server data. |

#### App Active Tick CB

Clientbound `Client_onAppActiveTickCB`, ID 47. Answers both active ticks.

This message has no fields.

## Baseapp

### Serverbound

#### Baseapp Hello

Serverbound `Baseapp_hello`, ID 200. Same fields as [Loginapp Hello](#loginapp-hello).

#### Baseapp Import Client Messages

Serverbound `Baseapp_importClientMessages`, ID 207. The client skips it when its cache is current.

This message has no fields.

#### Baseapp Import Client Entity Def

Serverbound `Baseapp_importClientEntityDef`, ID 208. The client skips it when its cache is current.

This message has no fields.

#### Login Baseapp

Serverbound `Baseapp_loginBaseapp`, ID 202.

| Field Name | Field Type | Notes |
|---|---|---|
| Account | STRING | The name from [Login Successfully](#login-successfully). |
| Password | STRING | The password sent in [Login](#login). |

#### Relogin Baseapp

Serverbound `Baseapp_reloginBaseapp`, ID 204.

| Field Name | Field Type | Notes |
|---|---|---|
| Account | STRING | |
| Password | STRING | |
| Rnd UUID | UINT64 | From [Created Proxies](#created-proxies). |
| Entity ID | INT32 | |

#### Baseapp Client Active Tick

Serverbound `Baseapp_onClientActiveTick`, ID 206. Sent every 15 s; see [Login rules](#login-rules).

This message has no fields.

#### Base Remote Method Call

Serverbound `Base_onRemoteMethodCall`, ID 301. Calls a base method of an entity.

| Field Name | Field Type | Notes |
|---|---|---|
| Entity ID | INT32 | |
| Method UType | UINT16 | Method ID from the entity definition. |
| Arguments | Varies | The method's arguments in declaration order. |

#### Remote Call Cell Method From Client

Serverbound `Baseapp_onRemoteCallCellMethodFromClient`, ID 205. Calls a cell method. Same fields as [Base Remote Method Call](#base-remote-method-call).

### Clientbound

#### Import Client Entity Def

Clientbound `Client_onImportClientEntityDef`, ID 519.

| Field Name | Field Type | Notes |
|---|---|---|
| Alias Count | UINT16 | Number of entries in Aliases. |
| Aliases | Array of Alias Entry | Alias Count entries. |
| Entity Types | Array of Entity Type Entry | Repeated until the end of the message, no count. |

Alias Entry:

| Field Name | Field Type | Notes |
|---|---|---|
| UID | UINT16 | |
| Base Name | STRING | |
| Alias | STRING | |
| Key Count | UINT8 | Only present if Base Name is `"FIXED_DICT"`. |
| Implemented By | STRING | Only present if Base Name is `"FIXED_DICT"`. |
| Keys | Array of (STRING key, UINT16 UID) | Only present if Base Name is `"FIXED_DICT"`. Key Count entries. |
| Item UID | UINT16 | Only present if Base Name is `"ARRAY"`. |

Entity Type Entry:

| Field Name | Field Type | Notes |
|---|---|---|
| Name | STRING | Must match a client class (`KBEngine.<name>`). |
| UType | UINT16 | |
| Property Count | UINT16 | |
| Client Method Count | UINT16 | |
| Base Method Count | UINT16 | |
| Cell Method Count | UINT16 | |
| Properties | Array of Property Entry | Property Count entries. |
| Methods | Array of Method Entry | Client, then base, then cell methods: Client + Base + Cell Method Count entries. |

Property Entry:

| Field Name | Field Type | Notes |
|---|---|---|
| UType | UINT16 | |
| Flags | UINT32 | See [Property flags](#property-flags). |
| Alias ID | INT16 | |
| Name | STRING | Must match a client C# property. |
| Default | STRING | |
| Type UID | UINT16 | See [Entity type UIDs](#entity-type-uids). |

Method Entry:

| Field Name | Field Type | Notes |
|---|---|---|
| UType | UINT16 | |
| Alias ID | INT16 | |
| Name | STRING | Client methods must match the client's C# methods. Base and cell methods are looked up by name when the client calls them. |
| Arg Count | UINT8 | |
| Arg Types | Array of UINT16 | Arg Count type UIDs. |

- Type references: the client resolves type UIDs after reading the whole table, so forward references are allowed.
- Built-in properties: every entity type starts with `position` (utype 40000, flags ALL_CLIENTS=4, alias 0, VECTOR3), `direction` (40001, 4, alias 1, VECTOR3) and `spaceID` (40002, CELL_PRIVATE=2, alias 2, UINT32).
- Alias IDs: the client decides whether an entity type uses alias IDs for properties and for methods from the last entry it reads. With alias ID -1 on user entries, IDs on the wire are UINT16 utypes. An entity type with no user properties ends with `spaceID` (alias 2) and therefore uses UINT8 property IDs. Start user property utypes at 3 so they cannot collide with alias IDs 0-2, which the client stores in the same dictionary.
- Request arguments: before sending a base or cell call, the client checks each value against the declared type. Any numeric value in range passes a numeric type; STRING and UNICODE need a string, BLOB a `byte[]` and ARRAY a `List<object>`.
- Callback and property types must be exact. The client invokes callbacks with the decoded values and unboxes properties to their exact types, so INT32 must decode to `int`, UINT8 to `byte`, ARRAY to `List<object>`, and so on.

The `Avatar` definition is in [protocol/kbe/avatar.json](../protocol/kbe/avatar.json), described in [protocol/kbe/README.md](../protocol/kbe/README.md).

#### Created Proxies

Clientbound `Client_onCreatedProxies`, ID 504.

| Field Name | Field Type | Notes |
|---|---|---|
| Rnd UUID | UINT64 | Sent back in [Relogin Baseapp](#relogin-baseapp). |
| Entity ID | INT32 | |
| Entity Type | STRING | `"Avatar"`. |

#### Login Baseapp Failed

Clientbound `Client_onLoginBaseappFailed`, ID 505.

| Field Name | Field Type | Notes |
|---|---|---|
| Failed Code | UINT16 | See [Server error codes](#server-error-codes). |

#### Relogin Baseapp Successfully

Clientbound `Client_onReloginBaseappSuccessfully`, ID 46.

| Field Name | Field Type | Notes |
|---|---|---|
| Rnd UUID | UINT64 | |

#### Relogin Baseapp Failed

Clientbound `Client_onReloginBaseappFailed`, ID 7.

| Field Name | Field Type | Notes |
|---|---|---|
| Failed Code | UINT16 | See [Server error codes](#server-error-codes). |

#### Client Remote Method Call

Clientbound `Client_onRemoteMethodCall`, ID 506. Calls a client method of an entity.

| Field Name | Field Type | Notes |
|---|---|---|
| Entity ID | INT32 | |
| Method ID | UINT8 or UINT16 | UINT8 alias ID if the entity type uses method aliases, else UINT16 utype. |
| Arguments | Varies | The method's arguments in declaration order. |

#### Update Propertys

Clientbound `Client_onUpdatePropertys`, ID 511.

| Field Name | Field Type | Notes |
|---|---|---|
| Entity ID | INT32 | |
| Properties | Array of (Property ID, Value) | Repeated until the end of the message, no count. Property ID is a UINT8 alias ID if the entity type uses property aliases, else a UINT16 utype. Value uses the property's type. |

#### Kicked

Clientbound `Client_onKicked`, ID 517.

| Field Name | Field Type | Notes |
|---|---|---|
| Error Code | UINT16 | See [Server error codes](#server-error-codes). |
