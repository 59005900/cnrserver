from __future__ import annotations

import math

from . import bottactics as bt

CLOSE = 9.0


def hp_frac(who) -> float:
    hp = getattr(who, "hp", 100) or 0
    mx = getattr(who, "max_hp", 100) or 100
    return max(0.05, min(1.0, float(hp) / float(mx)))


def spread_e(bot) -> float:
    return float(bot.stats.spread_degrees) if bot.stats is not None else 2.0


def counter_strafe(bot, d: float) -> bool:
    if d <= CLOSE or bot.weapon.type in (1, 8):
        return False
    e = spread_e(bot)
    still = bt.error_degrees(e, bot.weapon.type, bot.burst_shots, 0.0)
    moving = bt.error_degrees(e, bot.weapon.type, bot.burst_shots, 1.0)
    return moving > still * 1.5


def adad(m, bot, facing: float, now: float, dt: float) -> None:
    if now >= bot.strafe_until or not bot.strafe_dir:
        bot.strafe_dir = -bot.strafe_dir if bot.strafe_dir else m.rng.choice((-1, 1))
        bot.strafe_until = now + m.rng.uniform(0.25, 0.6)
        if bot.target_d is not None and bot.target_d <= CLOSE + 3 \
                and m.rng.random() < float(bot.skill.get("strafe_jump_chance", 0.0)):
            m._jump(bot)
    m._strafe(bot, facing, now, dt)
    if not bot.strafe_dir:
        bot.strafe_dir = m.rng.choice((-1, 1))


def shoot(m, bot, key, who, distance: float, now: float, aim: dict | None = None) -> None:
    sk = {**bot.skill, **(aim or {})}
    if now < bot.reload_until or now < bot.next_shot:
        return
    if bot.ammo <= 0:
        m._start_reload(bot, now)
        return
    e = spread_e(bot)
    wtype = bot.weapon.type
    rec = bt.recovery_seconds(e)
    idle = now - bot.last_shot
    bot.burst_shots = int(bot.burst_shots * max(0.0, 1.0 - idle / rec)) if idle > 0 else bot.burst_shots
    if bot.vy != 0.0 and distance > CLOSE and wtype not in (1, 8):
        return
    moving = 1.0 if bot.status == 2 or bot.vy != 0.0 else 0.0
    settle = max(0.0, 1.0 - (now - bot.aim_since) / max(0.05, float(sk.get("aim_seconds", 0.15))))
    speed = getattr(who, "speed", None)
    if speed is None:
        speed = m._run_speed(who) if getattr(who, "status", 0) == 2 else 0.0
    speed = math.hypot(speed, 0.3 * (getattr(who, "vy", 0.0) or 0.0))
    lead = math.degrees(math.atan2(speed * float(sk.get("lead_latency", 0.05)), max(0.5, distance)))
    aim = float(sk.get("aim_error_degrees", 0.25)) * (1.0 + 3.0 * settle) + lead
    err = bt.error_degrees(e, wtype, bot.burst_shots, moving)
    tpos = getattr(who, "pos", None)
    shown, head_shown = m.exposure(bot.pos, tpos) if tpos else (1.0, True)
    if not shown:
        return
    value, hit_head, hit_body = expected(err, aim, distance, shown, head_shown, wtype)
    sps = max(0.1, float(sk["shots_per_second"]))
    if distance > CLOSE and bot.burst_shots > 0 and wtype not in (1, 8):
        fresh = expected(bt.error_degrees(e, wtype, 0, moving), aim, distance, shown, head_shown, wtype)[0]
        if value * (1.0 + rec * sps) < fresh:
            m._stop_firing(bot, now)
            return
    bot.next_shot = now + 1.0 / sps
    bot.ammo -= 1
    bot.burst_shots += 1
    bot.last_shot = now
    if not bot.firing:
        bot.firing = True
        m._rpc(bot, bot.view_id, 5, [2])
    bot.first_shot.setdefault(key, now)
    m._noise(bot.team, bot.nr, bot.pos, now)
    r = m.rng.random()
    if r < hit_head:
        m._apply_hit(bot, key, who, distance, True)
    elif r < hit_head + hit_body:
        m._apply_hit(bot, key, who, distance, False)


def expected(err: float, aim: float, distance: float, shown: float, head_shown: bool, wtype: int):
    if wtype == 1:
        return (0.9, 0.0, 0.9) if distance <= 2.5 else (0.0, 0.0, 0.0)
    body = bt.cone_hit(err, aim, distance, bt.BODY_RADIUS * math.sqrt(shown))
    head = bt.cone_hit(err, aim, distance, bt.HEAD_RADIUS) if head_shown else 0.0
    at_head = 4.0 * head + 0.5 * max(0.0, body - head)
    if head_shown and at_head > body:
        return at_head, head, max(0.0, body - head) * 0.5
    return body, 0.0, body
