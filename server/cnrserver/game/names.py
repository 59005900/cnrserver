from __future__ import annotations

import random

PAIRS = (
    ("Reliable", "Brian"),
    ("Frank", "Jack"),
    ("Able", "Rose"),
    ("Just", "Bradley"),
    ("Lazy", "Cheryl"),
    ("Humorous", "Carol"),
    ("Sporting", "Alfred"),
    ("Modest", "Lily"),
    ("Cultured", "Judy"),
    ("Impartial", "Jacob"),
    ("Modest", "Sue"),
    ("Frugal", "Bruce"),
    ("Genteel", "Adeline"),
    ("Romantic", "Mark"),
    ("Childish", "Alex"),
    ("Selfish", "Mark"),
)
ADJECTIVES = tuple(adjective for adjective, _ in PAIRS)
NAMES = tuple(name for _, name in PAIRS)
COMBOS = tuple(dict.fromkeys(f"{adjective} {name}" for adjective in ADJECTIVES for name in NAMES))


def random_parts(rng=None) -> tuple[str, str]:
    rng = rng or random
    return rng.choice(ADJECTIVES), rng.choice(NAMES)


def random_name(rng=None) -> str:
    adjective, name = random_parts(rng)
    return f"{adjective} {name}"
