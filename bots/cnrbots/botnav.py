from __future__ import annotations

import bisect
import collections
import heapq
import math
import random

from cnrserver.photon.maps import PLAYER_RADIUS, STEP, VoxelMap, _r

Pos = tuple[float, float, float]
Node = tuple[int, int, int]
SUB = 0.2
GRAVITY = 20.0
SMOOTH_AHEAD = 16

_STEPS = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]


class Walker:
    def __init__(self, vmap: VoxelMap, up: float = 1.5, drop: float = 3.0):
        self.map = vmap
        self.up = up
        self.drop = drop

    def support(self, x: float, z: float, y: float) -> float | None:
        best = None
        r = PLAYER_RADIUS * 0.9
        for ox, oz in ((0, 0), (r, 0), (-r, 0), (0, r), (0, -r)):
            g = self.map.ground(x + ox, z + oz, y, STEP, 64.0)
            if g is not None and (best is None or g > best):
                best = g
        return best

    def spawn(self, x: float, y: float, z: float) -> Pos:
        g = self.map.ground(x, z, y + 3.0, 0.0, 32.0)
        return (float(x), g if g is not None else float(y), float(z))

    def advance(self, pos: Pos, target: Pos, dist: float, vy: float = 0.0, dt: float = 0.15
                ) -> tuple[Pos, float, bool]:
        out = self._advance(pos, target, dist, vy, dt)
        (nx, ny, nz), nvy, ok = out
        if ny != pos[1] and not self._lerp_free(pos, (nx, ny, nz)):
            vertical = (pos[0], ny, pos[2])
            if vertical != (nx, ny, nz) and self._lerp_free(pos, vertical):
                return vertical, nvy, False
            return pos, 0.0, False
        return out

    def _lerp_free(self, a: Pos, b: Pos) -> bool:
        n = max(1, int(math.dist(a, b) / 0.05))
        return all(self.map.body_free(*(a[k] + (b[k] - a[k]) * i / n for k in range(3)))
                   for i in range(1, n + 1))

    def _advance(self, pos: Pos, target: Pos, dist: float, vy: float = 0.0, dt: float = 0.15
                 ) -> tuple[Pos, float, bool]:
        x, y, z = pos
        m = self.map
        floor = self.support(x, z, y)
        hover = (floor is None or floor < y - 1e-3) and vy == 0.0 and target[::2] != pos[::2]
        if hover:
            pass
        elif floor is None or floor < y - 1e-3 or vy > 0.0:
            vy -= GRAVITY * dt
            ny = y + vy * dt
            if floor is not None and ny <= floor:
                ny, vy = floor, 0.0
            if not m.body_free(x, ny, z, step=0.0):
                ny, vy = y, 0.0
            y = ny
        else:
            vy = 0.0
        dx, dz = target[0] - x, target[2] - z
        length = math.hypot(dx, dz)
        if length < 1e-6 or dist <= 0:
            return (x, y, z), vy, True
        dist = min(dist, length)
        ux, uz = dx / length, dz / length
        moved = 0.0
        while moved < dist - 1e-9:
            d = min(SUB, dist - moved)
            qx, qz = x + ux * d, z + uz * d
            if m.sweep_free(x, z, qx, qz, y):
                x, z = qx, qz
                moved += d
                s = self.support(x, z, y)
                if s is not None and y - STEP - 1e-6 <= s <= y + STEP + 1e-6 and vy == 0.0:
                    y = s
                continue
            ahead = m.ground(qx + ux * (PLAYER_RADIUS + 0.05), qz + uz * (PLAYER_RADIUS + 0.05), y, self.up, 0.0)
            if ahead is not None and y + 1e-3 < ahead <= y + self.up and m.body_free(x, ahead, z, step=0.0) \
                    and vy == 0.0 and not hover and m.sweep_free(x, z, qx, qz, ahead):
                return (x, ahead, z), 0.0, True
            return (x, y, z), self._after(x, y, z, vy, hover), moved > 0
        return (x, y, z), self._after(x, y, z, vy, hover), True

    def _after(self, x: float, y: float, z: float, vy: float, hover: bool) -> float:
        if hover:
            s = self.support(x, z, y)
            if s is None or s < y - 1e-3:
                return -1e-3
        return vy

    def straight(self, a: Pos, b: Pos) -> bool:
        pos, vy = a, 0.0
        for _ in range(int(math.dist(a[::2], b[::2]) / 0.3) + 12):
            pos, vy, ok = self.advance(pos, b, 0.6, vy)
            if not ok or pos[1] < a[1] - self.drop - 1e-6 or pos[1] > max(a[1], b[1]) + 1e-6:
                return False
            if math.dist(pos[::2], b[::2]) < 1e-3:
                return abs(pos[1] - b[1]) <= STEP + 1e-6 or vy != 0.0
        return False


JUMP = 1.5


def for_map(vmap: VoxelMap, up: float = JUMP, drop: float = 3.0) -> "Navigator":
    cache = vmap.__dict__.setdefault("_navigators", {})
    nav = cache.get((up, drop))
    if nav is None:
        nav = cache[(up, drop)] = Navigator(vmap, up=up, drop=drop)
    return nav


class Navigator:
    def __init__(self, vmap: VoxelMap, max_nodes: int = 2500, up: float = JUMP, drop: float = 3.0):
        self.map = vmap
        self.walker = Walker(vmap, up, drop)
        self.max_nodes = max_nodes
        self.up, self.drop = up, drop
        self._cells: list[Pos] | None = None
        self._info: NavInfo | None = None
        self.last_nodes: list[Node] = []
        self._straight_cache: dict[tuple[Pos, Pos], bool] = {}
        self._links: dict[Node, list[tuple[Node, float]]] = {}

    @staticmethod
    def key(x: int, floor: float, z: int) -> Node:
        return (x, round(floor * 16), z)

    @staticmethod
    def pos(n: Node) -> Pos:
        return (float(n[0]), n[1] / 16.0, float(n[2]))

    def node(self, p: Pos) -> Node | None:
        x, z = _r(p[0]), _r(p[2])
        g = self.map.ground(x, z, p[1], self.up, self.drop + 1)
        if g is None or not self.map.body_free(x, g, z):
            return None
        return self.key(x, g, z)

    def neighbours(self, n: Node) -> list[tuple[Node, float]]:
        links = self._links.get(n)
        if links is None:
            links = self._links[n] = list(self._neighbours(n))
        return links

    def _reach(self, x: int, z: int, y: float) -> float | None:
        g = self.map.ground(x, z, y, self.up, self.drop)
        if g is None or not self.map.body_free(x, g, z):
            return None
        return g

    def _neighbours(self, n: Node):
        x, _, z = n
        y = n[1] / 16.0
        for dx, dz in _STEPS:
            g = self._reach(x + dx, z + dz, y)
            if g is None:
                continue
            if dx and dz:
                a, b = self._reach(x + dx, z, y), self._reach(x, z + dz, y)
                if a is None or b is None or abs(a - y) > STEP or abs(b - y) > STEP or abs(g - y) > STEP:
                    continue
            cost = (1.4142 if dx and dz else 1.0) + (0.6 if g > y + STEP else 0.0)
            yield self.key(x + dx, g, z + dz), cost

    def walkable_cells(self) -> list[Pos]:
        if self._cells is None:
            out = []
            for x, y, z in self.map.solid:
                top = self.map.span(x, y, z)[1]
                if (x, y + 1, z) in self.map.solid:
                    continue
                g = self.map.ground(x, z, top, 0.0, 0.0)
                if g is not None and abs(g - top) < 1e-6 and self.map.body_free(x, g, z):
                    out.append((float(x), g, float(z)))
            self._cells = out
        return self._cells

    def random_point(self, rng: random.Random, near: Pos | None = None, radius: float = 0.0) -> Pos | None:
        cells = self.walkable_cells()
        if not cells:
            return None
        for _ in range(40):
            p = rng.choice(cells)
            if near is None or not radius or math.dist(p[::2], near[::2]) <= radius:
                return p
        return None

    @property
    def info(self) -> "NavInfo":
        if self._info is None:
            self._info = NavInfo(self)
        return self._info

    def path(self, start: Pos, goal: Pos, avoid: dict[Node, float] | None = None) -> list[Pos] | None:
        self.last_nodes = []
        s = self.node(start)
        if s is None:
            return None
        gx, gz = _r(goal[0]), _r(goal[2])

        def h(c: Node) -> float:
            return math.hypot(c[0] - gx, c[2] - gz) + abs(c[1] / 16.0 - goal[1]) * 0.5

        best, best_h = s, h(s)
        came: dict[Node, Node | None] = {s: None}
        cost = {s: 0.0}
        heap = [(best_h, 0, s)]
        n = 0
        while heap and n < self.max_nodes:
            _, _, c = heapq.heappop(heap)
            n += 1
            hc = h(c)
            if hc < best_h:
                best, best_h = c, hc
            if c[0] == gx and c[2] == gz:
                best = c
                break
            for nb, step in self.neighbours(c):
                new = cost[c] + step + (avoid.get(nb, 0.0) if avoid else 0.0)
                if new < cost.get(nb, math.inf):
                    cost[nb] = new
                    came[nb] = c
                    heapq.heappush(heap, (new + h(nb), n, nb))
        nodes = []
        c = best
        while c is not None:
            nodes.append(c)
            c = came[c]
        nodes.reverse()
        self.last_nodes = nodes
        pts = [self.pos(c) for c in nodes]
        if len(pts) > SMOOTH_AHEAD:
            return self.smooth(pts[:SMOOTH_AHEAD]) + pts[SMOOTH_AHEAD:]
        return self.smooth(pts)

    def _straight(self, a: Pos, b: Pos) -> bool:
        key = (a, b)
        hit = self._straight_cache.get(key)
        if hit is None:
            if len(self._straight_cache) > 200_000:
                self._straight_cache.clear()
            hit = self._straight_cache[key] = self.walker.straight(a, b)
        return hit

    def smooth(self, pts: list[Pos]) -> list[Pos]:
        if len(pts) <= 2:
            return pts[1:]
        out, i = [], 0
        while i < len(pts) - 1:
            j = min(len(pts) - 1, i + 8)
            while j > i + 1 and not self._straight(pts[i], pts[j]):
                j -= 1
            out.append(pts[j])
            i = j
        return out


class NavInfo:
    BUCKET = 8
    WEIGHTS = ("interior", "choke", "cover", "high")

    def __init__(self, nav: Navigator):
        m = nav.map
        starts = []
        for marker in (0x8001, 0x8002, 0x8003):
            for p in m.points(marker):
                n = nav.node(nav.walker.spawn(*p))
                if n is not None:
                    starts.append(n)
        if not starts:
            cells = nav.walkable_cells()
            if cells:
                c = cells[len(cells) // 2]
                starts = [nav.key(int(c[0]), c[1], int(c[2]))]
        seen = set(starts)
        q = collections.deque(starts)
        while q:
            c = q.popleft()
            for nb, _ in nav.neighbours(c):
                if nb not in seen:
                    seen.add(nb)
                    q.append(nb)
        self.cells: list[Node] = sorted(seen)
        self.index = {c: i for i, c in enumerate(self.cells)}
        ys = sorted(c[1] / 16.0 for c in self.cells) or [0.0]
        base = ys[len(ys) // 4]
        self.roofed, self.choke, self.cover, self.high = [], [], [], []
        for x, fy, z in self.cells:
            y = fy / 16.0
            self.roofed.append(any(y + 1.1 < lo < y + 12 for lo, _ in m.column(x, z)))
            cov = 0
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                if any(lo < y + 1.3 and hi > y + 0.6 for lo, hi in m.column(x + dx, z + dz)):
                    cov += 1
            self.cover.append(cov)
            linked = {(nb[0] - x, nb[2] - z) for nb, _ in nav.neighbours((x, fy, z))}
            ew = (1, 0) in linked or (-1, 0) in linked
            ns = (0, 1) in linked or (0, -1) in linked
            ew_wall = (1, 0) not in linked and (-1, 0) not in linked
            ns_wall = (0, 1) not in linked and (0, -1) not in linked
            self.choke.append((ew_wall and ns) or (ns_wall and ew))
            self.high.append(max(0.0, y - base))
        self.building = [-1] * len(self.cells)
        self.buildings: list[list[int]] = []
        for i, c in enumerate(self.cells):
            if not self.roofed[i] or self.building[i] != -1:
                continue
            comp, stack = [], [i]
            self.building[i] = len(self.buildings)
            while stack:
                j = stack.pop()
                comp.append(j)
                for nb, _ in nav.neighbours(self.cells[j]):
                    k = self.index.get(nb)
                    if k is not None and self.roofed[k] and self.building[k] == -1:
                        self.building[k] = self.building[i]
                        stack.append(k)
            self.buildings.append(comp)
        keep = []
        for comp in self.buildings:
            if len(comp) >= 4:
                keep.append(comp)
            else:
                for j in comp:
                    self.building[j] = -1
        for bid, comp in enumerate(keep):
            for j in comp:
                self.building[j] = bid
        self.buildings = keep
        self.buckets: dict[tuple[int, int], list[int]] = {}
        for i, (x, _, z) in enumerate(self.cells):
            self.buckets.setdefault((x // self.BUCKET, z // self.BUCKET), []).append(i)
        self._tables: dict[tuple, list[float]] = {}

    def pos(self, i: int) -> Pos:
        x, fy, z = self.cells[i]
        return (float(x), fy / 16.0, float(z))

    def at(self, p: Pos) -> int | None:
        x, z = _r(p[0]), _r(p[2])
        for i in self.buckets.get((x // self.BUCKET, z // self.BUCKET), ()):
            c = self.cells[i]
            if c[0] == x and c[2] == z and abs(c[1] / 16.0 - p[1]) < 0.6:
                return i
        return None

    def weight(self, i: int, w: dict) -> float:
        return (1.0 + w.get("interior", 3.0) * self.roofed[i] + w.get("choke", 1.5) * self.choke[i]
                + w.get("cover", 0.5) * min(self.cover[i], 3) / 3 + w.get("high", 1.0) * min(self.high[i], 4.0) / 4)

    def _table(self, w: dict) -> list[float]:
        key = tuple(float(w.get(k, -1.0)) for k in self.WEIGHTS)
        t = self._tables.get(key)
        if t is None:
            acc, t = 0.0, []
            for i in range(len(self.cells)):
                acc += self.weight(i, w)
                t.append(acc)
            self._tables[key] = t
        return t

    def sample(self, rng: random.Random, w: dict) -> int | None:
        t = self._table(w)
        if not t:
            return None
        return min(len(t) - 1, bisect.bisect_left(t, rng.random() * t[-1]))

    def near(self, p: Pos, radius: float) -> list[int]:
        b, out = self.BUCKET, []
        x0, x1 = int((p[0] - radius) // b), int((p[0] + radius) // b)
        z0, z1 = int((p[2] - radius) // b), int((p[2] + radius) // b)
        r2 = radius * radius
        for bx in range(x0, x1 + 1):
            for bz in range(z0, z1 + 1):
                for i in self.buckets.get((bx, bz), ()):
                    x, _, z = self.cells[i]
                    if (x - p[0]) ** 2 + (z - p[2]) ** 2 <= r2:
                        out.append(i)
        return out

    def sample_near(self, rng: random.Random, p: Pos, radius: float, w: dict) -> int | None:
        cand = self.near(p, radius)
        if not cand:
            return None
        weights = [self.weight(i, w) for i in cand]
        return rng.choices(cand, weights)[0]
