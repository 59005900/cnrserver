from __future__ import annotations

import asyncio
import random
import struct
import time
import zlib
from functools import lru_cache
from zipfile import ZipFile

from google.protobuf.message import DecodeError

from ..proto import message
from . import maps
from .codes import Err, GameProp
from .plugins import RoomPlugin
from .protocol16 import Byte, IntArray, TypedArray, T_FLOAT

WAITING, COUNTDOWN, FLY, IN_GAME, FINISHED = range(5)
INIT, ADD, REMOVE, PICK, OVER, JUMP = range(1, 7)
PREFIX = "riovox.protocol.photon.client."


def vector(*values):
    return TypedArray(T_FLOAT, values)


@lru_cache(maxsize=4)
def surfaces(path, cx, cz, radius, spacing):
    points = []
    try:
        with ZipFile(path) as archive:
            for rx in range(2):
                for rz in range(2):
                    raw = archive.read(f"20/TerrainData/r.{rx}.{rz}.nbt")
                    for i in range(1024):
                        x, z = (32 * rx + i % 32) * 16, (32 * rz + i // 32) * 16
                        if x % spacing or z % spacing or (x + 8 - cx)**2 + (z + 8 - cz)**2 > radius**2:
                            continue
                        entry = struct.unpack_from("<I", raw, i * 4)[0]
                        if not entry:
                            continue
                        off = (entry >> 8) * 4096
                        size = struct.unpack_from("<I", raw, off)[0]
                        sections = maps._nbt(zlib.decompress(raw[off + 5:off + 5 + size], 47))
                        heights = (int(s) * 16 + y for s, planes in sections.items() for y in range(16)
                                   if struct.unpack_from("<H", planes[0], ((y * 18 + 9) * 18 + 9) * 2)[0])
                        h = max(heights, default=-1)
                        if h >= 0:
                            points.append((x + 8.5, h + 1.0, z + 8.5))
    except (OSError, KeyError, ValueError, struct.error, zlib.error):
        pass
    return points


class SurvivalPlugin(RoomPlugin):
    name = "SurvivalGame"

    def __init__(self, room, world=None):
        super().__init__(room, world)
        self.rules = getattr(world, "survival_rules", {})
        self.cx, self.cz = self.rules.get("center", (512., 512.))
        self.radius = float(self.rules.get("radius", 300.))
        self.scales = self.rules.get("scales", [1., .6, .4, .3, .2, .1, .05])
        self.timer = None
        self.alive = set()
        self.plane = set()
        self.scene = message(PREFIX + "SurvivalSceneProps")()
        self.index = 0

    def on_create(self, actor, params):
        self.state = WAITING
        self.deadline = time.monotonic() + self.rules.get("gather_seconds", 12.)
        self.alive.add(actor.nr)
        self.room.props.update(c0=0, c1=WAITING, c2=0., c3=vector(self.cx, self.cz - self.radius, 0., 1.),
                               c4=self.circle(0), c5=self.circle(0), c6=vector(self.cx, self.cz - self.radius, 0.),
                               c7=1, c8=0, c9=0, ca=1)
        self._schedule()

    def circle(self, index):
        return vector(self.cx, self.cz, self.radius * self.scales[index])

    def on_join(self, actor, params):
        if self.state != WAITING:
            return Err.GAME_CLOSED
        self.alive.add(actor.nr)

    def after_join(self, actor):
        self._set_room({"ca": len(self.alive), "c7": len(self.alive)})

    def on_leave(self, actor):
        self._eliminate(actor, left=True)

    def on_close(self):
        if self.timer:
            self.timer.cancel()
            self.timer = None

    def _schedule(self):
        self.timer = asyncio.get_running_loop().call_later(self.rules.get("tick_seconds", 1.), self._timer)

    def _timer(self):
        self.timer = None
        self.tick(time.monotonic())
        if self.state != FINISHED and self.room.actors:
            self._schedule()

    def _init_loot(self):
        points = surfaces(self.rules.get("map_zip", maps.DEFAULT_MAP_ZIP), self.cx, self.cz, self.radius,
                          self.rules.get("loot_spacing", 32))
        for point in points:
            self.index += 1
            pkg = self.scene.props[self.index]
            pkg.postion.x, pkg.postion.y, pkg.postion.z = point
            item = random.choice(self.rules.get("items", [1, 101, 201, 301, 401]))
            pkg.goods[0].id = item
            pkg.goods[0].num = 30 if 301 <= item <= 305 else 1
        self.broadcast(INIT, self.scene.SerializeToString())

    def _eliminate(self, actor, left=False):
        if actor.nr not in self.alive:
            return
        rank = len(self.alive)
        self.alive.remove(actor.nr)
        self.plane.discard(actor.nr)
        if not left:
            self.broadcast(OVER, rank, [actor])
        self._set_room({"c7": len(self.alive), "c9": len(self.plane)})
        if self.state == WAITING:
            self._set_room({"ca": len(self.alive)})
        elif len(self.alive) <= 1:
            self._finish()

    def _finish(self):
        self.state = FINISHED
        self.on_close()
        self._set_room({"c1": FINISHED, "c2": 0., "c0": 2})
        for rank, nr in enumerate(sorted(self.alive), 1):
            self.broadcast(OVER, rank, [self.room.actors[nr]])
        self.alive.clear()

    def on_raise_event(self, actor, code, data, params):
        if not INIT <= code <= JUMP:
            return True
        if actor.nr not in self.alive or self.state not in (FLY, IN_GAME):
            return False
        if code == JUMP:
            self.plane.discard(actor.nr)
            self._set_room({"c9": len(self.plane)})
        elif code in (ADD, OVER):
            if isinstance(data, bytes):
                try:
                    pkg = message(PREFIX + "SurvivalGoodPkg").FromString(data)
                except DecodeError:
                    pkg = None
                if pkg and pkg.goods:
                    self.index += 1
                    self.scene.props[self.index].CopyFrom(pkg)
                    self.broadcast(ADD, [self.index, data])
            if code == OVER:
                self._eliminate(actor)
        elif code == PICK and isinstance(data, IntArray) and len(data) == 2:
            index, item = data
            pkg = self.scene.props.get(index)
            if pkg is not None and item in pkg.goods:
                self.broadcast(PICK, pkg.goods[item].SerializeToString(), [actor])
                del pkg.goods[item]
                if not pkg.goods:
                    del self.scene.props[index]
                self.broadcast(REMOVE, data)
        return False

    def tick(self, now):
        left = max(0., self.deadline - now)
        if self.state == WAITING:
            if left and not self.room.is_full():
                return
            self.state = COUNTDOWN
            self.deadline = now + self.rules.get("countdown_seconds", 10.)
            self._set_room({Byte(GameProp.IS_OPEN): False, "c1": COUNTDOWN, "c2": float(self.deadline - now)})
            self.world.room_changed(self.room)
        elif self.state == COUNTDOWN:
            if left:
                return self._set_room({"c2": left})
            self.state = FLY
            self.plane = self.alive.copy()
            self.deadline = now + self.rules.get("fly_seconds", 60.)
            self._init_loot()
            self._set_room({"c1": FLY, "c2": float(self.deadline - now), "c9": len(self.plane)})
        elif self.state == FLY:
            if left and self.plane:
                z = self.cz + self.radius * (1. - 2. * left / self.rules.get("fly_seconds", 60.))
                return self._set_room({"c2": left, "c6": vector(self.cx, z, z)})
            self.plane.clear()
            self.state = IN_GAME
            self.step = 0
            self._set_room({"c1": IN_GAME, "c9": 0})
            self._wait(now)
        elif self.state == IN_GAME:
            if left:
                props = {"c2": left}
                if self.shrinking:
                    a, b = self.scales[self.step:self.step + 2]
                    scale = b + (a - b) * left / self.rules.get("shrink_seconds", 20.)
                    props["c5"] = vector(self.cx, self.cz, self.radius * scale)
                return self._set_room(props)
            if self.step == len(self.scales) - 1:
                return self._finish()
            if self.shrinking:
                self.step += 1
                self._wait(now)
            else:
                self.shrinking = True
                self.deadline = now + self.rules.get("shrink_seconds", 20.)
                self._set_room({"c0": 1, "c2": float(self.deadline - now)})

    def _wait(self, now):
        self.shrinking = False
        final = self.step == len(self.scales) - 1
        self.deadline = now + (self.rules.get("final_seconds", 30.) if final else self.rules.get("wait_seconds", 25.))
        self._set_room({"c0": 2 if final else 0, "c2": float(self.deadline - now), "c8": self.step,
                        "c4": self.circle(self.step + int(not final)), "c5": self.circle(self.step)})
