from __future__ import annotations

import logging
import random
from zipfile import BadZipFile, ZipFile

from google.protobuf.message import DecodeError

from ..proto import message
from . import hooks, profile, rewards as R
from .shop import DEFAULT_CONFIG

COMMON = "riovox.protocol.common.client."
ONLINE, DAILY, DAILY_ATP, ROOKIE, VIP, EVENT_VIP = range(6)
ORDER, ONE_OF = 0, 1
ONLINE_SECONDS = "4"
log = logging.getLogger(__name__)


def _load(game):
    try:
        with ZipFile(game.config.get("catalog_path", DEFAULT_CONFIG)) as z:
            tasks = message(COMMON + "AllTasks").FromString(z.read("task.data")).tasks
            achievements = message(COMMON + "AllAchievements").FromString(z.read("achievement.data")).achievements
            return dict(tasks), dict(achievements)
    except (OSError, KeyError, BadZipFile, DecodeError) as exc:
        log.warning("Tasks disabled, cannot load the client catalogue: %s", exc)
        return {}, {}


def catalog(game):
    if not hasattr(game, "task_catalog"):
        game.task_catalog = _load(game)
    return game.task_catalog


def today(game) -> int:
    return game.now() // 86400


def _state(game, rec):
    return rec.extra.setdefault("tasks", {"day": -1, "list": {}, "limits": {}})


def _new_day(game, rec):
    tasks, _ = catalog(game)
    state = _state(game, rec)
    state.update(day=today(game), list={}, limits={})
    groups: dict[int, list] = {}
    daily = game.seeds.get("tasks", {}).get("daily", {})
    for tid, t in sorted(tasks.items()):
        if t.type == DAILY and tid not in daily.get("excluded_ids", ()):
            groups.setdefault(t.randomType, []).append(tid)
        elif t.type == ONLINE or (t.type == VIP and daily.get("include_vip", True)):
            state["list"][str(tid)] = [0, 0, 0]
    for ids in groups.values():
        tid = random.choice(ids)
        t = tasks[tid]
        level = random.randrange(len(t.levels)) if t.style == ONE_OF else 0
        state["list"][str(tid)] = [level, 0, 0]
    return state


def _rookie(game, rec):
    tasks, _ = catalog(game)
    rookie = rec.extra.setdefault("rookie", {"start": today(game), "stage": 0, "list": {}})
    stages = sorted({tid // 100 % 100 for tid, t in tasks.items() if t.type == ROOKIE})
    days = int(game.seeds.get("tasks", {}).get("rookie", {}).get("days_per_stage", 1))
    while True:
        stage_ids = [tid for tid, t in tasks.items() if t.type == ROOKIE and tid // 100 % 100 == rookie["stage"]]
        if not rookie["list"] and stage_ids:
            rookie["list"] = {str(tid): [0, 0, 0] for tid in sorted(stage_ids)}
        done = rookie["list"] and all(v[2] > 0 for v in rookie["list"].values())
        later = [s for s in stages if s > rookie["stage"]]
        if not (done and later and today(game) - rookie["start"] >= days * later[0]):
            return rookie
        rookie["stage"], rookie["list"] = later[0], {}


def ensure_day(game, entity) -> bool:
    rec = profile.avatar_record(entity)
    state = _state(game, rec)
    new = state["day"] != today(game)
    if new:
        _new_day(game, rec)
        entity.data["online_since"] = game.now()
    for extra in hooks.get(game, "daily_tasks"):
        for tid in extra(entity):
            if tid in catalog(game)[0]:
                state["list"].setdefault(str(tid), [0, 0, 0])
    return new


def online_seconds(game, entity) -> int:
    state = _state(game, profile.avatar_record(entity))
    since = entity.data.get("online_since", game.now())
    return int(state["limits"].get(ONLINE_SECONDS, 0)) + max(0, game.now() - since)


def add_limit(game, entity, key: int, n: int = 1) -> int:
    ensure_day(game, entity)
    limits = _state(game, profile.avatar_record(entity))["limits"]
    limits[str(key)] = limits.get(str(key), 0) + n
    return limits[str(key)]


def limit(game, entity, key: int) -> int:
    ensure_day(game, entity)
    return _state(game, profile.avatar_record(entity))["limits"].get(str(key), 0)


def _entries(game, rec):
    state, rookie = _state(game, rec), _rookie(game, rec)
    return {**state["list"], **rookie["list"]}


def _task_list(entries, only=None):
    tl = message(COMMON + "TaskList")()
    for key, (level, cur, got) in sorted(entries.items(), key=lambda kv: int(kv[0])):
        if only is None or key in only:
            tl.list.add(taskId=int(key), level=level, curNum=cur, gettedIndex=got)
    return tl


def daily_content(game, entity):
    rec = profile.avatar_record(entity)
    state = _state(game, rec)
    dc = message(COMMON + "DailyContent")(createTime=state["day"] * 86400)
    entries = _entries(game, rec)
    if "10101" in entries and rec.extra.get("friends"):
        entries["10101"][1] = 1
    if "10602" in entries and not entries["10602"][1]:
        data = profile.avatar_data_message(rec)
        custom = data.ugcItems.get(1)
        if any(w.grade > 3 for w in data.systemWeapons.values()) or (
                custom and any(w.extraData.grade > 3 for w in custom.weapons.properties.values())):
            entries["10602"][1] = 1
    dc.tasks.CopyFrom(_task_list(entries))
    for key, value in state["limits"].items():
        dc.dailyLimit[int(key)] = int(value)
    dc.dailyLimit[int(ONLINE_SECONDS)] = online_seconds(game, entity)
    if rec.extra.get("vip_draw_day") == today(game):
        dc.dailyLimit[7] = max(dc.dailyLimit[7], 1)
    day, count = rec.extra.get("armor_free_reforge", (-1, 0))
    if day == today(game):
        dc.dailyLimit[9] = count
    return dc


def push(game, entity) -> None:
    entity.client.onDailyContent(daily_content(game, entity).SerializeToString())


def _current(game, entity, tid, entry):
    tasks, _ = catalog(game)
    t = tasks[tid]
    if t.type == ONLINE:
        return online_seconds(game, entity)
    if t.type == VIP:
        return int(entity.props.get("subscriptionExpiryTime", 0) > game.now())
    if t.type == ROOKIE and tid % 100 == 3:
        return entity.props.get("level", 1)
    for computed in hooks.get(game, "task_current"):
        value = computed(entity, tid)
        if value is not None:
            return value
    return entry[1]


def record(game, entity, kind: str, amount: int = 1, value: int | None = None) -> None:
    _advance(game, entity, {kind: amount}, value)


def _advance(game, entity, amounts, value=None):
    if ensure_day(game, entity):
        push(game, entity)
    seeds = game.seeds.get("tasks", {})
    rec = profile.avatar_record(entity)
    tasks, achievements = catalog(game)
    changed = set()
    for key, entry in _entries(game, rec).items():
        kind = seeds.get("progress", {}).get(key)
        if kind in amounts and entry[2] == 0:
            amount = amounts[kind]
            t = tasks[int(key)]
            if kind in ("friend", "weapon_grade_b"):
                new = 1
            else:
                new = entry[1] + amount if t.style == ORDER else min(entry[1] + amount, t.levels[entry[0]].goal)
            if new != entry[1]:
                entry[1] = new
                changed.add(key)
    if changed:
        entity.client.onTaskUpdate(_task_list(_entries(game, rec), changed).SerializeToString())
    ach = rec.avatar_data.setdefault("achievements", {}).setdefault("achievements", {})
    for aid, akind in seeds.get("achievements", {}).items():
        if akind in amounts and int(aid) in achievements:
            amount = amounts[akind]
            old = ach.get(aid, 0)
            new = max(old, value if value is not None else amount) if akind == "story" else old + amount
            if new != old:
                ach[aid] = new
                entity.client.onAchievementUpdate(int(aid), new)
    profile.save(game, entity)


def record_match(game, entity, mode: str, *, won: bool, kills=0, headshots=0, multi_kills=0, sniper_kills=0,
                 pistol_kills=0, shotgun_kills=0, goldlike_kills=0, seconds=0, rounds=0, custom_map=False):
    events = [(f"match:{mode}", 1), (f"win:{mode}", int(won)), ("kill", kills), (f"kill:{mode}", kills),
              ("kill_custom_map" if custom_map else "kill_system_map", kills), ("headshot", headshots),
              ("multi_kill", multi_kills), ("sniper_kill", sniper_kills), ("pistol_kill", pistol_kills),
              ("shotgun_kill", shotgun_kills), ("goldlike_kill", goldlike_kills), (f"round:{mode}", rounds),
              ("custom_playtime", seconds if custom_map else 0)]
    _advance(game, entity, {kind: amount for kind, amount in events if amount > 0})


def _choose_rewards(rec, level):
    for index, rl in enumerate(level.rewardLists):
        if not all(R.owned(rec, r) for r in rl.rewards):
            return index
    return len(level.rewardLists) - 1


def register(registry, game):
    catalog(game)

    @registry.on_created("Avatar")
    def login(entity):
        entity.data["online_since"] = game.now()
        if not catalog(game)[0]:
            return
        ensure_day(game, entity)
        profile.save(game, entity)
        push(game, entity)

    @registry.on_destroyed("Avatar")
    def logout(entity):
        if "avatar" not in entity.data or not catalog(game)[0]:
            return
        if not ensure_day(game, entity):
            rec = profile.avatar_record(entity)
            _state(game, rec)["limits"][ONLINE_SECONDS] = online_seconds(game, entity)
        game.avatars.save(profile.avatar_record(entity))

    @registry.req("Avatar", "reqReceiveTaskReward")
    def receive(entity, task_id):
        reply = entity.client.onReceiveTaskRewardResult
        if ensure_day(game, entity):
            push(game, entity)
        tasks, _ = catalog(game)
        rec = profile.avatar_record(entity)
        entry = _entries(game, rec).get(str(task_id))
        if entry is None or task_id not in tasks:
            return reply(201, task_id, b"")
        t = tasks[task_id]
        level = t.levels[entry[0]]
        if entry[2] > 0 or _current(game, entity, task_id, entry) < level.goal or not level.rewardLists:
            return reply(-1, task_id, b"")
        index = _choose_rewards(rec, level)
        items = list(level.rewardLists[index].rewards)
        for swap in hooks.get(game, "task_rewards"):
            changed = swap(entity, task_id, items)
            if changed is not None:
                items = changed
                break
        granted = R.grant(game, entity, items, save=False)
        if t.style == ORDER and entry[0] + 1 < len(t.levels):
            entry[0], entry[2] = entry[0] + 1, 0
        else:
            entry[2] = index + 1
        before = rec.extra["rookie"]["stage"]
        advanced = _rookie(game, rec)["stage"] != before
        profile.save(game, entity)
        reply(200, task_id, granted.SerializeToString())
        if advanced:
            push(game, entity)
        else:
            entity.client.onTaskUpdate(_task_list(_entries(game, rec), {str(task_id)}).SerializeToString())

    @registry.req("Avatar", "reqReceiveAchievementReward")
    def achievement(entity, achievement_id):
        reply = entity.client.onReceiveAchievementRewardResult
        _, achievements = catalog(game)
        props = achievements.get(achievement_id)
        if props is None:
            return reply(201, achievement_id, 0, b"")
        data = profile.avatar_record(entity).avatar_data.setdefault("achievements", {})
        got = data.setdefault("recordGots", {}).get(str(achievement_id), 0)
        value = entity.props.get("level", 1) if achievement_id == 1 else \
            data.get("achievements", {}).get(str(achievement_id), 0)
        if got >= len(props.levels) or value < props.levels[got].goal:
            return reply(-1, achievement_id, got, b"")
        granted = R.grant(game, entity, list(props.levels[got].rewardList.rewards), save=False)
        data["recordGots"][str(achievement_id)] = got + 1
        profile.save(game, entity)
        reply(200, achievement_id, got + 1, granted.SerializeToString())
