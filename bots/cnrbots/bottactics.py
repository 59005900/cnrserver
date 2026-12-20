from __future__ import annotations

import math

HEAR_SHOTS = 30.0
HEAR_STEPS = 8.0

SPREAD_PARAMS = {
    2: (0.77, 0.10, 0.20, 1.53),
    3: (0.15, 0.90, 0.30, 0.60),
    4: (0.15, 0.90, 0.20, 0.62),
    5: (0.50, 0.10, 0.60, 0.79),
    6: (0.77, 0.10, 0.70, 1.53),
    7: (0.15, 0.60, 0.10, 0.36),
}
BODY_RADIUS = 0.55
HEAD_RADIUS = 0.15


def burst_growth(weapon_type: int, shots: int) -> float:
    add, _, _, add1 = SPREAD_PARAMS.get(weapon_type, SPREAD_PARAMS[5])
    return sum(add ** ((k + 1) ** add1) for k in range(max(0, shots)))


def error_degrees(e: float, weapon_type: int, shots: int, moving: float) -> float:
    _, base, mov, _ = SPREAD_PARAMS.get(weapon_type, SPREAD_PARAMS[5])
    return e * (base + burst_growth(weapon_type, shots) + mov * max(0.0, min(1.0, moving)))


def recovery_seconds(e: float) -> float:
    return 0.05 * e + 0.36


def cone_hit(spread_deg: float, aim_deg: float, distance: float, radius: float) -> float:
    r = math.hypot(max(spread_deg, 1e-6), max(aim_deg, 0.0))
    alpha = math.degrees(math.atan2(radius, max(0.3, distance)))
    rho = min(1.0, alpha / r)
    return 1.0 - (1.0 - rho * rho) ** 1.5
