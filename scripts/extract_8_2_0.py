import pathlib
import sys
import zipfile

APK = "com.joydo.minestrikenew.apk"
OBB = "Android/obb/com.joydo.minestrikenew/main.129.com.joydo.minestrikenew.obb"


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python -I scripts/extract_8_2_0.py PATH_TO_XAPK")
    xapk = pathlib.Path(sys.argv[1])
    root = pathlib.Path(__file__).resolve().parent.parent / "game" / "8.2.0"
    for sub, src in (("xapk", xapk), ("apk", root / "xapk" / APK), ("obb", root / "xapk" / OBB)):
        dest = root / sub
        dest.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(src) as z:
            z.extractall(dest)
        print(f"{src.name} -> {dest}")


if __name__ == "__main__":
    main()
