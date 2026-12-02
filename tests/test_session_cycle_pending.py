"""`session-cycle pending` tells the coach the state of each session, without storage noise."""

from redline.cli.session_cycle import told


def test_a_pending_row_keeps_what_the_coach_acts_on_and_drops_identifiers_and_blanks():
    row = {"iso_week": "2030-W26", "id": "a659bc50", "athlete_id": "athlete",
           "plan_id": "d9140058", "source_session_id": "d81fb8f0", "observation_id": None,
           "plan_digest": "c59bb23b", "logical_key": "2030-w26-easy-1", "state": "planned",
           "started_at": None, "error": "", "candidate_session_keys": [],
           "elevation_loss_attempts": 0, "updated_at": "2030-06-24T06:46:39+00:00",
           "title": "EF courte", "scheduled_on": "2030-06-25"}

    assert told(row) == {"iso_week": "2030-W26", "logical_key": "2030-w26-easy-1",
                         "state": "planned", "elevation_loss_attempts": 0,
                         "title": "EF courte", "scheduled_on": "2030-06-25"}
