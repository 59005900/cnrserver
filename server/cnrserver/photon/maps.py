from __future__ import annotations

import gzip
import io
import logging
import math
import struct
from functools import lru_cache
from pathlib import Path
from zipfile import ZipFile

from . import blockshapes

log = logging.getLogger("photon.maps")

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_MAP_ZIP = ROOT / "game/8.2.0/obb/assets/ConfigData/map.zip"
PLAYER_RADIUS, PLAYER_HEIGHT, SKIN, STEP = 0.42, 1.2, 0.08, 0.3
SOLO_BIRTH, TEAM_A_BIRTH, TEAM_B_BIRTH, MONSTER_POINT, SUPPLY_POINT = 0x8003, 0x8001, 0x8002, 0x800E, 0x800F


def _nbt(data: bytes):
    r = io.BytesIO(data)

    def rd(fmt):
        return struct.unpack(fmt, r.read(struct.calcsize(fmt)))[0]

    def name():
        return r.read(rd(">H")).decode("utf-8", "replace")

    def payload(tag):
        if tag == 1:
            return rd(">b")
        if tag == 2:
            return rd(">h")
        if tag == 3:
            return rd(">i")
        if tag == 4:
            return rd(">q")
        if tag == 5:
            return rd(">f")
        if tag == 6:
            return rd(">d")
        if tag == 7:
            return r.read(rd(">i"))
        if tag == 8:
            return name()
        if tag == 9:
            inner, n = rd(">b"), rd(">i")
            return [payload(inner) for _ in range(n)]
        if tag == 10:
            out = {}
            while (t := rd(">b")) != 0:
                key = name()
                out[key] = payload(t)
            return out
        if tag == 11:
            return [rd(">i") for _ in range(rd(">i"))]
        if tag == 12:
            return [rd(">q") for _ in range(rd(">i"))]
        raise ValueError(f"bad NBT tag {tag}")

    tag = rd(">b")
    name()
    return payload(tag)


def _seg_box_d2(x0: float, z0: float, dx: float, dz: float, ax: float, az: float, bx: float, bz: float) -> float:
    t0, t1 = 0.0, 1.0
    for p0, d, lo, hi in ((x0, dx, ax, bx), (z0, dz, az, bz)):
        if abs(d) < 1e-12:
            if p0 < lo or p0 > hi:
                t0, t1 = 1.0, 0.0
                break
        else:
            u, v = (lo - p0) / d, (hi - p0) / d
            if u > v:
                u, v = v, u
            t0, t1 = max(t0, u), min(t1, v)
            if t0 > t1:
                break
    if t0 <= t1:
        return 0.0
    def box_d2(x: float, z: float) -> float:
        ex = max(ax - x, 0.0, x - bx)
        ez = max(az - z, 0.0, z - bz)
        return ex * ex + ez * ez
    best = min(box_d2(x0, z0), box_d2(x0 + dx, z0 + dz))
    ll = dx * dx + dz * dz
    if ll > 1e-12:
        for cx, cz in ((ax, az), (ax, bz), (bx, az), (bx, bz)):
            t = max(0.0, min(1.0, ((cx - x0) * dx + (cz - z0) * dz) / ll))
            ex, ez = x0 + dx * t - cx, z0 + dz * t - cz
            best = min(best, ex * ex + ez * ez)
    return best


def _r(v: float) -> int:
    return math.floor(v + 0.5)


class VoxelMap:
    def __init__(self, chunks: dict[str, bytes]):
        self.solid: set[tuple[int, int, int]] = set()
        self.spans: dict[tuple[int, int, int], tuple[float, float]] = {}
        self.markers: dict[int, list[tuple[int, int, int]]] = {}
        for key, arr in chunks.items():
            cx, cy, cz = (int(v) for v in key.split("_"))
            for y in range(16):
                for x in range(16):
                    base = (y * 18 + x + 1) * 18 + 1
                    for z in range(16):
                        o = (base + z) * 4
                        block = arr[o] | arr[o + 1] << 8
                        if not block:
                            continue
                        p = (cx * 16 + x, cy * 16 + y, cz * 16 + z)
                        if block & 0x8000:
                            self.markers.setdefault(block, []).append(p)
                            continue
                        span = blockshapes.span(block, arr[o + 3])
                        if span is None:
                            continue
                        self.solid.add(p)
                        if span != blockshapes.FULL:
                            self.spans[p] = span
        for pts in self.markers.values():
            pts.sort()
        self._build_columns()

    def points(self, block: int) -> list[tuple[int, int, int]]:
        return self.markers.get(block, [])

    def free(self, x: int, y: int, z: int) -> bool:
        return (x, y, z) not in self.solid and (x, y + 1, z) not in self.solid

    def span(self, x: int, y: int, z: int) -> tuple[float, float] | None:
        p = (x, y, z)
        if p not in self.solid:
            return None
        lo, hi = self.spans.get(p, blockshapes.FULL)
        return y + lo, y + hi

    def _build_columns(self) -> None:
        cols: dict[tuple[int, int], list[list[float]]] = {}
        for x, y, z in sorted(self.solid, key=lambda p: (p[0], p[2], p[1])):
            lo, hi = self.spans.get((x, y, z), blockshapes.FULL)
            iv = cols.setdefault((x, z), [])
            if iv and y + lo <= iv[-1][1] + 1e-9:
                iv[-1][1] = max(iv[-1][1], y + hi)
            else:
                iv.append([y + lo, y + hi])
        self.columns = {k: tuple((a, b) for a, b in v) for k, v in cols.items()}

    def column(self, x: int, z: int) -> tuple[tuple[float, float], ...]:
        return self.columns.get((x, z), ())

    def point_solid(self, x: float, y: float, z: float) -> bool:
        for lo, hi in self.columns.get((_r(x), _r(z)), ()):
            if lo <= y <= hi:
                return True
        return False

    def ground(self, x: float, z: float, y: float, up: float = 1.0, down: float = 6.0) -> float | None:
        iv = self.columns.get((_r(x), _r(z)), ())
        best = None
        hi_lim, lo_lim = y + up + 1e-6, y - down - 1e-6
        for i, (lo, top) in enumerate(iv):
            if top > hi_lim:
                break
            if top < lo_lim:
                continue
            if i + 1 < len(iv) and iv[i + 1][0] - top < PLAYER_HEIGHT - 1e-6:
                continue
            best = top
        return best

    def body_free(self, x: float, y: float, z: float, radius: float = PLAYER_RADIUS, height: float = PLAYER_HEIGHT,
                  step: float = STEP) -> bool:
        y0, y1 = y + step, y + height
        cols = self.columns
        r2 = radius * radius - 1e-9
        for bx in range(_r(x - radius), _r(x + radius) + 1):
            dx = max(bx - 0.5 - x, 0.0, x - bx - 0.5)
            for bz in range(_r(z - radius), _r(z + radius) + 1):
                dz = max(bz - 0.5 - z, 0.0, z - bz - 0.5)
                if dx * dx + dz * dz >= r2:
                    continue
                for lo, hi in cols.get((bx, bz), ()):
                    if lo < y1 and hi > y0:
                        return False
        return True

    def sweep_free(self, x0: float, z0: float, x1: float, z1: float, y: float, radius: float = PLAYER_RADIUS,
                   height: float = PLAYER_HEIGHT, step: float = STEP) -> bool:
        y0, y1 = y + step, y + height
        cols = self.columns
        r2 = radius * radius - 1e-9
        dx, dz = x1 - x0, z1 - z0
        for bx in range(_r(min(x0, x1) - radius), _r(max(x0, x1) + radius) + 1):
            for bz in range(_r(min(z0, z1) - radius), _r(max(z0, z1) + radius) + 1):
                iv = cols.get((bx, bz))
                if not iv or not any(lo < y1 and hi > y0 for lo, hi in iv):
                    continue
                if _seg_box_d2(x0, z0, dx, dz, bx - 0.5, bz - 0.5, bx + 0.5, bz + 0.5) < r2:
                    return False
        return True

    def stand_y(self, x: float, z: float, y: float, step: int = 1, drop: int = 6) -> float | None:
        bx, bz, by = int(x // 1), int(z // 1), int(round(y))
        for yy in range(by + step, by - drop - 1, -1):
            if (bx, yy - 1, bz) in self.solid and self.free(bx, yy, bz):
                return float(yy)
        return None


@lru_cache(maxsize=16)
def load(map_name: str, zip_path: str = str(DEFAULT_MAP_ZIP)) -> VoxelMap | None:
    try:
        with ZipFile(zip_path) as z:
            raw = z.read(f"{map_name}/TerrainData/r.0.0.nbt")
    except (OSError, KeyError) as exc:
        log.warning("map %s not readable from %s: %s", map_name, zip_path, exc)
        return None
    root = _nbt(gzip.decompress(raw))
    return VoxelMap({k: v for k, v in root.items() if isinstance(v, (bytes, bytearray))})
