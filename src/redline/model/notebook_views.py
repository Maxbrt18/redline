"""The JSON the iOS app reads: one declared shape per screen.

`Board` and `NotebookService` build these objects and the app reads them, so this module
is the one description of what crosses between Python and Swift. They are TypedDicts
rather than dataclasses because what travels is a JSON object, where an absent key
(`NotRequired`) is not a null. mypy holds the builders to these shapes;
tests/test_notebook_contract.py holds the served JSON and the app's fixtures to them, and
tests/ios_contract.py writes the app's Swift models from them.

This module skips `from __future__ import annotations`: a TypedDict reads `NotRequired`
when the class is created, and a string annotation would hide it from `__required_keys__`.
"""

from typing import Any, Literal, NotRequired, TypedDict


class Targets(TypedDict, total=False):
    """The typed limits of a session; a limit the plan does not set is absent."""

    distance_target_km: float
    distance_cap_km: float
    duration_cap_min: int
    hr_cap_bpm: int
    carbs_target_g_h: int


class PainReading(TypedDict):
    zone: str
    label: str
    value: float


class Fact(TypedDict):
    """The known measures of an observation, and the typed caps they exceed."""

    observation_id: str
    kind: str
    date: str
    km: float | None
    duration_min: int | None
    hr_avg: float | None
    rpe: float | None
    pains: list[PainReading]
    enjoyment: float | None
    dplus: float | None
    started_at: str | None
    over: list[str]


class StrengthFact(TypedDict):
    """A strength report, which carries none of a run's measures."""

    duration_min: int | None
    pains: list[PainReading]
    over: list[str]


class UnplannedFact(Fact):
    """What was run or walked with no program session to carry it."""

    title: str


#: What a session's line shows once it happened: a run's measures, or a strength report.
#: Nothing tags them; a strength report carries no `observation_id`.
SessionFact = Fact | StrengthFact


class PlanRecovery(TypedDict):
    """How a segment is recovered from: jogged, walked, or floated at a pace band in s/km
    (slowest first), for seconds or metres."""

    kind: Literal["jog", "walk", "float"]
    seconds: int | None
    metres: int | None
    pace_s: list[float] | None


class PlanSegment(TypedDict):
    """A segment of a session served in blocks: its effort domain, its seconds or metres,
    its pace band in s/km (slowest first) rendered from today's calibration, none before
    one or for a sprint, and its recovery, none after the last."""

    domain: Literal["steady", "first_threshold", "effort_marathon", "effort_half",
                    "effort_10k", "effort_5k", "effort_3k", "goal_pace", "by_duration",
                    "sprint"]
    seconds: int | None
    metres: int | None
    pace_s: list[float] | None
    recovery: PlanRecovery | None


class PlanBlock(TypedDict):
    """A block of a session served in blocks: its segments, run `repeat` times."""

    repeat: int
    segments: list[PlanSegment]


class PlanKey(TypedDict):
    """A key session of a trame's week: its number (what a session links to), its dose or
    its blocks, and its intensity rendered from today's calibration at the length of its
    repetitions and its week's distance to the race: a pace band in s/km (slowest first)
    with the RPE its session type aims at, or an RPE band alone; neither when the reference
    is not known yet. A first time the race requires carries its transition's label
    instead."""

    position: int
    workout: str
    role: Literal["key", "flagship", "test", "first"]
    reps: int | None
    rep_seconds: int | None
    recovery_seconds: int | None
    pace_s: list[float] | None
    rpe: list[float] | None
    transition: str | None
    #: A session type no dose carries: its blocks at its size, each segment at its pace.
    blocks: list[PlanBlock] | None


class SessionKey(TypedDict):
    """A planned session's key session in the cycle's trame: its dose and intensity, its
    phase, and its place among the key sessions of the same workout in that phase (the
    second threshold of three in the specific phase)."""

    key: PlanKey
    phase: Literal["recovery", "development", "specific", "taper", "general", "rebuild"]
    rank: int
    count: int


class SessionItem(TypedDict):
    id: str
    date: str
    title: str
    kind: str
    workout: str
    status: str
    start_time: str | None
    location: str | None
    note: str | None
    planned: list[str]
    fact: SessionFact | None
    entry_id: str | None
    transition: str | None
    targets: Targets
    change: str | None
    #: The key session of the cycle's trame this session runs; None for any other.
    key: SessionKey | None


class StripDay(TypedDict):
    date: str
    letter: str
    abbr: str
    today: bool
    done_km: float | None
    planned_km: float | None
    planned_label: str | None
    long: bool
    rest: bool


class PainPeak(TypedDict):
    zone: str
    label: str
    peak: float | None


class Totals(TypedDict):
    km_done: float
    #: The km the week is expected to run, its race included (`weekly_plan.expected_km`).
    km_target: float | None
    runs_done: int
    runs_planned: int
    dplus: float
    strength_done: int
    strength_planned: int
    load: int
    pain_peaks: list[PainPeak]


class PainWeek(TypedDict):
    week: str
    peak: float | None


class PainTrendZone(TypedDict):
    zone: str
    label: str
    weeks: list[PainWeek]


class PainTrend(TypedDict):
    cap: float
    zones: list[PainTrendZone]


class Race(TypedDict):
    name: str
    date: str
    days: int
    start_time: NotRequired[str]
    distance_km: NotRequired[float]
    elevation_gain_m: NotRequired[float]
    elevation_loss_m: NotRequired[float]
    elevation_approximate: NotRequired[bool]
    target: NotRequired[str]


class TraceLevel(TypedDict):
    """A level of the instance's morning-trace scale: the answer sent back is its slug."""

    slug: str
    label: str
    #: Sending this level alerts the coach at once: the app asks to confirm it.
    alerts: bool


class WakeAsk(TypedDict):
    id: str
    type: Literal["wake"]
    zone: str
    label: str
    date: str
    after_effort: bool
    levels: list[TraceLevel]


class CellsAsk(TypedDict):
    id: str
    type: Literal["cells"]
    date: str
    kind: str
    km: float | None
    fields: list[str]
    labels: dict[str, str]
    #: Every cell of the debrief, answered or not: the rank shown is `total - fields + 1`.
    total: int
    #: Bounds the onset of digestive trouble, asked in quarter hours.
    duration_min: int | None
    #: The effort pains offered, from the scale's lowest level to its severe one.
    pain_values: list[float]
    #: A pain above it alerts the coach at once: the app asks to confirm it.
    pain_cap: float


class DailyAsk(TypedDict):
    id: str
    type: Literal["daily"]
    date: str
    fields: list[str]


class HrAsk(TypedDict):
    id: str
    type: Literal["hr"]
    date: str
    hr: int
    reference: int
    n: int
    pace_s: int


class MatchChoice(TypedDict):
    """A planned session an activity may have fulfilled: `key` is `<week>:<session id>`."""

    key: str
    title: str


class PendingActivity(TypedDict):
    """A Strava activity two planned sessions of its day could carry: nothing is recorded
    until someone says which one it was."""

    activity_id: int
    date: str
    #: The session family its sport belongs to: run, hike or bike.
    family: str
    name: str
    km: float | None
    duration_min: int | None
    started_at: str | None
    choices: list[MatchChoice]


class MatchAsk(PendingActivity):
    id: str
    type: Literal["match"]


Ask = WakeAsk | CellsAsk | DailyAsk | HrAsk | MatchAsk


class Done(TypedDict):
    """A write the service accepted."""

    status: Literal["ok"]


class Revised(Done):
    """A write that made the week's next revision."""

    revision: int


class Answered(TypedDict):
    """One answer written; `alert` says it went on to the coach."""

    status: Literal["ok"]
    alert: bool


class StrengthSlot(TypedDict):
    """One validation a dose asks for, walked out by `Dose.slots`.

    `n` and `of` count sets (or blocks), never slots; `s` is the side of a per-leg dose;
    `t` is what the slot aims at (seconds, repetitions, contacts in the block).
    """

    n: int
    of: int
    s: NotRequired[Literal["d", "g"]]
    t: NotRequired[int]


class StrengthDose(TypedDict):
    """A dose as the session runs it: `measure` picks the control, `slots` the walk."""

    measure: Literal["reps", "time", "amrap", "contacts"]
    text: str
    current_text: str
    slots: list[StrengthSlot]
    #: A reps dose's answers, the prescribed range in full.
    counts: NotRequired[list[int]]
    #: Between sets (or blocks), only when the session says so.
    rest_s: NotRequired[int]


class StrengthLoad(TypedDict):
    kg: float
    count: int


class StrengthExercise(TypedDict):
    #: Empty for an exercise added outside the program.
    slug: str
    name: str
    target: str
    cue: str
    equipment: list[str]
    load: StrengthLoad | None
    dose: StrengthDose
    #: What was done the last time, already written for the athlete.
    last: NotRequired[str]


class StrengthGate(TypedDict):
    """The day's pain guardrail, written by the coach: above `pain_max` on a watched zone
    (`zone`, or any of them), the exercises of `drop` are taken out and `say` is shown."""

    zone: NotRequired[str]
    pain_max: int
    drop: NotRequired[list[str]]
    say: str


class StrengthSession(TypedDict):
    """The strength session of the day, as frozen in its link."""

    sid: str
    session: str
    title: str
    rule: str
    date: str
    duration_min: int
    note: str
    exercises: list[StrengthExercise]
    gate: NotRequired[StrengthGate]
    #: Unix seconds; set when a link is issued.
    expires_at: NotRequired[int]


class WatchedZone(TypedDict):
    zone: str
    label: str


class StrengthSessionView(TypedDict):
    """A strength link resolved: its session, and the zones to ask about today."""

    status: Literal["ok"]
    session: StrengthSession
    #: The last reported prescription of the same routine, as it was stored then.
    previous_session: dict[str, Any] | None
    zones: list[WatchedZone]
    #: The movement cues of the session's exercises, by slug; an exercise without any is absent.
    cues: dict[str, list[str]]


class StrengthReportExercise(TypedDict):
    """One exercise of a posted report. `reps` is positional, one entry per slot walked,
    blanks included: the position tells which side a count belongs to."""

    i: int
    score: int | None
    skipped: bool
    gated: bool
    status: Literal["completed", "partial", "skipped", "gated"]
    note: str
    reps: list[int | None]


class StrengthPainPosted(TypedDict):
    before: int | None
    after: int | None


class StrengthReportPosted(TypedDict):
    """What the session posts back once done; the server parses it in `strength.parse_report`."""

    performed_on: str
    pains: dict[str, StrengthPainPosted]
    minutes: int | None
    note: str
    exercises: list[StrengthReportExercise]


class Launched(TypedDict):
    """Today's strength session handed out as a link, `/s#t=<token>`."""

    url: str


class StrengthClosed(TypedDict):
    """Why no guided session is offered today."""

    status: Literal["unavailable", "none", "blocked", "done"]
    date: str
    message: str


class StrengthReady(TypedDict):
    """The prescription snapshot belongs to the strength session, which has its own reader."""

    status: Literal["ready"]
    date: str
    session: StrengthSession
    revision: int
    signature: str


StrengthOffer = StrengthClosed | StrengthReady


class PlanNote(TypedDict):
    status: str
    message: str


class Tomorrow(TypedDict):
    date: str
    plan: str
    sessions: list[SessionItem]
    next: list[SessionItem]


class BoardToday(TypedDict):
    date: str
    week: str
    plan: PlanNote
    sessions: list[SessionItem]
    extra: list[UnplannedFact]
    tomorrow: Tomorrow
    strip: list[StripDay]
    totals: Totals
    asks: list[Ask]
    ahead: list[SessionItem]
    pain: PainTrend
    race: Race | None


class Entry(TypedDict):
    """An archived review or strength session, as listed."""

    id: str
    kind: str
    title: str
    period: str
    occurred_on: str
    created_at: str
    origin: str


class EntriesView(TypedDict):
    """A page of the archives, latest first."""

    entries: list[Entry]
    #: The offset of the next page; None on the last one.
    next_offset: int | None
    #: The latest weekly and the latest monthly.
    latest: list[Entry]


class StrengthSet(TypedDict):
    side: Literal["both", "right", "left"]
    set_index: int
    repetitions: int


class StrengthResult(TypedDict):
    """One exercise of a strength report, as the athlete reported it."""

    slug: str
    status: str | None
    note: str
    difficulty: int | None
    completed_slots: int | None
    sets: list[StrengthSet]


class StrengthReport(TypedDict):
    performed_on: str
    duration_minutes: int | None
    note: str
    #: Per zone, the pain before and after the session.
    pains: dict[str, dict[str, float | None]]
    exercises: list[StrengthResult]


class EntryView(TypedDict):
    """An archived review or strength session, opened."""

    id: str
    kind: str
    title: str
    period: str
    occurred_on: str
    created_at: str
    origin: str
    body: str
    #: A strength session's prescription, as announced.
    snapshot: dict[str, Any] | None
    #: What the athlete reported of that strength session.
    report: StrengthReport | None
    #: A monthly's weeklies.
    related: list[Entry]


class WeekPlan(PlanNote):
    revision: int | None


class NextWeek(TypedDict):
    week: str
    monday: str
    km_target: float | None
    runs_planned: int


class WeekOutlook(TypedDict):
    """A week to come whose program is not written yet: its sessions are the engine's
    draft of the version that holds it, a cycle in force, forecast or proposed."""

    certainty: Literal["draft", "forecast", "proposed"]
    kind: Literal["preparation", "general", "recovery", "rebuild"]
    level: Literal["progress", "maintain", "light"] | None
    phase: Literal["recovery", "development", "specific", "taper", "general", "rebuild"]
    deload: bool
    #: The Monday its cycle opens, for a forecast or a proposal; None in the cycle in force.
    opens_on: str | None


class WeekView(TypedDict):
    week: str
    monday: str
    current: str
    plan: WeekPlan
    #: None for a week written, begun or held by no version.
    outlook: WeekOutlook | None
    sessions: list[SessionItem]
    extra: list[UnplannedFact]
    pending: list[PendingActivity]
    totals: Totals
    strip: list[StripDay]
    review: Entry | None
    next: NextWeek | None


class PastWeek(TypedDict):
    week: str
    monday: str
    km_done: float
    #: The km the week was expected to run, its race included (`weekly_plan.expected_km`).
    km_target: float | None
    review: str | None


class DeviceGrant(TypedDict):
    """What `/notebook-api/devices` gives the iOS app: its device token, sent back in
    `Authorization: Bearer` on every later request."""

    device: str


class WeeksView(TypedDict):
    weeks: list[PastWeek]


class ZoneName(TypedDict):
    zone: str
    label: str


class InjuryPoint(TypedDict):
    date: str
    pain: float
    kind: str
    long: bool


class WakePoint(TypedDict):
    date: str
    pain: float


class InjuryWeek(TypedDict):
    week: str
    peak: float | None
    n: int
    wake: float | None


class ScaleStep(TypedDict):
    """A labelled level of the instance's effort-pain scale."""

    value: float
    text: str


class InjuryView(TypedDict):
    zone: str
    label: str
    zones: list[ZoneName]
    cap: float
    start: str
    today: str
    week: str
    points: list[InjuryPoint]
    wakes: list[WakePoint]
    weeks: list[InjuryWeek]
    missing: list[str]
    scale: list[ScaleStep]


class SessionMilestone(TypedDict):
    date: str
    label: str
    kind: Literal["session"]
    km: float


class DeadlineMilestone(TypedDict):
    date: str
    label: str
    kind: Literal["deadline"]
    overdue: bool


class RaceMilestone(TypedDict):
    date: str
    label: str
    kind: Literal["race"]
    start_time: str | None


Milestone = SessionMilestone | DeadlineMilestone | RaceMilestone


class Capability(TypedDict):
    label: str
    icon: str
    score: int
    scale: int
    number: int
    evaluated_on: str


class RouteStretch(TypedDict):
    """The climb up to an aid station or the finish, from the previous one."""

    to_km: float
    dplus_m: float
    dminus_m: float


class RouteClimb(TypedDict):
    """A climb of the route, timed at its foot at the plan's reference pace: `hours`
    includes the stops already made, `running_hours` does not."""

    start_km: float
    end_km: float
    gain_m: float
    grade_pct: float
    #: Its steepest section of homogeneous grade: grade and length.
    steepest_pct: float
    steepest_m: float
    #: A climb a runner would name; the others are bumps.
    main: bool
    hours: float
    running_hours: float


class RacePassage(TypedDict):
    """An aid station or the finish (empty name), timed at the plan's reference pace."""

    km: float
    name: str
    hours: float
    running_hours: float


class RacePlan(TypedDict):
    """The race plan of the typed race. Running time is proportional to the pace and the
    stops are not, so the app retimes every passage at any pace from these figures."""

    source: Literal["ign", "gpx"]
    length_km: float
    dplus_m: float
    dminus_m: float
    dplus_band_m: list[float] | None
    #: [km, m] every ~200 m, and the high point as [m, km].
    profile: list[list[float]]
    highest: list[float]
    stretches: list[RouteStretch]
    passages: list[RacePassage]
    climbs: list[RouteClimb]
    reference_pace_s: float
    #: The pace chosen with the coach; None: no passage is shown.
    pace_s_per_km: float | None
    stop_minutes: float
    carbs_g_h: int | None
    #: The relative bands: the median error, then nine times out of ten.
    model_error: list[float]
    #: Local start, YYYY-MM-DDTHH:MM; None without a start time.
    start: str | None


class PassageHour(TypedDict):
    """One hour of forecast at a passage's place; `time` is local, YYYY-MM-DDTHH:00."""

    time: str
    temp: int
    feels: int
    rain: int | None
    wind: int
    code: int | None
    day: bool


class ForecastHour(TypedDict):
    """One hour of a session's forecast; `code` is the WMO sky code."""

    hour: int
    temp: int
    feels: int
    rain: int | None
    wind: int
    code: int | None
    day: bool


class Forecast(TypedDict):
    """The forecast of an upcoming session: the hours around its start, and the night;
    `sunrise` and `sunset` are local, HH:MM."""

    place: str
    date: str
    hours: list[ForecastHour]
    sunrise: str | None
    sunset: str | None


class RacePlanView(TypedDict):
    plan: RacePlan
    #: For each passage, the hours of the race night at its place; None until the
    #: forecast reaches the race date.
    weather: list[list[PassageHour]] | None


class RaceView(TypedDict):
    race: Race | None
    plan: RacePlan | None
    milestones: list[Milestone]
    capabilities: list[Capability]


class RpeRange(TypedDict):
    """The RPE the dose run expects, calibrated on `sessions` declared RPE of its kind."""

    low: int
    high: int
    sessions: int


class DetailFact(Fact):
    moving_s: float | None
    hr_max: float | None
    cadence: float | None
    reserve: float | None
    #: Given only once the RPE is declared: shown before, it would steer the answer.
    rpe_expected: RpeRange | None


class DetailPlan(TypedDict):
    targets: Targets
    note: str | None
    #: The key session of the cycle's trame the session ran; None for any other.
    key: SessionKey | None


class DetailAsk(TypedDict):
    id: str
    fields: list[str]
    labels: dict[str, str]
    total: int
    duration_min: int | None
    pain_values: list[float]
    pain_cap: float


class WakeZone(TypedDict):
    zone: str
    label: str
    before: float | None
    after: float | None


class WakeTrace(TypedDict):
    """The wake trace before the session and the next morning, per zone."""

    zones: list[WakeZone]
    after_due: bool


class Effort(TypedDict):
    time_s: float
    dist_m: int
    pace_s: int | None
    hr: int | None
    cadence: int | None
    dplus: int


class Phase(Effort):
    kind: Literal["warmup", "rep", "recovery", "cooldown"]
    start: float
    end: float


class Rep(Phase):
    n: int
    hr_drop: int | None


class RepReading(TypedDict):
    last: int
    fastest_before: int
    slowest_before: int
    final_acceleration: bool


class Quality(TypedDict):
    phases: list[Phase]
    reps: list[Rep]
    reading: RepReading | None


class KmSplit(TypedDict):
    n: int
    dist_m: int
    moving_s: int
    pace_s: int
    hr: int | None
    cadence: int | None
    dplus: int
    dminus: int


class StopSummary(TypedDict):
    count: int
    total_s: int
    longest_s: int
    longest_km: int | None


class Drift(TypedDict):
    first: int
    second: int


class Curves(TypedDict):
    t: list[int]
    duration: int
    hr: list[int | None] | None
    alt: list[float | None] | None


class Series(Curves):
    bands: list[list[float]]
    stops: list[list[int]]


class ZoneSeconds(TypedDict):
    max: int | None
    seconds: list[int]


class Previous(TypedDict):
    """The last session of the same type, for comparison."""

    date: str
    km: float | None
    hr_avg: float | None
    rpe: float | None
    pains: list[PainReading]
    enjoyment: float | None
    rep_dplus: int | None
    rep_hr: int | None


class Conditions(TypedDict, total=False):
    """The weather of a run; a capture without a reading only knows its WBGT."""

    temp: float | None
    feels_like: float | None
    humidity: float | None
    wind: float | None
    wbgt: float | None
    conditions: str


class Gear(TypedDict):
    name: str
    km: int
    retire_at_km: float | None
    status: str | None


class NextDay(TypedDict):
    date: str
    titles: list[str]
    families: list[list[str]]
    planned: list[str]


class WeekContext(TypedDict):
    week: str
    current: bool
    km_done: float
    km_target: float | None
    runs_done: int
    runs_planned: int
    next: NextDay | None


class SessionView(TypedDict):
    id: str
    date: str
    kind: str
    title: str | None
    workout: str | None
    quality: bool
    # A string: Strava ids are 64-bit, and a JavaScript number holds an integer exactly
    # only up to 2**53.
    strava_id: str | None
    fact: DetailFact
    plan: DetailPlan | None
    ask: DetailAsk | None
    wake: WakeTrace
    phases: list[Phase] | None
    reps: list[Rep] | None
    reading: RepReading | None
    km: list[KmSplit] | None
    stops: StopSummary | None
    drift: Drift | None
    series: Series | None
    hr_bounds: list[int] | None
    zones: ZoneSeconds | None
    previous: Previous | None
    weather: Conditions | None
    gear: Gear | None
    week: WeekContext


class ReorganizeSession(TypedDict):
    """A session the plan holds on a day, as the reorganisation screen lists it."""

    id: str
    title: str
    kind: str
    workout: str
    #: The binding figure, short: "≤50 min", "25 km".
    figure: str


class DayState(TypedDict):
    """How a day presents itself, as stated or as its weekly habit gives it."""

    kind: Literal["as_planned", "off", "short", "easy", "more", "with_others", "other_sport"]
    minutes: int | None
    pace: Literal["easy", "mixed", "workout"] | None
    required: bool | None
    sport: str | None
    demanding: bool | None
    run_too: bool | None
    #: It comes from the habit of that weekday.
    habit: bool


class ReorganizeDay(TypedDict):
    date: str
    sessions: list[ReorganizeSession]
    #: What is already known of the day: stated for it, else its habit.
    stated: DayState | None
    #: The habit in force for that weekday on that date.
    habit_id: str | None
    #: The plan keeps the day for rest.
    rest: bool
    #: Before today: shown, never moved.
    past: bool


class VariantMove(TypedDict):
    session: str
    title: str
    before: str
    after: str


class VariantDrop(TypedDict):
    session: str
    title: str
    #: The distance the week loses, when the session states one.
    km: float | None


class VariantNote(TypedDict):
    """A preference the variant bends; the app words it from `remark`."""

    remark: Literal["impact_near_hard", "load_above_plan", "long_off_days",
                    "group_uncarried", "rest_day_used"]
    title: str | None
    date: str | None
    value: int | None


class VariantDay(TypedDict):
    date: str
    #: The short labels of what the day holds, in order.
    labels: list[str]
    #: The day's planned load, on the scale of the week.
    load: float
    moved: bool
    carried: bool


class Variant(TypedDict):
    moves: list[VariantMove]
    dropped: list[VariantDrop]
    notes: list[VariantNote]
    days: list[VariantDay]
    around_min: int | None


class Proposal(TypedDict):
    """A revision the coach proposed for the week, taken with one tap."""

    id: str
    title: str
    body: str
    #: What it changes, one line per session, in the coach's words.
    lines: list[str]


class ReorganizeView(TypedDict):
    """The athlete's week to reorganise, and the variants the days they stated allow.

    `blocked` names why nothing can move: a dated check awaits an answer, the plan is
    missing, or the week is over."""

    week: str
    revision: int
    #: False while the coach has not written the week: the days are stated for it.
    written: bool
    blocked: Literal["awaiting", "missing", "closed"] | None
    days: list[ReorganizeDay]
    variants: list[Variant]
    others: int
    #: Titles of the demanding sessions a pain signal keeps from moving earlier.
    held_back: list[str]
    #: What the coach proposed for this revision of the week, if the athlete asked.
    proposals: list[Proposal]


class Habit(DayState):
    id: str
    weekday: int
    starts_on: str
    ends_on: str | None


class HabitsView(TypedDict):
    habits: list[Habit]


class WeekSettingsView(TypedDict):
    """The week the athlete declares, and what holds where they declare nothing."""

    #: The runs a week a trame starting now is shaped on: the declared ones, never more
    #: than the days open.
    runs_per_week: int
    #: The runs a week declared; None: the days open hold.
    runs_declared: int | None
    #: The days a week the habits leave open to a run.
    days_open: int
    #: The ISO weekdays the long run goes on.
    long_run_weekdays: list[int]
    #: The weekdays declared; None: the rulebook's hold.
    long_run_declared: list[int] | None


class PlanWeek(TypedDict):
    week: str
    monday: str
    phase: Literal["recovery", "development", "specific", "taper", "general", "rebuild"]
    deload: bool
    #: The trame's volume, plus the race in the race week.
    volume_km: float
    #: The km run in the week so far, for a week begun; None for a week to come.
    done_km: float | None
    #: A closed week whose km run lie within the rulebook's tolerance of its volume; None
    #: for the week in progress, a week to come, or without a declared tolerance.
    on_trame: bool | None
    long_run_km: float
    qualities: int
    #: The portion the long run ends on, in km; None for an easy long run.
    segment_km: float | None
    #: The portion's effort domain, whether it rises from the easy pace to it, and its
    #: pace band in s/km (slowest first) from today's calibration, none before one.
    segment_domain: Literal["steady", "first_threshold", "effort_marathon", "effort_half",
                            "goal_pace"] | None
    segment_rising: bool
    segment_pace_s: list[float] | None
    keys: list[PlanKey]
    state: Literal["done", "current", "upcoming"]
    #: The week's program is written: the Week screen opens it with the coach's sessions.
    written: bool
    #: How sure the week is: its program written, the engine's draft of the cycle in
    #: force, a cycle to come the planner forecasts, or a proposal still to take.
    certainty: Literal["written", "draft", "forecast", "proposed"]


class PlanRisk(TypedDict):
    #: Every `plan_generator.TrameRisk`, which `tests/test_notebook_contract.py` holds it to.
    kind: Literal["window_short", "specific_short", "time_bound", "ramp_bound",
                  "no_session_type", "first_unplaced", "below_domain",
                  "few_runs", "runs_above_days"]
    value: float
    reference: float
    workout: str
    phase: str | None


class PlanRace(TypedDict):
    name: str
    date: str


class PlanCycle(TypedDict):
    kind: Literal["preparation", "general", "recovery", "rebuild"]
    level: Literal["progress", "maintain", "light"] | None
    version: int
    candidate: str
    race: PlanRace | None
    weeks: list[PlanWeek]
    risks: list[PlanRisk]
    #: What follows the cycle: the next general block, the recovery after the race, the
    #: general preparation after a recovery or a rebuild.
    next: Literal["block", "recovery", "general"]


class PlanWeekChange(TypedDict):
    """A week of the cycle in force that changed against the forecast it opened in place
    of: its volume and its key sessions as forecast."""

    week: str
    monday: str
    volume_km_before: float
    volume_km: float
    keys_before: list[PlanKey]
    keys_changed: bool


class PlanProposalSummary(TypedDict):
    id: str
    race: PlanRace | None
    weeks: int
    starts_on: str
    peak_km: float
    expires_on: str


class TodayTodo(TypedDict):
    """What waits for the athlete besides the day itself, each item once it applies."""

    #: The following week while its program is not written: the athlete may state its days.
    next_week: str | None
    #: The review of the current week, else of the previous one, once written.
    review: Entry | None
    proposal: PlanProposalSummary | None


class TodayView(BoardToday):
    strength: StrengthOffer
    todo: TodayTodo


class PlanView(TypedDict):
    current_week: str
    #: None before the planner writes the first version.
    cycle: PlanCycle | None
    proposal: PlanProposalSummary | None
    #: The goal's race ahead the horizon runs to; None without one.
    goal: PlanRace | None
    #: The cycles to come after the one in force, in their order: the forecasts, or the
    #: proposal still open. The first may start within the cycle in force: a general block
    #: gives way to the goal's preparation.
    horizon: list[PlanCycle]
    #: In the first week of a cycle opened in place of its forecast, its weeks that changed
    #: against it; empty otherwise.
    changes: list[PlanWeekChange]


class PlanAlternative(TypedDict):
    option: str
    rejected_because: str


class PlanChange(TypedDict):
    """The cycle in force against the proposal: its kind, its highest weekly volume and its
    most quality sessions a week; None without a cycle in force."""

    kind: Literal["preparation", "general", "recovery", "rebuild"] | None
    volume_km: float | None
    qualities: int | None


class CycleProposalView(TypedDict):
    id: str
    candidate: str
    race: PlanRace | None
    weeks: list[PlanWeek]
    peak_km: float
    long_run_km: float
    flagships: int
    risks: list[PlanRisk]
    current: PlanChange
    alternatives: list[PlanAlternative]
    proposed_on: str
    expires_on: str
