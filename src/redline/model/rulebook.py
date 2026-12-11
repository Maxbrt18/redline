"""The compiled rulebook: the guardrails IN FORCE, one line each, and their parameters.

Guardrails must not live in plan prose interleaved with their history, or the model has
to dig the current version out of a palimpsest. The rulebook keeps the two apart:

- **the rule in force**: short, parameterised, graded, with its owner;
- **its reasoning and history**: stay with the named owner.

The rulebook belongs to the instance: `rulebook.toml` at the vault root. Without it the
engine applies `rulebook.default.toml`, its default. One replaces the other entirely: a
partial merge would let two versions of the same rule coexist, the very fault this module
exists to prevent.

It is the SINGLE SOURCE of the thresholds the code applies (`redline ledger`,
`transitions.py`) and of the transition kinds a program may carry. A threshold cited in a rule's text (`{pain_cap}`) is rendered from the same value:
what the coach reads is what the code applies.

It also declares the instance's pain scales (`[scales]`, `redline.model.pain_scales`):
the rules compare a pain with the roles of its own scale, never with a number of the
engine's.

And the strength lineages the progression engine follows (`[progression]`,
`redline.model.progression`): one per exercise sheet, with the range and step of each
variable. Those numbers constrain a method, so they live here, never in a sheet.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import string
import tomllib
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from functools import lru_cache
from pathlib import Path

from redline.coach.fr import evidence as evidence_text
from redline.coach.fr import rulebook as text

from . import evidence, formats, paths
from .errors import ConfigError
from .pain_scales import SCALES_SCHEMA, PainScales
from .pain_scales import build as build_scales
from .progression import DeclarationError, Lineages, parse_lineages
from .schema import Schema, SchemaError, field

FILENAME = "rulebook.toml"
DEFAULT = Path(__file__).with_name("rulebook.default.toml")

#: Rules the engine enforces itself: the coach must read them, otherwise the code would
#: reject from the program what the injected rulebook does not state.
ENFORCED = ("n1", "n2", "n3", "n4", "n7", "n8", "po")

#: The thresholds of the easy-run permit: declared together or not at all, since the
#: permit cannot be judged on part of them.
PERMIT_PARAMETERS = ("permit_weeks", "permit_min_runs", "permit_agreement_min",
                     "permit_withdrawal_days")
#: The graded verdicts of the permit (tolerance, minor gaps, a shorter withdrawal after a
#: failure): declared together, and only on top of `PERMIT_PARAMETERS`.
PERMIT_GRADED_PARAMETERS = ("permit_tolerance_min", "permit_tolerance_pct",
                            "permit_minor_pct", "permit_minor_hr_bpm",
                            "permit_failure_withdrawal_days")
#: The raw-duration guard, which also counts the envelope in load: only on top of
#: `PERMIT_GRADED_PARAMETERS`, whose tolerance and minor gap it then reads in load.
PERMIT_LOAD_PARAMETER = "permit_raw_guard_pct"
#: The expected-RPE method (`redline.analysis.expected_rpe`), declared together or not at
#: all; in this order, the fields of its `Settings`.
RPE_MODEL_PARAMETERS = ("rpe_model_weeks", "rpe_model_min_sessions",
                        "rpe_model_settled_sessions", "rpe_range_width",
                        "rpe_range_width_unsettled", "rpe_intensity_exponent")
#: The goal-time estimate (`redline.analysis.race_estimate`), declared together or not at
#: all; in this order, the fields of its `Settings`.
ESTIMATE_PARAMETERS = ("estimate_window_weeks", "estimate_min_source_km", "estimate_noise_vdot",
                       "estimate_drift_vdot2_month", "estimate_exponent_sd",
                       "estimate_band_pct", "estimate_break_min_days", "estimate_bound_weeks")
#: The critical speed (`redline.analysis.critical_speed`), declared together or not at all.
CRITICAL_SPEED_PARAMETERS = ("critical_speed_weeks", "critical_speed_first_threshold_pct",
                             "critical_speed_threshold_low_pct",
                             "critical_speed_threshold_high_pct")
#: The calibration of fitness (`redline.analysis.calibration`), declared together or not at
#: all.
CALIBRATION_PARAMETERS = ("calibration_band_sd", "calibration_fresh_weeks")

RULEBOOK_SCHEMA = Schema("rulebook.toml", [
    field("parameters", dict, schema=Schema("[parameters]", [
        field("transition_lookback_days", int, minimum=7, maximum=90),
        field("transitions_per_week", int, minimum=0, maximum=7),
        field("gate_effort_peak", float, minimum=0, maximum=10,
              note="on the effort-pain scale, at or below its cap"),
        field("gate_trend_weeks", int, minimum=1, maximum=8),
        field("hard_min_hours", float, minimum=0.25, maximum=6),
        field("wake_trace_until", str, pattern=formats.TIME,
              note="local time HH:MM"),
        field("missed_after_hours", float, minimum=0.5, maximum=24,
              note="hours after its planned start a session still not done counts as missed"),
        field("missed_cutoff", str, pattern=formats.TIME,
              note="local time HH:MM after which a session without a start time is missed"),
        field("signal_window_days", int, minimum=7, maximum=90,
              note="days the daily signal looks back over"),
        field("low_desire_checkins", int, minimum=2, maximum=14,
              note="latest daily check-ins all at low desire that raise a signal"),
        field("missed_sessions_signal", int, minimum=1, maximum=14,
              note="sessions missed within the window that raise a signal"),
        field("gear_alert_pct", int, minimum=50, maximum=100,
              note="share of its inspection distance at which a pair raises an alert, in %"),
        # Optional: an instance rulebook written before them states no fuelling ceiling,
        # and none applies until it declares one.
        field("carbs_cap_g_h", int, required=False, minimum=30, maximum=150,
              note="highest fuelling target a session may carry, in g/h"),
        field("carbs_mix_above_g_h", int, required=False, minimum=30, maximum=150,
              note="above this target, the session names a glucose-fructose mix"),
        # Optional: absent, a reorganisation keeps one run and two sessions a day, does
        # not compare its load with the plan's, and lets the long run go any day.
        field("runs_per_day", int, required=False, minimum=1, maximum=3,
              note="most runs a reorganisation puts on one day"),
        field("sessions_per_day", int, required=False, minimum=1, maximum=4,
              note="most sessions, runs and strength together, on one day"),
        field("reorganize_load_margin_pct", int, required=False, minimum=0, maximum=200,
              note="a reorganised week whose load over 3 days exceeds the plan's peak by "
                   "more than this (%) says so"),
        field("long_run_weekdays", list, required=False,
              item=field("weekday", int, minimum=1, maximum=7),
              note="ISO weekdays the long run stays on unless the athlete pins it elsewhere"),
        # Optional: absent, rules n3 and n4 stay with the coach alone. Present, the
        # engine refuses the revisions that break their verifiable part.
        field("persistent_wake_mornings", int, required=False, minimum=2, maximum=7,
              note="consecutive mornings at the base of the morning-trace scale or above: "
                   "pain persisting beyond 48 h"),
        field("pain_no_quality_days", int, required=False, minimum=1, maximum=42,
              note="days without quality from the morning persistence is established"),
        field("pain_cut_pct", int, required=False, minimum=0, maximum=100,
              note="cut of a week planned before persistence was established, in %"),
        # Optional: absent, the weekly review prepares no prediction for the long runs.
        field("long_run_wake_max", float, required=False, minimum=0, maximum=10,
              note="the highest wake trace expected the morning after a long run: the "
                   "weekly review prepares one prediction per long run on it"),
        field("poor_nights_streak", int, required=False, minimum=2, maximum=7,
              note="consecutive poor nights that remove quality"),
        field("alarm_no_quality_days", int, required=False, minimum=1, maximum=14,
              note="days without quality after poor nights or a high easy-run HR"),
        # Every week is written within a cycle version: the planner's thresholds are
        # required.
        field("cycle_ramp_max_pct", float, minimum=1, maximum=50,
              note="most a trame's weekly volume climbs from one build week to the next, "
                   "in %"),
        field("cycle_long_step_max_pct", float, minimum=1, maximum=50,
              note="most a trame's long run climbs from one build week to the next, in %"),
        # Optional, all six or none (`RPE_MODEL_PARAMETERS`): absent, no session has an
        # expected RPE and none is read against one.
        field("rpe_model_weeks", int, required=False, minimum=2, maximum=104,
              note="weeks of history a kind's expected RPE is calibrated on"),
        field("rpe_model_min_sessions", int, required=False, minimum=2, maximum=20,
              note="declared RPE a kind needs before it has an expected RPE"),
        field("rpe_model_settled_sessions", int, required=False, minimum=2, maximum=50,
              note="from this many declared RPE, the narrow range applies"),
        field("rpe_range_width", float, required=False, minimum=0.5, maximum=3,
              note="half-width of the expected range, before its bounds are rounded"),
        field("rpe_range_width_unsettled", float, required=False, minimum=0.5, maximum=4,
              note="half-width while the kind has fewer declared RPE than settled"),
        field("rpe_intensity_exponent", float, required=False, minimum=0, maximum=4,
              note="exponent of a run's intensity in its dose"),
        # Optional: absent or false, a quality run's RPE is read against its whole-session
        # dose; true, against its WER load (`redline.analysis.rep_dose`), once
        # `redline evaluate-quality-dose` shows it predicts the athlete's RPE better.
        field("rpe_quality_dose_reps", bool, required=False,
              note="a quality run's RPE is read against its WER load"),
        # Optional, all eight or none (`ESTIMATE_PARAMETERS`): absent, no goal time is
        # estimated from the declared all-out efforts.
        field("estimate_window_weeks", int, required=False, minimum=4, maximum=260,
              note="weeks back an all-out effort still informs the estimate"),
        field("estimate_min_source_km", float, required=False, minimum=0.4, maximum=50,
              note="shortest flat all-out effort an estimate reads, in km"),
        field("estimate_noise_vdot", float, required=False, minimum=0.1, maximum=5,
              note="standard deviation of one all-out effort around the form, in VDOT"),
        field("estimate_drift_vdot2_month", float, required=False, minimum=0, maximum=5,
              note="variance the form gains each month without an effort, in VDOT²"),
        field("estimate_exponent_sd", float, required=False, minimum=0, maximum=0.2,
              note="uncertainty of the endurance exponent, on the log of the time per unit "
                   "of log distance"),
        field("estimate_band_pct", int, required=False, minimum=50, maximum=99,
              note="coverage of the estimate's range, in %"),
        field("estimate_break_min_days", int, required=False, minimum=1, maximum=365,
              note="a declared break this long after the last effort makes it an upper bound"),
        field("estimate_bound_weeks", int, required=False, minimum=1, maximum=52,
              note="weeks of sessions whose held pieces bound the form from below"),
        # Optional, all four or none (`CRITICAL_SPEED_PARAMETERS`): absent, no critical
        # speed is fitted.
        field("critical_speed_weeks", int, required=False, minimum=1, maximum=104,
              note="weeks back an all-out effort still enters the critical-speed fit"),
        field("critical_speed_first_threshold_pct", float, required=False, minimum=50,
              maximum=100, note="the first threshold, the top of an easy run, in % of CS"),
        field("critical_speed_threshold_low_pct", float, required=False, minimum=50,
              maximum=100, note="slowest pace of a threshold session, in % of CS"),
        field("critical_speed_threshold_high_pct", float, required=False, minimum=50,
              maximum=100, note="fastest pace of a threshold session, in % of CS"),
        field("cycle_held_weeks", int, minimum=4, maximum=104,
              note="weeks back the highest weekly volume held is read"),
        field("cycle_start_weeks", int, minimum=1, maximum=12,
              note="closed weeks whose mean volume is a cycle's starting volume"),
        field("cycle_floor_pct", int, minimum=50, maximum=100,
              note="the share of a week's volume under which cutting its draft needs a "
                   "typed restriction, in %"),
        field("cycle_week_tolerance_pct", int, minimum=1, maximum=50,
              note="how far a closed week's km run may stand from its trame volume, in %"),
        field("easy_min_minutes", int, minimum=10, maximum=90,
              note="shortest easy run the engine's draft writes, in minutes"),
        field("cycle_proposal_days", int, minimum=1, maximum=30,
              note="days a proposed cycle version stays open to be taken"),
        # Optional: absent, a preparation never climbs back to the volume held before a
        # race (`redline.analysis.cycle_inputs`).
        field("cycle_return_weeks", int, required=False, minimum=1, maximum=12,
              note="weeks after a race of priority A or B within which a preparation "
                   "climbs back to the volume held before it"),
        # Optional, both or none (`CALIBRATION_PARAMETERS`): absent, no calibration is
        # adopted.
        field("calibration_band_sd", float, required=False, minimum=0.5, maximum=5,
              note="the estimate leaves the calibration's band beyond this many of its "
                   "standard deviations"),
        field("calibration_fresh_weeks", int, required=False, minimum=1, maximum=52,
              note="a calibration whose newest effort is older is provisional"),
        # Optional: absent, the climbs of an easy run are not judged by their HR
        # (`redline.analysis.grade_hr`).
        field("climb_hr_margin_bpm", int, required=False, minimum=0, maximum=30,
              note="climbs of an easy run whose mean HR exceeds the athlete's easy HR at "
                   "their grade by more than this, in bpm, are named"),
        # Optional: absent, the debrief of an easy or long run carries no gap of that
        # kind. Read on the kilometres of the run (`redline.model.debrief.split_gaps`).
        field("split_hr_margin_bpm", int, required=False, minimum=0, maximum=30,
              note="a kilometre whose mean HR exceeds the session's HR cap by more than "
                   "this, in bpm, is named"),
        field("split_fast_start_pct", float, required=False, minimum=1, maximum=30,
              note="a first kilometre faster than the median of the others by at least "
                   "this, in %, is a fast start"),
        field("split_fade_pct", float, required=False, minimum=1, maximum=30,
              note="a last third slower than the kilometres before by at least this, "
                   "in %, is a fade"),
        field("split_decoupling_pct", float, required=False, minimum=1, maximum=30,
              note="a speed-to-HR ratio that drops by at least this between the halves, "
                   "in %, is a decoupling"),
        field("split_min_km", int, required=False, minimum=3, maximum=20,
              note="kilometres a run needs before its start, fade or decoupling is read"),
        # Optional: absent, the coach alone holds the number of quality sessions. Present,
        # `redline week-plan revise` refuses a week that prescribes more.
        field("quality_sessions_per_week", int, required=False, minimum=0, maximum=7,
              note="most quality sessions a week may prescribe"),
        # Optional, all four or none (`PERMIT_PARAMETERS`): absent, no easy-run permit is
        # judged (`redline.model.permit`).
        field("permit_weeks", int, required=False, minimum=1, maximum=8,
              note="ISO weeks the supervised period lasts, the week of the first sealed "
                   "choice included"),
        field("permit_min_runs", int, required=False, minimum=1, maximum=20,
              note="easy runs run in the supervised period to obtain the permit"),
        field("permit_agreement_min", int, required=False, minimum=0, maximum=60,
              note="a run within this many minutes of the coach's sealed choice agrees "
                   "with it"),
        field("permit_withdrawal_days", int, required=False, minimum=1, maximum=42,
              note="days of supervision after a run that triggers a withdrawal; with the "
                   "graded thresholds, after a morning trace above the base only"),
        # Optional, all five or none (`PERMIT_GRADED_PARAMETERS`), and only with the four
        # above: absent, any run past its envelope or over the HR cap is a failure.
        field("permit_tolerance_min", int, required=False, minimum=0, maximum=30,
              note="minutes past its envelope a run may last without any gap ..."),
        field("permit_tolerance_pct", float, required=False, minimum=0, maximum=50,
              note="... or this share of the envelope, in %, whichever is larger"),
        field("permit_minor_pct", float, required=False, minimum=0, maximum=100,
              note="past the tolerance and up to this share above its envelope, in %, a "
                   "run is a minor gap; beyond, a failure"),
        field("permit_minor_hr_bpm", int, required=False, minimum=0, maximum=30,
              note="a mean HR at most this many bpm above the cap is a minor gap; beyond, "
                   "a failure"),
        field("permit_failure_withdrawal_days", int, required=False, minimum=1, maximum=42,
              note="days of supervision after a failure, or a second minor gap within the "
                   "length of the supervised period"),
        # Optional, and only with the five above: absent, the envelope counts raw minutes.
        field("permit_raw_guard_pct", float, required=False, minimum=0, maximum=100,
              note="declared, the envelope counts equivalent minutes at the reference easy "
                   "pace, and a raw duration more than this share above it, in %, fails"),
    ])),
    field("scales", dict, schema=SCALES_SCHEMA),
    # Optional: absent, no lineage is followed. Its schema is derived from the ladders of
    # the progression families (`redline.model.progression`), which validate it.
    field("progression", dict, required=False,
          note="the strength lineages the progression engine follows"),
    field("transitions", list, minimum=1, maximum=12, item=field(
        "transition", dict, schema=Schema("[[transitions]]", [
            field("slug", str, pattern=formats.SLUG),
            field("label", str, minimum=1, maximum=40),
            field("quality", bool, required=False),
        ]))),
    field("rules", list, minimum=1, maximum=20, item=field(
        "rule", dict, schema=Schema("[[rules]]", [
            field("id", str, pattern=r"[a-z0-9]{1,4}"),
            field("title", str, minimum=1, maximum=40),
            field("text", str, minimum=1, maximum=400),
            field("grade", str, required=False, minimum=1, maximum=120,
                  note="overrides the grade the evidence register gives the rule"),
            field("owner", str, minimum=1, maximum=200),
            field("enforced_by", str, minimum=1, maximum=300),
        ]))),
])


class RulebookError(ConfigError):
    """Unreadable or non-conforming rulebook."""


@dataclass(frozen=True)
class Parameters:
    transition_lookback_days: int
    transitions_per_week: int
    gate_effort_peak: float
    gate_trend_weeks: int
    hard_min_hours: float
    wake_trace_until: dt.time
    missed_after_hours: float
    missed_cutoff: dt.time
    signal_window_days: int
    low_desire_checkins: int
    missed_sessions_signal: int
    gear_alert_pct: int
    cycle_ramp_max_pct: float
    cycle_long_step_max_pct: float
    cycle_held_weeks: int
    cycle_start_weeks: int
    cycle_proposal_days: int
    cycle_floor_pct: int
    cycle_week_tolerance_pct: int
    easy_min_minutes: int
    carbs_cap_g_h: int | None = None
    carbs_mix_above_g_h: int | None = None
    runs_per_day: int = 1
    sessions_per_day: int = 2
    reorganize_load_margin_pct: int | None = None
    long_run_weekdays: tuple[int, ...] = ()
    persistent_wake_mornings: int | None = None
    pain_no_quality_days: int | None = None
    pain_cut_pct: int | None = None
    long_run_wake_max: float | None = None
    poor_nights_streak: int | None = None
    alarm_no_quality_days: int | None = None
    rpe_model_weeks: int | None = None
    rpe_model_min_sessions: int | None = None
    rpe_model_settled_sessions: int | None = None
    rpe_range_width: float | None = None
    rpe_range_width_unsettled: float | None = None
    rpe_intensity_exponent: float | None = None
    rpe_quality_dose_reps: bool = False
    estimate_window_weeks: int | None = None
    estimate_min_source_km: float | None = None
    estimate_noise_vdot: float | None = None
    estimate_drift_vdot2_month: float | None = None
    estimate_exponent_sd: float | None = None
    estimate_band_pct: int | None = None
    estimate_break_min_days: int | None = None
    estimate_bound_weeks: int | None = None
    critical_speed_weeks: int | None = None
    critical_speed_first_threshold_pct: float | None = None
    critical_speed_threshold_low_pct: float | None = None
    critical_speed_threshold_high_pct: float | None = None
    calibration_band_sd: float | None = None
    calibration_fresh_weeks: int | None = None
    cycle_return_weeks: int | None = None
    climb_hr_margin_bpm: int | None = None
    split_hr_margin_bpm: int | None = None
    split_fast_start_pct: float | None = None
    split_fade_pct: float | None = None
    split_decoupling_pct: float | None = None
    split_min_km: int | None = None
    quality_sessions_per_week: int | None = None
    permit_weeks: int | None = None
    permit_min_runs: int | None = None
    permit_agreement_min: int | None = None
    permit_withdrawal_days: int | None = None
    permit_tolerance_min: int | None = None
    permit_tolerance_pct: float | None = None
    permit_minor_pct: float | None = None
    permit_minor_hr_bpm: int | None = None
    permit_failure_withdrawal_days: int | None = None
    permit_raw_guard_pct: float | None = None

    def spoken(self) -> dict[str, str]:
        """Thresholds as a rule's text states them: decimal comma."""
        def said(value: object) -> str:
            if isinstance(value, float):
                return f"{value:g}".replace(".", ",")
            if isinstance(value, dt.time):
                return value.strftime("%H:%M")
            return str(value)
        return {name: said(value) for name, value in vars(self).items()
                if value is not None and not isinstance(value, tuple)}


@dataclass(frozen=True)
class TransitionKind:
    slug: str
    label: str
    quality: bool = False


@dataclass(frozen=True)
class Rule:
    """A rule in force. `text` is what the coach applies; the rest locates it."""

    id: str
    title: str
    text: str
    grade: str
    owner: str
    enforced_by: str

    def line(self) -> str:
        return f"{self.id} {self.title} : {self.text} ({self.grade})"


@dataclass(frozen=True)
class Rulebook:
    parameters: Parameters
    scales: PainScales
    transitions: tuple[TransitionKind, ...]
    rules: tuple[Rule, ...]
    source: Path
    progression: Lineages = dataclass_field(default_factory=Lineages)

    @property
    def kinds(self) -> tuple[str, ...]:
        return tuple(kind.slug for kind in self.transitions)

    @property
    def quality_kinds(self) -> frozenset[str]:
        return frozenset(kind.slug for kind in self.transitions if kind.quality)

    def label(self, slug: str) -> str:
        """The declared label; a slug since removed from the rulebook stays readable."""
        for kind in self.transitions:
            if kind.slug == slug:
                return kind.label
        return slug

    def spoken(self) -> dict[str, str]:
        """Every value a rule's text or a reading note may cite, as the coach says it."""
        return _spoken(self.parameters, self.scales)

    def render(self) -> str:
        """The block injected to the coach: the rule in force, never its history."""
        lines = [text.BLOCK_OPEN]
        lines.extend("- " + rule.line() for rule in self.rules)
        lines.append(text.BLOCK_CLOSE)
        return "\n".join(lines)


def _spoken(parameters: Parameters, scales: PainScales) -> dict[str, str]:
    return {**parameters.spoken(), **scales.spoken()}


def _duplicates(values: list[str]) -> list[str]:
    return sorted({value for value in values if values.count(value) > 1})


@lru_cache(maxsize=1)
def default_parameters() -> dict:
    """The parameters of the engine's default rulebook, as declared."""
    return tomllib.loads(DEFAULT.read_text(encoding="utf-8"))["parameters"]


def _grade(entry: dict, raw: dict) -> str:
    """The grade the evidence register gives a rule, as the coach says it.

    The rule keeps its claim's grade while every parameter its text cites keeps its own
    (`evidence.standing`); a parameter declared outside its published range, or a rule
    the register does not know, makes it the instance's convention.
    """
    register = evidence.load()
    claim = register.claim(evidence.RULE_KEY.format(id=entry["id"]))
    if claim is None:
        return evidence_text.INSTANCE_CONVENTION
    defaults = default_parameters()
    for _, name, _, _ in string.Formatter().parse(entry["text"]):
        cited = register.claim(f"rulebook:parameters.{name}")
        if (name in raw and cited is not None
                and evidence.standing(cited, raw[name], defaults.get(name))
                is not cited.grade):
            return evidence_text.INSTANCE_CONVENTION
    return evidence_text.GRADES[claim.grade]


def parse(text: str, source: Path) -> Rulebook:
    try:
        payload = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise RulebookError(f"{source} unreadable: {exc}") from None
    try:
        RULEBOOK_SCHEMA.validate(payload, str(source))
    except SchemaError as exc:
        raise RulebookError(str(exc)) from None
    raw = payload["parameters"]
    parameters = Parameters(**{
        **raw,
        "long_run_weekdays": tuple(raw.get("long_run_weekdays") or ()),
        "wake_trace_until": dt.time.fromisoformat(raw["wake_trace_until"]),
        "missed_cutoff": dt.time.fromisoformat(raw["missed_cutoff"]),
        **{name: float(raw[name])
           for name in ("gate_effort_peak", "hard_min_hours",
                        "missed_after_hours", "split_fast_start_pct", "split_fade_pct",
                        "split_decoupling_pct", "permit_tolerance_pct", "permit_minor_pct",
                        "rpe_range_width", "rpe_range_width_unsettled",
                        "rpe_intensity_exponent", "cycle_ramp_max_pct",
                        "cycle_long_step_max_pct", "estimate_min_source_km",
                        "estimate_noise_vdot", "estimate_drift_vdot2_month",
                        "estimate_exponent_sd", "critical_speed_first_threshold_pct",
                        "critical_speed_threshold_low_pct", "critical_speed_threshold_high_pct",
                        "calibration_band_sd", "long_run_wake_max")
           if name in raw}})
    scales = build_scales(payload["scales"])
    problems = []
    progression = Lineages()
    try:
        progression = parse_lineages(payload.get("progression"), scales.effort_pain.cap)
    except DeclarationError as exc:
        problems.append(str(exc))
    for group, label in ((PERMIT_PARAMETERS, "permit thresholds"),
                         (PERMIT_GRADED_PARAMETERS, "graded permit thresholds"),
                         (RPE_MODEL_PARAMETERS, "expected-RPE thresholds"),
                         (ESTIMATE_PARAMETERS, "goal-estimate thresholds"),
                         (CRITICAL_SPEED_PARAMETERS, "critical-speed thresholds"),
                         (CALIBRATION_PARAMETERS, "calibration thresholds")):
        declared = [name for name in group if name in raw]
        if declared and len(declared) != len(group):
            problems.append(f"parameters: the {label} go together, missing "
                            + ", ".join(name for name in group if name not in raw))
    if (raw.get("critical_speed_threshold_low_pct", 0)
            > raw.get("critical_speed_threshold_high_pct", 100)):
        problems.append("parameters: critical_speed_threshold_low_pct is above "
                        "critical_speed_threshold_high_pct")
    if (any(name in raw for name in PERMIT_GRADED_PARAMETERS)
            and not all(name in raw for name in PERMIT_PARAMETERS)):
        problems.append("parameters: the graded permit thresholds need the permit thresholds")
    if (PERMIT_LOAD_PARAMETER in raw
            and not all(name in raw for name in PERMIT_GRADED_PARAMETERS)):
        problems.append(f"parameters: {PERMIT_LOAD_PARAMETER} needs the graded permit "
                        "thresholds")
    if parameters.gate_effort_peak > scales.effort_pain.cap:
        problems.append(f"parameters.gate_effort_peak {parameters.gate_effort_peak:g} is above "
                        f"the effort-pain cap {scales.effort_pain.cap:g}")
    for what, values in (("transition", [entry["slug"] for entry in payload["transitions"]]),
                         ("rule", [entry["id"] for entry in payload["rules"]])):
        if doubled := _duplicates(values):
            problems.append(f"duplicate {what}: {', '.join(doubled)}")
    ids = {entry["id"] for entry in payload["rules"]}
    if missing := [rule for rule in ENFORCED if rule not in ids]:
        problems.append("rule enforced by the engine missing from the rulebook: "
                        + ", ".join(missing))
    spoken = _spoken(parameters, scales)
    rules = []
    for entry in payload["rules"]:
        cited = {name for label in ("text", "enforced_by")
                 for _, name, _, _ in string.Formatter().parse(entry[label]) if name}
        if unknown := sorted(cited - spoken.keys()):
            problems.append(f"rule {entry["id"]}: unknown threshold {", ".join(unknown)} (known: {", ".join(sorted(spoken))})")
            continue
        rules.append(Rule(**{**entry, "text": entry["text"].format_map(spoken),
                             "enforced_by": entry["enforced_by"].format_map(spoken),
                             "grade": entry.get("grade") or _grade(entry, raw)}))
    if problems:
        raise RulebookError("\n  - ".join([f"{source} :", *problems]))
    return Rulebook(
        parameters=parameters,
        scales=scales,
        transitions=tuple(TransitionKind(**entry) for entry in payload["transitions"]),
        rules=tuple(rules),
        source=source,
        progression=progression,
    )


def location(vault: Path) -> Path:
    """The instance rulebook if it exists, else the engine's."""
    own = vault / FILENAME
    return own if own.is_file() else DEFAULT


def digest(vault: Path) -> str:
    """Fingerprint of the rulebook file in force, instance or engine default."""
    return hashlib.sha256(location(vault).read_bytes()).hexdigest()[:16]


@lru_cache(maxsize=4)
def _load(path: Path, _mtime_ns: int) -> Rulebook:
    return parse(path.read_text(encoding="utf-8"), path)


def load(vault: Path) -> Rulebook:
    """The vault rulebook, reread if it changed: the service does not restart."""
    path = location(vault)
    return _load(path, path.stat().st_mtime_ns)


def current() -> Rulebook:
    """The rulebook of this process's vault (`VAULT_PATH`)."""
    return load(paths.vault_root())


def render() -> str:
    """The rulebook block in force, as sent with each packet."""
    return current().render()
