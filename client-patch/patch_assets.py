"""Replace the front service URL in the Unity scenes and assets inside the OBB."""
from __future__ import annotations

import argparse
import pathlib
import struct
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
OBB_NAME = "main.129.com.joydo.minestrikenew.obb"
DEFAULT_IN = ROOT / "game/8.2.0/xapk/Android/obb/com.joydo.minestrikenew" / OBB_NAME
DEFAULT_OUT = ROOT / "client-patch/output" / OBB_NAME
FRONT_URL = "https://cnrfps.joydogames.com:80"


def pad4(n: int) -> int:
    return (-n) % 4


def find_object(data: bytes, rel: int) -> int:
    meta_size, _, _, _ = struct.unpack_from(">IIII", data, 0)
    hits = []
    for i in range(20, 20 + meta_size - 8, 4):
        bs, sz = struct.unpack_from("<II", data, i)
        if not (bs <= rel < bs + sz and bs % 8 == 0 and 0 < sz < (64 << 20)):
            continue
        def entry_ok(k: int) -> bool:
            path_id, ebs, esz, tid = struct.unpack_from("<qIIi", data, k - 8)
            return path_id != 0 and ebs % 8 == 0 and 0 <= tid < 100000 and (k == i or ebs >= bs + sz or ebs + esz <= bs)
        if entry_ok(i) and any(28 <= k and k + 12 <= 20 + meta_size and entry_ok(k) for k in (i - 20, i + 20)):
            hits.append(i)
    if len(hits) != 1:
        raise ValueError(f"object table entry for offset {rel:#x} not unique: {hits}")
    return hits[0]


def patch_serialized(data: bytes, old: bytes, new: bytes) -> tuple[bytes, int]:
    meta_size, file_size, version, data_off = struct.unpack_from(">IIII", data, 0)
    if not (9 <= version < 22) or data[16] != 0:
        raise ValueError(f"unsupported SerializedFile version {version} / big-endian data")
    buf = bytearray(data)
    needle = struct.pack("<I", len(old)) + old
    count = 0
    start = data_off
    while True:
        pos = bytes(buf).find(needle, start)
        if pos < 0:
            break
        if (pos - data_off) % 4:
            start = pos + 1
            continue
        entry = find_object(bytes(buf), pos - data_off)
        bs, sz = struct.unpack_from("<II", buf, entry)
        obj = bytes(buf[data_off + bs: data_off + bs + sz])
        p = pos - data_off - bs
        tail = p + 4 + len(old) + pad4(len(old))
        new_obj = obj[:p] + struct.pack("<I", len(new)) + new + b"\0" * pad4(len(new)) + obj[tail:]
        if len(new_obj) <= sz:
            buf[data_off + bs: data_off + bs + sz] = new_obj + b"\0" * (sz - len(new_obj))
            struct.pack_into("<II", buf, entry, bs, len(new_obj))
            start = data_off + bs + len(new_obj)
        else:
            buf += b"\0" * ((-len(buf)) % 8)
            nbs = len(buf) - data_off
            buf += new_obj
            buf[data_off + bs: data_off + bs + sz] = b"\0" * sz
            struct.pack_into("<II", buf, entry, nbs, len(new_obj))
            struct.pack_into(">I", buf, 4, len(buf))
            start = data_off
        count += 1
    return bytes(buf), count


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", type=pathlib.Path, default=DEFAULT_IN, help="original OBB")
    ap.add_argument("--output", type=pathlib.Path, default=DEFAULT_OUT)
    ap.add_argument("--front-url", default="http://10.0.2.2:8080")
    ap.add_argument("--replace", action="append", default=[], metavar="OLD=NEW")
    ap.add_argument("--scan", metavar="TEXT", help="list entries containing TEXT and exit")
    args = ap.parse_args()

    src = zipfile.ZipFile(args.input)
    if args.scan:
        t = args.scan.encode()
        for info in src.infolist():
            d = src.read(info)
            if t in d:
                print(f"{info.filename}: {d.count(t)}x")
        return

    pairs = [(FRONT_URL.encode(), args.front_url.rstrip("/").encode())]
    for item in args.replace:
        old, sep, new = item.partition("=")
        if not sep:
            raise SystemExit(f"--replace needs OLD=NEW, got {item!r}")
        pairs.append((old.encode(), new.encode()))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with zipfile.ZipFile(args.output, "w") as out:
        for info in src.infolist():
            data = src.read(info)
            if info.filename.startswith("assets/bin/Data/") and data[8:12] == b"\0\0\0\x11":
                for old, new in pairs:
                    if old in data:
                        data, n = patch_serialized(data, old, new)
                        if n:
                            print(f"{info.filename}: {old.decode()!r} -> {new.decode()!r} ({n}x)")
                            total += n
            zi = zipfile.ZipInfo(info.filename, info.date_time)
            zi.external_attr = info.external_attr
            out.writestr(zi, data, info.compress_type)
    if not total:
        raise SystemExit("nothing replaced")
    chk = zipfile.ZipFile(args.output)
    left = [n for n in chk.namelist() if n.startswith("assets/bin/Data/") and any(o in chk.read(n) for o, _ in pairs)]
    if left:
        raise SystemExit(f"old string still present in {left}")
    print(f"{total} replacement(s); wrote {args.output}")


if __name__ == "__main__":
    main()
