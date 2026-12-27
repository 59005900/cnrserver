from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "server"), str(HERE)]

from cnrserver.versions import DEFAULT_VERSION, list_versions, load_version
from profiles import android_820

RECIPES = {
    ("8.2.0", "android-820"): android_820,
}


def main() -> None:
    selector = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    selector.add_argument("--version", metavar="VERSION", help=f"client version (default: {DEFAULT_VERSION})")
    selector.add_argument("--list-versions", action="store_true", help="list available APK builders and exit")
    selected, _ = selector.parse_known_args()
    try:
        if selected.list_versions:
            for version in list_versions():
                if (version.id, version.patch_profile) in RECIPES:
                    print(version.id, version.patch_profile, version.status)
            return
        version = load_version(selected.version)
    except (ValueError, OSError) as error:
        selector.error(str(error))
    recipe = RECIPES.get((version.id, version.patch_profile))
    if recipe is None:
        selector.error(f"no APK builder for {version.id} (profile {version.patch_profile})")

    parser = argparse.ArgumentParser(parents=[selector], allow_abbrev=False,
                                     description=f"Build and sign a Cops N Robbers {version.id} APK for your server.")
    recipe.add_arguments(parser)
    parser.set_defaults(version=version.id)
    recipe.build(parser.parse_args())


if __name__ == "__main__":
    main()
