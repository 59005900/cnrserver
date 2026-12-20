from __future__ import annotations

import hashlib
import logging
import math
import threading
import time
import tomllib
from pathlib import Path

import numpy as np

from . import botfight, bottactics as bt

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
SEEDS = ROOT / "seeds"
DATA = ROOT / "data"
VIEW = 70.0
LETHAL_RANGE = 75.0
EYE = 1.7
BODY = ((1.72, 0.2), (1.5, 0.2), (1.2, 0.6))
RUN = 7.5
YRES = 0.05
EYE_FORWARD = 0.3
RAY_STEP = 0.2
AIM_KEYS = ("aim_error_degrees", "lead_latency", "aim_seconds")
VERSION = 5


def load_config(path: str | Path | None = None) -> dict:
    p = Path(path) if path else SEEDS / "bots_brain.toml"
    try:
        with open(p, "rb") as f:
            return tomllib.load(f)
    except OSError:
        return {"weights": {}, "tiers": {}}


class MapModel:
    def __init__(self, nav, cache_dir: Path | None = DATA):
        info = nav.info
        self.info = info
        n = len(info.cells)
        P = np.array([info.pos(i) for i in range(n)], dtype=np.float32)
        self.G = g = 2.0 if n <= 4000 else 3.0
        keys: dict = {}
        groups: list[list[int]] = []
        reg = np.empty(n, np.int32)
        for i in range(n):
            x, y, z = P[i]
            k = (int(math.floor(x / g)), int(round(float(y))), int(math.floor(z / g)))
            r = keys.get(k)
            if r is None:
                r = keys[k] = len(groups)
                groups.append([])
            groups[r].append(i)
            reg[i] = r
        R = self.R = len(groups)
        rep = np.empty(R, np.int32)
        for r, grp in enumerate(groups):
            c = P[grp].mean(0)
            rep[r] = grp[int(np.argmin(((P[grp] - c) ** 2).sum(1)))]
        self.reg_of, self.groups, self.rep = reg, groups, rep
        self.pos = P[rep]
        self.cover = np.array([np.mean([info.cover[i] for i in grp]) for grp in groups], np.float32)
        self.high = np.array([np.mean([info.high[i] for i in grp]) for grp in groups], np.float32)
        edges = set()
        for i, c in enumerate(info.cells):
            for nb, _ in nav.neighbours(c):
                j = info.index.get(nb)
                if j is not None and reg[j] != reg[i]:
                    edges.add((int(reg[i]), int(reg[j])))
        e = np.array(sorted(edges), np.int32).reshape(-1, 2)
        self.src, self.dst = e[:, 0], e[:, 1]
        deg = np.bincount(self.src, minlength=R).astype(np.float32)
        self.ew = (1.0 / np.maximum(1.0, deg[self.src])).astype(np.float32)
        d = self.pos[:, None, :] - self.pos[None, :, :]
        self.dist = np.sqrt((d ** 2).sum(-1)).astype(np.float32)
        self.key = hashlib.sha1(self.pos.tobytes() + bytes([VERSION])).hexdigest()[:16]
        expo = self._load(cache_dir)
        if expo is None:
            t0 = time.perf_counter()
            expo = _visibility(nav.map, self.pos, self.dist)
            log.info("bot brain: visibility of %d regions in %.1f s", R, time.perf_counter() - t0)
            self._save(cache_dir, expo)
        leth = np.clip(1.0 - (self.dist / LETHAL_RANGE) ** 2, 0.0, 1.0)
        self.W = (expo * leth).astype(np.float32)
        seen = np.maximum(expo, expo.T)
        self.S = (seen * (self.dist <= VIEW)).astype(np.float32)
        self._near_cache: dict = {}

    def _path(self, cache_dir):
        return None if cache_dir is None else Path(cache_dir) / f"vis_{self.key}.npz"

    def _load(self, cache_dir):
        p = self._path(cache_dir)
        if p is None or not p.exists():
            return None
        try:
            with np.load(p) as z:
                expo = z["expo"].astype(np.float32)
            return expo if expo.shape == (self.R, self.R) else None
        except Exception:
            return None

    def _save(self, cache_dir, expo) -> None:
        p = self._path(cache_dir)
        if p is None:
            return
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            np.savez_compressed(p, expo=expo.astype(np.float16))
        except OSError as exc:
            log.warning("bot brain: cannot cache visibility in %s: %s", p, exc)

    def region(self, pos) -> int:
        i = self.info.at(pos)
        if i is not None:
            return int(self.reg_of[i])
        d = ((self.pos - np.asarray(pos, np.float32)) ** 2).sum(1)
        return int(np.argmin(d))

    def near(self, r: int, radius: float) -> np.ndarray:
        key = (r, radius)
        out = self._near_cache.get(key)
        if out is None:
            out = np.flatnonzero(self.dist[r] <= radius)
            if len(self._near_cache) > 20000:
                self._near_cache.clear()
            self._near_cache[key] = out
        return out


def _occupancy(vmap, P):
    xs = [k[0] for k in vmap.columns] or [0]
    zs = [k[1] for k in vmap.columns] or [0]
    x0, z0 = min(xs), min(zs)
    nx, nz = max(xs) - x0 + 1, max(zs) - z0 + 1
    y0 = float(P[:, 1].min()) - 1.0
    ny = int(math.ceil((float(P[:, 1].max()) + 6.0 - y0) / YRES)) + 1
    occ = np.zeros((nx, ny, nz), bool)
    for (x, z), iv in vmap.columns.items():
        for lo, hi in iv:
            a = max(0, int(math.ceil((lo - y0) / YRES)))
            b = min(ny - 1, int(math.floor((hi - y0) / YRES)))
            if a <= b:
                occ[x - x0, a:b + 1, z - z0] = True
    return occ, (x0, y0, z0)


def _visibility(vmap, P, dist) -> np.ndarray:
    occ, (x0, y0, z0) = _occupancy(vmap, P)
    nx, ny, nz = occ.shape
    R = len(P)
    expo = np.zeros((R, R), np.float32)
    s_idx, r_idx = np.nonzero((dist <= VIEW) & ~np.eye(R, dtype=bool))
    order = np.argsort(dist[s_idx, r_idx], kind="stable")
    s_idx, r_idx = s_idx[order], r_idx[order]
    fwd = (P[r_idx] - P[s_idx])[:, [0, 2]]
    fwd = fwd / np.maximum(1e-6, np.linalg.norm(fwd, axis=1))[:, None] * EYE_FORWARD
    for h, wgt in BODY:
        tgt = P + np.array([0, h, 0], np.float32)
        i = 0
        while i < len(s_idx):
            L = float(dist[s_idx[i], r_idx[i]])
            steps = max(2, int(math.ceil((L + 1.0) / RAY_STEP)))
            chunk = max(256, 3_000_000 // steps)
            si, ri = s_idx[i:i + chunk], r_idx[i:i + chunk]
            L = float(dist[si[-1], ri[-1]]) + 1.0
            steps = max(2, int(math.ceil(L / RAY_STEP)))
            a = P[si] + np.array([0, EYE, 0], np.float32)
            a[:, 0] += fwd[i:i + chunk, 0]
            a[:, 2] += fwd[i:i + chunk, 1]
            b = tgt[ri]
            t = (np.arange(1, steps, dtype=np.float32) / steps)[None, :, None]
            pts = a[:, None, :] + t * (b - a)[:, None, :]
            ix = np.floor(pts[..., 0] + 0.5).astype(np.int32) - x0
            iy = np.floor((pts[..., 1] - y0) / YRES + 0.5).astype(np.int32)
            iz = np.floor(pts[..., 2] + 0.5).astype(np.int32) - z0
            inside = (ix >= 0) & (ix < nx) & (iy >= 0) & (iy < ny) & (iz >= 0) & (iz < nz)
            solid = np.zeros(ix.shape, bool)
            solid[inside] = occ[ix[inside], iy[inside], iz[inside]]
            clear = ~solid.any(1)
            expo[si[clear], ri[clear]] += wgt
            i += chunk
    return expo


_models: dict = {}
_lock = threading.Lock()


def model_for(nav, wait: bool = True, cache_dir: Path | None = DATA) -> MapModel | None:
    key = id(nav)
    with _lock:
        hit = _models.get(key)
        if isinstance(hit, MapModel):
            return hit
        if hit == "building":
            if not wait:
                return None
        else:
            _models[key] = "building"
            if not wait:
                def build():
                    try:
                        _models[key] = MapModel(nav, cache_dir)
                    except Exception:
                        log.exception("bot brain: map model failed")
                        _models.pop(key, None)
                threading.Thread(target=build, daemon=True).start()
                return None
    if hit == "building":
        while _models.get(key) == "building":
            time.sleep(0.05)
        out = _models.get(key)
        return out if isinstance(out, MapModel) else None
    try:
        m = MapModel(nav, cache_dir)
    except Exception:
        with _lock:
            _models.pop(key, None)
        raise
    with _lock:
        _models[key] = m
    return m


class Experience:
    FIELDS = ("died", "killer", "seen")

    def __init__(self, model: MapModel, enabled: bool = True, half_life_days: float = 3.0,
                 cache_dir: Path | None = DATA):
        self.m = model
        self.enabled = enabled
        self.half = half_life_days * 86400.0
        self.path = None if cache_dir is None else Path(cache_dir) / f"exp_{model.key}.npz"
        self.a = {f: np.zeros(model.R, np.float32) for f in self.FIELDS}
        self.stamp = time.time()
        self.dirty, self.saved = False, time.time()
        if self.enabled and self.path is not None and self.path.exists():
            try:
                with np.load(self.path) as z:
                    if z["died"].shape == (model.R,):
                        self.a = {f: z[f].astype(np.float32) for f in self.FIELDS}
                        self.stamp = float(z["stamp"])
            except Exception:
                pass
        self._decay()
        self.refresh_risk()

    def refresh_risk(self) -> None:
        m = self.m
        counts = self.a["died"].copy()
        np.add.at(counts, m.dst, 0.35 * self.a["died"][m.src] * (m.src != m.dst))
        self.risk = 0.8 * counts / (2.0 + counts)

    def _decay(self) -> None:
        now = time.time()
        k = 0.5 ** (max(0.0, now - self.stamp) / self.half)
        for v in self.a.values():
            v *= k
        self.stamp = now

    def add(self, field: str, region: int, w: float = 1.0) -> None:
        if self.enabled:
            self.a[field][region] += w
            if field == "died":
                self.refresh_risk()
            self.dirty = True

    def prior(self) -> np.ndarray | None:
        v = self.a["seen"] + 2.0 * self.a["killer"]
        s = float(v.sum())
        if s < 1.0:
            return None
        v = v + 0.02 * s / self.m.R
        return (v / v.sum()).astype(np.float32)

    def maybe_save(self, every: float = 60.0) -> None:
        if not (self.enabled and self.dirty) or time.time() - self.saved < every:
            return
        self.save()

    def save(self) -> None:
        if not (self.enabled and self.dirty) or self.path is None:
            return
        self._decay()
        self.refresh_risk()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp.npz")
            np.savez_compressed(tmp, stamp=np.float64(self.stamp), **self.a)
            tmp.replace(self.path)
            self.dirty, self.saved = False, time.time()
        except OSError as exc:
            log.warning("bot brain: cannot save experience %s: %s", self.path, exc)


class TeamBelief:
    def __init__(self, model: MapModel, spawn: np.ndarray, prior: np.ndarray | None = None,
                 mask: np.ndarray | None = None):
        self.m = model
        self.spawn, self.mask = spawn.astype(np.float32), mask
        self.spawn /= max(1.0, float(self.spawn.sum()))
        self.refresh_prior(prior)
        self.p: dict = {}
        self.aim: dict = {}
        self.T: np.ndarray = np.zeros(model.R, np.float32)
        self._avoid: dict = {}

    def refresh_prior(self, prior) -> None:
        model, mask = self.m, self.mask
        base = self.spawn
        if prior is not None:
            base = 0.75 * base + 0.25 * prior
        if mask is not None:
            base = base * mask
        s = float(base.sum())
        self.base = base / s if s > 0 else np.full(model.R, 1.0 / model.R, np.float32)
        self.prior = prior

    def track(self, keys) -> None:
        keys = set(keys)
        for k in list(self.p):
            if k not in keys:
                del self.p[k]
        for k in keys:
            if k not in self.p:
                self.p[k] = self.base.copy()

    def respawned(self, key) -> None:
        self.p[key] = self.base.copy()
        self.aim.pop(key, None)

    def step(self, dt: float, seen: np.ndarray | None, visible: dict, miss: float) -> None:
        m = self.m
        a = min(0.95, RUN * dt / m.G)
        for key, v in self.p.items():
            r = visible.get(key)
            if r is not None:
                v[:] = 0.0
                v[r] = 1.0
                continue
            spread = np.bincount(m.dst, weights=v[m.src] * m.ew, minlength=m.R).astype(np.float32)
            v *= 1.0 - a
            v += a * spread
            if seen is not None:
                v[seen] *= miss
            s = float(v.sum())
            if s < 1e-6:
                v[:] = self.base
            else:
                v /= s

    def observe(self, key, pos, radius: float, strength: float) -> None:
        v = self.p.get(key)
        if v is None:
            return
        r = self.m.region(pos)
        d = self.m.dist[r]
        g = np.exp(-(d / max(0.5, radius)) ** 2).astype(np.float32)
        g[d > 3 * radius] = 0.0
        s = float(g.sum())
        if s <= 0:
            return
        v *= 1.0 - strength
        v += strength * g / s

    def aimed(self, key, from_pos, at_pos, now: float) -> None:
        self.aim[key] = (math.atan2(at_pos[0] - from_pos[0], at_pos[2] - from_pos[2]), now, self.m.region(from_pos))

    def threat(self, now: float, cone: float) -> np.ndarray:
        m = self.m
        T = np.zeros(m.R, np.float32)
        for key, v in self.p.items():
            idx = np.flatnonzero(v > 1e-4)
            if len(idx) > 400:
                idx = idx[np.argsort(v[idx])[-400:]]
            t = v[idx] @ m.W[idx]
            aim = self.aim.get(key)
            if aim is not None and cone > 0 and now - aim[1] < 30.0:
                src = aim[2]
                if v[src] > 0.2:
                    dx = m.pos[:, 0] - m.pos[src, 0]
                    dz = m.pos[:, 2] - m.pos[src, 2]
                    c = np.cos(np.arctan2(dx, dz) - aim[0])
                    t = t * (1.0 + cone * float(v[src]) * np.clip(c, 0.0, 1.0) ** 4)
            T += t
        self.T = T
        self._avoid = {}
        return T

    def total(self) -> np.ndarray:
        out = np.zeros(self.m.R, np.float32)
        for v in self.p.values():
            out += v
        return out


class Brain:
    def __init__(self, mgr, config: dict | None = None):
        self.mgr = mgr
        self.cfg = config or load_config()
        self.model: MapModel | None = None
        self.exp: Experience | None = None
        self.beliefs: dict = {}
        self.sightings: dict = {}
        self.contact: dict = {}
        self.mask: np.ndarray | None = None
        self.stats = {"updates": 0, "decisions": 0}

    def load_map(self, nav, wait: bool) -> None:
        self.model = None
        cache = None if self.mgr.cfg.get("brain_cache") is False else DATA
        self.model = model_for(nav, wait=wait, cache_dir=cache) if nav is not None else None
        self._finish_load()

    def _finish_load(self) -> None:
        m = self.model
        if m is None:
            return
        cache = None if self.mgr.cfg.get("brain_cache") is False else DATA
        exp = self.mgr.cfg.get("experience", True)
        self.exp = Experience(m, bool(exp), cache_dir=cache if exp is True else None)
        arena = self.mgr.cfg.get("arena")
        if arena:
            x0, z0, x1, z1 = (float(v) for v in arena)
            self.mask = ((m.pos[:, 0] >= x0) & (m.pos[:, 0] <= x1) & (m.pos[:, 2] >= z0)
                         & (m.pos[:, 2] <= z1)).astype(np.float32)
        else:
            self.mask = None
        self.reset_round()

    def ready(self) -> bool:
        if self.model is None and self.mgr.nav is not None:
            cache = None if self.mgr.cfg.get("brain_cache") is False else DATA
            self.model = model_for(self.mgr.nav, wait=False, cache_dir=cache)
            if self.model is not None:
                self._finish_load()
        return self.model is not None

    def reset_round(self) -> None:
        m = self.model
        if m is None:
            return
        from .bots import COP, ROBBER
        prior = self.exp.prior() if self.exp else None
        self.beliefs = {}
        self.home = {}
        for team, enemy in ((COP, ROBBER), (ROBBER, COP)):
            if self.mgr.cfg.get("half_match"):
                points = np.asarray(self.mgr.spawn_points(team))[:, [0, 2]]
                origin = points.mean(axis=0)
                axis = np.asarray(self.mgr.spawn_points(enemy))[:, [0, 2]].mean(axis=0) - origin
                xy = m.pos[:, [0, 2]]
                home = np.min(np.linalg.norm(xy[:, None] - points, axis=2), axis=1)
                own_side = ((xy - origin) @ axis) < 0.5 * (axis @ axis)
                self.home[team] = (np.clip(1 - home/12, 0, 1), own_side)
            spawn = np.zeros(m.R, np.float32)
            for p in self.mgr.spawn_points(enemy):
                r = m.region(p)
                spawn[m.near(r, 2.5 * m.G)] += 1.0
            if self.mask is not None:
                spawn *= self.mask
            if spawn.sum() <= 0:
                spawn[:] = 1.0 if self.mask is None else self.mask
            self.beliefs[team] = TeamBelief(m, spawn, prior, self.mask)
        self.sightings = {COP: {}, ROBBER: {}}
        now = self.mgr.clock() if self.mgr.active else getattr(self.mgr, "_now", 0.0)
        self.contact = {COP: now, ROBBER: now}

    def tier(self, bot) -> dict:
        t = dict(self.cfg.get("tiers", {}).get(bot.tier) or self.cfg.get("tiers", {}).get("elite") or {})
        return t

    def weights(self, bot) -> dict:
        w = dict(self.cfg.get("weights", {}))
        return w

    def update(self, now: float, dt: float) -> None:
        m, mgr = self.model, self.mgr
        if m is None or not self.beliefs:
            return
        self.stats["updates"] += 1
        for team, belief in self.beliefs.items():
            mates = [b for b in mgr.bots.values() if b.alive and b.team == team and getattr(b, "brain_on", False)]
            if not mates:
                continue
            alive = []
            for key, _, who in mgr._enemies(mates[0]):
                alive.append(key)
            dead_or_new = set(alive) - set(belief.p)
            belief.track(alive)
            for k in dead_or_new:
                belief.respawned(k)
            seen = None
            for b in mates:
                r = m.region(b.pos)
                row = m.S[r] > 0.3
                seen = row if seen is None else (seen | row)
            miss = min(float(self.tier(b).get("sight_miss", 0.05)) for b in mates)
            belief.step(dt, seen, self.sightings.get(team, {}), miss)
            self.sightings[team] = {}
            belief.threat(now, float(self.weights(mates[0]).get("aim_cone", 1.5)))
            if self.exp and self.exp.enabled:
                belief.T += self.exp.risk
        if self.exp:
            self.exp.maybe_save()

    def heard(self, team: int, key, pos, radius: float = 3.0, strength: float = 0.8) -> None:
        b = self.beliefs.get(team)
        if b is not None:
            b.observe(key, pos, radius, strength)

    def gunfire(self, team: int, now: float) -> None:
        self.contact[team] = now

    def reach(self, bot) -> float:
        hit = bot.brain.get("reach")
        if hit is None:
            table = self.mgr.cfg.get("weapon_ranges") or {}
            types = [w.type for w in bot.loadout.weapons] if bot.loadout else [bot.weapon.type]
            cap = float(bot.skill.get("fire_range") or self.mgr.cfg["fire_range"])
            hit = max(min(float((table.get(str(t)) or table.get("default") or [16.0, 40.0])[1]), cap) for t in types)
            bot.brain["reach"] = hit
        return hit

    def shot_at(self, team: int, key, src_pos, victim_pos, now: float) -> None:
        b = self.beliefs.get(team)
        if b is not None and src_pos is not None:
            self.contact[team] = now
            b.observe(key, src_pos, 3.0, 0.9)
            b.aimed(key, src_pos, victim_pos, now)

    def died(self, bot, killer_pos, human_killer: bool) -> None:
        human_killer = human_killer or bool(self.mgr.cfg.get("learn_from_bots"))
        if self.exp and self.model is not None and human_killer:
            self.exp.add("died", self.model.region(bot.pos))
            if killer_pos is not None:
                self.exp.add("killer", self.model.region(killer_pos))
            if self.exp.enabled:
                self.exp.save()
                belief = self.beliefs.get(bot.team)
                if belief is not None:
                    belief.refresh_prior(self.exp.prior())
                    belief._avoid.clear()

    def enemy_down(self, team: int, key) -> None:
        b = self.beliefs.get(team)
        if b is not None and key in b.p:
            b.respawned(key)

    def seen_human(self, pos) -> None:
        if self.exp and self.model is not None:
            self.exp.add("seen", self.model.region(pos), 0.02)

    def avoid(self, bot) -> dict | None:
        m, b = self.model, self.beliefs.get(bot.team)
        if m is None or b is None:
            return None
        lam = float(self.weights(bot).get("lambda", 6.0)) * float(self.tier(bot).get("risk_scale", 1.0))
        key = round(lam, 3)
        hit = b._avoid.get(key)
        if hit is not None:
            return hit
        cost = b.T[m.reg_of] * lam
        if self.mask is not None:
            cost = cost + (1.0 - self.mask[m.reg_of]) * 1000.0
        idx = np.flatnonzero(cost > 0.05)
        cells = m.info.cells
        out = {cells[i]: float(cost[i]) for i in idx}
        b._avoid[key] = out
        return out

    def describe(self, bot) -> str:
        m, b = self.model, self.beliefs.get(bot.team)
        if not getattr(bot, "brain_on", False) or m is None or b is None:
            return "brain=off"
        fmt = lambda r: "(%.0f,%.1f,%.0f)" % tuple(m.pos[r])
        goal = bot.brain.get("goal")
        tot = b.total()
        top = int(np.argmax(tot)) if tot.sum() > 0 else None
        learned = float(self.exp.risk[m.region(bot.pos)]) if self.exp else 0.0
        return "brain goal=%s U=%.2f threat=%.2f learned=%.2f enemy~%s p=%.2f" % (
            fmt(goal) if goal is not None else "-", bot.brain.get("U", 0.0), float(b.T[m.region(bot.pos)]),
            learned, fmt(top) if top is not None else "-", float(tot[top]) if top is not None else 0.0)

    def think(self, bot, now: float, dt: float) -> None:
        mgr, m = self.mgr, self.model
        sk = bot.skill
        tier = self.tier(bot)
        belief = self.beliefs[bot.team]
        st = bot.brain
        visible = []
        view = float(sk.get("view_distance") or mgr.cfg["view_distance"])
        hearing = float(tier.get("hearing", 1.0))
        for key, pos, who in mgr._enemies(bot):
            d = math.dist(bot.pos, pos)
            if d <= view and mgr.exposure(bot.pos, pos, first=True)[0] > 0:
                visible.append((d, key, pos, who))
                self.sightings[bot.team][key] = m.region(pos)
                if not hasattr(who, "skill") or mgr.cfg.get("learn_from_bots"):
                    self.seen_human(pos)
            else:
                bot.seen_at.pop(key, None)
                if hearing > 0 and d <= bt.HEAR_STEPS and getattr(who, "status", 0) == 2:
                    belief.observe(key, pos, 2.0, 0.5 * hearing)
        r = m.region(bot.pos)
        self._check_progress(bot, now, belief, visible)
        if now < st.get("commit_until", 0.0):
            st["goal"] = st["commit_goal"]
        elif now >= st.get("next", 0.0) or (visible and not st.get("fighting")):
            self.decide(bot, r, now, tier, belief, visible)
            st["next"] = now + float(tier.get("decision_seconds", 0.3)) * mgr.rng.uniform(0.8, 1.2)
        st["fighting"] = bool(visible)
        if visible:
            self.fight(bot, r, now, dt, visible, belief, tier)
        else:
            self.move(bot, r, now, dt, belief, tier)

    def _check_progress(self, bot, now, belief, visible):
        st, m = bot.brain, self.model
        if (bot.firing or bot.reload_until > now or now - bot.hit_at < 0.6
                or now - bot.last_shot < 0.75):
            st.pop("motion", None)
            st.pop("commit_until", None)
            return
        pos = bot.pos[::2]
        start, anchor, prev, heading, travel, flips = st.get("motion", (now, pos, pos, (0, 0), 0, 0))
        if math.dist(pos, anchor) > 3.5 or now - start > 3.0:
            start, anchor, prev, heading, travel, flips = now, pos, pos, (0, 0), 0, 0
        dx, dz = pos[0]-prev[0], pos[1]-prev[1]
        step = math.hypot(dx, dz)
        if step > 0.1:
            if dx*heading[0] + dz*heading[1] < -0.5*step:
                flips += 1
            heading = (dx/step, dz/step)
            travel += step
        st["motion"] = (start, anchor, pos, heading, travel, flips)
        if flips < 3 or travel < 7 or now-start < 1.2:
            return
        st.pop("motion", None)
        r = m.region(bot.pos)
        distance = m.dist[r]
        choices = (distance >= 7) & (distance <= 14)
        if self.mask is not None:
            choices &= self.mask > 0
        candidates = np.flatnonzero(choices)
        if not len(candidates):
            return
        if visible:
            target = m.region(min(visible, key=lambda v: v[0])[2])
        elif belief.p:
            target = int(np.argmax(belief.total()))
        else:
            return
        score = -m.dist[target, candidates] - 5 * belief.T[candidates]
        old = st.get("commit_goal", st.get("goal"))
        if old is not None:
            score -= np.maximum(0, 6 - m.dist[old, candidates])
        st["commit_goal"] = int(candidates[np.argmax(score)])
        st["commit_until"] = now + 1.8
        st["next"] = 0.0
        bot.path, bot.path_goal, bot.escape = [], None, None

    def _candidates(self, bot, r: int, belief: TeamBelief) -> np.ndarray:
        m, rng = self.model, self.mgr.rng
        near = m.near(r, 3.0 * m.G)
        ring = m.near(r, 25.0)
        out = [np.array([r]), near]
        if len(ring):
            out.append(np.asarray(rng.sample(list(ring), min(12, len(ring))), np.int64))
        tot = belief.total()
        if tot.sum() > 0:
            peaks = np.argsort(tot)[-3:]
            out.append(peaks)
            top = int(peaks[-1])
            col = m.S[:, top] / (1.0 + m.dist[r] / 20.0)
            out.append(np.argsort(col)[-10:])
        goal = bot.brain.get("goal")
        if goal is not None:
            out.append(np.array([goal]))
        c = np.unique(np.concatenate(out).astype(np.int64))
        if self.mask is not None:
            c = c[self.mask[c] > 0] if (self.mask[c] > 0).any() else c
        return c

    def _camp_pressure(self, bot, r, now, belief, visible):
        home, own_side = self.home[bot.team]
        st = bot.brain
        if (any(own_side[self.model.region(v[2])] for v in visible)
                or any(float(p[own_side].sum()) >= 0.65 for p in belief.p.values())):
            st["defend_until"] = now + 2.0
        if now < st.get("defend_until", 0.0) or not home[r]:
            st.pop("home_since", None)
            return 0.0
        elapsed = now - st.setdefault("home_since", now)
        return min(2.5, max(0.0, elapsed - 3.0) * 0.5)

    def decide(self, bot, r: int, now: float, tier: dict, belief: TeamBelief, visible) -> None:
        mgr, m = self.mgr, self.model
        self.stats["decisions"] += 1
        w = self.weights(bot)
        st = bot.brain
        c = self._candidates(bot, r, belief)
        A = np.zeros(len(c), np.float32)
        I = np.zeros(len(c), np.float32)
        reach = self.reach(bot)
        for v in belief.p.values():
            idx = np.flatnonzero(v > 1e-4)
            if len(idx) > 400:
                idx = idx[np.argsort(v[idx])[-400:]]
            A += (m.W[np.ix_(c, idx)] * (m.dist[np.ix_(c, idx)] <= reach)) @ v[idx]
            I += m.S[np.ix_(c, idx)] @ v[idx]
        T = belief.T[c]
        hp = max(0.05, bot.hp / max(1, bot.max_hp))
        risk = float(w.get("risk", 1.5)) * float(tier.get("risk_scale", 1.0)) * (1.0 + float(w.get("hp_risk", 1.5)) * (1.0 - hp))
        if now < bot.reload_until or bot.ammo <= 0:
            risk *= 2.0
        speed = max(1.0, mgr._run_speed(bot))
        t = m.dist[r, c] / speed
        route = 0.5 * (belief.T[r] + T)
        mates = [b for b in mgr.bots.values() if b is not bot and b.alive and b.team == bot.team]
        crowd = np.zeros(len(c), np.float32)
        cross = np.zeros(len(c), np.float32)
        tot = belief.total()
        top = int(np.argmax(tot)) if tot.sum() > 0 else None
        for mate in mates:
            g = mate.brain.get("goal") if getattr(mate, "brain", None) else None
            g = g if g is not None else m.region(mate.pos)
            crowd += np.clip(1.0 - m.dist[g, c] / 6.0, 0.0, 1.0)
            if top is not None:
                a1 = np.arctan2(m.pos[c, 0] - m.pos[top, 0], m.pos[c, 2] - m.pos[top, 2])
                a2 = math.atan2(m.pos[g, 0] - m.pos[top, 0], m.pos[g, 2] - m.pos[top, 2])
                cross += np.abs(np.sin((a1 - a2) / 2.0)) * (m.S[c, top] > 0)
        goal = st.get("goal")
        quiet = now - self.contact.get(bot.team, now)
        attack = float(w.get("attack", 1.0)) * (1.0 + float(w.get("push", 1.0)) * min(1.0, quiet / 30.0))
        U = (attack * A - risk * T + float(w.get("info", 0.4)) * I
             - float(w.get("time", 0.08)) * t - float(w.get("route", 0.5)) * t * route
             - float(w.get("team", 0.6)) * crowd + float(w.get("cross", 0.3)) * cross
             + float(w.get("cover", 0.1)) * m.cover[c] / 8.0 + float(w.get("height", 0.1)) * np.minimum(m.high[c], 4.0) / 4.0)
        if top is not None and not visible:
            pressure = min(1.0, max(0.0, quiet / 8.0))
            U += pressure * float(w.get("push", 1.0)) * (m.dist[r, top] - m.dist[c, top]) / 16.0
        if goal is not None and (goal != r or visible):
            U = U + float(w.get("hold", 0.15)) * (c == goal)
        if bot.team in self.home:
            pressure = self._camp_pressure(bot, r, now, belief, visible)
            U -= pressure * self.home[bot.team][0][c]
        noise = float(tier.get("decision_noise", 0.0))
        if noise > 0:
            U = U + np.asarray([mgr.rng.gauss(0.0, noise) for _ in range(len(c))], np.float32)
        best = int(c[int(np.argmax(U))])
        st["goal"] = best
        st["U"] = float(U.max())

    def _watch(self, bot, r: int, belief: TeamBelief):
        m = self.model
        best, best_v = None, 0.02
        for v in belief.p.values():
            idx = np.flatnonzero(v > 1e-3)
            if not len(idx):
                continue
            val = v[idx] * m.W[idx, r]
            k = int(np.argmax(val))
            if val[k] > best_v:
                best, best_v = int(idx[k]), float(val[k])
        if best is None:
            return None
        return tuple(float(x) for x in m.pos[best])

    def _contact(self, r: int, belief: TeamBelief) -> float | None:
        m = self.model
        tot = belief.total()
        near = m.dist[r] <= 45.0
        mass = float(tot[near].sum())
        if mass < 0.15 and belief.T[r] < 0.05:
            return None
        if mass <= 0:
            return 30.0
        return float((tot[near] * m.dist[r][near]).sum() / mass)

    def move(self, bot, r: int, now: float, dt: float, belief: TeamBelief, tier: dict) -> None:
        mgr, m = self.mgr, self.model
        bot.target = None
        bot.target_d = None
        mgr._stop_firing(bot, now)
        contact = self._contact(r, belief)
        mgr._pick_weapon(bot, contact, now)
        clip = int(bot.skill.get("magazine", 30))
        if now >= bot.reload_until and bot.ammo < clip * 0.5 and belief.T[r] < 0.1:
            mgr._start_reload(bot, now)
        goal = bot.brain.get("goal", r)
        gpos = tuple(float(x) for x in m.pos[goal])
        bot.gaze = self._watch(bot, r, belief)
        if goal != r and math.dist(bot.pos[::2], gpos[::2]) > 1.0:
            mgr._go(bot, gpos, now, dt)
            return
        if belief.T[r] > float(tier.get("exposed", 0.08)):
            facing = bot.gaze or gpos
            _shuffle(mgr, bot, gpos, facing, now, dt)
        else:
            bot.status = 1

    def fight(self, bot, r: int, now: float, dt: float, visible, belief: TeamBelief, tier: dict) -> None:
        mgr, m = self.mgr, self.model
        sk = bot.skill
        visible.sort(key=lambda v: (mgr.protected(v[3], now),
            v[0] * (0.4 + 0.6 * botfight.hp_frac(v[3])) * (0.7 if v[1] == bot.target else 1.0)))
        d, key, pos, who = visible[0]
        bot.target_d = d
        if key != bot.target:
            bot.target, bot.aim_since = key, mgr._acquire_time(bot, pos, now)
        if bot.ammo <= 0 and bot.loadout:
            loaded = [i for i, w in enumerate(bot.loadout.weapons) if w.type not in (1, 8) and i != bot.windex
                      and bot.mags.get(i, 0) > 0]
            if loaded:
                mgr._wield(bot, max(loaded, key=lambda i: mgr._weapon_score(bot, i, d, mgr._indoors(bot.pos), len(visible))), now)
        mgr._pick_weapon(bot, d, now, enemies=len(visible))
        want = math.atan2(pos[0] - bot.pos[0], pos[2] - bot.pos[2])
        mgr._turn(bot, want, dt)
        bot.pitch = mgr._pitch_to(bot, pos)
        pref, reach = mgr._ranges(bot)
        reloading = now < bot.reload_until
        ready = now >= bot.next_shot and not reloading and now >= bot.switch_until
        first = bot.seen_at.setdefault(key, now)
        aimed = abs(((want - bot.yaw + math.pi) % (2 * math.pi)) - math.pi) < math.radians(8)
        can_fire = (not mgr.protected(who, now) and d <= reach and aimed and now >= bot.switch_until
                    and now - first >= float(sk["reaction_seconds"]))
        goal = bot.brain.get("goal", r)
        gpos = tuple(float(x) for x in m.pos[goal])
        stop = ready and can_fire and bot.vy == 0.0 and botfight.counter_strafe(bot, d) \
            and (bot.cs_since is None or now - bot.cs_since < 0.35)
        if not stop and bot.cs_since is not None and now - bot.cs_since >= 0.65:
            bot.cs_since = None
        if d > reach and math.dist(gpos, pos) >= d - 1.0 and now >= bot.brain.get("commit_until", 0.0):
            mgr._go(bot, pos, now, dt)
        elif goal != r and math.dist(bot.pos[::2], gpos[::2]) > 1.0 and not stop:
            mgr._go(bot, gpos, now, dt)
        elif stop:
            bot.cs_since = bot.cs_since if bot.cs_since is not None else now
            bot.status = 1
        elif d > reach:
            mgr._go(bot, pos, now, dt)
        else:
            botfight.adad(mgr, bot, want, now, dt)
        if can_fire:
            botfight.shoot(mgr, bot, key, who, d, now, {k: tier[k] for k in AIM_KEYS if k in tier})
        else:
            mgr._stop_firing(bot, now)


def _shuffle(mgr, bot, anchor, facing, now: float, dt: float) -> None:
    if now >= bot.strafe_until or not bot.strafe_dir:
        bot.strafe_dir = -bot.strafe_dir if bot.strafe_dir else mgr.rng.choice((-1, 1))
        bot.strafe_until = now + mgr.rng.uniform(0.4, 0.8)
    base = math.atan2(facing[0] - anchor[0], facing[2] - anchor[2]) if facing else 0.0
    a = base + bot.strafe_dir * math.pi / 2
    mgr._step(bot, (anchor[0] + math.sin(a) * 0.9, anchor[1], anchor[2] + math.cos(a) * 0.9), dt, 0.5, face=False)
