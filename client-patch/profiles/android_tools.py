from __future__ import annotations

import os
import pathlib
import re
import shutil
import subprocess
import sys
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[2]
HERE = ROOT / "client-patch"
CONFIG = HERE / "client-tools.toml"
UNITY_JAR = "Variations/il2cpp/Release/Classes/classes.jar"
KEY_ALIAS, KEY_PASS = "cnr-reforged", "cnr-reforged"
METADATA = "assets/bin/Data/Managed/Metadata/global-metadata.dat"


def executable(name: str) -> str:
    if os.name != "nt":
        return name
    return name + (".bat" if name in {"d8", "apksigner"} else ".exe")


def find_tools(*, unity=True):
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
    sdk = locate("android_sdk", sdks, ["platforms/android-28/android.jar", "build-tools"] if unity else ["build-tools"])

    if not unity:
        return jdk, sdk, None

    players = [HERE / "AndroidPlayer", tools / "android/unity-2018.2.0f2/AndroidPlayer"]
    for hub in (programs / "Unity/Hub/Editor", pathlib.Path("/Applications/Unity/Hub/Editor"), home / "Unity/Hub/Editor"):
        editor = hub / "2018.2.0f2"
        for data in ("Editor/Data", "Unity.app/Contents"):
            players.append(editor / data / "PlaybackEngines/AndroidPlayer")
    return jdk, sdk, locate("unity_player", players, [UNITY_JAR, "Apk/res"])


def build_tools(sdk: pathlib.Path, *, unity=True) -> pathlib.Path:
    versions = sorted((sdk / "build-tools").glob("*"), key=lambda p: [int(x) if x.isdigit() else 0 for x in re.split(r"[.-]", p.name)])
    required = ("d8", "aapt2", "zipalign", "apksigner") if unity else ("zipalign", "apksigner")
    for version in reversed(versions):
        if all((version / executable(name)).is_file() for name in required):
            return version
    raise SystemExit(f"No complete Android Build-Tools installation under {sdk}")


def run(cmd: list, env: dict | None = None) -> None:
    cmd = [str(c) for c in cmd]
    print("  $", " ".join(pathlib.Path(cmd[0]).name if i == 0 else c for i, c in enumerate(cmd))[:200])
    subprocess.run(cmd, check=True, env=env)


def sign_apk(jdk, bt, unsigned, final, env):
    aligned = unsigned.with_name("aligned.apk")
    run([bt / executable("zipalign"), "-f", "-p", "4", unsigned, aligned])

    ks = HERE / "debug.keystore"
    if not ks.exists():
        run([jdk / "bin" / executable("keytool"), "-genkeypair", "-keystore", ks, "-storepass", KEY_PASS, "-keypass", KEY_PASS,
             "-alias", KEY_ALIAS, "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
             "-dname", "CN=cnrserver (unofficial)"], env)
    run([bt / executable("apksigner"), "sign", "--ks", ks, "--ks-pass", "pass:" + KEY_PASS, "--ks-key-alias", KEY_ALIAS,
         "--out", final, aligned], env)
    run([bt / executable("apksigner"), "verify", final], env)
