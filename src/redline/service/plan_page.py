"""A runner's plan as one self-contained HTML page (`redline.analysis.runner_plan`).

A plan is kept as its page as written (`page`): every week in words, so that a week gone
reads the same after the plan is written again from new answers (`merged`). The page is
rendered from it at each reading (`render`). Its words come from
`redline.coach.fr.plan_page` and from the renderings the instance's own plan uses
(`prescription.readout`, `cycle_report.intensity_words`), so a session reads the same on
the page as in the coach's messages. The page fetches nothing; a small script marks the
week the reader's day falls in and folds the weeks gone, without it every week stays open.
"""

from __future__ import annotations

import base64
import functools
import hashlib
from html import escape

from redline.analysis import critical_speed, cycle_report, weekly_draft
from redline.analysis.runner_plan import Plan, PlanWeek
from redline.coach import dates
from redline.coach.fr import cycle as cycle_text
from redline.coach.fr import fitness as fitness_words
from redline.coach.fr import plan_page as text
from redline.model import iso_week, paths, prescription, session_kinds, weekly_plan

#: The app's palette, light and dark, declared once for the iPhone app and the pages alike.
TOKENS = paths.ENGINE_ROOT / "ios" / "Config" / "tokens.css"
#: The figures' face, the one the app bundles (SIL Open Font License beside it).
FIGURES = paths.ENGINE_ROOT / "ios" / "Redline" / "Fonts" / "BarlowCondensed-Bold.woff2"

#: The page's own rules, on the names `tokens.css` declares: ink on the paper, white
#: sections, the red track at the head, figures in Barlow Condensed. Red marks intensity,
#: the main action and the reader's week, nothing else; volume is ink.
RULES = """
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink);
  font: 16px/1.45 -apple-system, BlinkMacSystemFont, system-ui, "Segoe UI", sans-serif;
  -webkit-text-size-adjust: 100%; }
main { max-width: 44rem; margin: 0 auto; padding: 0 1rem 3rem; }
.figure, .km b, dl.paces dd, .daynum { font-family: "Barlow Condensed", system-ui, sans-serif;
  font-weight: 700; font-variant-numeric: tabular-nums; letter-spacing: .01em; }
header.track { background: var(--track-flat); color: var(--on-track);
  margin: 0 -1rem; padding: 2.2rem 1.25rem 1.4rem; }
header.track .kicker { font-size: .78rem; font-weight: 700; letter-spacing: .08em;
  text-transform: uppercase; margin: 0; opacity: .85; }
header.track h1 { font-size: 2rem; line-height: 1.1; margin: .35rem 0 .2rem; }
header.track p { margin: .1rem 0; }
header.track .figure { font-size: 4.5rem; line-height: 1; margin: .8rem 0 .2rem; }
header.track .figure span { font-family: -apple-system, system-ui, sans-serif;
  font-size: 1.05rem; font-weight: 600; margin-left: .35rem; }
header.track .action { display: inline-block; margin-top: 1.2rem; background: var(--on-track);
  color: var(--tartan); border-radius: 999px; padding: .6rem 1.1rem; font-weight: 600;
  text-decoration: none; }
header.paper { padding: 2.2rem 0 .5rem; }
header.paper h1 { font-size: 2rem; line-height: 1.1; margin: 0 0 .5rem; }
header.paper p { color: var(--muted); margin: .2rem 0; }
header.paper a { color: var(--accent); font-weight: 600; text-decoration: none; }
h2 { font-size: 1.2rem; margin: 2rem 0 .6rem; }
.box { background: var(--card); border-radius: var(--radius); padding: .9rem 1rem; }
.box ul { margin: 0; padding-left: 1.1rem; }
.box li + li { margin-top: .5rem; }
dl.paces { display: grid; grid-template-columns: 1fr auto; gap: .5rem 1rem; margin: 0;
  align-items: baseline; }
dl.paces dt { color: var(--muted); }
dl.paces dd { margin: 0; font-size: 1.35rem; text-align: right; }
.note { color: var(--muted); font-size: .9rem; margin: .8rem 0 0; }
.bars { display: flex; align-items: flex-end; gap: 3px; height: 7rem; }
.bars a { flex: 1; min-width: 4px; border-radius: 3px 3px 0 0; background: var(--data); }
.bars a.deload { background: var(--ghost); }
.bars a.current { background: var(--accent); }
.legend { display: flex; flex-wrap: wrap; gap: .3rem 1rem; margin: .7rem 0 0; padding: 0;
  list-style: none; color: var(--muted); font-size: .85rem; }
.legend i { display: inline-block; width: .7rem; height: .7rem; border-radius: 2px;
  margin-right: .35rem; vertical-align: -1px; background: var(--data); }
.legend i.deload { background: var(--ghost); }
.legend i.current { background: var(--accent); }
details.week { background: var(--card); border-radius: var(--radius); margin: .6rem 0;
  scroll-margin-top: 1rem; }
details.week.current { box-shadow: 0 0 0 2px var(--accent); }
details.week summary { cursor: pointer; list-style: none; padding: .85rem 1rem;
  display: flex; justify-content: space-between; gap: 1rem; align-items: center; }
details.week summary::-webkit-details-marker { display: none; }
summary strong { font-size: 1.05rem; }
summary .flag { background: var(--accent); color: var(--on-track); border-radius: 999px;
  font-size: .72rem; font-weight: 700; padding: .1rem .5rem; margin-left: .4rem;
  vertical-align: 2px; text-transform: uppercase; letter-spacing: .04em; }
summary small { display: block; color: var(--muted); font-size: .88rem; }
.km { white-space: nowrap; color: var(--muted); font-size: .9rem; }
.km b { color: var(--ink); font-size: 1.9rem; margin-right: .15rem; }
ol.days { list-style: none; margin: 0; padding: 0 1rem .4rem; }
ol.days li { display: grid; grid-template-columns: 3.2rem 1fr; gap: .75rem;
  padding: .65rem 0; border-top: 1px solid var(--grid); }
.date { text-align: center; color: var(--muted); font-size: .72rem; font-weight: 600;
  text-transform: uppercase; letter-spacing: .04em; line-height: 1.1; }
.daynum { display: block; color: var(--ink); font-size: 1.45rem; }
ol.days .title { margin: 0; font-weight: 600; }
ol.days .key .title::after { content: ""; display: inline-block; width: .5rem;
  height: .5rem; border-radius: 50%; background: var(--red); margin-left: .45rem;
  vertical-align: 2px; }
ol.days .race .title { color: var(--h-race); }
ol.days .rest .title { color: var(--muted); font-weight: 400; }
ol.days .title.strength { color: var(--h-str); margin-top: .6rem; }
ol.days ul.exercises li { color: var(--ink); margin-top: .45rem; }
ol.days ul.exercises b { font-weight: 600; }
ol.days ul.exercises small { display: block; color: var(--muted); font-size: .85rem; }
ol.days .title.strength:first-child { margin-top: 0; }
ol.days .key .title.strength::after { content: none; }
ol.days ul { margin: .15rem 0 0; padding: 0; list-style: none; font-size: .93rem; }
ol.days ul li { display: block; padding: 0; border: 0; color: var(--muted); }
footer { color: var(--faint); font-size: .85rem; margin-top: 2.5rem; }
form .box { margin-bottom: .6rem; }
form .box > * + * { margin-top: 1rem; }
form label, form legend { display: block; font-weight: 600; margin-bottom: .25rem; padding: 0; }
form .hint { color: var(--muted); font-size: .85rem; margin-bottom: .4rem; }
form .hint:first-child, form label + .hint, form legend + .hint { margin-top: 0; }
form input[type=text], form input[type=number], form input[type=date] {
  width: 100%; font: inherit; padding: .6rem .7rem; border: 1px solid var(--grid);
  border-radius: 10px; background: var(--bg); color: var(--ink); }
form input:focus { outline: 2px solid var(--ink); outline-offset: 1px; }
form fieldset { border: 0; margin-left: 0; margin-right: 0; padding: 0; }
form .choices { display: flex; flex-wrap: wrap; gap: .4rem; }
form .choices label { font-weight: 500; background: var(--panel); border-radius: 999px;
  padding: .4rem .85rem; margin: 0; cursor: pointer; }
form .choices label:has(input:checked) { background: var(--ink); color: var(--bg); }
form .choices input { position: absolute; opacity: 0; pointer-events: none; }
form .choices label:has(input:focus-visible) { outline: 2px solid var(--accent); }
form .pair { display: grid; grid-template-columns: 1fr 1fr; gap: .5rem; }
form .pair input[type=date] { grid-column: span 2; }
form .error { color: var(--over); font-size: .88rem; font-weight: 600; margin: .3rem 0 0; }
form .invalid input { border-color: var(--over); }
button { width: 100%; background: var(--accent); color: #fff; border: 0;
  border-radius: 999px; padding: .85rem 1.1rem; font: inherit; font-weight: 700;
  cursor: pointer; margin-top: 1rem; }
.alert { color: var(--over); font-weight: 600; }
@media print {
  header.track { background: none; color: var(--ink); }
  header.track .action { display: none; }
  details.week { break-inside: avoid; }
}
"""


@functools.cache
def style() -> str:
    """The palette, the figures' face and the page's rules, as one style sheet."""
    face = base64.b64encode(FIGURES.read_bytes()).decode()
    return (TOKENS.read_text(encoding="utf-8")
            + '@font-face { font-family: "Barlow Condensed"; font-weight: 700; '
            f'font-display: swap; src: url(data:font/woff2;base64,{face}) format("woff2"); }}'
            + RULES)


#: Marks the week the reader's day falls in, folds the weeks gone and opens on the week.
SCRIPT = """
const today = new Date().toLocaleDateString("sv");
for (const week of document.querySelectorAll("details.week")) {
  if (week.dataset.last < today) week.open = false;
  if (week.dataset.first <= today && today <= week.dataset.last) {
    week.classList.add("current");
    week.querySelector(".flag").hidden = false;
    document.querySelector(`.bars a[href="#${week.id}"]`)?.classList.add("current");
    week.scrollIntoView({block: "start"});
  }
}
"""

#: What a page may run and load: its own style, its face and the one script above,
#: nothing fetched.
CSP = ("default-src 'none'; style-src 'unsafe-inline'; font-src data:; script-src 'sha256-"
       + base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
       + "'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")


def _pace(seconds: float) -> str:
    whole = round(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


def _km(value: float) -> str:
    return fitness_words.number(value)


# ------------------------------------------------------------------ the page as written

#: The session families the page writes: the runs and the strength, never a note.
SHOWN = ("run", session_kinds.STRENGTH)


def _paces(plan: Plan) -> tuple[list[list[str]], str]:
    refs = plan.pacing.refs
    rows = [[text.PACE_EASY, text.PACE_EASY_VALUE.format(pace=_pace(plan.runner.easy_pace_s))]]
    settings = critical_speed.settings()
    if refs.first_threshold_mps is not None:
        rows.append([text.PACE_FIRST,
                     text.PACE_ONE.format(pace=_pace(1000 / refs.first_threshold_mps))])
    if refs.critical_speed_mps is not None and settings is not None:
        speed = refs.critical_speed_mps
        rows.append([text.PACE_THRESHOLD, text.PACE_VALUE.format(
            fast=_pace(1000 / (speed * settings.threshold_high_pct / 100)),
            slow=_pace(1000 / (speed * settings.threshold_low_pct / 100)))])
    if refs.goal_speed_mps is not None:
        rows.append([text.PACE_GOAL,
                     text.PACE_ONE.format(pace=_pace(1000 / refs.goal_speed_mps))])
    if plan.critical_speed_mps is None:
        note = text.PACES_WORDS
    else:
        note = text.PACES_FROM.format(dates=dates.listing(
            sorted({dates.day_month(effort.on) for effort in plan.runner.efforts})))
    return rows, note


def _details(session: dict, week: PlanWeek, plan: Plan) -> list[str]:
    """What a session asks, in the order the instance's own plan says it, each pace
    rendered from the runner's references. A key session's distance holds a warm-up and
    a cool-down (`weekly_draft.AROUND_KEY_KM`), shared evenly: the page says them, as no
    coach does."""
    pacing, trame, bound = plan.pacing, week.trame, week.week
    parts = []
    if session.get("distance_target_km") is not None:
        parts.append(text.KM.format(km=_km(session["distance_target_km"])))
    around = session.get("key_position") is not None
    if around:
        parts.append(text.WARM_UP.format(km=_km(weekly_draft.AROUND_KEY_KM / 2)))
    parts += prescription.readout(session, cycle_report.effort_of(trame, bound.label, pacing))
    key = next((key for key in trame.keys if key.week == bound.label
                and key.position == session.get("key_position")), None)
    if key is not None and key.blocks is None:
        parts.append(cycle_report.intensity_words(pacing.key(key, trame)))
    if session.get("portion_km") and bound.segment is not None:
        parts.append(cycle_report.intensity_words(
            pacing.render(bound.segment.intensity, trame, bound.label)))
    if around:
        parts.append(text.COOL_DOWN.format(km=_km(weekly_draft.AROUND_KEY_KM / 2)))
    return [part for part in parts if part]


def _strength(session: dict, plan: Plan) -> dict:
    """A strength session as its routine serves it, reduced and trimmed as drafted: its
    rule and its length, then each exercise with its dose and its cue."""
    served = plan.program.build({"session": session["routine"], **session["strength"]})
    return {"details": [served["rule"],
                        text.STRENGTH_MINUTES.format(minutes=served["duration_min"])],
            "exercises": [[exercise.name, exercise.dose.human(), exercise.cue]
                          for exercise in served["exercises"]]}


def _week(week: PlanWeek, plan: Plan) -> dict:
    days = iso_week.dates(week.week.label)
    phase = text.PHASE.format(phase=cycle_text.PHASES[str(week.week.phase)])
    listed = []
    for day in days:
        sessions = sorted((session for session in week.sessions
                           if session["kind"] in SHOWN and session["date"] == day.isoformat()),
                          key=lambda session: session["kind"] == session_kinds.STRENGTH)
        listed.append({
            "weekday": dates.weekday(day, "abbreviated"), "day": day.day,
            "sessions": [{"title": session["title"],
                          **(_strength(session, plan)
                             if session["kind"] == session_kinds.STRENGTH
                             else {"details": _details(session, week, plan)}),
                          "quality": weekly_plan.is_quality(session),
                          "race": session.get("workout") == session_kinds.RACE,
                          "strength": session["kind"] == session_kinds.STRENGTH}
                         for session in sessions]})
    return {"label": week.week.label, "first": days[0].isoformat(),
            "last": days[-1].isoformat(), "deload": week.week.deload,
            "volume_km": week.week.volume_km,
            "dates": text.WEEK_DATES.format(first=dates.day_month(days[0]),
                                            last=dates.day_month(days[-1])),
            "phase": f"{phase}, {text.DELOAD}" if week.week.deload else phase,
            "days": listed}


def page(plan: Plan) -> dict:
    """The plan as its page says it, in words, as JSON keeps it."""
    runner = plan.runner
    rows, note = _paces(plan)
    return {
        "written_on": plan.written_on.isoformat(),
        "kicker": text.KICKER.format(distance=_km(runner.distance_km),
                                     terrain=text.TERRAINS[runner.terrain]),
        "title": runner.race_name or text.RACE_DEFAULT.format(
            date=dates.day_month(runner.race_on)),
        "for": text.FOR.format(name=runner.name) if runner.name else None,
        "race_on": text.RACE_ON.format(date=dates.full_date(runner.race_on)),
        "written": text.WRITTEN.format(date=dates.day_month(plan.written_on)),
        "paces": rows, "paces_note": note,
        "weeks": [_week(week, plan) for week in plan.weeks],
    }


def merged(before: dict | None, after: dict) -> dict:
    """The page written anew: the weeks of `before` ahead of `after`'s first as they
    were written, then `after`."""
    if before is None or not after["weeks"]:
        return after
    first = after["weeks"][0]["label"]
    kept = [week for week in before["weeks"] if week["label"] < first]
    return {**after, "weeks": [*kept, *after["weeks"]]}


# ------------------------------------------------------------------ reading


def _overview(weeks: list[dict]) -> str:
    peak = max((week["volume_km"] for week in weeks), default=0) or 1
    bars = "".join(
        f'<a href="#w-{week["label"]}"{' class="deload"' if week["deload"] else ""} '
        f'style="height:{max(week["volume_km"] / peak * 100, 4):.0f}%" '
        f'title="{escape(text.WEEK.format(number=number))}, '
        f'{escape(text.WEEK_KM.format(km=_km(week["volume_km"])))}"></a>'
        for number, week in enumerate(weeks, start=1))
    legend = f"<li><i></i>{escape(text.LEGEND_VOLUME)}</li>"
    if any(week["deload"] for week in weeks):
        legend += f'<li><i class="deload"></i>{escape(text.LEGEND_DELOAD)}</li>'
    legend += f'<li><i class="current"></i>{escape(text.CURRENT)}</li>'
    return (f'<h2>{escape(text.OVERVIEW_TITLE)}</h2><div class="box"><div class="bars">{bars}'
            f'</div><ul class="legend">{legend}</ul></div>')


def _day(day: dict) -> str:
    date = (f'<span class="date">{escape(day["weekday"])}'
            f'<span class="daynum">{day["day"]}</span></span>')
    if not day["sessions"]:
        return f'<li class="rest">{date}<div><p class="title">{escape(text.REST)}</p></div></li>'
    classes = sorted({*(["key"] if any(s["quality"] for s in day["sessions"]) else []),
                      *(["race"] if any(s["race"] for s in day["sessions"]) else [])})
    rows = "".join(
        f'<p class="title{" strength" if session.get("strength") else ""}">'
        f'{escape(session["title"])}</p>'
        + ("<ul>" + "".join(f"<li>{escape(part)}</li>" for part in session["details"])
           + "</ul>" if session["details"] else "")
        + ('<ul class="exercises">' + "".join(
            f"<li><b>{escape(name)}</b> {escape(dose)}<small>{escape(cue)}</small></li>"
            for name, dose, cue in session["exercises"]) + "</ul>"
           if session.get("exercises") else "")
        for session in day["sessions"])
    marked = f' class="{" ".join(classes)}"' if classes else ""
    return f"<li{marked}>{date}<div>{rows}</div></li>"


def _week_html(number: int, week: dict) -> str:
    days = "".join(_day(day) for day in week["days"])
    return (f'<details class="week" id="w-{week["label"]}" data-first="{week["first"]}" '
            f'data-last="{week["last"]}" open><summary><div>'
            f"<strong>{escape(text.WEEK.format(number=number))}</strong>"
            f'<span class="flag" hidden>{escape(text.CURRENT)}</span>'
            f'<small>{escape(week["dates"])}</small><small>{escape(week["phase"])}</small>'
            f'</div><span class="km"><b>{_km(week["volume_km"])}</b>{escape(text.KM_UNIT)}'
            f'</span></summary><ol class="days">{days}</ol></details>')


def document(title: str, body: str) -> str:
    """A whole page around `body`, with the style and the script every page shares."""
    return (f'<!DOCTYPE html><html lang="{text.LANG}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="robots" content="noindex, nofollow">'
            '<meta name="referrer" content="same-origin">'
            '<meta name="color-scheme" content="light dark">'
            f"<title>{escape(title)}</title><style>{style()}</style></head><body><main>"
            f"{body}<footer>{escape(text.FOOTER)}</footer></main>"
            f"<script>{SCRIPT}</script></body></html>\n")


def render(written: dict, edit_href: str) -> str:
    """The plan's page, from the page as written; `edit_href` opens the answers again."""
    header = [f'<p class="kicker">{escape(written["kicker"])}</p>',
              f'<h1>{escape(written["title"])}</h1>',
              f'<p class="figure">{len(written["weeks"])}'
              f'<span>{escape(text.WEEKS_UNIT)}</span></p>']
    if written.get("for"):
        header.append(f'<p>{escape(written["for"])}</p>')
    header += [f'<p>{escape(written["race_on"])}</p>', f'<p>{escape(written["written"])}</p>']
    before = "".join(f"<li>{escape(line)}</li>" for line in text.BEFORE)
    paces = "".join(f"<dt>{escape(name)}</dt><dd>{escape(value)}</dd>"
                    for name, value in written["paces"])
    weeks = "".join(_week_html(number, week)
                    for number, week in enumerate(written["weeks"], start=1))
    body = (f'<header class="track">{"".join(header)}'
            f'<a class="action" href="{escape(edit_href)}">{escape(text.EDIT)}</a></header>'
            f'<h2>{escape(text.BEFORE_TITLE)}</h2><div class="box"><ul>{before}</ul></div>'
            f'<h2>{escape(text.PACES_TITLE)}</h2><div class="box"><dl class="paces">{paces}'
            f'</dl><p class="note">{escape(written["paces_note"])}</p></div>'
            f'{_overview(written["weeks"])}<h2>{escape(text.WEEKS_TITLE)}</h2>{weeks}')
    return document(text.TITLE.format(race=written["title"]), body)
