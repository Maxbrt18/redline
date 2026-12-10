"""Names of the transactional intents understood by the storage layer."""

from __future__ import annotations

import hashlib
import json

OBSERVATION_ADD = "observation.add"
#: An observation that should not exist (a duplicate, an activity deleted on Strava).
OBSERVATION_REMOVE = "observation.remove"
ACTIVITY_LINK = "activity.link"
MEASUREMENT_COMPLETE = "measurement.complete"
#: Average heart rate declared doubtful (no armband, or a non-fatigue context).
HR_DOUBT = "measurement.hr_doubt"
EXPOSURE_UPSERT = "exposure.upsert"
PLAN_REVISE = "plan.revise"
DAILY_UPSERT = "daily.upsert"
CAPABILITY_EVALUATE = "capability.evaluate"
THREAD_UPSERT = "thread.upsert"
QUESTION_REVIEW = "question.review"
QUESTION_ASK = "question.ask"
DEADLINE_UPSERT = "deadline.upsert"
SESSION_START = "session.start"
SESSION_MATCH = "session.match"
#: The angle chosen for a proactive message. A turn command, so cancelled with the turn;
#: it mutates nothing, it DEPOSITS -- see `OperationalStore.turn_angle`.
PROACTIVE_ANGLE = "proactive.angle"
GEAR_UPSERT = "gear.upsert"
PREDICTION_UPSERT = "prediction.upsert"
CORRECTION_REGISTER = "correction.register"
#: Easy-run permit: the coach's choice, sealed before the athlete decides.
PERMIT_SEAL = "permit.seal"
#: Revisions the coach proposes for a week; none is active until the athlete takes one.
PLAN_PROPOSE = "plan.propose"
#: An effort declared run all out, and a declared training break.
EFFORT_UPSERT = "effort.upsert"
BREAK_UPSERT = "break.upsert"
#: A preparation proposed to the athlete, and a new level of the general preparation.
CYCLE_PROPOSE = "cycle.propose"
CYCLE_LEVEL = "cycle.level"
#: The coach retains a candidate that starts later: the plan review waits for its week.
CYCLE_DEFER = "cycle.defer"
#: The coach declares the start of an athlete without a volume to start from.
CYCLE_START = "cycle.start"

ACTIVE = (
    OBSERVATION_ADD, OBSERVATION_REMOVE, ACTIVITY_LINK, MEASUREMENT_COMPLETE, HR_DOUBT, EXPOSURE_UPSERT, PLAN_REVISE,
    DAILY_UPSERT, CAPABILITY_EVALUATE,
    THREAD_UPSERT, QUESTION_REVIEW, QUESTION_ASK, DEADLINE_UPSERT,
    SESSION_START, SESSION_MATCH,
    PROACTIVE_ANGLE,
    GEAR_UPSERT, PREDICTION_UPSERT, CORRECTION_REGISTER, PERMIT_SEAL, PLAN_PROPOSE,
    EFFORT_UPSERT, BREAK_UPSERT, CYCLE_PROPOSE, CYCLE_LEVEL, CYCLE_DEFER,
    CYCLE_START,
)


def digest(payload: dict) -> str:
    """A short fingerprint of a payload: two commands with the same content share it."""
    canonical = json.dumps(payload, default=lambda value: value.isoformat(), ensure_ascii=False,
                           sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]
