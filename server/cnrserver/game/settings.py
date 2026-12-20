from copy import deepcopy
from datetime import datetime, time, timezone

from . import contest, events, mail

HOME = {"easter_2019": ("event_easter2019", "event"), "xmas_2018": ("event_xmas2018", "event"),
        "sakura_festival_2019": ("events", "sakura_festival_2019")}
FIELDS = {"season": ("start_time", "end_time", "weekdays", "open_second", "close_second"),
          "contest": ("enabled", "id", "start", "times", "minimum_level", "finalists")}


def load(game):
    game.config = game.config.copy()
    spring = game.seeds.get("event_spring2019", {}).get("spring_festival_2019", {})
    home = events.home_event(game)
    flags = {key: game.seeds.get(file, {}).get(group, {}).get("enabled", True)
             for key, (file, group) in HOME.items()}
    game.file_settings = {"events": {
        "home_event": home if flags.get(home) else "",
        "spring_festival_2019": game.config.get("spring_festival_2019", spring.get("enabled", True)),
        "xmas_2017": game.seeds.get("event_xmas2017", {}).get("event", {}).get("enabled", False)}}
    game.home_flags = flags
    for section, keys in FIELDS.items():
        seed = game.seeds.get(section, {})
        if all(k in seed for k in keys):
            game.file_settings[section] = deepcopy({k: seed[k] for k in keys})
    game.overrides = game.storage.game_settings()
    for section, values in game.overrides.items():
        if section in game.file_settings:
            apply(game, section, values)


def current(game, section):
    return game.overrides.get(section, game.file_settings[section])


def apply(game, section, values):
    if section == "events":
        home = values["home_event"]
        game.config.update(home_event=home, spring_festival_2019=values["spring_festival_2019"])
        for name, (file, group) in HOME.items():
            if file in game.seeds:
                game.seeds[file][group]["enabled"] = name == home or game.home_flags[name]
        if "event_xmas2017" in game.seeds:
            game.seeds["event_xmas2017"]["event"]["enabled"] = values["xmas_2017"]
    else:
        game.seeds[section].update(values)
        if section == "contest" and hasattr(game, "refresh_contest"):
            game.refresh_contest()


def start_time(game, values):
    if values["start"] != "auto":
        return values["start"]
    row = game.storage.workshop.single("SELECT start FROM contest_calendar WHERE contest=?", values["id"])
    return row[0] if row else game.now()


def validate_contest(game, values, reset):
    seed = {**game.seeds["contest"], **values}
    if any(not 1 <= values[k] <= 2147483647 for k in ("minimum_level", "finalists", "id")):
        raise ValueError("Invalid contest ID, voting level or finalist count.")
    info = contest.build_schedule(seed, start_time(game, values))
    old = current(game, "contest")
    db = game.storage.workshop
    settled = db.single("SELECT 1 FROM contest_calendar WHERE contest=? AND settled=1", info.id)
    if values["id"] != old["id"]:
        previous = db.single("SELECT settled FROM contest_calendar WHERE contest=?", old["id"])
        if previous and not previous[0] and db.single("SELECT 1 FROM contest_entries WHERE contest=?", old["id"]):
            raise ValueError("Finish the current contest and deliver its prizes before changing IDs.")
        if not reset and db.single("SELECT 1 FROM contest_calendar WHERE contest=?", info.id):
            raise ValueError("Choose an unused contest ID.")
    if reset and info.closeTime <= game.now():
        return
    if values["enabled"] and info.closeTime <= game.now():
        raise ValueError("Set the contest closing time in the future.")
    if values["enabled"] and settled:
        raise ValueError("This contest has paid out. Choose a new ID.")
    if db.single("SELECT 1 FROM contest_entries WHERE contest=?", info.id) and info.openTime > game.now():
        raise ValueError("This contest already has entries. Keep submissions open or disable the contest.")
    if db.single("SELECT 1 FROM contest_votes WHERE contest=? AND round=2", info.id):
        if game.now() < info.secondPickTime or values["finalists"] != old["finalists"]:
            raise ValueError("Final voting has started. Keep the finalist count and final voting round.")


def save(game, section, changes):
    if section not in game.file_settings:
        raise ValueError("Unknown settings group.")
    values = game.file_settings[section] if changes is None else changes
    if section == "events":
        home = values["home_event"]
        if home and (home not in events.HOME_SLOT or HOME[home][0] not in game.seeds):
            raise ValueError("Choose one available home event.")
        if values["spring_festival_2019"] and not game.seeds.get("event_spring2019", {}).get("spring_festival_2019", {}).get("pool"):
            raise ValueError("Spring Festival needs a prize pool.")
    elif section == "season":
        if values["start_time"] >= values["end_time"] or values["open_second"] >= values["close_second"]:
            raise ValueError("Season end and daily closing time must follow their opening times.")
        if not values["weekdays"] or not set(values["weekdays"]) <= set(range(1, 8)):
            raise ValueError("Select at least one weekday.")
    elif section == "contest":
        validate_contest(game, values, changes is None)
    old = current(game, section)
    game.storage.save_settings(section, changes)
    if changes is None:
        game.overrides.pop(section, None)
    else:
        game.overrides[section] = changes
    if section == "contest" and values != old:
        mail.store(game).clear_announcements(old["id"])
    apply(game, section, values)


def parse_date(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo or dt.year < 1970 or dt.year > 2038:
        raise ValueError("Enter a UTC date between 1970 and January 2038.")
    stamp = int(dt.replace(tzinfo=timezone.utc).timestamp())
    if stamp > 2147483647:
        raise ValueError("The client only supports dates through 2038-01-19 03:14:07 UTC.")
    return stamp


def parse_time(value):
    t = time.fromisoformat(value)
    if t.tzinfo:
        raise ValueError("Use a UTC time without an offset.")
    return t.hour * 3600 + t.minute * 60 + t.second
