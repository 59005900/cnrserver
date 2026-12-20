import hashlib
import json
from datetime import datetime, timezone

from ..game import settings
from .pages import hidden

HOME = {"": "None", "easter_2019": "Easter Carnival 2019", "xmas_2018": "Ice Carnival 2018",
        "sakura_festival_2019": "Sakura Festival 2019"}
TIMES = {"valid_time": "Earliest creation", "open_time": "Submissions open", "first_pick_time": "First vote opens",
         "official_filter_time": "Submissions and first vote close", "second_pick_time": "Final vote opens",
         "bulletin_time": "Final vote closes", "close_time": "Results close"}


def revision(values):
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def check(key, label, on, text_first=False):
    box = f'<input type="checkbox" name="{key}" value="1"{" checked" if on else ""}>'
    return f"<label>{label} {box}</label>" if text_first else f"<label>{box} {label}</label>"


def date(key, label, stamp):
    value = datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return f'<label>{label}<input required type="datetime-local" step="1" name="{key}" value="{value}"></label>'


def number(key, label, value):
    return f'<label>{label}<input required type="number" min="1" name="{key}" value="{value}"></label>'


def events_form(game, data):
    options = "".join(f'<option value="{k}"{" selected" if k == data["home_event"] else ""}>{v}</option>'
                      for k, v in HOME.items())
    return (f'<label>Home screen<select name="home_event">{options}</select></label>'
            '<p class="dim">Only one event can occupy the home screen. Ice Carnival has no home button in 8.2.0.</p>'
            '<h4>Independent events</h4>'
            + check("spring_festival_2019", "Spring Festival 2019", data["spring_festival_2019"], True)
            + check("xmas_2017", "Christmas 2017", data["xmas_2017"], True)
            + '<p class="dim">These events require a client patch or mod for full functionality in 8.2.0.</p>')


def season_form(game, data):
    out = f'<p>Season {game.seeds["season"]["index"]}</p>'
    out += date("start_time", "Starts", data["start_time"]) + date("end_time", "Ends", data["end_time"])
    out += '<div class="row"><span>Days active</span>' + "".join(check(f"day{i}", day, i in data["weekdays"])
           for i, day in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"), 1)) + '</div>'
    for key, label in (("open_second", "Daily opening"), ("close_second", "Daily closing")):
        seconds = data[key]
        value = f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}"
        out += f'<label>{label}<input type="time" required step="1" name="{key}" value="{value}"></label>'
    return out


def contest_form(game, data):
    start = settings.start_time(game, data)
    return (check("enabled", "Enable Workshop contest", data["enabled"], True)
            + number("id", "Contest ID", data["id"])
            + '<p class="dim">Use a new ID for a new contest. Prizes go out after results close.</p>'
            + "".join(date(k, title, start + data["times"][k]) for k, title in TIMES.items())
            + number("minimum_level", "Minimum voting level", data["minimum_level"])
            + number("finalists", "Finalists per category", data["finalists"]))


def render(v, game):
    if not hasattr(game, "file_settings"):
        settings.load(game)
    out = ['<h4 class="section" id="events">Events and schedules</h4>',
           '<p>For changes to be seen, players should sign in to the game again. All dates are in UTC.</p>',
           '<div class="boxes schedules">']
    for section, label, fields in (("events", "Events", events_form), ("season", "Season", season_form),
                                   ("contest", "Workshop contest", contest_form)):
        if section not in game.file_settings:
            continue
        data = settings.current(game, section)
        reset = ('<button name="reset" value="1" formnovalidate>Use file settings</button>'
                 if section in game.overrides else "")
        link = (f'<a href="/config/{section}/prizes">Edit prizes</a>' if section in ("season", "contest") else "")
        out.append(f'<form method="post" action="/config/{section}"><fieldset class="box settings">'
                   f'<legend>{label}</legend>{hidden(v)}<input type="hidden" name="revision" value="{revision(data)}">'
                   f'{fields(game, data)}<div class="row"><button>Save {label.lower()}</button>{reset}{link}</div></fieldset></form>')
    return "".join(out) + '</div>'


def update(game, section, form):
    if not hasattr(game, "file_settings"):
        settings.load(game)
    if section not in game.file_settings or revision(settings.current(game, section)) != form.get("revision"):
        raise ValueError("Settings changed. Reload before saving.")
    if form.get("reset") == "1":
        settings.save(game, section, None)
        return "Restored file settings."
    if section == "events":
        data = {"home_event": form["home_event"], "spring_festival_2019": form.get("spring_festival_2019") == "1",
                "xmas_2017": form.get("xmas_2017") == "1"}
    elif section == "season":
        data = {key: settings.parse_date(form[key]) for key in ("start_time", "end_time")}
        data.update({key: settings.parse_time(form[key]) for key in ("open_second", "close_second")})
        data["weekdays"] = [i for i in range(1, 8) if form.get(f"day{i}") == "1"]
    else:
        dates = {key: settings.parse_date(form[key]) for key in TIMES}
        start = dates["open_time"]
        data = {key: int(form[key]) for key in ("id", "minimum_level", "finalists")}
        if not all(1 <= n <= 2147483647 for n in data.values()):
            raise ValueError("Enter positive whole numbers for the contest settings.")
        data.update(enabled=form.get("enabled") == "1", start=start,
                    times={key: stamp - start for key, stamp in dates.items()})
    settings.save(game, section, data)
    return "Settings saved."
