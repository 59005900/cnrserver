"""Replace string literals in Unity 2018.2 IL2CPP metadata (version 24)."""
from __future__ import annotations

import argparse
import pathlib
import re
import struct
import sys

SANITY = 0xFAB11BAF
ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_IN = ROOT / "game/8.2.0/apk/assets/bin/Data/Managed/Metadata/global-metadata.dat"
DEFAULT_OUT = ROOT / "client-patch/output/global-metadata.dat"

FRONT_URL = "https://cnrfps.joydogames.com:80"
PHOTON_FALLBACK = "116.62.17.166"


class Metadata:
    def __init__(self, data: bytes):
        self.buf = bytearray(data)
        sanity, self.version = struct.unpack_from("<Ii", self.buf, 0)
        if sanity != SANITY:
            raise SystemExit(f"not a global-metadata.dat (sanity {sanity:#x})")
        if self.version != 24:
            print(f"warning: metadata version {self.version}, this tool was written for 24", file=sys.stderr)
        self.header_size = struct.unpack_from("<i", self.buf, 8)[0]
        self.npairs = (self.header_size - 8) // 8

    def pair(self, i: int) -> tuple[int, int]:
        return struct.unpack_from("<ii", self.buf, 8 + 8 * i)

    def set_pair(self, i: int, off: int, size: int) -> None:
        struct.pack_into("<ii", self.buf, 8 + 8 * i, off, size)

    @property
    def literal_count(self) -> int:
        return self.pair(0)[1] // 8

    def literal(self, idx: int) -> tuple[int, int]:
        return struct.unpack_from("<Ii", self.buf, self.pair(0)[0] + 8 * idx)

    def set_literal(self, idx: int, length: int, data_index: int) -> None:
        struct.pack_into("<Ii", self.buf, self.pair(0)[0] + 8 * idx, length, data_index)

    def literal_bytes(self, idx: int) -> bytes:
        length, di = self.literal(idx)
        start = self.pair(1)[0] + di
        return bytes(self.buf[start:start + length])

    def literals(self) -> list[str]:
        return [self.literal_bytes(i).decode("utf-8", "replace") for i in range(self.literal_count)]

    def grow_literal_data(self, payload: bytes) -> int:
        data_off, data_size = self.pair(1)
        pad = (-len(payload)) % 4
        insert_at = data_off + data_size
        self.buf[insert_at:insert_at] = payload + b"\0" * pad
        delta = len(payload) + pad
        for i in range(self.npairs):
            off, size = self.pair(i)
            if i == 1:
                self.set_pair(i, off, size + delta)
            elif off >= insert_at:
                self.set_pair(i, off + delta, size)
        return data_size

    def replace(self, idx: int, new: bytes) -> str:
        length, di = self.literal(idx)
        if len(new) <= length:
            start = self.pair(1)[0] + di
            self.buf[start:start + length] = new + b"\0" * (length - len(new))
            self.set_literal(idx, len(new), di)
            return "in place"
        self.set_literal(idx, len(new), self.grow_literal_data(new))
        return "appended"


def check_overlaps(md: Metadata) -> None:
    spans = sorted((di, di + ln) for ln, di in (md.literal(i) for i in range(md.literal_count)) if ln)
    for (a0, a1), (b0, b1) in zip(spans, spans[1:]):
        if b0 < a1:
            raise SystemExit(f"literal data overlaps at {b0:#x}; in-place rewrite is unsafe")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", type=pathlib.Path, default=DEFAULT_IN)
    ap.add_argument("--output", type=pathlib.Path, default=DEFAULT_OUT)
    ap.add_argument("--front-url", default="http://10.0.2.2:8080",
                    help=f"replaces {FRONT_URL!r} (default: the host PC as seen from the Android emulator)")
    ap.add_argument("--photon-fallback", metavar="HOST",
                    help=f"replaces the hard-coded Photon master fallback {PHOTON_FALLBACK!r}")
    ap.add_argument("--replace", action="append", default=[], metavar="OLD=NEW",
                    help="replace every literal exactly equal to OLD (repeatable)")
    ap.add_argument("--list", metavar="REGEX", help="print literals matching REGEX and exit")
    args = ap.parse_args()

    raw = args.input.read_bytes()
    md = Metadata(raw)
    if args.list:
        rx = re.compile(args.list)
        for i, s in enumerate(md.literals()):
            if rx.search(s):
                print(f"{i:6d} {s!r}")
        return

    pairs: list[tuple[str, str]] = []
    if args.front_url:
        pairs.append((FRONT_URL, args.front_url.rstrip("/")))
    if args.photon_fallback:
        pairs.append((PHOTON_FALLBACK, args.photon_fallback))
    for item in args.replace:
        old, sep, new = item.partition("=")
        if not sep:
            raise SystemExit(f"--replace needs OLD=NEW, got {item!r}")
        pairs.append((old, new))

    check_overlaps(md)
    before = md.literals()
    index: dict[str, list[int]] = {}
    for i, s in enumerate(before):
        index.setdefault(s, []).append(i)

    expected = list(before)
    for old, new in pairs:
        hits = index.get(old, [])
        if not hits:
            raise SystemExit(f"literal not found: {old!r}")
        for i in hits:
            how = md.replace(i, new.encode("utf-8"))
            expected[i] = new
            print(f"literal {i}: {old!r} -> {new!r} ({how})")

    out = Metadata(bytes(md.buf))
    after = out.literals()
    bad = [i for i, (a, b) in enumerate(zip(after, expected)) if a != b]
    if len(after) != len(expected) or bad:
        raise SystemExit(f"verification failed at literals {bad[:10]}")
    for i in range(out.npairs - 1):
        off, size = out.pair(i)
        nxt = out.pair(i + 1)[0]
        if size and nxt and off + size > nxt:
            raise SystemExit(f"section {i} overlaps section {i + 1} after patching")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(out.buf)
    print(f"verified {len(after)} literals, wrote {args.output} ({len(out.buf)} bytes, was {len(raw)})")


if __name__ == "__main__":
    main()
