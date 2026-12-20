from types import SimpleNamespace
from unittest.mock import Mock

import _path  # noqa: F401

from cnrserver.game import profile
from cnrserver.game.context import GameContext, load_seeds
from cnrserver.game.shop import DEFAULT_CONFIG
from cnrserver.game.store import AvatarStore
from cnrserver.kbe.dispatch import Registry
from cnrserver.proto import message

HAVE_CATALOG = DEFAULT_CONFIG.exists()
COMMON = "riovox.protocol.common.client."


class Clock:
    def __init__(self, t=1_699_923_600):
        self.t = t

    def __call__(self):
        return self.t


def make_game(test, config=None, path=None):
    game = GameContext(None, AvatarStore(path or ":memory:"), load_seeds(), config or {})
    game.now = Clock()
    test.addCleanup(game.avatars.close)
    return game


def entity(game, avatar_id, **props):
    rec = game.avatars.get(avatar_id) or profile.new_avatar(game, avatar_id, avatar_id)
    values = dict(rec.props, **props)
    e = SimpleNamespace(props=values, data={"avatar": rec, "avatar_id": avatar_id}, client=Mock())
    e.set = values.update
    return e


def register(game, *modules):
    registry = Registry()
    for mod in modules:
        mod.register(registry, game)
    return registry


def call(registry, name, e, *args):
    return registry.methods["Avatar", name](e, *args)


def created(registry, e):
    for hook in registry.created.get("Avatar", []):
        hook(e)


def rewards_of(blob):
    return [(r.type, r.itemId, r.num) for r in message(COMMON + "RewardList").FromString(blob).rewards]
