"""The `redline plan-page` command: the invitations of runners the instance does not
follow, each to one plan they write and rewrite themselves.

    redline plan-page invite --label antoine     a new invitation; prints its link once
    redline plan-page list                       every invitation and its plan
    redline plan-page renew --label antoine      a new link for it; the old one answers 404
    redline plan-page revoke --label antoine     its link answers 404 from now on

The runner opens the link, answers the questions and reads the plan the service writes
from them (`redline.service.plan_pages`). Only the link's hash is kept: a lost link is
renewed, never read back. The link is printed under `COACH_BASE_URL` when it is set.
"""

from __future__ import annotations

import argparse
import os
import secrets

from redline.cli import _args
from redline.model import entrypoint
from redline.storage.repository import open_store

#: 24 lowercase hexadecimal characters, as `redline.service.plan_pages.LINK` reads them.
LINK_BYTES = 12


def _address(link: str) -> str:
    base = os.environ.get("COACH_BASE_URL", "").strip().rstrip("/")
    return f"{base}/plans/{link}/"


def main() -> int:
    parser = _args.Parser(description=__doc__,
                          formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (("invite", "a new invitation"),
                            ("renew", "a new link for an invitation"),
                            ("revoke", "an invitation's link answers nothing from now on")):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--label", required=True,
                             help="the operator's name for the invitation")
    commands.add_parser("list", help="every invitation and its plan")
    args = parser.parse_args()
    store = open_store("plan-page")
    if args.command == "list":
        for row in store.runner_plans():
            state = "revoked" if row["revoked_at"] else "live"
            written = row["written_on"].isoformat() if row["written_on"] else "not written"
            print(f"{row['label']}\t{state}\twritten: {written}\trace: {row['race_on'] or '-'}")
        return 0
    if args.command == "revoke":
        store.revoke_runner_plan(args.label)
        print(f"revoked: {args.label}")
        return 0
    link = secrets.token_hex(LINK_BYTES)
    if args.command == "invite":
        store.invite_runner(args.label, link)
    else:
        store.renew_runner_plan(args.label, link)
    print(_address(link))
    return 0


if __name__ == "__main__":
    entrypoint.run(main)
