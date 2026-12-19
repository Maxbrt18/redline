"""The questions a runner answers for their plan, as an HTML form, and their answers read.

`read` turns the posted form into the answers `runner_plan.RUNNER` declares, or names in
French each field to fix; `values` gives a form back the answers it was written from.
Numbers take a decimal comma or point. Two efforts or none: one alone fits no critical
speed.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from html import escape

from redline.analysis import critical_speed, runner_plan
from redline.coach import dates
from redline.coach.fr import plan_page as text
from redline.model import formats
from redline.model.vocabulary import RaceTerrain

from .plan_page import document

#: The efforts the form asks for.
EFFORTS = 2
WEEKDAYS = tuple(range(1, 8))
#: A Monday, to name the weekdays in the instance's locale.
MONDAY = dt.date(2030, 1, 7)
DATE = re.compile(formats.DATE)
CLOCK = re.compile(runner_plan.CLOCK)
PACE = re.compile(r"\d{1,2}:[0-5]\d")

#: Each answer read from a text field: its name, its words, whether it is required.
TEXTS = {
    "name": text.NAME, "race_date": text.RACE_DATE, "distance_km": text.RACE_DISTANCE,
    "goal_time": text.GOAL_TIME, "race_name": text.RACE_NAME, "weekly_km": text.WEEKLY_KM,
    "longest_km": text.LONGEST_KM, "held_km": text.HELD_KM, "easy_pace": text.EASY_PACE,
    "runs_per_week": text.RUNS,
}
#: The field a refusal of the plan is said next to.
REFUSED_AT = {"no_template": "distance_km", "race_too_soon": "race_date",
              "efforts_unfit": "efforts"}


def _number(raw: str, low: float, high: float, errors: dict[str, str], name: str,
            *, required: bool = True) -> float | None:
    if not raw:
        if required:
            errors[name] = text.REQUIRED
        return None
    try:
        value = float(raw.replace(",", "."))
    except ValueError:
        value = None
    if value is None or not low <= value <= high:
        errors[name] = text.NUMBER.format(low=f"{low:g}", high=f"{high:g}")
        return None
    return value


def _matched(raw: str, pattern: re.Pattern, shape: str, errors: dict[str, str], name: str,
             *, required: bool = True) -> str | None:
    if not raw:
        if required:
            errors[name] = text.REQUIRED
        return None
    if not pattern.fullmatch(raw):
        errors[name] = (text.DATE_FORMAT if pattern is DATE
                        else text.CLOCK_FORMAT.format(format=shape))
        return None
    if pattern is DATE:
        try:
            dt.date.fromisoformat(raw)
        except ValueError:
            errors[name] = text.DATE_FORMAT
            return None
    return raw


def _days(raw: Sequence[str]) -> list[int]:
    return sorted({int(day) for day in raw if day in {str(day) for day in WEEKDAYS}})


def read(form: Mapping[str, Sequence[str]]) -> tuple[dict | None, dict[str, str], dict]:
    """The answers the form gives, or None and the French error of each field to fix;
    and the values to show the form again with."""
    def one(name: str) -> str:
        return (form.get(name) or [""])[0].strip()

    values: dict = {name: one(name) for name in TEXTS}
    values |= {"terrain": one("terrain"), "days": _days(form.get("days") or []),
               "long_run_days": _days(form.get("long_run_days") or [])}
    for index in range(1, EFFORTS + 1):
        for part in ("distance_m", "time", "date"):
            values[f"effort{index}_{part}"] = one(f"effort{index}_{part}")
    errors: dict[str, str] = {}
    race = {"date": _matched(values["race_date"], DATE, "", errors, "race_date"),
            "distance_km": _number(values["distance_km"], 1, 400, errors, "distance_km"),
            "terrain": values["terrain"] if values["terrain"] in tuple(RaceTerrain) else None}
    if race["terrain"] is None:
        errors["terrain"] = text.REQUIRED
    goal = _matched(values["goal_time"], CLOCK, "H:MM:SS", errors, "goal_time", required=False)
    if goal:
        race["goal_time"] = goal
    if values["race_name"]:
        race["name"] = values["race_name"][:80]
    running = {
        "weekly_km": _number(values["weekly_km"], 0, 300, errors, "weekly_km"),
        "longest_km": _number(values["longest_km"], 0, 100, errors, "longest_km"),
        "easy_pace": _matched(values["easy_pace"], PACE, "M:SS", errors, "easy_pace"),
        "runs_per_week": _number(values["runs_per_week"], 1, 14, errors, "runs_per_week"),
        "days": values["days"],
    }
    if not values["days"]:
        errors["days"] = text.DAYS_NEEDED
    held = _number(values["held_km"], 0, 300, errors, "held_km", required=False)
    if held is not None:
        running["held_km"] = held
    if values["long_run_days"]:
        running["long_run_days"] = values["long_run_days"]
    efforts = []
    for index in range(1, EFFORTS + 1):
        parts = [values[f"effort{index}_{part}"] for part in ("distance_m", "time", "date")]
        if not any(parts):
            continue
        if not all(parts):
            errors["efforts"] = text.EFFORT_PARTIAL
            continue
        found = {"distance_m": _number(parts[0], 100, 50000, errors, "efforts"),
                 "time": _matched(parts[1], CLOCK, "MM:SS", errors, "efforts"),
                 "date": _matched(parts[2], DATE, "", errors, "efforts")}
        if found["distance_m"] is not None and found["time"] and found["date"]:
            efforts.append({**found, "distance_m": int(found["distance_m"])})
    if len(efforts) == 1 and "efforts" not in errors:
        errors["efforts"] = text.EFFORTS_PAIR
    if errors:
        return None, errors, values
    runs = running["runs_per_week"]
    assert isinstance(runs, float)
    answers: dict = {"race": race, "running": {**running, "runs_per_week": int(runs)}}
    if values["name"]:
        answers["name"] = values["name"][:40]
    if efforts:
        answers["efforts"] = efforts
    return runner_plan.RUNNER.validate(answers, "answers"), {}, values


def values(answers: dict | None) -> dict:
    """The form's values for the answers a plan was written from; empty without them."""
    if answers is None:
        return {"days": [], "long_run_days": [], "terrain": RaceTerrain.ROAD}
    race, running = answers["race"], answers["running"]

    def shown(value: float | None) -> str:
        return "" if value is None else f"{value:g}".replace(".", ",")

    found = {"name": answers.get("name", ""), "race_date": race["date"],
             "distance_km": shown(race["distance_km"]), "terrain": race["terrain"],
             "goal_time": race.get("goal_time", ""), "race_name": race.get("name", ""),
             "weekly_km": shown(running["weekly_km"]),
             "longest_km": shown(running["longest_km"]),
             "held_km": shown(running.get("held_km")), "easy_pace": running["easy_pace"],
             "runs_per_week": str(running["runs_per_week"]), "days": running["days"],
             "long_run_days": running.get("long_run_days", [])}
    for index, effort in enumerate(answers.get("efforts") or [], start=1):
        found |= {f"effort{index}_distance_m": str(effort["distance_m"]),
                  f"effort{index}_time": effort["time"], f"effort{index}_date": effort["date"]}
    return found


# ------------------------------------------------------------------ the form


def _error(errors: dict[str, str], name: str) -> str:
    return f'<p class="error">{escape(errors[name])}</p>' if name in errors else ""


def _input(name: str, kind: str, values: dict, errors: dict[str, str], **attributes) -> str:
    label, hint = TEXTS[name]
    extra = "".join(f' {key.replace("_", "-")}="{escape(str(value))}"'
                    for key, value in attributes.items())
    return (f'<div class="field{" invalid" if name in errors else ""}">'
            f'<label for="{name}">{escape(label)}</label>'
            + (f'<p class="hint">{escape(hint)}</p>' if hint else "")
            + f'<input type="{kind}" id="{name}" name="{name}" '
            f'value="{escape(str(values.get(name, "")))}"{extra}>'
            + _error(errors, name) + "</div>")


def _choices(name: str, words: tuple[str, str], chosen: Sequence[int],
             errors: dict[str, str]) -> str:
    label, hint = words
    boxes = "".join(
        f'<label><input type="checkbox" name="{name}" value="{day}"'
        f'{" checked" if day in chosen else ""}> '
        f'{escape(dates.weekday(MONDAY + dt.timedelta(days=day - 1)))}</label>'
        for day in WEEKDAYS)
    return (f'<fieldset><legend>{escape(label)}</legend>'
            + (f'<p class="hint">{escape(hint)}</p>' if hint else "")
            + f'<div class="choices">{boxes}</div>{_error(errors, name)}</fieldset>')


def _terrain(values: dict, errors: dict[str, str]) -> str:
    label, _ = text.RACE_TERRAIN
    radios = "".join(
        f'<label><input type="radio" name="terrain" value="{slug}"'
        f'{" checked" if values.get("terrain") == slug else ""}> {escape(words)}</label>'
        for slug, words in text.TERRAIN_CHOICES.items())
    return (f'<fieldset><legend>{escape(label)}</legend><div class="choices">{radios}</div>'
            f'{_error(errors, "terrain")}</fieldset>')


def _efforts(values: dict, errors: dict[str, str]) -> str:
    rows = "".join(
        f'<p class="hint">{escape(text.EFFORT.format(number=index))}</p><div class="pair">'
        f'<input type="number" inputmode="numeric" name="effort{index}_distance_m" '
        f'aria-label="{escape(text.EFFORT_DISTANCE)}" placeholder="{escape(text.EFFORT_DISTANCE)}" '
        f'value="{escape(values.get(f"effort{index}_distance_m", ""))}">'
        f'<input type="text" name="effort{index}_time" aria-label="{escape(text.EFFORT_TIME)}" '
        f'placeholder="MM:SS" value="{escape(values.get(f"effort{index}_time", ""))}">'
        f'<input type="date" name="effort{index}_date" aria-label="{escape(text.EFFORT_DATE)}" '
        f'value="{escape(values.get(f"effort{index}_date", ""))}"></div>'
        for index in range(1, EFFORTS + 1))
    return (f'<h2>{escape(text.EFFORTS_SECTION)}</h2><div class="box">'
            f'<p class="hint">{escape(text.EFFORTS_HINT)}</p>{rows}'
            f'{_error(errors, "efforts")}</div>')


def render(values: dict, errors: dict[str, str], *, written: bool, plan_href: str) -> str:
    """The form, filled with `values`, each error next to its field."""
    alert = f'<p class="alert">{escape(text.FORM_ERRORS)}</p>' if errors else ""
    back = (f'<p><a href="{escape(plan_href)}">{escape(text.BACK)}</a></p>'
            if written else "")
    def section(title: str, content: str) -> str:
        return f'<h2>{escape(title)}</h2><div class="box">{content}</div>'

    fields = (
        '<div class="box">'
        + _input("name", "text", values, errors, maxlength=40, autocomplete="given-name")
        + "</div>"
        + section(text.RACE_SECTION,
                  _input("race_date", "date", values, errors, required=True)
                  + _input("distance_km", "text", values, errors, inputmode="decimal",
                           required=True)
                  + _terrain(values, errors)
                  + _input("goal_time", "text", values, errors, placeholder="1:45:00")
                  + _input("race_name", "text", values, errors, maxlength=80))
        + section(text.RUNNING_SECTION,
                  _input("weekly_km", "text", values, errors, inputmode="decimal",
                         required=True)
                  + _input("longest_km", "text", values, errors, inputmode="decimal",
                           required=True)
                  + _input("held_km", "text", values, errors, inputmode="decimal")
                  + _input("easy_pace", "text", values, errors, placeholder="6:15",
                           required=True))
        + section(text.WEEK_SECTION,
                  _input("runs_per_week", "number", values, errors, min=1, max=14,
                         required=True)
                  + _choices("days", text.DAYS, values.get("days", []), errors)
                  + _choices("long_run_days", text.LONG_DAYS, values.get("long_run_days", []),
                             errors))
        + _efforts(values, errors))
    submit = text.SUBMIT_AGAIN if written else text.SUBMIT
    body = (f'<header class="paper"><h1>{escape(text.FORM_TITLE)}</h1>'
            f'<p>{escape(text.FORM_INTRO)}</p>{back}</header>{alert}'
            f'<form method="post">{fields}<button type="submit">{escape(submit)}</button>'
            f"</form>")
    return document(text.FORM_TITLE, body)


def refused(refusal: runner_plan.Refusal) -> dict[str, str]:
    """The form's error for a plan the answers cannot give: for efforts, why they fit
    nothing."""
    if refusal.gap is not None:
        words = text.EFFORTS_GAPS[refusal.gap].format(
            low=f"{critical_speed.FIT_MIN_MINUTES:g}", high=f"{critical_speed.FIT_MAX_MINUTES:g}",
            spread=f"{critical_speed.FIT_MIN_SPREAD_MINUTES:g}")
    else:
        words = text.REFUSALS[refusal.reason]
    return {REFUSED_AT[refusal.reason]: words}
