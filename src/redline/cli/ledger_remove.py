#!/usr/bin/env python3
"""Removes an observation that should not exist, by its stable identity.

For a session recorded twice, an activity deleted on Strava, or a row written by
mistake: `redline ledger-remove --key strava:90000000003 --reason "<why>"`. The key is
the one `redline fact-read observations` shows; a date is not enough, since removing
the wrong row of a day cannot be undone from the conversation.

The planned session the row fulfilled waits for an activity again, and the audit keeps
the removed row. To record the right session afterwards, use `redline ledger-add` or
`redline session-cycle match`.
"""

from __future__ import annotations

import argparse

from redline.cli import _args
from redline.coach.fr import ledger as wording
from redline.model import agent_input, commands, entrypoint
from redline.model.errors import InputError

ACTOR = "ledger-remove"


def main() -> int:
    parser = _args.Parser(
        description=__doc__.splitlines()[0],
        epilog=__doc__.split("\n\n", 1)[1],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--key", required=True,
                        help="idempotency key of the observation (redline fact-read observations)")
    parser.add_argument("--reason", required=True,
                        help="why the row should not exist, kept in the audit")
    args = parser.parse_args()
    key, reason = args.key.strip(), args.reason.strip()
    if not reason:
        parser.error("--reason must say why the row should not exist")

    from redline.storage import open_store

    store = open_store(ACTOR)
    # Checked NOW, not at the turn boundary: a wrong key read here lets the coach retry
    # before its reply is written.
    if store.observation_id(key) is None:
        recent = " · ".join(
            f"{row["occurred_on"].isoformat()} {row["kind"]} (key={row["idempotency_key"]})"
            for row in store.observation_rows()[:5])
        raise InputError(f"unknown observation: {key}. Recent -- {recent}")
    payload = {"idempotency_key": key, "reason": reason}
    submitted = store.submit(commands.OBSERVATION_REMOVE, payload,
                             command_key=f"observation-remove:{key}",
                             turn_id=agent_input.current_turn(), actor=ACTOR)
    line = wording.REMOVAL_STAGED if submitted.staged else wording.REMOVAL_RECORDED
    print(line.format(key=key))
    return 0


if __name__ == "__main__":
    entrypoint.run(main)
