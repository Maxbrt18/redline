"""The repetitions card, built by the service from the Strava laps."""

from redline.model import debrief
from redline.model.activity import Lap

THRESHOLD = {"workout": "threshold", "title": "Seuil doux en côte, calibration"}


def _laps(*rows):
    """Laps from (`m:ss`, km, average HR), as a watch screen shows them."""
    def seconds(text):
        minutes, secs = text.split(":")
        return int(minutes) * 60 + int(secs)
    return [Lap(moving_s=seconds(t), distance_m=round(d * 1000, 1), hr_avg_bpm=h)
            for t, d, h in rows]


# Laps of a sample activity: warm-up, 4 x 3 min uphill, jog recoveries, cool-down
# faster than the recoveries.
THRESHOLD_ON_THE_15TH = _laps(
    ("17:42", 2.453, 155.7), ("3:04", 0.654, 178.6), ("3:26", 0.498, 159.6),
    ("3:02", 0.647, 178.0), ("4:43", 0.683, 158.7), ("3:01", 0.652, 178.7),
    ("4:49", 0.675, 154.2), ("3:06", 0.667, 177.4), ("4:24", 0.664, 154.1),
    ("9:57", 1.621, 154.5))


def test_the_threshold_of_the_15th_gives_four_reps_and_three_recoveries():
    card = debrief.quality_card(THRESHOLD_ON_THE_15TH, THRESHOLD, "15/10")
    assert card["title"] == "Seuil doux en côte, calibration"
    assert card["date"] == "15/10"
    assert [(rep["label"], rep["time_s"], rep["dist_m"]) for rep in card["reps"]] == [
        ("R1", 184.0, 654.0), ("R2", 182.0, 647.0), ("R3", 181.0, 652.0),
        ("R4", 186.0, 667.0)]
    assert [rep.get("recovery") for rep in card["reps"]] == [
        {"time_s": 206.0, "dist_m": 498.0}, {"time_s": 283.0, "dist_m": 683.0},
        {"time_s": 289.0, "dist_m": 675.0}, None]
    assert card["reps"][0]["hr"] == 179.0


def test_the_laps_are_read_against_the_dose_the_session_declares():
    declared = {**THRESHOLD, "reps": 4, "rep_seconds": 180, "recovery_seconds": 180}
    card = debrief.quality_card(THRESHOLD_ON_THE_15TH, declared, "15/10")
    assert [(rep["label"], rep["time_s"]) for rep in card["reps"]] == [
        ("3′ (1/4)", 184.0), ("3′ (2/4)", 182.0), ("3′ (3/4)", 181.0), ("3′ (4/4)", 186.0)]
    assert card["reps"][1]["recovery"] == {"time_s": 283.0, "dist_m": 683.0}, \
        "a jogged recovery is the athlete's to stretch"
    other = {**declared, "rep_seconds": 600}
    assert [rep["label"] for rep in debrief.quality_card(THRESHOLD_ON_THE_15TH, other)["reps"]] \
        == ["R1", "R2", "R3", "R4"], "laps that do not fit a dose are read from the laps alone"


LADDER = [{"repeat": 1, "segments": [{"domain": "by_duration", "seconds": 480,
                                      "recovery": {"kind": "jog", "seconds": 120}}]},
          {"repeat": 3, "segments": [{"domain": "by_duration", "seconds": 180,
                                      "recovery": {"kind": "jog", "seconds": 90}}]},
          {"repeat": 2, "segments": [{"domain": "by_duration", "seconds": 60,
                                      "recovery": {"kind": "jog", "seconds": 60}}]}]


def test_a_session_served_in_blocks_is_read_segment_by_segment():
    laps = _laps(("15:00", 2.4, 140), ("4:12", 1.0, 160), ("3:48", 0.9, 165),
                 ("2:00", 0.3, 150), ("3:02", 0.7, 170), ("1:30", 0.2, 150),
                 ("2:58", 0.7, 172), ("1:35", 0.2, 150), ("3:00", 0.7, 173),
                 ("1:30", 0.2, 150), ("1:00", 0.25, 175), ("1:00", 0.15, 150),
                 ("0:59", 0.25, 176), ("10:00", 1.7, 145))
    reps = debrief.session_reps(laps, {"workout": "mixed", "blocks": LADDER})
    assert [(rep["label"], rep["time_s"], rep["domain"]) for rep in reps] == [
        ("8′", 480.0, "by_duration"), ("3′ (1/3)", 182.0, "by_duration"),
        ("3′ (2/3)", 178.0, "by_duration"), ("3′ (3/3)", 180.0, "by_duration"),
        ("1′ (1/2)", 60.0, "by_duration"), ("1′ (2/2)", 59.0, "by_duration")]
    assert reps[0]["dist_m"] == 1900.0, "two automatic laps make one segment"
    assert "recovery" not in reps[-1], "the last recovery is the cool-down's"
    assert debrief.session_reps(laps[:6], {"workout": "mixed", "blocks": LADDER}) is None, \
        "a session served in blocks is never read from the laps alone"


def test_a_floated_recovery_is_held_to_its_length_and_a_stop_spans_no_lap():
    fartlek = [{"repeat": 3, "segments": [{"domain": "goal_pace", "seconds": 60, "recovery": {
        "kind": "float", "seconds": 60, "domain": "first_threshold"}}]}]
    laps = _laps(("12:00", 2.0, 140), ("1:00", 0.25, 165), ("1:00", 0.21, 160),
                 ("1:01", 0.25, 166), ("1:00", 0.21, 161), ("0:59", 0.25, 167),
                 ("8:00", 1.4, 145))
    reps = debrief.session_reps(laps, {"workout": "race-pace", "blocks": fartlek})
    assert [rep["recovery"] for rep in reps[:2]] == [
        {"time_s": 60.0, "dist_m": 210.0, "domain": "first_threshold"},
        {"time_s": 60.0, "dist_m": 210.0, "domain": "first_threshold"}]
    long_float = [*laps[:2], *_laps(("2:30", 0.5, 160)), *laps[3:]]
    assert debrief.session_reps(long_float, {"workout": "race-pace", "blocks": fartlek}) is None
    stopped = {"workout": "threshold", "reps": 2, "rep_seconds": 300, "recovery_seconds": 60}
    reps = debrief.session_reps(_laps(("10:00", 1.8, 140), ("5:00", 1.2, 170),
                                      ("5:02", 1.2, 171), ("8:00", 1.3, 145)), stopped)
    assert [rep["time_s"] for rep in reps] == [300.0, 302.0] and "recovery" not in reps[0]


def test_auto_laps_of_a_continuous_run_are_not_reps():
    ef = _laps(*[("6:05", 1.0, 148)] * 6, ("6:20", 1.0, 150))
    assert debrief.workout_reps(ef) is None


def test_only_a_quality_session_gets_a_card():
    assert debrief.quality_card(THRESHOLD_ON_THE_15TH, {"workout": "easy"}) is None
    assert debrief.quality_card(THRESHOLD_ON_THE_15TH, None) is None
    assert debrief.quality_card(THRESHOLD_ON_THE_15TH, {"workout": "long", "transition": "quality"})


def test_contiguous_fast_laps_are_one_rep_and_a_standing_recovery_is_slow():
    laps = _laps(("10:00", 1.6, 140), ("4:00", 1.0, 170), ("4:00", 1.0, 172),
                 ("2:00", 0.0, 130), ("4:05", 1.0, 173), ("8:00", 1.3, 140))
    reps = debrief.workout_reps(laps)
    assert [(rep["time_s"], rep["dist_m"]) for rep in reps] == [(480.0, 2000.0),
                                                                  (245.0, 1000.0)]
    assert reps[0]["recovery"] == {"time_s": 120.0, "dist_m": 0.0}


def test_a_single_effort_or_no_laps_gives_no_card():
    assert debrief.workout_reps([]) is None
    assert debrief.workout_reps(_laps(("10:00", 1.6, 140), ("4:00", 1.0, 170),
                                      ("8:00", 1.3, 140))) is None


# ------------------------------------------------------------------ the bot

import time  # noqa: E402
from datetime import time as dtime  # noqa: E402
from unittest.mock import MagicMock  # noqa: E402

from conftest import FakeAgent  # noqa: E402

from redline.service.agent import RunResult  # noqa: E402
from redline.service.outbox import Outbox  # noqa: E402
from redline.service.proactive import ProactiveJob, ProactiveScheduler  # noqa: E402
from redline.service.vault import PersistenceResult  # noqa: E402

CARD = debrief.quality_card(THRESHOLD_ON_THE_15TH, THRESHOLD, "15/10")


def _bot(make_bot, tmp_path):
    outbox = Outbox(tmp_path / "outbox")
    repo = MagicMock()
    repo.sync.return_value = False
    repo.is_clean.return_value = True
    repo.ensure_clean.return_value = []
    repo.active_revision.return_value = None
    repo.persist_turn.return_value = PersistenceResult(True)
    repo.ledger_cells.return_value = ([], [])
    repo.drain_alerts.return_value = []
    repo.head.return_value = "0123456789abcdef"
    repo.activity_recorded.return_value = True

    def render(card, activity_id):
        outbox.target(f"workout-{activity_id}.png").write_bytes(b"\x89PNG")
        return True

    repo.render_workout_card.side_effect = render
    agent = FakeAgent(result=RunResult(full_text="Quatre montées régulières, bravo."))
    # A window open all day: the test does not depend on the hour it runs at.
    return (make_bot(agent=agent, repo=repo, outbox=outbox,
                     proactive_active_start=dtime(0, 0)), agent, repo)


def test_the_job_carries_the_card_and_the_quality_flag_from_the_snapshot():
    job = ProactiveScheduler._job("4242", {
        "id": "strava:1", "kind": "strava_debrief", "detail": "1",
        "snapshot": {"activity": {"id": 1}, "quality": True, "quality_card": CARD}})
    assert job.quality and job.workout_card == CARD


def test_a_quality_debrief_sends_its_card_without_the_model(make_bot, store, tmp_path):
    bot, agent, repo = _bot(make_bot, tmp_path)
    store.proactive.enqueue_job("strava:1", "strava_debrief", "90000000005",
                                time.time() - 1)
    record = store.proactive.claim_due_job(time.time())

    bot._respond_proactive(ProactiveJob(
        psid="4242", kind="strava_debrief", prompt="débriefe", job_id=record["id"],
        detail=record["detail"], workout_card=CARD, quality=True))

    repo.render_workout_card.assert_called_once_with(CARD, "90000000005")
    assert bot._client.send_image.called
    assert "chart-workout" not in agent.calls[0]["message"]


def test_a_quality_debrief_runs_on_the_judgement_route(make_bot, tmp_path):
    bot, agent, _ = _bot(make_bot, tmp_path)
    bot._respond_proactive(ProactiveJob(psid="4242", kind="strava_debrief",
                                        prompt="p", quality=True))
    bot._respond_proactive(ProactiveJob(psid="4242", kind="strava_debrief", prompt="p"))
    # Codex in the tests: N2 = Sol, N1 = Luna.
    assert [call["model"] for call in agent.calls] == ["gpt-6-sol", "gpt-6-luna"]


def test_an_easy_run_debrief_renders_no_card(make_bot, tmp_path):
    bot, _, repo = _bot(make_bot, tmp_path)
    bot._respond_proactive(ProactiveJob(psid="4242", kind="strava_debrief", prompt="p",
                                        detail="1"))
    repo.render_workout_card.assert_not_called()
