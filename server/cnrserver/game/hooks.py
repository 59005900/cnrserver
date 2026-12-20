from __future__ import annotations


def _table(game) -> dict:
    return game.__dict__.setdefault("hooks", {})


def add(game, name: str, fn) -> None:
    _table(game).setdefault(name, []).append(fn)


def get(game, name: str) -> list:
    return list(_table(game).get(name, ()))
