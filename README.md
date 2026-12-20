# cnrserver

A (mostly*) complete reimplementation of an old Cops N Robbers (CNR) mobile FPS game server, designed for version 8.2.0 of the game. It includes experimental plugin support for [optional bot players](bots/README.md) and a web admin panel. The [Android client patcher](client-patch/README.md) connects a copy of the game you supply to your server.

<p align="center">
  <a href="docs/images/game-menu.png"><img src="docs/images/game-menu.png" width="38%" alt="Game mode selection"></a>
  <a href="docs/images/game-inventory.png"><img src="docs/images/game-inventory.png" width="38%" alt="Weapon inventory"></a>
  <br>
  <a href="docs/images/game-match.png"><img src="docs/images/game-match.png" width="38%" alt="Team match on a snowy map"></a>
  <a href="docs/images/game-courtyard.png"><img src="docs/images/game-courtyard.png" width="38%" alt="Courtyard at sunset"></a>
</p>

For the full game catalogue and maps, [build the client](#creating-a-client) or extract your own 8.2.0 XAPK from the repository root before starting the server.

```sh
python -I scripts/extract_8_2_0.py "path/to/cops_n_robbers_8.2.0.xapk"
```

## Dependencies

To run the server:

- **Python 3.12**
- The Python packages in [server/requirements.txt](server/requirements.txt) (`protobuf`, `cryptography` and `prompt_toolkit`), installed with `python -m pip install -r server/requirements.txt`.
- [NumPy](bots/requirements.txt) is optional for the bundled bot plugin (`python -m pip install -r bots/requirements.txt`).

Building a patched client needs a JDK, Android SDK and Unity Android Build Support package, see [Creating a client](#creating-a-client).

## Compatibility

The server and the client patcher target the Android 8.2.0 client of Cops N Robbers. Other game versions are not supported or tested yet.

| Feature | Status | Notes |
|---|---|---|
| Account management | Supported | Email binding is disabled. |
| Classic and custom rooms | Supported | |
| Season Mode | Supported | |
| Zombie Mode (Abyss) | Supported | |
| Survival (Battle Royale) | Supported* | *The 8.2.0 client still shows "Temporary Closure" on its button and uses an experimental/testing map. |
| Story Mode | Supported | Payouts are estimates. |
| Shop, treasure, armor, arsenal, tasks | Supported | Some prices and rates are estimates. |
| Friends, private chat, Legion, mail | Supported | |
| Workshop (UGC) | Supported | Includes support for crafting events. |
| Events (Easter, Sakura, Christmas, Spring Festival) | Partial | Full support, but only one home-slot event at a time. The Christmas and Spring Festival events are available in code but not functional in 8.2.0 |

See the [server reference](docs/SERVER.md) for more details.

## Start the server

Install Python 3.12 and run these commands from the root. To use the bundled bot plugin, install [its dependencies](bots/README.md#install-and-enable) as well.

```sh
cd server
python -m pip install -r requirements.txt
python -m cnrserver
```

## Local configuration

The server runs with [cnrserver.example.toml](server/config/cnrserver.example.toml) until you copy it to `server/config/cnrserver.toml`. Edit the local copy and restart the server.

## Network setup and information

The CNR server runs three services on these ports. Make sure that these ports are not allocated by other services before running.

| Protocol | Ports | Used for |
|---|---|---|
| TCP | `8080` | HTTP discovery and account services |
| TCP | `20013`, `20015` | KBEngine login and lobby |
| TCP | `4533`, `4530`, `4531` | Photon name, master and match servers |
| UDP | `5058`, `5055`, `5056` | Photon name, master and match servers |

Optionally, these ports are used:

| Protocol | Port | Used for |
|---|---|---|
| TCP | `20021` | Web admin panel plugin |

By default, the server runs on localhost, where clients can only connect if they are running on the host machine. The server settings allow you to configure a public host IP, which you will need to do to connect from another device on the same LAN or over the Internet.

You can configure the public host by specifying `public_host` in `cnrserver.toml`, or the `--public-host` flag.

The reason this needs to be configured is because the discovery server returns the IP addresses for CNR servers to the game client. If localhost is the configured public host and you patch the client to connect to your LAN IP, the client will receive the localhost IP which will fail as there will be no server running on their phone.

### Example configurations

See below for examples of how to configure `public_host` for different client usecases.


| Game client is: | Address to use |
|---|---|
| Running only the server host machine | `127.0.0.1` |
| Running on an emulator on the server computer | Use the assigned address by the emulator used for reaching the host machine. For Android Studio, the emulator uses `10.0.2.2` to reach the host. Check your emulator's networking settings for more information. |
| On another device on the same LAN | Use the server's LAN IPv4 Address. Allow the game ports through the server's firewall software, if required.|
| On a different network over a private VPN | Use the server's LAN IPv4 address if the VPN gives players a route to the server's LAN. If the server itself joins the VPN and players connect to it directly through the VPN, use its VPN IPv4 address. |
| On a different network over the public internet | Use the server's reachable public IPv4 address and follow the port forwarding steps below as a prerequisite. |

The standard configuration listens on all IPv4 interfaces. If whatever reason you need to limit access to your server to localhost on a public server, you can, restrict inbound traffic in the host firewall again or set `[http].bind_host`, `[kbe].bind_host` and `[photon].listen_host` to `127.0.0.1`.

### Letting players connect over the internet

To let players connect over the internet, you should do the following:

1. Allow the TCP and UDP ports listed above through the host firewall. If your server is behind a router, reserve its LAN IP and forward those ports to it. Keep each external port the same as the corresponding server port.
2. Set `--public-host` to the public IPv4 address, or a DNS name that points to it, and build the Android client with the corresponding HTTP URL.
3. Test from another network, such as a phone on mobile data. Test both login and entering a match. Some routers cannot reach their own public address from inside the LAN. If you have players on both networks, choose an advertised address they can all reach, such as a shared VPN address.

If your public IP address changes, you can use a DNS name for `public_host` and the client's HTTP URL instead, such as a dynamic DNS hostname or a domain on Cloudflare. The game client can't use a hostname for Photon, so the server looks the name up and gives the game the IP address. It checks the name again every minute, so when your IP changes and the DNS record updates, players get the new address without restarting the server or patching the game again.

If you are behind carrier-grade NAT and cannot accept incoming connections, use a shared private VPN or host on a machine with a reachable public IPv4 address.

Never forward the web panel port `20021`; it is for server administration only. These plugins also are not designed to run outside the server host for now. The bundled HTTP service uses plain HTTP; see [Using HTTPS](#using-https-for-the-http-service) to put it behind a TLS proxy. For games with friends, a private VPN can keep the game ports accessible only to members.

### Optional but recommended: Using HTTPS and a domain for the HTTP service

cnrserver uses HTTP by default, so logins and session tokens cross the network unencrypted. To serve the web services (account, data, mail, friends and Workshop files) over HTTPS, put a proxy in front of the server that ends TLS and forwards to the HTTP service. A client built for HTTPS also no longer depends on an additional patch to allow insecure requests which Android blocks over HTTP by default in latest versions.

KBEngine and Photon services are plain TCP/UDP and do not use TLS. Keep forwarding those ports as described above and keep `public_host` set to the server's public IPv4 address, or a DNS name that points straight to it. Players can still see this address. This setup has not been tested with the game client yet.

The example below uses [Cloudflare](https://www.cloudflare.com/) with a Cloudflare Tunnel, which is free for this use case and handles the certificate.

You will need to purchase a domain name and have that domain managed by Cloudflare. A domain can cost money, but you can get some for free if you are a student in some places. Do not use the free `trycloudflare.com` subdomains, as they change every time the tunnel starts and therefore cannot be built into a client.

Cloudflare does not provide complete DDoS protection for this usecase without a paid plan. It's free plan does not proxy the other service ports, so its DDoS protection only covers the web services and your original server IP is still exposed.

First, install [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/) on the server machine, create the tunnel and point your hostname at it. The first command opens a browser to sign in and choose the domain.

```sh
cloudflared tunnel login
cloudflared tunnel create cnr
cloudflared tunnel route dns cnr cnr.example.com
```

Next, create `config.yml` in the cloudflared folder (`~/.cloudflared` on Linux and macOS, `C:\Users\<you>\.cloudflared` on Windows). Set `credentials-file` to the file that `create` printed.

```yaml
tunnel: cnr
credentials-file: /path/to/<tunnel-id>.json
ingress:
  - hostname: cnr.example.com
    service: http://127.0.0.1:8080
  - service: http_status:404
```

Start the tunnel with `cloudflared tunnel run cnr`, and use `cloudflared service install` to keep it running after a reboot. The tunnel only makes outbound connections, so ports `80`, `443` and `8080` do not need to be open or forwarded.

Then make cnrserver listen only on the local machine and tell clients to use HTTPS. In `server/config/cnrserver.toml`, keep `public_host` as it is and change the `[http]` and `[public]` sections to the following.

```toml
[http]
bind_host = "127.0.0.1"
ports = [8080]

[public]
protocol = "https"
host = "cnr.example.com"
port = 443
```

`[public] host` is the address the game uses for the web services, which must be the DNS name on the certificate. The game servers keep using `public_host`. Restart the server afterward. The log lines starting `startCheck advertises` show the addresses clients receive, and the web services should appear as `https://cnr.example.com`. If `public_host` is a DNS name on Cloudflare, set its record to **DNS only** (grey cloud). Otherwise the name points to Cloudflare instead of your server, and the game ports will not connect.

Finally, build the client with the HTTPS front URL and install it as described in [Build and install](#build-and-install).

```sh
python -I client-patch/build_apk.py --xapk "path/to/cops_n_robbers_8.2.0.xapk" --front-url "https://cnr.example.com"
```

Test from a phone on mobile data. You may choose to go to `https://your.domain/startCheck` in the phone's browser first if you want. The page may show an error because the server expects a `POST`, but it must not show a certificate warning.

Cloudflare's free plan limits request bodies to about 100 MB, which is enough for legitimate Workshop uploads. If you use Cloudflare's proxy instead of a tunnel, with an orange-cloud DNS record pointing at your server, set the SSL mode to **Full (strict)** and install a free Cloudflare Origin Certificate on a reverse proxy. Do not use **Flexible**, because it sends logins to your server over plain HTTP.

## Creating a client

Shared with the server software are APK builder/patcher scripts to patch the game into working with your new CNR server. This will be your server client.

To create a client, acquire the Cops N Robbers 8.2.0 XAPK (an APK and OBB bundled into one file) from the Internet, for example from Uptodown.

### Dependencies

- **JDK 11 or newer** with `javac --release 8` support and `keytool`, such as [Eclipse Temurin](https://adoptium.net/).
- **Android SDK Platform 28 and Build-Tools**. Install both through Android Studio's SDK Manager or run `sdkmanager "platforms;android-28" "build-tools;28.0.3"`. Newer Build-Tools also work.
- **Unity Android Build Support 2018.2.0f2**. The builder only needs files from the `AndroidPlayer` folder.

### Get Android Build Support without a Unity account (optional, recommended)

Follow these instructions if you do not use the Unity Hub, or do not want to register a Unity account.

1. [Download Unity's Android Build Support package](https://download.unity3d.com/download_unity/787658998520/TargetSupportInstaller/UnitySetup-Android-Support-for-Editor-2018.2.0f2.exe) from the Unity web site.
2. Do not run the executable. Open the `.exe` with an archiver tool like 7zip instead.
3. Extract the folder named `$INSTDIR$_59_` and rename it to `AndroidPlayer`. Check that it contains `Variations/il2cpp/Release/Classes/classes.jar` and `Apk/res`.
4. Place the folder at `client-patch/AndroidPlayer` in the repository so the builder finds it automatically. To keep it elsewhere, set `unity_player` below.

The SHA-256 checksum of the package used for this project is `804817c6396e8b15d7cff6081da806c0c56bff45bd74c349bc51afe1225f45d0` if you wish to verify it.

### Tool locations (optional)

The builder checks common JDK, Android Studio SDK and Unity Hub locations on Windows, macOS and Linux. It also recognises existing `JAVA_HOME`, `ANDROID_HOME`, `ANDROID_SDK_ROOT` and `CNR_TOOLS` settings.

To override tool locations, copy [client-tools.example.toml](client-patch/client-tools.example.toml) to `client-patch/client-tools.toml` and set the paths you need.

```toml
jdk = '~/tools/jdk-17'
android_sdk = '~/Android/Sdk'
unity_player = '~/tools/AndroidPlayer'
```

Use the JDK folder containing `bin`, the SDK folder containing the `platforms` and `build-tools`, and Unity's `AndroidPlayer` folder containing the `Variations/il2cpp/Release/Classes/classes.jar` file and `Apk/res`. Absolute paths such as `'C:/Program Files/Java/jdk-17'` work too.

### Build and install

You can build a client using the following script:

```sh
python -I client-patch/build_apk.py --xapk "path/to/cops_n_robbers_8.2.0.xapk" --front-url "http://SERVER_IP:8080"
```
The `SERVER_IP` can be the server's IP address or a DNS name, as mentioned prior.

The builder writes the APK and an OBB named for the package to `client-patch/output/`. Install both on the target device. The default package ID is `org.cnrreforged.local` to avoid package conflicts. You can pass `--package com.yourpackagename.here` If you wish to change it.

You can share the APK and OBB to your device and install it together using an app like [Universal Installer](https://github.com/pass-with-high-score/universal-installer)

If you are using the Android Debug Bridge (ADB), you can install the APK/OBB using the following commands by running ADB.

```sh
adb install -r -g client-patch/output/cnrserver-8.2.0.apk
adb shell mkdir -p /sdcard/Android/obb/org.cnrreforged.local
adb push client-patch/output/main.129.org.cnrreforged.local.obb /sdcard/Android/obb/org.cnrreforged.local/
```

Open the game with the server running and choose **Quick Start** to create a guest account.

## Manage the server

The server can be managed through the CLI through a variety of commands. See the [admin console reference](docs/ADMIN_CONSOLE.md) for commands, offline editing and scripting.

The optional, but recommended [web control panel](docs/WEB_ADMIN.md) lets you monitor rooms, manage players and run console commands in a browser. The guide includes setup instructions and screenshots.


## Security and Privacy

cnrserver is experimental software for an older game client with known bugs. It has undergone limited security testing.

- The server [hashes passwords](server/cnrserver/core/passwords.py) with scrypt (with the following parameters: `N=16384`, `r=8`, `p=1`) and a fresh 16-byte random salt per password. If Python lacks scrypt, it uses PBKDF2-HMAC-SHA256 with 600,000 iterations. The server hashes legacy plaintext passwords when it opens the account database. Older backups may still contain plaintext passwords.
- The default account service uses plain HTTP (see [Using HTTPS](#using-https-for-the-http-service)). Password hashing protects stored credentials only. Avoid sending credentials over untrusted networks and keep the admin panel on localhost.
- **Chat history.** The server stores private messages between friends in SQLite, including the message text, sender, recipient and timestamp. Signed-in administrators can [read conversations between current friends](docs/WEB_ADMIN.md#friends-and-messages). Restrict access to the panel, database and backups.

Guests can add a username and password to their existing account (`allow_binding`). Email binding is unsupported. Leave the optional email field blank when registering. The server cannot send verification or password reset emails and has no portal for personal data requests.

Server operators should tell players how to submit requests and handle them in accordance with applicable data protection laws. If there is reasonable doubt about a requester’s identity, operators should ask only for the information necessary to verify it.

## Advanced reference

- [Server configuration and gameplay data](docs/SERVER.md)
- [Workshop](docs/WORKSHOP.md)
- [Client internals and emulator test setups](docs/CLIENT_PATCH.md)
- [Server development and plugins](docs/SERVER_DEVELOPMENT.md)
- [Documentation index](docs/INDEX.md)
