"""Session types: the intents they serve, named for the coach."""

from __future__ import annotations

from redline.coach.fr import session_types as wording
from redline.model.vocabulary import SessionIntent


def test_every_intent_has_a_french_label():
    assert set(wording.INTENTS) == set(SessionIntent)
