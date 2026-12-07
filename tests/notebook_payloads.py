"""What the notebook API answers, as the iOS app's fixtures.

tests/test_notebook_contract.py reads each payload against `redline.model.notebook_views`,
so a key the service renames breaks a fixture too.
"""

from __future__ import annotations

from redline.coach.fr import session_labels
from redline.model import notebook_views as views

CURRENT_WEEK = "2026-W41"
PREVIOUS_WEEK = "2026-W40"
KNEE = {"zone": "knee", "label": "Genou"}
#: The fixture's morning-trace scale, as the wake question offers it.
TRACE_LEVELS = [{"slug": "none", "label": "aucune", "alerts": False},
                {"slug": "very-light", "label": "très légère", "alerts": False},
                {"slug": "light", "label": "légère", "alerts": False},
                {"slug": "clear", "label": "nette", "alerts": True}]
#: The fixture's effort pains, from its lowest level to its severe one, and its cap.
PAIN_VALUES = [0, 0.5, 1, 1.5, 2, 2.5, 3]
PAIN_CAP = 2


def ef(identifier, date, status="planned", fact=None):
    """An easy run of the plan, carrying the fact of its observation once done."""
    return {
        "id": identifier,
        "date": date,
        "title": "EF, permis accompagné",
        "kind": "run",
        "workout": "easy",
        "status": status,
        "start_time": None,
        "location": None,
        "note": "Tu choisis la durée.",
        "planned": ["≤55 min", "RPE 2-3", "Z1-Z2, 130-157 bpm"],
        "fact": fact,
        "entry_id": None,
        "transition": None,
        "change": None,
        "targets": {"duration_cap_min": 55, "hr_cap_bpm": 157},
        "key": None,
    }


def strip_day(day, letter):
    return {
        "date": f"2026-10-{day:02d}",
        "letter": letter,
        "abbr": session_labels.short("rest" if day == 5 else "long" if day == 11 else "easy"),
        "today": day == 9,
        "done_km": 8.35 if day == 6 else None,
        "planned_km": 16 if day == 11 else None,
        "planned_label": "≤55′" if day == 9 else None,
        "long": day == 11,
        "rest": day == 5,
    }


def past_week(number, monday, km_done, km_target):
    return {
        "week": f"2026-W{number}",
        "monday": monday,
        "km_done": km_done,
        "km_target": km_target,
        "review": None,
    }


ENTRY = {
    "id": "one",
    "kind": "monthly",
    "title": "Monthly · 2026-09",
    "period": "2026-09",
    "occurred_on": "2026-09-01",
    "created_at": "2026-09-01 08:00:00+00:00",
    "origin": "delivery",
}

#: The review of the week before the fixture's.
REVIEW = {
    **ENTRY,
    "id": "review-w40",
    "kind": "weekly",
    "title": "Weekly · 2026-W40",
    "period": PREVIOUS_WEEK,
    "occurred_on": "2026-10-04",
    "created_at": "2026-10-04 19:00:00+00:00",
}

STRENGTH = {
    "id": "w41-ven-renfo",
    "date": "2026-10-09",
    "title": "Renfo, séance unique",
    "kind": "strength",
    "workout": "strength",
    "status": "planned",
    "start_time": None,
    "location": None,
    "note": None,
    "planned": [],
    "fact": None,
    "entry_id": None,
    "transition": None,
    "change": None,
    "targets": {},
    "key": None,
}

DONE = ef("w41-mar-ef", "2026-10-06", "done", {
    "observation_id": "6b0f3c1e-1d1a-4a39-9e0d-5c1b0b5d2f11",
    "kind": "easy",
    "date": "2026-10-06",
    "km": 8.35,
    "duration_min": 48,
    "hr_avg": 162,
    "rpe": 3,
    "pains": [{**KNEE, "value": 0.5}],
    "enjoyment": 8,
    "dplus": 20,
    "started_at": "2026-10-06T07:10:00+02:00",
    "over": ["hr_avg"],
})

DETAIL = {
    "id": DONE["fact"]["observation_id"],
    "date": "2026-10-06",
    "kind": "easy",
    "title": DONE["title"],
    "workout": "easy",
    "quality": False,
    "strava_id": None,
    "fact": {**DONE["fact"], "moving_s": 2880, "hr_max": None, "cadence": None, "reserve": None,
             "rpe_expected": {"low": 2, "high": 4, "sessions": 6}},
    "plan": {"targets": DONE["targets"], "note": None, "key": None},
    "ask": None,
    "wake": {"zones": [{**KNEE, "before": None, "after": None}], "after_due": False},
    "phases": None,
    "reps": None,
    "reading": None,
    "km": None,
    "stops": None,
    "drift": None,
    "series": None,
    "hr_bounds": None,
    "zones": None,
    "previous": None,
    "weather": None,
    "gear": None,
    "week": {
        "week": CURRENT_WEEK,
        "current": True,
        "km_done": 14.06,
        "km_target": 41,
        "runs_done": 2,
        "runs_planned": 5,
        "next": None,
    },
}

TOTALS = {
    "km_done": 14.06,
    "km_target": 41,
    "runs_done": 2,
    "runs_planned": 5,
    "dplus": 27,
    "strength_done": 1,
    "strength_planned": 2,
    "load": 25,
    "pain_peaks": [{**KNEE, "peak": 1.0}],
}

STRIP = [strip_day(day, letter)
         for day, letter in zip(range(5, 12), "LMMJVSD", strict=True)]

#: A strength session of the day: one exercise of each measure, a per-leg dose, a rest, the
#: pain guardrail on the knee.
STRENGTH_SESSION_OF_DAY = {
    "sid": "w41-renfo-a",
    "session": "renfo-a",
    "title": "Renfo A",
    "rule": "Arrêter une série si la douleur dépasse 3.",
    "date": "vendredi 9 octobre",
    "duration_min": 30,
    "note": "Charge stable cette semaine.",
    "gate": {"zone": "knee", "pain_max": 3, "drop": ["sauts"],
             "say": "Genou au-dessus de 3 : les sauts sautent aujourd'hui."},
    "exercises": [
        {"slug": "mollets", "name": "Mollets sur une jambe", "target": "Mollets",
         "cue": "Monter haut, descendre lentement.", "equipment": ["Marche"],
         "load": {"kg": 8.0, "count": 1}, "last": "D 12, 12 · G 11, 12",
         "dose": {"measure": "reps", "text": "2 × 10-12 par jambe",
                  "current_text": "10-12 répétitions", "counts": [10, 11, 12], "rest_s": 60,
                  "slots": [{"n": 1, "of": 2, "s": "d", "t": 12}, {"n": 1, "of": 2, "s": "g", "t": 12},
                            {"n": 2, "of": 2, "s": "d", "t": 12}, {"n": 2, "of": 2, "s": "g", "t": 12}]}},
        {"slug": "gainage", "name": "Gainage ventral", "target": "Tronc", "cue": "",
         "equipment": [], "load": None,
         "dose": {"measure": "time", "text": "2 × 45 s", "current_text": "45 s", "rest_s": 30,
                  "slots": [{"n": 1, "of": 2, "t": 45}, {"n": 2, "of": 2, "t": 45}]}},
        {"slug": "sauts", "name": "Sauts sur place", "target": "Pieds", "cue": "",
         "equipment": [], "load": None,
         "dose": {"measure": "contacts", "text": "20 contacts, par blocs de 10",
                  "current_text": "10 contacts", "rest_s": 30,
                  "slots": [{"n": 1, "of": 2, "t": 10}, {"n": 2, "of": 2, "t": 10}]}},
        {"slug": "pompes", "name": "Pompes", "target": "Haut du corps", "cue": "",
         "equipment": [], "load": {"kg": 0.0, "count": 1},
         "dose": {"measure": "amrap", "text": "1 × jusqu'à fatigue",
                  "current_text": "Jusqu'à échec technique",
                  "slots": [{"n": 1, "of": 1}]}},
    ],
}

#: The same session resolved from its link, with the previous one of its routine.
STRENGTH_SESSION = {
    "status": "ok",
    "session": {**STRENGTH_SESSION_OF_DAY, "expires_at": 4_102_444_800},
    "previous_session": {**STRENGTH_SESSION_OF_DAY, "sid": "w40-renfo-a", "exercises": [
        {**exercise, "dose": {**exercise["dose"], "text": "2 × 10 par jambe"}}
        if exercise["slug"] == "mollets" else exercise
        for exercise in STRENGTH_SESSION_OF_DAY["exercises"] if exercise["slug"] != "pompes"]},
    "zones": [KNEE],
    "cues": {"mollets": ["Genou tendu, monter sur la pointe.", "Trois secondes pour redescendre."]},
}

TODAY = {
    "date": "2026-10-09",
    "week": CURRENT_WEEK,
    "plan": {"status": "valid", "message": ""},
    "sessions": [ef("w41-ven-ef", "2026-10-09"), STRENGTH],
    "extra": [],
    "tomorrow": {"date": "2026-10-10", "plan": "valid", "sessions": [], "next": []},
    "ahead": [],
    "strip": STRIP,
    "totals": TOTALS,
    "asks": [{
        "id": "cell:6b0f3c1e-1d1a-4a39-9e0d-5c1b0b5d2f10",
        "type": "cells",
        "date": "2026-10-07",
        "kind": "easy",
        "km": 5.71,
        "fields": ["pain:knee", "rpe"],
        "labels": {"pain:knee": "Genou"},
        "total": 3,
        "duration_min": None,
        "pain_values": PAIN_VALUES,
        "pain_cap": PAIN_CAP,
    }],
    "pain": {"cap": 2.0, "zones": [{**KNEE, "weeks": [
        {"week": PREVIOUS_WEEK, "peak": 1.5},
        {"week": CURRENT_WEEK, "peak": 1.0},
    ]}]},
    "race": {
        "name": "TargetRace",
        "date": "2026-11-26",
        "days": 50,
        "start_time": "09:00",
        "distance_km": 45,
    },
    "strength": {
        "status": "ready",
        "signature": "old",
        "revision": 3,
        "date": "2026-10-09",
        "session": STRENGTH_SESSION_OF_DAY,
    },
    "todo": {"next_week": "2026-W42", "review": REVIEW, "proposal": None},
}

WEEK = {
    "week": CURRENT_WEEK,
    "monday": "2026-10-05",
    "current": CURRENT_WEEK,
    "plan": {"status": "valid", "message": "", "revision": 3},
    "sessions": [DONE, ef("w41-ven-ef", "2026-10-09"), STRENGTH],
    "extra": [],
    "pending": [],
    "totals": TOTALS,
    "strip": STRIP,
    "review": None,
    "next": None,
    "outlook": None,
}

#: A week to come of the preparation the planner forecasts: the engine's draft of it.
WEEK_OUTLOOK = {
    **WEEK,
    "week": "2026-W45",
    "monday": "2026-11-02",
    "plan": {"status": "invalid", "message": "", "revision": None},
    "sessions": [ef("w45-mar-ef", "2026-11-03"), ef("w45-ven-ef", "2026-11-06")],
    "outlook": {"certainty": "forecast", "kind": "preparation", "level": None,
                "phase": "specific", "deload": False, "opens_on": "2026-11-02"},
}

INJURY = {
    **KNEE,
    "zones": [KNEE],
    "cap": 2.0,
    "start": "2026-09-28",
    "today": "2026-10-09",
    "week": CURRENT_WEEK,
    "points": [
        {"date": "2026-10-03", "pain": 1.5, "kind": "long", "long": True},
        {"date": "2026-10-06", "pain": 0.5, "kind": "easy", "long": False},
        {"date": "2026-10-07", "pain": 2.5, "kind": "easy", "long": False},
    ],
    "wakes": [{"date": "2026-10-08", "pain": 0.0}],
    "weeks": [
        {"week": PREVIOUS_WEEK, "peak": 1.5, "n": 1, "wake": None},
        {"week": CURRENT_WEEK, "peak": 2.5, "n": 2, "wake": 0.0},
    ],
    "missing": ["2026-10-07"],
    "scale": [{"value": 1, "text": "Pas gênante."}],
}

WEEKS = {"weeks": [
    past_week(40, "2026-09-28", 38.2, 40.0),
    past_week(39, "2026-09-21", 35.0, 36.0),
    past_week(38, "2026-09-14", 31.5, 34.0),
    past_week(37, "2026-09-07", 29.0, 30.0),
    past_week(36, "2026-08-31", 27.4, None),
]}

#: A fictional route: 42 km, two aid stations, timed at the chosen pace of 5:30/km.
RACE_PLAN = {
    "source": "ign", "length_km": 42.2, "dplus_m": 905, "dminus_m": 910,
    "dplus_band_m": [890, 921],
    "profile": [[0, 320], [5, 410], [10, 620], [15, 540], [20, 700], [25, 480], [30, 520],
                [35, 390], [40, 350], [42.2, 330]],
    "highest": [700, 20.0],
    "stretches": [{"to_km": 14.0, "dplus_m": 340, "dminus_m": 120},
                  {"to_km": 28.0, "dplus_m": 380, "dminus_m": 400},
                  {"to_km": 42.2, "dplus_m": 185, "dminus_m": 390}],
    "passages": [{"km": 14.0, "name": "Le Col", "hours": 1.42, "running_hours": 1.42},
                 {"km": 28.0, "name": "Le Lac", "hours": 2.85, "running_hours": 1.39},
                 {"km": 42.2, "name": "", "hours": 4.21, "running_hours": 1.32}],
    "climbs": [{"start_km": 6.0, "end_km": 10.0, "gain_m": 210, "grade_pct": 5.3,
                "steepest_pct": 11.0, "steepest_m": 400, "main": True,
                "hours": 0.6, "running_hours": 0.6},
               {"start_km": 16.5, "end_km": 20.0, "gain_m": 160, "grade_pct": 4.6,
                "steepest_pct": 5.5, "steepest_m": 900, "main": True,
                "hours": 1.75, "running_hours": 1.7083},
               {"start_km": 29.0, "end_km": 29.4, "gain_m": 18, "grade_pct": 4.5,
                "steepest_pct": 4.5, "steepest_m": 400, "main": False,
                "hours": 3.0, "running_hours": 2.9167}],
    "reference_pace_s": 330.0, "pace_s_per_km": 330.0, "stop_minutes": 2.5, "carbs_g_h": 60,
    "model_error": [0.04, 0.085], "start": "2026-11-26T09:00",
}

RACE = {
    "race": TODAY["race"] | {"target": "<4 h 30"},
    "plan": RACE_PLAN,
    "milestones": [
        {"date": "2026-10-04", "label": "Accès vélo", "kind": "deadline", "overdue": True},
        {"date": "2026-10-14", "label": "Frontale ≥400 lm", "kind": "deadline", "overdue": False},
        {"date": "2026-11-26", "label": "Départ", "kind": "race", "start_time": "09:00"},
    ],
    "capabilities": [{
        "label": "Genou",
        "icon": "run",
        "score": 3,
        "scale": 5,
        "number": 5,
        "evaluated_on": "2026-10-04",
    }],
}


#: The plan screen, with the forecast at each passage.
RACE_PLAN_VIEW = {
    "plan": RACE_PLAN,
    "weather": [[{"time": f"2026-11-26T{hour:02d}:00", "temp": 3 + hour - 9, "feels": hour - 9,
                  "rain": 10, "wind": 14, "code": 2, "day": True} for hour in range(9, 16)]
                for _ in range(3)],
}


def _variant_day(day, labels, load, moved=False, carried=False):
    return {"date": f"2026-10-{day:02d}", "labels": labels, "load": load, "moved": moved,
            "carried": carried}


REORGANIZE = {
    "week": CURRENT_WEEK,
    "revision": 3,
    "written": True,
    "blocked": None,
    "days": [
        {"date": "2026-10-05", "sessions": [], "rest": True, "past": True, "stated": None, "habit_id": None},
        {"date": "2026-10-06", "past": True, "rest": False, "stated": None, "habit_id": None,
         "sessions": [
            {"id": "w41-mar-ef", "title": "EF, permis accompagné", "kind": "run",
             "workout": "easy", "figure": "≤55 min"}]},
        {"date": "2026-10-07", "sessions": [], "rest": False, "past": True,
         "stated": {"kind": "other_sport", "minutes": None, "pace": None, "required": None,
                    "sport": "Volley", "demanding": False, "run_too": False, "habit": True},
         "habit_id": "5d1c0c5e-8a4b-4f1e-9a43-2f0b8f3c1a77"},
        {"date": "2026-10-08", "sessions": [], "rest": False, "past": True, "stated": None,
         "habit_id": None},
        {"date": "2026-10-09", "past": False, "rest": False, "stated": None, "habit_id": None,
         "sessions": [
            {"id": "w41-ven-ef", "title": "EF, permis accompagné", "kind": "run",
             "workout": "easy", "figure": "≤55 min"}]},
        {"date": "2026-10-10", "sessions": [], "rest": False, "past": False, "stated": None,
         "habit_id": None},
        {"date": "2026-10-11", "past": False, "rest": False, "stated": None, "habit_id": None,
         "sessions": [
            {"id": "w41-dim-sl", "title": "Sortie longue", "kind": "run", "workout": "long",
             "figure": "16 km"}]},
    ],
    "variants": [{
        "moves": [{"session": "w41-ven-ef", "title": "EF, permis accompagné",
                   "before": "2026-10-09", "after": "2026-10-10"}],
        "dropped": [],
        "notes": [{"remark": "load_above_plan", "title": None, "date": None, "value": 30}],
        "days": [_variant_day(5, [], 0), _variant_day(6, ["EF"], 137), _variant_day(7, [], 0),
                 _variant_day(8, [], 0), _variant_day(9, [], 0),
                 _variant_day(10, ["EF"], 137, moved=True, carried=True),
                 _variant_day(11, ["SL"], 540)],
        "around_min": None,
    }],
    "others": 4,
    "held_back": [],
    "proposals": [],
}

PROPOSAL = {"id": "8b0f3c1e-1d1a-4a39-9e0d-5c1b0b5d2f42", "title": "Le seuil samedi, à frais",
            "body": "Tu sors des partiels jeudi : le seuil passe au premier jour reposé.",
            "lines": ["Seuil : vendredi devient samedi"]}


HABITS = {"habits": [{
    "id": "5d1c0c5e-8a4b-4f1e-9a43-2f0b8f3c1a77", "weekday": 3, "starts_on": "2026-09-01",
    "ends_on": None, "kind": "other_sport", "minutes": None, "pace": None, "required": None,
    "sport": "Volley", "demanding": False, "run_too": False, "habit": True}]}

WEEK_SETTINGS = {"runs_per_week": 5, "runs_declared": 5, "days_open": 6,
                 "long_run_weekdays": [7], "long_run_declared": [7]}


#: Each screen's payload and the shape its route declares, by the name of the route. The
#: iOS app decodes the same payloads (tests/ios_contract.py exports them).
#: The forecast of a session to come: the hours from its start, and the night.
WEATHER = {
    "place": "Paris",
    "date": "2026-10-09",
    "hours": [{"hour": hour, "temp": 21 - hour, "feels": 19 - hour, "rain": 10 * (hour - 16),
               "wind": 12, "code": 2, "day": True} for hour in (17, 18, 19)],
    "sunrise": "07:55",
    "sunset": "19:05",
}


#: A page of archives, with the next page to ask for.
ENTRIES = {
    "entries": [ENTRY, {**ENTRY, "id": "two", "kind": "weekly", "title": "Weekly · W39",
                        "period": "2026-W39", "occurred_on": "2026-09-27",
                        "created_at": "2026-09-27 19:00:00+00:00"},
                {**ENTRY, "id": "three", "kind": "strength", "title": "Renfo du 22 septembre",
                 "period": "2026-09-22", "occurred_on": "2026-09-22",
                 "created_at": "2026-09-22 18:00:00+00:00"}],
    "next_offset": 40,
    "latest": [ENTRY],
}

#: A strength session opened: its prescription and what was done of it.
ENTRY_VIEW = {
    "id": "three",
    "kind": "strength",
    "title": "Renfo du 22 septembre",
    "period": "2026-09-22",
    "occurred_on": "2026-09-22",
    "created_at": "2026-09-22 18:00:00+00:00",
    "origin": "delivery",
    "body": "Bien tenu. On garde la charge la semaine prochaine.",
    "snapshot": {"sid": "w39-renfo", "exercises": [
        {"slug": "squat", "name": "Squat", "dose": {"text": "3 × 10"}},
        {"slug": "pont", "name": "Pont fessier", "dose": {"text": "3 × 12, 2 s en haut"}}]},
    "report": {
        "performed_on": "2026-09-22",
        "duration_minutes": 30,
        "note": "Genou calme.",
        "pains": {"knee": {"before": 1.0, "after": 0.5}},
        "exercises": [
            {"slug": "squat", "status": "completed", "note": "", "difficulty": 6,
             "completed_slots": 3,
             "sets": [{"side": "both", "set_index": index, "repetitions": 10}
                      for index in (1, 2, 3)]},
            {"slug": "pont", "status": "partial", "note": "Crampe à la dernière série.",
             "difficulty": None, "completed_slots": 2,
             "sets": [{"side": "both", "set_index": index, "repetitions": 12}
                      for index in (1, 2)]}]},
    "related": [],
}


def plan_key(position, workout, reps, rep_seconds, *, role="key", pace=None, rpe=None,
             transition=None, blocks=None):
    """A key session of a trame's week, as the Plan screen shows it."""
    return {"position": position, "workout": workout, "role": role, "reps": reps,
            "rep_seconds": rep_seconds, "recovery_seconds": 60 if reps else None,
            "pace_s": pace, "rpe": rpe, "transition": transition, "blocks": blocks}


def segment(domain, *, seconds=None, metres=None, pace=None, recovery=None):
    """A segment of a key session served in blocks."""
    return {"domain": domain, "seconds": seconds, "metres": metres, "pace_s": pace,
            "recovery": recovery}


def recovery(kind, *, seconds=None, metres=None, pace=None):
    return {"kind": kind, "seconds": seconds, "metres": metres, "pace_s": pace}


#: A fartlek of 12 x (1 min at the goal pace, 1 min floated at the first threshold).
FARTLEK = [{"repeat": 12, "segments": [segment(
    "goal_pace", seconds=60, pace=[258.0, 254.0],
    recovery=recovery("float", seconds=60, pace=[301.0, 286.0]))]}]
#: A ladder of 8 min, 3 x 3 min and 5 x 1 min, each at the pace its duration calls for.
LADDER = [
    {"repeat": 1, "segments": [segment("by_duration", seconds=480, pace=[276.0, 265.0],
                                       recovery=recovery("jog", seconds=120))]},
    {"repeat": 3, "segments": [segment("by_duration", seconds=180, pace=[268.0, 258.0],
                                       recovery=recovery("jog", seconds=90))]},
    {"repeat": 5, "segments": [segment("by_duration", seconds=60, pace=[250.0, 240.0],
                                       recovery=recovery("jog", seconds=60))]}]


#: A half on the road prepared over thirteen weeks: (week, phase, deload, km, long run,
#: key sessions); the fifth is the current one.
PREPARATION = [
    ("2026-W37", "development", False, 30.0, 9.0, [plan_key(0, "test", None, None, role="test")]),
    ("2026-W38", "development", False, 31.5, 9.4,
     [plan_key(1, "threshold", 3, 480, pace=[264.0, 252.0])]),
    ("2026-W39", "development", False, 31.5, 9.4,
     [plan_key(1, "mixed", None, None, rpe=[7.0, 8.0], blocks=LADDER)]),
    ("2026-W40", "development", False, 33.0, 9.9,
     [plan_key(1, "threshold", 3, 600, pace=[264.0, 252.0]),
      plan_key(2, "long", None, None, role="first", transition="reconnaissance du tracé")]),
    (CURRENT_WEEK, "development", False, 33.0, 9.9,
     [plan_key(1, "threshold", 3, 600, pace=[264.0, 252.0])]),
    ("2026-W42", "development", True, 24.8, 7.4, [plan_key(1, "hills", 6, 45, rpe=[7.0, 8.0])]),
    ("2026-W43", "specific", False, 33.0, 9.9,
     [plan_key(1, "race-pace", 3, 600, pace=[258.0, 254.0])]),
    ("2026-W44", "specific", False, 34.5, 10.9,
     [plan_key(1, "race-pace", 4, 600, pace=[258.0, 254.0]),
      plan_key(2, "threshold", 3, 720, pace=[264.0, 252.0])]),
    ("2026-W45", "specific", False, 34.5, 10.9,
     [plan_key(1, "race-pace", None, None, pace=[258.0, 254.0], blocks=FARTLEK)]),
    ("2026-W46", "specific", True, 25.9, 8.2, [plan_key(1, "race-pace", 3, 900, pace=[258.0, 254.0])]),
    ("2026-W47", "specific", False, 36.0, 12.0,
     [plan_key(1, "race-pace", 2, 1500, role="flagship", pace=[258.0, 254.0])]),
    ("2026-W48", "taper", False, 21.2, 7.1, [plan_key(1, "race-pace", 3, 480, pace=[258.0, 254.0])]),
    ("2026-W49", "taper", False, 14.4, 0.0, []),
]
MONDAYS = {"2026-W37": "2026-09-07", "2026-W38": "2026-09-14", "2026-W39": "2026-09-21",
           "2026-W40": "2026-09-28", CURRENT_WEEK: "2026-10-05", "2026-W42": "2026-10-12",
           "2026-W43": "2026-10-19", "2026-W44": "2026-10-26", "2026-W45": "2026-11-02",
           "2026-W46": "2026-11-09", "2026-W47": "2026-11-16", "2026-W48": "2026-11-23",
           "2026-W49": "2026-11-30"}
#: What the weeks begun ran: the third falls short of its trame, the current one is under way.
RUN_KM = {"2026-W37": 29.4, "2026-W38": 32.1, "2026-W39": 27.6, "2026-W40": 33.8,
          CURRENT_WEEK: 14.1}


#: The fixture rulebook's `cycle_week_tolerance_pct`.
TOLERANCE_PCT = 10


def plan_week(week, phase, deload, volume, long_run, keys, *, current=CURRENT_WEEK,
              certainty="draft"):
    state = "done" if week < current else "current" if week == current else "upcoming"
    written = certainty == "draft" and week in {CURRENT_WEEK, "2026-W42"}
    on_trame = (abs(RUN_KM[week] - volume) <= volume * TOLERANCE_PCT / 100
                if state == "done" else None)
    return {"week": week, "monday": MONDAYS[week], "phase": phase, "deload": deload,
            "volume_km": volume, "done_km": None if state == "upcoming" else RUN_KM[week],
            "on_trame": on_trame,
            "long_run_km": long_run, "qualities": len(keys),
            **_portion(phase, deload, week), "keys": keys,
            "state": state, "written": written,
            "certainty": ("written" if written or state == "done" else
                          "draft" if certainty == "draft" else certainty)}


def _portion(phase, deload, week):
    """The portion a week ends its long run on: the goal pace in the specific block, a
    progressive finish once at its cap in the development, none otherwise."""
    if deload or phase not in ("specific", "development") or (
            phase == "development" and week < "2026-W40"):
        return {"segment_km": None, "segment_domain": None, "segment_rising": False,
                "segment_pace_s": None}
    if phase == "specific":
        return {"segment_km": 3.0, "segment_domain": "goal_pace", "segment_rising": False,
                "segment_pace_s": [259.0, 251.0]}
    return {"segment_km": 3.5, "segment_domain": "first_threshold", "segment_rising": True,
            "segment_pace_s": [301.0, 271.0]}


TIME_BOUND = {"kind": "time_bound", "value": 36.0, "reference": 38.0, "workout": "",
              "phase": None}
HALF = {"name": "Semi des Berges", "date": "2026-12-06"}
PLAN = {
    "current_week": CURRENT_WEEK,
    "cycle": {"kind": "preparation", "level": None, "version": 1, "candidate": "balanced",
              "race": HALF, "weeks": [plan_week(*week) for week in PREPARATION],
              "risks": [TIME_BOUND], "next": "recovery"},
    "proposal": None,
    "goal": HALF,
    "horizon": [],
    "changes": [],
}
#: A general block opened this week in place of its forecast, then the goal's preparation
#: the planner forecasts.
GENERAL_BLOCK = [
    (CURRENT_WEEK, "general", False, 31.0, 11.0,
     [plan_key(1, "threshold", 3, 360, pace=[264.0, 252.0])]),
    ("2026-W42", "general", False, 34.0, 12.0, [plan_key(1, "hills", 8, 45, rpe=[7.0, 8.0])]),
    ("2026-W43", "general", False, 33.0, 12.0, [plan_key(1, "mixed", None, None,
                                                         rpe=[7.0, 8.0], blocks=LADDER)]),
    ("2026-W44", "general", True, 29.0, 11.0, []),
]
PLAN_HORIZON = {
    "current_week": CURRENT_WEEK,
    "cycle": {"kind": "general", "level": "maintain", "version": 1, "candidate": "",
              "race": None, "weeks": [plan_week(*week) for week in GENERAL_BLOCK],
              "risks": [], "next": "block"},
    "proposal": None,
    "goal": HALF,
    "horizon": [{"kind": "preparation", "level": None, "version": 1,
                 "candidate": "balanced", "race": HALF,
                 "weeks": [plan_week(*week, certainty="forecast")
                           for week in PREPARATION[8:]],
                 "risks": [], "next": "recovery"}],
    "changes": [{"week": CURRENT_WEEK, "monday": "2026-10-05", "volume_km_before": 33.0,
                 "volume_km": 31.0,
                 "keys_before": [plan_key(1, "threshold", 3, 480, pace=[264.0, 252.0])],
                 "keys_changed": True}],
}
CYCLE_PROPOSAL = {
    "id": "6b1d6c2e-5c3a-4a8e-9f00-1f2a3b4c5d6e", "candidate": "balanced", "race": HALF,
    "weeks": [plan_week(*week, current="2026-W36", certainty="proposed")
              for week in PREPARATION],
    "peak_km": 36.0, "long_run_km": 12.0, "flagships": 1, "risks": [TIME_BOUND],
    "current": {"kind": "general", "volume_km": 32.0, "qualities": 1},
    "alternatives": [{"option": "cautious",
                      "rejected_because": "4 semaines de spécifique laissent l’allure courte"}],
    "proposed_on": "2026-08-30", "expires_on": "2026-09-06",
}


#: A write accepted, and one that made the week's next revision.
DONE = {"status": "ok"}
REVISED = {"status": "ok", "revision": 3}

#: An answer written that went on to the coach.
ANSWERED = {"status": "ok", "alert": True}


SCREENS = {
    "today": (views.TodayView, TODAY),
    "week": (views.WeekView, WEEK),
    "week-outlook": (views.WeekView, WEEK_OUTLOOK),
    "weeks": (views.WeeksView, WEEKS),
    "injury": (views.InjuryView, INJURY),
    "race": (views.RaceView, RACE),
    "session": (views.SessionView, DETAIL),
    "race-plan": (views.RacePlanView, RACE_PLAN_VIEW),
    "plan": (views.PlanView, PLAN),
    "plan-horizon": (views.PlanView, PLAN_HORIZON),
    "plan-proposal": (views.CycleProposalView, CYCLE_PROPOSAL),
    "reorganize": (views.ReorganizeView, REORGANIZE),
    "habits": (views.HabitsView, HABITS),
    "week-settings": (views.WeekSettingsView, WEEK_SETTINGS),
    "weather": (views.Forecast, WEATHER),
    "entries": (views.EntriesView, ENTRIES),
    "entry": (views.EntryView, ENTRY_VIEW),
    "answer": (views.Answered, ANSWERED),
    "done": (views.Done, DONE),
    "revised": (views.Revised, REVISED),
    "strength-session": (views.StrengthSessionView, STRENGTH_SESSION),
    "launch": (views.Launched, {"url": "https://coach.example.org/s#t=" + "A" * 32}),
}
