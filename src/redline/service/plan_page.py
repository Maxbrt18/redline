"""A runner's plan as one self-contained HTML page (`redline.analysis.runner_plan`).

The page holds everything it shows: no script, font or style is fetched, so it reads the
same from a file, from the plans directory a web server serves, or printed. Its words come
from `redline.coach.fr.plan_page` and from the renderings the instance's own plan uses
(`weekly_plan.distance_of`, `prescription.readout`, `cycle_report.intensity_words`), so a
session reads the same on the page as in the coach's messages. A small script marks the
week the reader's day falls in and folds the weeks gone; without it every week stays open.
Search engines are asked not to index it.
"""

from __future__ import annotations

import datetime as dt
from html import escape

from redline.analysis import critical_speed, cycle_report
from redline.analysis.runner_plan import Plan, PlanWeek
from redline.coach import dates
from redline.coach.fr import cycle as cycle_text
from redline.coach.fr import fitness as fitness_words
from redline.coach.fr import plan_page as text
from redline.model import iso_week, prescription, session_kinds, weekly_plan

STYLE = """
:root { --paper: #f5f0e6; --card: #fffdf8; --ink: #1d1b18; --muted: #6b655c;
  --rule: #e2d9c8; --red: #c8261e; --red-soft: #ecc3bb; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--ink);
  font: 16px/1.45 -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif; }
main { max-width: 44rem; margin: 0 auto; padding: 1.5rem 1rem 3rem; }
header .kicker { color: var(--red); font-weight: 600; font-size: .8rem;
  letter-spacing: .06em; text-transform: uppercase; margin: 0; }
h1 { font-size: 1.9rem; line-height: 1.15; margin: .3rem 0 .4rem; }
h2 { font-size: 1.05rem; margin: 2rem 0 .6rem; }
header p { margin: .1rem 0; color: var(--muted); }
.box { background: var(--card); border: 1px solid var(--rule); border-radius: 12px;
  padding: .9rem 1rem; }
.box ul { margin: 0; padding-left: 1.1rem; }
.box li + li { margin-top: .45rem; }
dl.paces { display: grid; grid-template-columns: 1fr auto; gap: .35rem 1rem; margin: 0; }
dl.paces dt { color: var(--muted); }
dl.paces dd { margin: 0; font-variant-numeric: tabular-nums; font-weight: 600;
  text-align: right; }
.note { color: var(--muted); font-size: .9rem; margin: .7rem 0 0; }
.bars { display: flex; align-items: flex-end; gap: 3px; height: 7rem; }
.bars a { flex: 1; min-width: 4px; border-radius: 3px 3px 0 0; background: var(--ink); }
.bars a.general { background: var(--muted); }
.bars a.specific { background: var(--red); }
.bars a.taper { background: var(--red-soft); }
.bars a.deload { opacity: .45; }
.bars a.current { outline: 2px solid var(--red); outline-offset: 2px; }
.legend { display: flex; flex-wrap: wrap; gap: .3rem .9rem; margin: .6rem 0 0;
  padding: 0; list-style: none; color: var(--muted); font-size: .85rem; }
.legend i { display: inline-block; width: .7rem; height: .7rem; border-radius: 2px;
  margin-right: .35rem; vertical-align: -1px; background: var(--ink); }
.legend i.general { background: var(--muted); }
.legend i.specific { background: var(--red); }
.legend i.taper { background: var(--red-soft); }
details.week { background: var(--card); border: 1px solid var(--rule); border-radius: 12px;
  margin: .6rem 0; }
details.week.current { border-color: var(--red); }
details.week summary { cursor: pointer; list-style: none; padding: .8rem 1rem;
  display: flex; justify-content: space-between; gap: 1rem; align-items: baseline; }
details.week summary::-webkit-details-marker { display: none; }
summary strong { font-size: 1.02rem; }
summary span { color: var(--muted); font-size: .88rem; }
summary .flag { color: var(--red); font-weight: 600; }
summary .km { color: var(--ink); font-weight: 600; font-variant-numeric: tabular-nums;
  white-space: nowrap; }
ol.days { list-style: none; margin: 0; padding: 0 1rem .6rem; }
ol.days li { display: grid; grid-template-columns: 4.6rem 1fr; gap: .6rem;
  padding: .55rem 0; border-top: 1px solid var(--rule); }
ol.days .date { color: var(--muted); font-size: .88rem; }
ol.days .title { margin: 0; font-weight: 600; }
ol.days .key .title::after { content: ""; display: inline-block; width: .45rem;
  height: .45rem; border-radius: 50%; background: var(--red); margin-left: .4rem;
  vertical-align: 2px; }
ol.days .race .title { color: var(--red); }
ol.days .rest .title { color: var(--muted); font-weight: 400; }
ol.days .detail { margin: .1rem 0 0; font-size: .93rem; }
footer { color: var(--muted); font-size: .85rem; margin-top: 2.5rem; }
@media print {
  body { background: #fff; }
  details.week { break-inside: avoid; }
  .bars a.current { outline: none; }
}
"""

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


def _pace(seconds: float) -> str:
    whole = round(seconds)
    return f"{whole // 60}:{whole % 60:02d}"


def _km(value: float) -> str:
    return fitness_words.number(value)


def _race_name(plan: Plan) -> str:
    runner = plan.runner
    return runner.race_name or text.RACE_DEFAULT.format(date=dates.day_month(runner.race_on))


def _header(plan: Plan) -> str:
    runner = plan.runner
    kicker = text.KICKER.format(distance=_km(runner.distance_km),
                                terrain=text.TERRAINS[runner.terrain])
    lines = [f'<p class="kicker">{escape(kicker)}</p>', f"<h1>{escape(_race_name(plan))}</h1>"]
    if runner.name:
        lines.append(f"<p>{escape(text.FOR.format(name=runner.name))}</p>")
    written = text.WRITTEN.format(date=dates.day_month(plan.written_on), weeks=len(plan.weeks))
    lines.append(f"<p>{escape(written)}</p>")
    return "<header>" + "".join(lines) + "</header>"


def _before() -> str:
    items = "".join(f"<li>{escape(line)}</li>" for line in text.BEFORE)
    return f'<h2>{escape(text.BEFORE_TITLE)}</h2><div class="box"><ul>{items}</ul></div>'


def _band(speed_mps: float, low_pct: float, high_pct: float) -> str:
    return text.PACE_VALUE.format(fast=_pace(1000 / (speed_mps * high_pct / 100)),
                                  slow=_pace(1000 / (speed_mps * low_pct / 100)))


def _paces(plan: Plan) -> str:
    refs = plan.pacing.refs
    rows = [(text.PACE_EASY, text.PACE_EASY_VALUE.format(pace=_pace(plan.runner.easy_pace_s)))]
    settings = critical_speed.settings()
    if refs.first_threshold_mps is not None:
        rows.append((text.PACE_FIRST,
                     text.PACE_ONE.format(pace=_pace(1000 / refs.first_threshold_mps))))
    if refs.critical_speed_mps is not None and settings is not None:
        rows.append((text.PACE_THRESHOLD, _band(refs.critical_speed_mps,
                                                settings.threshold_low_pct,
                                                settings.threshold_high_pct)))
    if refs.goal_speed_mps is not None:
        rows.append((text.PACE_GOAL,
                     text.PACE_ONE.format(pace=_pace(1000 / refs.goal_speed_mps))))
    listed = "".join(f"<dt>{escape(name)}</dt><dd>{escape(value)}</dd>" for name, value in rows)
    if plan.critical_speed_mps is None:
        note = text.PACES_WAIT.format(protocol=fitness_words.test_protocol())
    else:
        note = text.PACES_FROM.format(dates=dates.listing(
            sorted({dates.day_month(effort.on) for effort in plan.runner.efforts})))
    return (f'<h2>{escape(text.PACES_TITLE)}</h2><div class="box"><dl class="paces">{listed}'
            f'</dl><p class="note">{escape(note)}</p></div>')


def _anchor(week: PlanWeek) -> str:
    return f"w-{week.week.label}"


def _classes(week: PlanWeek) -> str:
    return " ".join([str(week.week.phase), *(["deload"] if week.week.deload else [])])


def _overview(plan: Plan) -> str:
    peak = max((week.week.volume_km for week in plan.weeks), default=0) or 1
    bars = "".join(
        f'<a href="#{_anchor(week)}" class="{_classes(week)}" '
        f'style="height:{max(week.week.volume_km / peak * 100, 4):.0f}%" '
        f'title="{escape(text.WEEK.format(number=number))} · '
        f'{escape(text.WEEK_KM.format(km=_km(week.week.volume_km)))}"></a>'
        for number, week in enumerate(plan.weeks, start=1))
    phases = dict.fromkeys(str(week.week.phase) for week in plan.weeks)
    legend = "".join(f'<li><i class="{phase}"></i>{escape(cycle_text.PHASES[phase])}</li>'
                     for phase in phases)
    if any(week.week.deload for week in plan.weeks):
        legend += f'<li><i style="opacity:.45"></i>{escape(text.DELOAD)}</li>'
    return (f'<h2>{escape(text.OVERVIEW_TITLE)}</h2><div class="box"><div class="bars">{bars}'
            f'</div><ul class="legend">{legend}</ul></div>')


def _details(session: dict, week: PlanWeek, plan: Plan) -> list[str]:
    """What a session asks, in the order the instance's own plan says it, each pace
    rendered from the runner's references."""
    pacing, trame, bound = plan.pacing, week.trame, week.week
    parts = []
    if session.get("distance_target_km") is not None:
        parts.append(text.KM.format(km=_km(session["distance_target_km"])))
    parts += prescription.readout(session, cycle_report.effort_of(trame, bound.label, pacing))
    key = next((key for key in trame.keys if key.week == bound.label
                and key.position == session.get("key_position")), None)
    if key is not None and key.blocks is None:
        parts.append(cycle_report.intensity_words(pacing.key(key, trame)))
    if session.get("portion_km") and bound.segment is not None:
        parts.append(cycle_report.intensity_words(
            pacing.render(bound.segment.intensity, trame, bound.label)))
    if session.get("workout") == session_kinds.TEST:
        parts.append(text.TEST_NOTE)
    return [part for part in parts if part]


def _day(day: dt.date, sessions: list[dict], week: PlanWeek, plan: Plan) -> str:
    label = f"{dates.weekday(day, 'abbreviated')} {day.day}"
    if not sessions:
        return (f'<li class="rest"><span class="date">{escape(label)}</span>'
                f'<div><p class="title">{escape(text.REST)}</p></div></li>')
    rows, classes = [], set()
    for session in sessions:
        if weekly_plan.is_quality(session):
            classes.add("key")
        if session.get("workout") == session_kinds.RACE:
            classes.add("race")
        detail = " · ".join(_details(session, week, plan))
        rows.append(f'<p class="title">{escape(session["title"])}</p>'
                    + (f'<p class="detail">{escape(detail)}</p>' if detail else ""))
    marked = f' class="{" ".join(sorted(classes))}"' if classes else ""
    return (f'<li{marked}><span class="date">{escape(label)}</span>'
            f'<div>{"".join(rows)}</div></li>')


def _week(number: int, week: PlanWeek, plan: Plan) -> str:
    days = iso_week.dates(week.week.label)
    by_day: dict[str, list[dict]] = {}
    for session in week.sessions:
        if session["kind"] == "run":
            by_day.setdefault(session["date"], []).append(session)
    phase = cycle_text.PHASES[str(week.week.phase)]
    if week.week.deload:
        phase += f", {text.DELOAD}"
    span = text.WEEK_DATES.format(first=dates.day_month(days[0]), last=dates.day_month(days[-1]))
    listed = "".join(_day(day, by_day.get(day.isoformat(), []), week, plan) for day in days)
    return (f'<details class="week" id="{_anchor(week)}" data-first="{days[0].isoformat()}" '
            f'data-last="{days[-1].isoformat()}" open><summary><div>'
            f"<strong>{escape(text.WEEK.format(number=number))}</strong> "
            f'<span class="flag" hidden>· {escape(text.CURRENT)}</span><br>'
            f"<span>{escape(span)} · {escape(phase)}</span></div>"
            f'<span class="km">{escape(text.WEEK_KM.format(km=_km(week.week.volume_km)))}</span>'
            f'</summary><ol class="days">{listed}</ol></details>')


def render(plan: Plan) -> str:
    """The page, whole."""
    weeks = "".join(_week(number, week, plan) for number, week in enumerate(plan.weeks, start=1))
    title = text.TITLE.format(race=_race_name(plan))
    return (f'<!DOCTYPE html><html lang="{text.LANG}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="robots" content="noindex, nofollow">'
            '<meta name="referrer" content="no-referrer">'
            f"<title>{escape(title)}</title><style>{STYLE}</style></head><body><main>"
            f"{_header(plan)}{_before()}{_paces(plan)}{_overview(plan)}"
            f"<h2>{escape(text.WEEKS_TITLE)}</h2>{weeks}"
            f"<footer>{escape(text.FOOTER)}</footer></main>"
            f"<script>{SCRIPT}</script></body></html>\n")
