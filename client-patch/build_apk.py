"""Build and sign a Cops N Robbers 8.2.0 APK for your server."""
from __future__ import annotations

import argparse
import hashlib
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tomllib
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
HERE = ROOT / "client-patch"
GAME = ROOT / "game"
ORIG_APK = GAME / "8.2.0/xapk/com.joydo.minestrikenew.apk"
ORIG_OBB = GAME / "8.2.0/xapk/Android/obb/com.joydo.minestrikenew/main.129.com.joydo.minestrikenew.obb"
OUT = HERE / "output"
CONFIG = HERE / "client-tools.toml"
UNITY_JAR = "Variations/il2cpp/Release/Classes/classes.jar"

ABIS = ("arm64-v8a", "armeabi-v7a", "x86")
METADATA = "assets/bin/Data/Managed/Metadata/global-metadata.dat"
KEY_ALIAS, KEY_PASS = "cnr-reforged", "cnr-reforged"
DEFAULT_PACKAGE = "org.cnrreforged.local"

LIB_HASHES = {
    "x86": "7d6b952588efd2a74056ce4dd88295c18b91e6f2c2830cd3bab12659c64cff61",
    "arm64-v8a": "999431ecad97ef1e60bfb463de763cbad41214f2e5c6c1e4dabd37436875b4c2",
    "armeabi-v7a": "ea34fc43fd61de94978f86dc26c43f9b09783ef7a2d17e9ea1872709775237b8",
}
UNITY_LIB_HASHES = {
    "x86": "8ba2668eaad6dea83991da8c01c36d408311f97c3deeef2b7eabdb3a0392ee61",
    "arm64-v8a": "d0ecf2c665618fa964810a303bb398144b1a3a45ce5dee6a57cf28dad79620ec",
    "armeabi-v7a": "106d352ee7fcf25280d5d221e5c66e17ac1672fabae0e9d512dc2226398b135e",
}
LOCAL_ROUTING = {
    "x86": (0x639DAB, "0f853c010000", "909090909090"),
    "arm64-v8a": (0x10A2E14, "01090054", "1f2003d5"),
    "armeabi-v7a": (0x68D3F4, "5b00001a", "00f020e3"),
}
UNITY_ANALYTICS_URLS = (
    b"https://config.uca.cloud.unity3d.com",
    b"https://cdp.cloud.unity3d.com/v1/events",
)


def local_client(abi: str, original: bytes) -> bytes:
    if hashlib.sha256(original).hexdigest() != LIB_HASHES[abi]:
        raise ValueError(f"{abi}: unexpected libil2cpp.so, expected the original 8.2.0 library")
    data = bytearray(original)
    for patches in (LOCAL_ROUTING,):
        offset, before, after = patches[abi]
        expected, change = bytes.fromhex(before), bytes.fromhex(after)
        if len(change) != len(expected) or data[offset:offset + len(expected)] != expected:
            raise ValueError(f"{abi}: instruction mismatch at {offset:#x}")
        data[offset:offset + len(expected)] = change
    return bytes(data)


def local_unity_client(abi: str, original: bytes) -> bytes:
    if hashlib.sha256(original).hexdigest() != UNITY_LIB_HASHES[abi]:
        raise ValueError(f"{abi}: unexpected libunity.so, expected the original 8.2.0 library")
    data = bytearray(original)
    for old in UNITY_ANALYTICS_URLS:
        idx = data.find(old)
        if idx < 0:
            raise ValueError(f"{abi}: Unity Analytics URL not found in libunity.so: {old!r}")
        if data.find(old, idx + 1) >= 0:
            raise ValueError(f"{abi}: Unity Analytics URL appears more than once in libunity.so: {old!r}")
        # Pad the loopback URL to preserve binary offsets.
        replacement = b"http://127.0.0.1/" + b"\0" * (len(old) - len(b"http://127.0.0.1/"))
        data[idx:idx + len(old)] = replacement
    return bytes(data)


def executable(name: str) -> str:
    if os.name != "nt":
        return name
    return name + (".bat" if name in {"d8", "apksigner"} else ".exe")


def find_tools():
    try:
        config = tomllib.loads(CONFIG.read_text(encoding="utf-8-sig")) if CONFIG.exists() else {}
    except (OSError, ValueError) as error:
        raise SystemExit(f"{CONFIG}: {error}") from error

    def locate(key, candidates, required):
        if key in config:
            if not isinstance(config[key], str) or not config[key]:
                raise SystemExit(f"Expected a directory for {key} in {CONFIG}")
            candidates = [ROOT / pathlib.Path(config[key]).expanduser()]
        for directory in candidates:
            if directory and all((directory / item).exists() for item in required):
                return directory.resolve()
        raise SystemExit(f"Cannot find {key} containing {', '.join(required)}. Check {key} in {CONFIG}")

    home = pathlib.Path.home()
    tools = pathlib.Path(os.environ.get("CNR_TOOLS", HERE / "tools")).expanduser()
    programs = pathlib.Path(os.environ.get("ProgramFiles", "C:/Program Files"))
    javac = shutil.which("javac")
    jdks = [pathlib.Path(os.environ["JAVA_HOME"])] if os.environ.get("JAVA_HOME") else []
    jdks.extend(sorted((tools / "jdk").glob("*"), reverse=True))
    if javac:
        jdks.append(pathlib.Path(javac).resolve().parent.parent)
    if os.name == "nt":
        jdks.extend([programs / "Android/Android Studio/jbr", *programs.glob("Eclipse Adoptium/jdk-*"),
                     *programs.glob("Java/jdk-*")])
    elif sys.platform == "darwin":
        jdks.extend(pathlib.Path("/Library/Java/JavaVirtualMachines").glob("*/Contents/Home"))
        jdks.append(pathlib.Path("/Applications/Android Studio.app/Contents/jbr/Contents/Home"))
    else:
        jdks.extend(pathlib.Path("/usr/lib/jvm").glob("*"))
    jdk = locate("jdk", jdks, ["bin/" + executable(name) for name in ("javac", "keytool")])

    sdks = [pathlib.Path(os.environ[k]) for k in ("ANDROID_HOME", "ANDROID_SDK_ROOT") if os.environ.get(k)]
    local = pathlib.Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
    sdks.extend([tools / "android/sdk", local / "Android/Sdk", home / "Library/Android/sdk", home / "Android/Sdk"])
    sdk = locate("android_sdk", sdks, ["platforms/android-28/android.jar", "build-tools"])

    players = [HERE / "AndroidPlayer", tools / "android/unity-2018.2.0f2/AndroidPlayer"]
    for hub in (programs / "Unity/Hub/Editor", pathlib.Path("/Applications/Unity/Hub/Editor"), home / "Unity/Hub/Editor"):
        editor = hub / "2018.2.0f2"
        for data in ("Editor/Data", "Unity.app/Contents"):
            players.append(editor / data / "PlaybackEngines/AndroidPlayer")
    return jdk, sdk, locate("unity_player", players, [UNITY_JAR, "Apk/res"])


def build_tools(sdk: pathlib.Path) -> pathlib.Path:
    versions = sorted((sdk / "build-tools").glob("*"), key=lambda p: [int(x) if x.isdigit() else 0 for x in re.split(r"[.-]", p.name)])
    for version in reversed(versions):
        if all((version / executable(name)).is_file() for name in ("d8", "aapt2", "zipalign", "apksigner")):
            return version
    raise SystemExit(f"No complete Android Build-Tools installation under {sdk}")


def run(cmd: list, env: dict | None = None) -> None:
    cmd = [str(c) for c in cmd]
    print("  $", " ".join(pathlib.Path(cmd[0]).name if i == 0 else c for i, c in enumerate(cmd))[:200])
    subprocess.run(cmd, check=True, env=env)


def obb_build_id(obb: pathlib.Path) -> str:
    rx = re.compile(r"^assets/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$")
    with zipfile.ZipFile(obb) as z:
        for n in z.namelist():
            m = rx.match(n)
            if m:
                return m.group(1)
    raise SystemExit(f"no assets/<build-id> marker in {obb}")


def prepare_res(build: pathlib.Path, orig: zipfile.ZipFile, player: pathlib.Path, app_name: str) -> pathlib.Path:
    res = build / "res"
    shutil.rmtree(res, ignore_errors=True)
    tmpl = player / "Apk/res"
    for sub in ("values", "values-v21", "mipmap-anydpi-v26"):
        shutil.copytree(tmpl / sub, res / sub)
    (res / "values/strings.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n<resources>\n    <string name="app_name">%s</string>\n</resources>\n' % app_name,
        encoding="utf-8")
    rx = re.compile(r"^res/(mipmap-[a-z]+dpi)-v4/(app_icon|app_icon_round|ic_launcher_background|ic_launcher_foreground)\.png$|^res/(drawable-xhdpi)-v4/(app_banner)\.png$")
    for n in orig.namelist():
        m = rx.match(n)
        if m:
            d = res / (m.group(1) or m.group(3))
            d.mkdir(parents=True, exist_ok=True)
            (d / ((m.group(2) or m.group(4)) + ".png")).write_bytes(orig.read(n))
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xapk", type=pathlib.Path, help="original XAPK to extract into game/8.2.0 before building")
    ap.add_argument("--front-url", default="http://10.0.2.2:8080")
    ap.add_argument("--photon-fallback", metavar="HOST")
    ap.add_argument("--replace", action="append", default=[], metavar="OLD=NEW")
    ap.add_argument("--abi", action="append", choices=ABIS, help="keep only these ABIs (repeatable; default all)")
    ap.add_argument("--app-name", default="CopNRobber")
    ap.add_argument("--package", default=DEFAULT_PACKAGE,
                    help="Android package ID; also changes the OBB folder/file name the game looks for")
    ap.add_argument("--output", type=pathlib.Path)
    args = ap.parse_args()
    abis = args.abi or list(ABIS)

    jdk, sdk, player = find_tools()
    bt = build_tools(sdk)
    if args.xapk:
        run([sys.executable, "-I", ROOT / "scripts/extract_8_2_0.py", args.xapk])
    for p in (ORIG_APK, ORIG_OBB):
        if not p.exists():
            hint = "" if args.xapk else " (pass --xapk path/to/cops_n_robbers_8.2.0.xapk)"
            raise SystemExit(f"missing {p}{hint}")
    android_jar = sdk / "platforms/android-28/android.jar"
    unity_jar = player / UNITY_JAR
    env = dict(os.environ, JAVA_HOME=str(jdk), PATH=str(jdk / "bin") + os.pathsep + os.environ.get("PATH", ""))
    build = OUT / "build"
    shutil.rmtree(build, ignore_errors=True)
    build.mkdir(parents=True)

    print("[1/7] patch global-metadata.dat")
    meta = build / "global-metadata.dat"
    cmd = [sys.executable, "-I", HERE / "patch_metadata.py", "--output", meta, "--front-url", args.front_url]
    if args.photon_fallback:
        cmd += ["--photon-fallback", args.photon_fallback]
    for r in args.replace:
        cmd += ["--replace", r]
    run(cmd)
    obb_out = OUT / f"main.129.{args.package}.obb"
    cmd = [sys.executable, "-I", HERE / "patch_assets.py", "--front-url", args.front_url, "--output", obb_out]
    for r in args.replace:
        cmd += ["--replace", r]
    run(cmd)

    print("[2/7] compile Java stubs")
    srcs = sorted(str(p) for p in (HERE / "java").rglob("*.java"))
    (build / "sources.txt").write_text("\n".join('"%s"' % s.replace("\\", "/") for s in srcs), encoding="utf-8")
    classes = build / "classes"
    run([jdk / "bin" / executable("javac"), "--release", "8", "-nowarn", "-Xlint:-options", "-encoding", "UTF-8",
         "-cp", os.pathsep.join([str(android_jar), str(unity_jar)]), "-d", classes, "@" + str(build / "sources.txt")], env)

    print("[3/7] dex (stubs + Unity classes.jar)")
    dex = build / "dex"
    dex.mkdir()
    class_files = [str(p) for p in classes.rglob("*.class")]
    (build / "d8-inputs.txt").write_text("\n".join(class_files + [str(unity_jar)]), encoding="utf-8")
    run([bt / executable("d8"), "--release", "--min-api", "16", "--lib", android_jar, "--output", dex, "@" + str(build / "d8-inputs.txt")], env)

    print("[4/7] resources + manifest (aapt2)")
    orig = zipfile.ZipFile(ORIG_APK)
    res = prepare_res(build, orig, player, args.app_name)
    build_id = obb_build_id(ORIG_OBB)
    manifest = (HERE / "AndroidManifest.xml.in").read_text(encoding="utf-8")
    for k, v in {"PACKAGE": args.package, "VERSION_CODE": "129", "VERSION_NAME": "8.2.0", "BUILD_ID": build_id}.items():
        manifest = manifest.replace("${%s}" % k, v)
    (build / "AndroidManifest.xml").write_text(manifest, encoding="utf-8")
    run([bt / executable("aapt2"), "compile", "--dir", res, "-o", build / "res.zip"])
    base = build / "base.apk"
    run([bt / executable("aapt2"), "link", "-I", android_jar, "--manifest", build / "AndroidManifest.xml",
         "--min-sdk-version", "16", "--target-sdk-version", "28", "-o", base, build / "res.zip"])

    print("[5/7] assemble")
    unsigned = build / "unsigned.apk"
    with zipfile.ZipFile(unsigned, "w") as out:
        with zipfile.ZipFile(base) as b:
            for i in b.infolist():
                comp = zipfile.ZIP_STORED if i.filename == "resources.arsc" else zipfile.ZIP_DEFLATED
                out.writestr(zipfile.ZipInfo(i.filename, (1980, 1, 1, 0, 0, 0)), b.read(i), comp)
        out.write(dex / "classes.dex", "classes.dex", zipfile.ZIP_DEFLATED)
        n_assets = 0
        for i in orig.infolist():
            name = i.filename
            if name.startswith("lib/"):
                if name.split("/")[1] not in abis:
                    continue
            elif not name.startswith("assets/") or name.startswith("assets/libjiagu") or name.endswith("/"):
                continue
            data = meta.read_bytes() if name == METADATA else orig.read(i)
            if name.startswith("lib/"):
                abi = name.split("/")[1]
                if name.endswith("/libil2cpp.so"):
                    data = local_client(abi, data)
                elif name.endswith("/libunity.so"):
                    data = local_unity_client(abi, data)
            out.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), data, zipfile.ZIP_STORED)
            n_assets += 1
        print(f"  {n_assets} original files (ABIs: {', '.join(abis)})")

    print("[6/7] zipalign")
    aligned = build / "aligned.apk"
    run([bt / executable("zipalign"), "-f", "-p", "4", unsigned, aligned])

    print("[7/7] sign")
    ks = HERE / "debug.keystore"
    if not ks.exists():
        run([jdk / "bin" / executable("keytool"), "-genkeypair", "-keystore", ks, "-storepass", KEY_PASS, "-keypass", KEY_PASS,
             "-alias", KEY_ALIAS, "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
             "-dname", "CN=cnrserver (unofficial)"], env)
    final = args.output or OUT / ("cnrserver-8.2.0%s.apk" % ("" if len(abis) == len(ABIS) else "-" + "-".join(abis)))
    run([bt / executable("apksigner"), "sign", "--ks", ks, "--ks-pass", "pass:" + KEY_PASS, "--ks-key-alias", KEY_ALIAS,
         "--out", final, aligned], env)
    run([bt / executable("apksigner"), "verify", final], env)
    print(f"done: {final} ({final.stat().st_size // (1 << 20)} MiB), OBB {obb_out.name}, unity.build-id {build_id}")


if __name__ == "__main__":
    main()
