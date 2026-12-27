# Patched client internals

[`client-patch/build_apk.py`](../client-patch/build_apk.py) builds a client for your server from an original Android release. This page explains what the builder changes and how it handles calls to missing Android libraries. For build and installation instructions, see [Creating a client](../README.md#creating-a-client) in the server README.

The builder reads the selected Version Definition and checks that the release and patch profile have a registered build recipe before invoking Android tools. Omit `--version` for the default 8.2.0 client, or pass `--version 8.2.0` explicitly. The [8.2.0 recipe](../client-patch/profiles/android_820.py) owns the XAPK layout, Unity version, supported ABIs and native library checks. A release that shares the same network protocol needs its own verified recipe registration.

## How the 8.2.0 APK is built

The 8.2.0 APK is protected by a packer called 360 Jiagu (`com.stub.StubApp`). The packer keeps the app's real Java code, `classes.dex`, encrypted inside `assets/libjiagu*.so`. The builder does not decrypt it. Instead, it builds a new APK around the original Unity game from these parts:

| Part | Where it comes from |
|---|---|
| Java player, the Java code that starts Unity | Unity 2018.2.0f2 `classes.jar`, from Unity's Android Build Support (`Variations/il2cpp/Release/Classes`) |
| Java stubs | [`client-patch/java/`](../client-patch/java/). See [Java stubs](#java-stubs-client-patchjava). |
| `lib/<abi>/libmain.so`, `libunity.so`, `libil2cpp.so` | The original APK. These are the game's native libraries, one set for each CPU type (ABI). `libil2cpp.so` holds the compiled game code and gets the [lobby routing patch](#lobby-routing-patch). `libunity.so` gets its Unity Analytics addresses (`config.uca.cloud.unity3d.com`, `cdp.cloud.unity3d.com`) replaced with `http://127.0.0.1/`. See [Unity Analytics patch](#unity-analytics-patch). Before it patches a file, the builder checks its SHA-256 hash. For `libil2cpp.so` it also checks the exact bytes it changes. |
| `assets/` | The original APK's assets, without `libjiagu*.so`. [`patch_metadata.py`](../client-patch/patch_metadata.py) patches `global-metadata.dat`, the file that holds the game code's built-in text. |
| OBB | The original `main.129` OBB, the large extra file that holds most of the game's scenes and assets. [`patch_assets.py`](../client-patch/patch_assets.py) changes its `frontServiceUrl`. The result is saved as `main.129.<package>.obb`. |
| Manifest | [`client-patch/AndroidManifest.xml.in`](../client-patch/AndroidManifest.xml.in). Default package `org.cnrreforged.local`, set with `--package`. versionCode 129. `unity.build-id` is copied from the OBB marker `assets/5aa569cf-...`. `usesCleartextTraffic=true` lets the app use plain `http://`. No SDK components. |
| Resources | Unity's template styles, the original launcher icons (PNGs) and the TV banner. The app name is `CopNRobber`, set with `--app-name`. |

On the first run, the builder makes a signing key, `client-patch/debug.keystore`, and signs the APK with it. The default package ID is `org.cnrreforged.local`, so the patched app installs next to the store version. You can pass `--package com.joydo.minestrikenew` instead. Then you must uninstall the original first, because the patched app is signed with a different key than the Google Play version.

By default, the builder includes code for arm64-v8a, armeabi-v7a and x86 devices. Pass `--abi x86` for a smaller build that runs only on an x86 emulator. The default front URL is `http://10.0.2.2:8080`. This is the address an Android Studio emulator uses to reach your computer.

## Where the server address is patched

The front service URL is the first address the game contacts. The game stores it in two places. You need to change both.

The first is a text string built into the game code: `"https://cnrfps.joydogames.com:80"`. The game sets it in `AccountServiceKit..ctor`, the code that creates `AccountServiceKit`. Unity stores these strings in `global-metadata.dat` (format v24). `patch_metadata.py` rewrites the string's entry in the `stringLiteral` table. A shorter value is written over the old one. A longer value is added to the end of the `stringLiteralData` section. That section grows, so the builder also moves the positions of the later sections in the file header.

The second is a value saved in the game's scene data. `AccountServiceKit` is a Unity component (`MonoBehaviour`). Its public `frontServiceUrl` field is saved in the scene `level1` and in the asset file `e9a9b0856c9901748b2a5ca990cd14ca`. Both are in the OBB. The saved value replaces the one set in code. If you patch only the string in the code, the game still talks to `cnrfps.joydogames.com`. `patch_assets.py` finds the object that holds the string in each Unity asset file (SerializedFile, format 17). A shorter value is written in place. A longer value is added at the end of the file. Only that object's entry in the file's table changes.

Two options change other addresses. `--photon-fallback` replaces `116.62.17.166`. This is the Photon game server address that `ConnectToPhotonRegion` falls back to. `--replace OLD=NEW` replaces any other string in the game code, and the same string in the saved scene data.

## Lobby routing patch

The `local_client` function in [`android_820.py`](../client-patch/profiles/android_820.py) patches `LobbyManager.ConnectToPhotonRegion` in `libil2cpp.so`. The original method sends most regions to Photon Cloud, the public Photon service. The patch makes every region use the Photon address in your server's startCheck response. Global, CN and JP all connect to your server. See [PHOTON.md](PHOTON.md) for the original routing.

## Unity Analytics patch

Unity 2018.2's `libunity.so` has two built-in Analytics and Connect addresses: `https://config.uca.cloud.unity3d.com` and `https://cdp.cloud.unity3d.com/v1/events`. The builder replaces both with `http://127.0.0.1/`, which points back at the device itself. It does this in `local_unity_client` in [`android_820.py`](../client-patch/profiles/android_820.py). The new text is padded with zero bytes to the old length, so nothing else in the file moves. The requests then stay on the device and fail without harm, instead of reaching Unity's servers. Only text changes, not code. The builder checks the hash of the original `libunity.so` for each ABI first.

The client is changed only where it could not reach this server otherwise, or where it would send analytics to Unity. Gameplay and UI stay as shipped. For example, Battle Royale still shows its "Temporary Closure" message, even though the server supports the mode. The builder does not change the source APK, and the patched app does not need root access.

## Java stubs (`client-patch/java/`)

The game is written in C# and calls Java libraries for features such as Facebook, ads and payments. The original APK encrypts these libraries, so the builder leaves them out. Calling a missing Java class would crash the game.

The builder supplies small replacements called stubs from `client-patch/java/`. Each stub has the name the game expects. Most methods do nothing or tell the game a feature is unavailable. To see which calls the game makes, look for the `CnrStub` tag in the Android log. [`StubLog.java`](../client-patch/java/org/cnrreforged/StubLog.java) records each call.

Here is what each stub replaces and what it does now:

| What it was | What it does now | Stub |
|---|---|---|
| Copy to clipboard | Still works. It copies text to the device's real clipboard. | [`CopyStringForm.java`](../client-patch/java/com/example/copystring/CopyStringForm.java) |
| A time check that compares the device clock to a trusted clock | Always trusts the device clock. | [`UnbiasedTime.java`](../client-patch/java/com/vasilij/unbiasedtime/UnbiasedTime.java) |
| The anti-cheat speed hack check, which reads the system timer | Still works. It returns the real system timer. | [`ACTkAndroidRoutines.java`](../client-patch/java/net/codestage/actk/androidnative/ACTkAndroidRoutines.java) |
| WeChat Pay | Tells the game WeChat Pay is not supported and does nothing. This class was only used for WeChat Pay. It was never the screen that starts the app. | [`MainActivity.java`](../client-patch/java/com/joydo/minestrikenew/MainActivity.java) |
| Facebook (SDK 7.9.0) | Does nothing. When the game starts Facebook, the stub tells it the player is not logged in. | [`FB.java`](../client-patch/java/com/facebook/unity/FB.java) |
| Google ads (plugin 3.13.1) | Does nothing. Banners, full-screen ads and reward videos never load. | [`com/google/unity/ads/`](../client-patch/java/com/google/unity/ads/) |
| Google AdMob setup | Does nothing. It only exists so the game's ad setup does not crash. | [`MobileAds.java`](../client-patch/java/com/google/android/gms/ads/MobileAds.java), [`AdRequest.java`](../client-patch/java/com/google/android/gms/ads/AdRequest.java), [`AdSize.java`](../client-patch/java/com/google/android/gms/ads/AdSize.java) |
| Heyzap ads | Does nothing and reports that ads are not available. | [`UnityHelper.java`](../client-patch/java/com/heyzap/sdk/extensions/unity3d/UnityHelper.java), [`HeyzapAds.java`](../client-patch/java/com/heyzap/sdk/ads/HeyzapAds.java) |
| ironSource ads | Does nothing. | [`AndroidBridge.java`](../client-patch/java/com/ironsource/unity/androidbridge/AndroidBridge.java) |
| AppLovin ads | Does nothing. | [`AppLovinFacade.java`](../client-patch/java/com/applovin/sdk/unity/AppLovinFacade.java) |
| Google Play, Amazon and Samsung in-app purchases | Returns nothing, so the game finds no store to buy from. | [`GooglePlayPurchasing.java`](../client-patch/java/com/unity/purchasing/googleplay/GooglePlayPurchasing.java), [`AmazonPurchasing.java`](../client-patch/java/com/unity/purchasing/amazon/AmazonPurchasing.java), [`SamsungPurchasing.java`](../client-patch/java/com/unity/purchasing/samsung/SamsungPurchasing.java) |
| Unity's payment channel service | Does nothing. | [`com/unity/channel/sdk/`](../client-patch/java/com/unity/channel/sdk/) |
| CloudMoolah payments | Tells the game it is not available. | [`PaymentActivity.java`](../client-patch/java/com/cm/androidforunity/PaymentActivity.java) |
| AliPay | Tells the game it is not supported. | [`PayDemoActivity.java`](../client-patch/java/com/joydo/minestrikenew/PayDemoActivity.java) |

The original app started from `UnityPlayerNativeActivity`. The patched app starts from Unity's standard `UnityPlayerActivity` instead.
