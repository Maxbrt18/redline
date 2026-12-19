"""The closed vocabularies stored in PostgreSQL, declared once.

Each value is an English slug: the schema's CHECK constraints, the CLIs' choices and the
notebook read them from here. What the athlete reads is a French label, looked up in
`redline.coach.fr`.
"""

from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum


class Sleep(StrEnum):
    """How a night felt (`daily_checkins.sleep`)."""

    GOOD = "good"
    FAIR = "fair"
    POOR = "poor"


class LifeLoad(StrEnum):
    """The day's load outside running (`daily_checkins.life_load`)."""

    LIGHT = "light"
    NORMAL = "normal"
    HIGH = "high"


class Desire(StrEnum):
    """The wish to run (`daily_checkins.desire`)."""

    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


class WeekSleep(StrEnum):
    """A week's sleep as the load gauge weighs it (`weekly_instruments.sleep`)."""

    OK = "ok"
    BAD_NIGHTS = "bad_nights"
    BAD_WEEK = "bad_week"


class WeekLifeLoad(StrEnum):
    """A week's life load as the load gauge weighs it (`weekly_instruments.life_load`)."""

    NORMAL = "normal"
    HIGH = "high"


class HrDoubt(StrEnum):
    """Why an average heart rate is doubtful (`observation_metrics.hr_doubt`).

    `no_sensor` invalidates it everywhere; `context` keeps it as a fact but out of the
    pace/HR comparisons.
    """

    NO_SENSOR = "no_sensor"
    CONTEXT = "context"


class Exposure(StrEnum):
    """What a session exposed the body to (`session_exposures.exposure_type`)."""

    CADENCE = "cadence"
    DESCENT = "descent"
    STRIDES = "strides"
    NUTRITION = "nutrition"
    GEAR = "gear"
    OTHER = "other"


class CapabilityStatus(StrEnum):
    """A capability's light (`capability_evaluations.status`)."""

    RED = "red"
    AMBER = "amber"
    GREEN = "green"


class ThreadKind(StrEnum):
    """What a conversation thread holds (`conversation_threads.kind`)."""

    PROMISE = "promise"
    FEELING = "feeling"
    OPEN_LOOP = "open_loop"


class ThreadStatus(StrEnum):
    """`conversation_threads.status`."""

    OPEN = "open"
    CLOSED = "closed"


class HrReason(StrEnum):
    """The explanation the athlete gives the notebook for a high heart rate."""

    SLEEP = "sleep"
    COLD = "cold"
    HEAT = "heat"
    NONE = "none"


class ElevationSource(StrEnum):
    """Where the elevation of a race route profile comes from (`analysis.route_profile`)."""

    IGN = "ign"
    GPX = "gpx"


class CarbMix(StrEnum):
    """The sugars a fuelling target is taken as (`planned_sessions.carbs_mix`), and the
    sugars a session's fuel was actually taken as (`observation_metrics.fuel_mix`)."""

    GLUCOSE = "glucose"
    GLUCOSE_FRUCTOSE = "glucose_fructose"


class FuelFormat(StrEnum):
    """What a session's carbohydrate came in (`observation_metrics.fuel_formats`)."""

    DRINK = "drink"
    GEL = "gel"
    CHEW = "chew"
    SOLID = "solid"


class GutSymptom(StrEnum):
    """The kinds of digestive trouble felt during a session
    (`observation_metrics.gut_symptom_kinds`)."""

    NAUSEA = "nausea"
    REFLUX = "reflux"
    CRAMPS = "cramps"
    BLOATING = "bloating"
    URGENCY = "urgency"


class Decider(StrEnum):
    """What settled a plan revision (`plan_revisions.decision`).

    A rule leaves no choice and identifies nothing; a judgment weighed options and must
    name the ones it set aside; the engine wrote the week's draft as it stands, since no
    revision held the week when it started (never a coach's revision).
    """

    RULE = "rule"
    JUDGMENT = "judgment"
    REQUEST = "request"
    ENGINE = "engine"


class DayKind(StrEnum):
    """How a day presents itself to the athlete when the week is reorganised.

    Named by what the athlete can do that day, never by its cause.
    """

    AS_PLANNED = "as_planned"
    OFF = "off"
    SHORT = "short"
    EASY = "easy"
    MORE = "more"
    WITH_OTHERS = "with_others"
    OTHER_SPORT = "other_sport"


class GroupPace(StrEnum):
    """How a group the athlete runs with moves: what kind of session it can carry."""

    EASY = "easy"
    MIXED = "mixed"
    WORKOUT = "workout"


class SessionPriority(StrEnum):
    """What a planned session weighs when days run short (`priority` of a session).

    A key session is never dropped by a reorganisation; an optional one goes first.
    """

    KEY = "key"
    SUPPORT = "support"
    OPTIONAL = "optional"


class ClimbIntent(StrEnum):
    """What a planned run asks of its climbs (`climb_intent`): what the debrief judges
    there. The HR cap never applies on a climb; the intent says what does, and the climbs
    run easy read their HR against the athlete's easy HR at their grade."""

    #: Easy effort, walking allowed: the HR of the climbs run is the athlete's own.
    EASY = "easy"
    #: Every climb run, as slowly as needed; the HR may rise. A walked climb is named.
    RUN_SLOW = "run_slow"
    #: Climbs at race effort: the effort's regularity from one climb to the next.
    RACE_EFFORT = "race_effort"
    #: The climbs are the repetitions: the rules of a quality session.
    HARD = "hard"
    #: Brisk walking from a grade on (`power_hike_from_pct`), easy running below.
    POWER_HIKE = "power_hike"


class DescentIntent(StrEnum):
    """What a planned run asks of its descents (`descent_intent`)."""

    #: Free descents, under the descent cap.
    RELAXED = "relaxed"
    #: Held or walked: clearly slower than the flat easy pace.
    HELD = "held"
    #: A descent dose: its loss and the next morning's trace.
    WORKED = "worked"


class SessionStructure(StrEnum):
    """Whether an easy or long run is run steady or carries prescribed efforts
    (`structure`): a pyramid, strides, a structure set by the group."""

    STEADY = "steady"
    EFFORTS = "efforts"


class DebriefVerdict(StrEnum):
    """What the service rules on a run's execution against its typed prescription
    (`strava_activity_intakes.debrief_verdict`), before the coach writes."""

    #: The run followed its prescription: nothing to correct.
    CONFORMING = "conforming"
    #: A choice of the athlete, during the run or of its route, went past the prescription.
    EXECUTION_GAP = "execution_gap"
    #: No prescription or no reading to judge against.
    UNDETERMINED = "undetermined"


class OverrideTarget(StrEnum):
    """What a revision takes one step beyond its cycle version (`cycle_overrides`): the
    week's volume or long run in the general preparation, a key session's dose, or a
    repetition's pace outside the key session's band."""

    VOLUME = "volume"
    LONG_RUN = "long_run"
    KEY_DOSE = "key_dose"
    REP_PACE = "rep_pace"


#: The overrides that name the session they bear on.
SESSION_OVERRIDES = (OverrideTarget.KEY_DOSE, OverrideTarget.REP_PACE)


class OverrideReason(StrEnum):
    """Why a planned session goes one step above its lineage's ceiling
    (`planned_sessions.override_reason`): the bounded override, never twice in a row."""

    #: The latest sessions showed more tolerance than the ladder credits.
    TOLERATED_MORE = "tolerated_more"
    #: The race requires this dose before the taper, and the weeks left do not wait.
    RACE_DEMAND = "race_demand"
    #: The athlete asked for it, informed of the ceiling.
    ATHLETE_CHOICE = "athlete_choice"


class Condition(StrEnum):
    """What a run's dose does not see and may still cost (`expected_rpe.Effect`)."""

    #: WBGT degrees above the optimum for running.
    HEAT = "heat"
    #: At least half the run below civil twilight.
    NIGHT = "night"


class RpeSide(StrEnum):
    """Where a declared RPE falls against the range its dose expects
    (`redline.analysis.expected_rpe`)."""

    WITHIN = "within"
    ABOVE = "above"
    BELOW = "below"
    #: No RPE declared, or no range to read it against.
    UNKNOWN = "unknown"


class RpeSign(StrEnum):
    """An independent sign, on the same session, that lets the coach speak of an RPE out
    of its expected range: without one, the RPE is noted and nothing is said."""

    #: A choice of the athlete went past the prescription: the correction goes to it.
    EXECUTION = "execution"
    #: The flat HR above the cap at the usual pace or slower.
    FLAT_HR_HIGH = "flat_hr_high"
    #: Climbs run above the athlete's easy HR at their grade, at the usual pace.
    CLIMB_HR_HIGH = "climb_hr_high"
    #: An easy run's HR above its usual one at the same pace.
    HR_AT_PACE = "hr_at_pace"
    #: A poor night declared the morning of the session.
    POOR_NIGHT = "poor_night"
    #: The previous session of the kind fell on the same side of its range: a pattern,
    #: worth one question if its answer changes what follows.
    PATTERN = "pattern"


class CallPurpose(StrEnum):
    """Why the service called a model provider (`agent_calls.purpose`)."""

    #: A coaching turn: a reply, an initiative, a debrief, a plan, an analysis.
    TURN = "turn"
    #: The small call that sizes how much a reply will read.
    TRIAGE = "triage"


class FindingKind(StrEnum):
    """One reading of a run against its prescription (`debrief_findings`)."""

    #: Flat HR above the cap at a pace faster than the reference easy pace.
    FLAT_TOO_FAST = "flat_too_fast"
    #: Flat HR above the cap at the reference easy pace or slower: a state or sensor sign.
    FLAT_HR_HIGH = "flat_hr_high"
    #: Climbs run above the athlete's easy HR at their grade, at a grade-adjusted pace
    #: faster than the reference easy pace.
    CLIMB_TOO_FAST = "climb_too_fast"
    #: Climbs run above the athlete's easy HR at their grade, at the reference easy pace
    #: or slower once adjusted to the grade: a state or sensor sign.
    CLIMB_HR_HIGH = "climb_hr_high"
    DPLUS_OVER = "dplus_over"
    DMINUS_OVER = "dminus_over"
    #: A climb walked on a run whose climbs were to be run.
    CLIMB_WALKED = "climb_walked"
    #: A grade past the power-hike threshold run instead of walked.
    STEEP_RUN = "steep_run"
    #: The share of the grades past the power-hike threshold that was walked.
    STEEP_WALKED_SHARE = "steep_walked_share"
    #: A descent run faster than the flat easy pace on a run whose descents were held.
    DESCENT_NOT_HELD = "descent_not_held"
    #: Repetitions run faster than their prescribed pace (`rep_pace_s`).
    REPS_FASTER = "reps_faster"
    #: Segments of a session served in blocks run faster than their pace band.
    SEGMENTS_FASTER = "segments_faster"
    #: Recoveries floated at an effort run faster than their pace band.
    FLOATS_FASTER = "floats_faster"
    #: The portion a long run ends on run faster than its pace band.
    PORTION_FASTER = "portion_faster"
    #: The dose run expects a clearly higher RPE than the dose prescribed: an execution
    #: choice, which receives the correction, never the RPE.
    RUN_ABOVE_PRESCRIPTION = "run_above_prescription"
    #: A declared RPE above the range the dose run expects.
    RPE_ABOVE = "rpe_above"
    #: A declared RPE below that range.
    RPE_BELOW = "rpe_below"


class FindingOwner(StrEnum):
    """Whose a finding is: what the coach does with it."""

    #: A choice made during the run: it receives the correction.
    ATHLETE = "athlete"
    #: A choice made before leaving, the route: named as such, apart from the HR.
    ROUTE = "route"
    #: The body's answer: a state or sensor sign, at most a question, never a reproach.
    BODY = "body"
    #: A fact to name, without reproach.
    NOTE = "note"


class ProactiveKind(StrEnum):
    """What a proactive job does (`proactive_jobs.kind`)."""

    STRAVA_DEBRIEF = "strava_debrief"
    STRAVA_DEBRIEF_LATE = "strava_debrief_late"
    SILENCE = "silence"
    LEDGER_INCOMPLETE = "ledger_incomplete"
    MORNING = "morning"
    WEEKLY = "weekly"
    WEEKLY_REPAIR = "weekly_repair"
    MONTHLY = "monthly"
    SESSION_FOLLOWUP = "session_followup"
    MISSED_SESSION = "missed_session"
    #: No longer queued: the morning message carries the sentinel's signals. Kept for
    #: the jobs already written.
    DAILY_SIGNAL = "daily_signal"
    PREMORTEM = "premortem"
    CORRECTION = "correction"
    DECISION_CHALLENGE = "decision_challenge"
    GUT_REVIEW = "gut_review"
    GEAR_ALERT = "gear_alert"
    RACE_COUNTDOWN = "race_countdown"
    STRENGTH_CARD = "strength_card"
    CALIBRATION_EVE = "calibration_eve"
    OPERATOR_MESSAGE = "operator_message"
    WAKE_TRACE = "wake_trace"
    CYCLE_TRANSITION = "cycle_transition"
    PLAN_REVIEW = "plan_review"
    CYCLE_PROPOSAL = "cycle_proposal"


class Cut(StrEnum):
    """What a revision removes from a future session (`weekly_plan.restrictions`): each
    one needs a typed premise."""

    REMOVED = "removed"
    CANCELLED = "cancelled"
    DISTANCE_CAP_LOWERED = "distance cap lowered"
    DISTANCE_TARGET_LOWERED = "distance target lowered"
    DURATION_CAP_LOWERED = "duration cap lowered"
    #: A demanding workout replaced by one that is not.
    HARD_REPLACED = "hard session replaced"
    STRENGTH_EXERCISE_DROPPED = "exercise dropped from strength"
    STRENGTH_HALF_DOSE = "strength at half dose"


class SessionStatus(StrEnum):
    """A planned session's status in a revision (`planned_sessions.status`).

    `done` is never written: it is read from the session cycle and kept by old revisions.
    """

    PLANNED = "planned"
    CANCELLED = "cancelled"
    DONE = "done"


#: What a new revision may write: `done` is never planned, it happens.
INTENT_STATUSES = (SessionStatus.PLANNED, SessionStatus.CANCELLED)
#: The statuses that settle a session: it happened or it never will.
SETTLED_STATUSES = frozenset({SessionStatus.DONE, SessionStatus.CANCELLED})


class CycleState(StrEnum):
    """Where a planned session stands in its life (`session_cycles.state`)."""

    PLANNED = "planned"
    STARTED = "started"
    COMPLETED = "completed"
    MISSED = "missed"
    CANCELLED = "cancelled"
    FOLLOWUP_DUE = "followup_due"
    CLOSED = "closed"


class MeasurementState(StrEnum):
    """Whether a measured value is known yet (`observation_measurements.state`)."""

    PENDING = "pending"
    KNOWN = "known"
    UNAVAILABLE = "unavailable"
    NOT_APPLICABLE = "not_applicable"


class EnrichmentState(StrEnum):
    """Where a Strava enrichment stands (`strava_activity_intakes.*_state`)."""

    PENDING = "pending"
    KNOWN = "known"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"


class IntakeStatus(StrEnum):
    """What became of a captured Strava activity (`strava_activity_intakes.status`)."""

    CAPTURED = "captured"
    MATCHED = "matched"
    AMBIGUOUS = "ambiguous"
    UNMATCHED = "unmatched"
    FAILED = "failed"


class ExposureOrigin(StrEnum):
    """Why an exposure happened (`exposures.origin`)."""

    PRESCRIBED = "prescribed"
    VOLUNTARY = "voluntary"
    SPONTANEOUS = "spontaneous"


class ExposureStatus(StrEnum):
    """Whether an exposure is established (`exposures.status`)."""

    CANDIDATE = "candidate"
    CONFIRMED = "confirmed"
    DISMISSED = "dismissed"


class Tolerance(StrEnum):
    """How an exposure was absorbed (`exposures.tolerance`)."""

    UNKNOWN = "unknown"
    EASY = "easy"
    STRAINED = "strained"
    PROTECTIVE = "protective"


class QuestionStatus(StrEnum):
    """Where a question asked to the athlete stands (`questions.status`)."""

    OPEN = "open"
    DEFERRED = "deferred"
    ANSWERED = "answered"
    EXPIRED = "expired"


class DeadlineStatus(StrEnum):
    """Where a deadline stands (`deadlines.status`)."""

    TODO = "todo"
    SCHEDULED = "scheduled"
    DONE = "done"


class RacePriority(StrEnum):
    """What a race weighs (`deadlines.priority`): the goal a preparation is built for, a
    race that serves it, a race run for its own sake."""

    A = "a"
    B = "b"
    C = "c"


class RaceState(StrEnum):
    """Where a race stands (`deadlines.race_state`). `abandoned`: started, not finished; a
    race not started is `cancelled`."""

    PROPOSED = "proposed"
    ACTIVE = "active"
    POSTPONED = "postponed"
    CANCELLED = "cancelled"
    RUN = "run"
    ABANDONED = "abandoned"
    DROPPED = "dropped"


#: The states a race no longer leaves: its deadline is done.
CLOSED_RACE_STATES = (RaceState.CANCELLED, RaceState.RUN, RaceState.ABANDONED,
                      RaceState.DROPPED)


class RaceTerrain(StrEnum):
    """Where a typed race is run (`context.terrain`): it picks the plan's template and the
    default climb intent."""

    ROAD = "road"
    TRAIL = "trail"


class PlanRefusal(StrEnum):
    """Why a runner's answers give no plan (`redline.analysis.runner_plan.Refusal`)."""

    #: The templates hold no preparation for the race's distance and terrain.
    NO_TEMPLATE = "no_template"
    #: The race falls before the plan's first week.
    RACE_TOO_SOON = "race_too_soon"
    #: The efforts fit no critical speed (`EffortsGap` says why).
    EFFORTS_UNFIT = "efforts_unfit"


class EffortsGap(StrEnum):
    """Why declared efforts fit no critical speed (`redline.analysis.critical_speed.gap`)."""

    #: Fewer than two efforts.
    COUNT = "count"
    #: An effort run before the weeks the fit reads, or after today.
    DATE = "date"
    #: An effort shorter or longer than the durations the model holds over.
    DURATION = "duration"
    #: The shortest and the longest effort too close in duration.
    SPREAD = "spread"
    #: The longer effort covers no more distance than the shorter one.
    NOT_FARTHER = "not_farther"
    #: The shorter effort is run no faster than the longer one: not both all out.
    SHORT_NOT_FASTER = "short_not_faster"


class EffortKind(StrEnum):
    """What an all-out effort was (`all_out_efforts.kind`)."""

    RACE = "race"
    TEST = "test"


class EffortTerrain(StrEnum):
    """The ground of an all-out effort (`all_out_efforts.terrain`): only a flat one reads
    as a road equivalence."""

    FLAT = "flat"
    HILLY = "hilly"


class GoalSource(StrEnum):
    """Where a race's time goal comes from (`context.goal_source`)."""

    #: The athlete's own figure.
    ATHLETE = "athlete"
    #: Set with the coach from recent races and sessions.
    COACH = "coach"
    #: A VDOT-style equivalence from a recent race.
    EQUIVALENCE = "equivalence"


class PlanPhase(StrEnum):
    """The phase of a week of a cycle's trame (`redline.model.plan_generator`)."""

    RECOVERY = "recovery"
    DEVELOPMENT = "development"
    SPECIFIC = "specific"
    TAPER = "taper"
    GENERAL = "general"
    REBUILD = "rebuild"


class CycleKind(StrEnum):
    """What a training cycle is for: preparing a goal, the general preparation between
    goals, recovering from a race, rebuilding after a break. One cycle is active at a
    time; each kind has its templates (`cycle_templates.toml`)."""

    PREPARATION = "preparation"
    GENERAL = "general"
    RECOVERY = "recovery"
    REBUILD = "rebuild"


class StrengthTrait(StrEnum):
    """What the plan reads of an exercise of the strength program (`redline.model.program`):
    a plyometric one jumps or lands, an eccentric one loads the muscle as it lengthens, an
    isometric one holds a position."""

    PLYOMETRIC = "plyometric"
    ECCENTRIC = "eccentric"
    ISOMETRIC = "isometric"


class StrengthDose(StrEnum):
    """How much of its routine a strength session serves (`cycle_templates.StrengthPlan`):
    all of it, one set fewer everywhere at the same load, or an activation without damage
    (isometric holds, no jump, no eccentric)."""

    FULL = "full"
    REDUCED = "reduced"
    MINIMAL = "minimal"


class StrengthCompanion(StrEnum):
    """What a strength session may share a day with (`program.Placement`): an easy session,
    or a demanding one (a key session, a long run, a race)."""

    EASY = "easy"
    DEMANDING = "demanding"


class CycleVersionState(StrEnum):
    """Where a version of a cycle stands (`cycle_versions.state`): proposed to the athlete,
    the one in force, replaced by a newer version, a proposal left untaken, ended by a
    transition to another cycle, or a cycle to come the planner wrote ahead
    (`redline.analysis.plan_horizon`), never in force."""

    PROPOSED = "proposed"
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    EXPIRED = "expired"
    CLOSED = "closed"
    FORECAST = "forecast"


#: The states a version leaves no more.
SETTLED_CYCLE_STATES = (CycleVersionState.SUPERSEDED, CycleVersionState.EXPIRED,
                        CycleVersionState.CLOSED)


class CycleCause(StrEnum):
    """Why a version of a cycle was written: created for a goal, replanned, a transition
    from the cycle before, a new general level, the next block of the general
    preparation, the takeover of an instance that had no cycle, a recovery lengthened
    while its morning trace stays above its base, or the general preparation after a
    recovery ended early, every signal clean."""

    CREATE = "create"
    REPLAN = "replan"
    TRANSITION = "transition"
    LEVEL_CHANGE = "level_change"
    BLOCK_END = "block_end"
    MIGRATION = "migration"
    EXTENSION = "extension"
    RECOVERED = "recovered"


class HypothesisKind(StrEnum):
    """What a preparation's version holds as long as it does (`redline.model.hypotheses`):
    the peak its volume and its long run climb to, the levels its key sessions reach, the
    first times its race requires, the time and the days a week the habits leave, the
    race it prepares, the goal time and the calibration its paces are rendered from, the
    plan engine's generation that wrote it."""

    VOLUME_HELD = "volume_held"
    LONG_RUN_HELD = "long_run_held"
    LINEAGE_POSITION = "lineage_position"
    FIRSTS = "firsts"
    AVAILABILITY = "availability"
    RUNS_PER_WEEK = "runs_per_week"
    GOAL = "goal"
    GOAL_TIME = "goal_time"
    CALIBRATION = "calibration"
    PLAN_GENERATION = "plan_generation"


class HypothesisOutcome(StrEnum):
    """What a version's fallen hypotheses call for: its paces rendered again from what
    changed, the week's draft adapting within its bounds, or a new version."""

    RECALIBRATE = "recalibrate"
    LOCAL = "local"
    REPLAN = "replan"


class GeneralLevel(StrEnum):
    """How much the general preparation asks: to progress, to maintain what is held, or
    to train lightly."""

    PROGRESS = "progress"
    MAINTAIN = "maintain"
    LIGHT = "light"


class IntensityRef(StrEnum):
    """What a key session's intensity is relative to. The speed references
    (`SPEED_REFS`) take a band in % of their speed, never of their pace; `rpe` takes a band
    on the 1-10 effort scale, `hr_zone` a band of heart-rate zones."""

    FIRST_THRESHOLD = "first_threshold"
    CRITICAL_SPEED = "critical_speed"
    GOAL_PACE = "goal_pace"
    RPE = "rpe"
    HR_ZONE = "hr_zone"


#: The references a band reads in % of their speed.
SPEED_REFS = (IntensityRef.FIRST_THRESHOLD, IntensityRef.CRITICAL_SPEED,
              IntensityRef.GOAL_PACE)


class CalibrationSource(StrEnum):
    """What a calibration was adopted on (`fitness_calibrations.source`): a declared
    all-out test, a declared race, or the first calibration of the athlete."""

    TEST = "test"
    RACE = "race"
    INITIAL = "initial"


class CalibrationConfidence(StrEnum):
    """How far a calibration can be trusted: measured on a recent effort, or provisional
    on older ones."""

    PROVISIONAL = "provisional"
    MEASURED = "measured"


class RetestReason(StrEnum):
    """Why a test is proposed rather than a calibration adopted: a session proved more than
    the calibration's band, or a declared break followed its newest effort."""

    SESSIONS_ABOVE = "sessions_above"
    BREAK = "break"


#: Who adopts a calibration: the rule on a declared effort, or the athlete's request.
CALIBRATION_DECIDERS = (Decider.RULE, Decider.REQUEST)


class KeyRole(StrEnum):
    """What a key session of a trame is: a key session, one of the flagship sessions that
    end its block, a test, or a first time its race requires (`transition`)."""

    KEY = "key"
    FLAGSHIP = "flagship"
    TEST = "test"
    FIRST = "first"


class DeloadMode(StrEnum):
    """How deloads come: weeks scheduled at a rhythm, or a few days triggered by
    signals."""

    SCHEDULED = "scheduled"
    TRIGGERED = "triggered"


class SessionIntent(StrEnum):
    """What a quality session develops (`redline.model.session_types`): what progresses
    by level, and what a type of session serves. The same format may serve two intents
    under two types."""

    #: Around the first threshold, never above half-marathon effort: minutes accumulated.
    FIRST_THRESHOLD = "first_threshold"
    #: Between the two thresholds, up to the second: short to medium repetitions.
    THRESHOLD = "threshold"
    #: 95 to 105 % of the goal race's pace: kilometres at that pace.
    RACE_PACE = "race_pace"
    #: From marathon to 5 km effort in one session, each segment's effort set by its
    #: duration: minutes of fast volume.
    MIXED = "mixed"
    #: A short neuromuscular contact (strides, short hills): a reminder, not a progression.
    SPEED = "speed"
    #: 5 km to 3 km efforts, sparingly.
    VO2 = "vo2"
    #: Repetitions uphill, run by their effort: their pace is the grade's.
    HILLS = "hills"


class SlotRole(StrEnum):
    """What a key session is to its week: the hard quality, the easier threshold of a week
    of five runs and more, or the neuromuscular reminder an easy run carries, which is not
    a quality."""

    HARD = "hard"
    MODERATE = "moderate"
    REMINDER = "reminder"


class Climbs(StrEnum):
    """What a phase of a preparation makes climb: the volume, the levels holding but on
    the weeks between, or the levels, the volume holding where it stands."""

    VOLUME = "volume"
    QUALITY = "quality"


class FatigueClass(StrEnum):
    """What a session type costs to absorb: a heavy one is spaced and counted."""

    LIGHT = "light"
    MODERATE = "moderate"
    HEAVY = "heavy"


class PaceDomain(StrEnum):
    """The effort a segment of a session type is run at: an effort, never a pace, rendered
    from the athlete's calibration."""

    #: The end of the easy paces, near 75 % of the speed at VO2max.
    STEADY = "steady"
    FIRST_THRESHOLD = "first_threshold"
    EFFORT_MARATHON = "effort_marathon"
    EFFORT_HALF = "effort_half"
    EFFORT_10K = "effort_10k"
    EFFORT_5K = "effort_5k"
    EFFORT_3K = "effort_3k"
    #: The goal race's pace: only in a preparation.
    GOAL_PACE = "goal_pace"
    #: The effort the segment's duration calls for: the longer, the slower.
    BY_DURATION = "by_duration"
    #: 90 to 95 % of top speed, relaxed.
    SPRINT = "sprint"


class RecoveryKind(StrEnum):
    """How a segment of a session type is recovered from: jogged, walked, or floated at a
    domain without stopping."""

    JOG = "jog"
    WALK = "walk"
    FLOAT = "float"


class SizeUnit(StrEnum):
    """What a session type's one free parameter counts: the repetitions of a block, the
    metres of a segment, the minutes of fast volume, or nothing for a fixed form."""

    REPS = "reps"
    METRES = "metres"
    FAST_MINUTES = "fast_minutes"
    FIXED = "fixed"


class DeadlineKind(StrEnum):
    """What a deadline is about (`deadlines.kind`)."""

    GENERAL = "general"
    MEDICAL = "medical"
    AVAILABILITY = "availability"
    RACE = "race"


class GearStatus(StrEnum):
    """Whether a piece of gear is still worn (`gear_items.status`)."""

    ACTIVE = "active"
    RETIRED = "retired"


class Direction(StrEnum):
    """Which way a prediction expects the load to move (`predictions.direction`)."""

    INCREASE = "increase"
    DECREASE = "decrease"
    NEUTRAL = "neutral"


class JobStatus(StrEnum):
    """Where a proactive job stands (`proactive_jobs.status`)."""

    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


#: The jobs still to run or running.
LIVE_JOBS = (JobStatus.PENDING, JobStatus.RUNNING)
#: The jobs that will never run again unless reopened.
FINISHED_JOBS = (JobStatus.DONE, JobStatus.FAILED)


class InboundStatus(StrEnum):
    """Whether an inbound message has been answered (`inbound_messages.status`)."""

    PENDING = "pending"
    DONE = "done"


class DeliveryStatus(StrEnum):
    """Where an outbound envelope stands (`outbound_deliveries.status`)."""

    PREPARED = "prepared"
    SENDING = "sending"
    DELIVERED = "delivered"
    FAILED = "failed"


#: The envelopes that may be sent again: never started, or failed for certain.
RESENDABLE_DELIVERIES = (DeliveryStatus.PREPARED, DeliveryStatus.FAILED)


def sql_values(members: Iterable[StrEnum]) -> str:
    """`'a','b'`, for a CHECK constraint: a whole vocabulary, or some of its members."""
    return ",".join(f"'{member}'" for member in members)
