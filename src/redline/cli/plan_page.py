"""The `redline plan-page` command: a plan written for a runner the instance does not
follow, as one HTML page.

    redline plan-page camille.toml --out /var/lib/redline/plans

The file declares the runner (`config/runner.example.toml`); the page is written to
`<out>/<link>/index.html`, `link` being the file's own, so the same runner keeps the same
address each time the plan is written again. A file without one gets a new link, printed
to add to it. The plan applies the instance's rulebook, templates and catalogue
(`VAULT_PATH`) and reads nothing of its athlete: `redline.analysis.runner_plan`.
"""

from __future__ import annotations

import argparse
import datetime as dt
from pathlib import Path

from redline.analysis import runner_plan
from redline.cli import _args
from redline.model import entrypoint
from redline.model.errors import InputError
from redline.service import plan_page


def main() -> int:
    parser = _args.Parser(description=__doc__,
                          formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("runner", type=Path, help="the runner's TOML file")
    parser.add_argument("--out", type=Path, required=True,
                        help="the plans directory; the page goes to <out>/<link>/index.html")
    parser.add_argument("--today", type=_args.day,
                        help="the day the plan is written, YYYY-MM-DD; default: today")
    args = parser.parse_args()
    runner = runner_plan.read(args.runner)
    today = args.today or dt.date.today()
    page = plan_page.render(runner_plan.plan(runner, today))
    link = runner.link or runner_plan.new_link()
    folder = args.out / link
    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "index.html").write_text(page, encoding="utf-8")
    except OSError as exc:
        raise InputError(f"{folder}: {exc.strerror}") from None
    print(f"written: {folder / 'index.html'}")
    if runner.link is None:
        print(f'new link: add `link = "{link}"` to {args.runner} to keep this address')
    return 0


if __name__ == "__main__":
    entrypoint.run(main)
