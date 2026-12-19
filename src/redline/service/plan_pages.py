"""The pages a runner the instance does not follow reaches through their invitation.

    GET  /plans/<link>/          the plan, or the questions while none is written
    GET  /plans/<link>/answers   the questions, filled with the last answers
    POST /plans/<link>/answers   the plan written from the answers, from next week

A link is the invitation's whole credential (`redline.storage.repository.runner_plans`):
one link, one plan, rewritten as often as its runner answers again, the weeks gone kept as
they were written (`plan_page.merged`). Any other link answers 404, a revoked one too.
A post must come from the service's own pages when the browser says where it comes from
(`_same_origin`).
"""

from __future__ import annotations

import logging
import re
from urllib.parse import urlsplit

from flask import Flask, Response, abort, redirect, request

from redline.analysis import runner_plan
from redline.coach.fr import plan_page as text
from redline.storage.database import StorageError
from redline.storage.repository import OperationalStore

from . import clock, plan_page, runner_form

log = logging.getLogger(__name__)

#: A link as `redline plan-page invite` makes it.
LINK = re.compile(r"[a-z0-9]{24}")


def _page(body: str, status: int = 200) -> Response:
    return Response(body, status=status, mimetype="text/html", headers={
        "Content-Security-Policy": plan_page.CSP,
        "X-Robots-Tag": "noindex, nofollow",
        "Referrer-Policy": "same-origin",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    })


def _same_origin(expected: str) -> bool:
    """Whether the post comes from the service's own pages. A browser names its origin,
    or says `null` where a referrer policy hides it and then marks the request as
    same-origin in `Sec-Fetch-Site`; a client that names neither is let through, as
    the link is the credential."""
    origin = request.headers.get("Origin")
    if origin is None or origin == expected:
        return True
    return origin == "null" and request.headers.get("Sec-Fetch-Site") == "same-origin"


def register(app: Flask, store: OperationalStore, base_url: str) -> None:
    origin = urlsplit(base_url)
    expected_origin = f"{origin.scheme}://{origin.netloc}" if origin.netloc else None

    def found(link: str) -> dict:
        if not LINK.fullmatch(link):
            abort(404)
        try:
            row = store.runner_plan(link)
        except StorageError:
            log.exception("runner plan unreadable")
            abort(503)
        if row is None:
            abort(404)
        return row

    @app.get("/plans/<link>/")
    def runner_plan_page(link: str):
        row = found(link)
        if row["page"] is None:
            return redirect(f"/plans/{link}/answers", code=303)
        return _page(plan_page.render(row["page"], f"/plans/{link}/answers"))

    @app.get("/plans/<link>/answers")
    def runner_plan_answers(link: str):
        row = found(link)
        return _page(runner_form.render(runner_form.values(row["answers"]), {},
                                        written=row["page"] is not None,
                                        plan_href=f"/plans/{link}/"))

    @app.post("/plans/<link>/answers")
    def runner_plan_write(link: str):
        row = found(link)
        if expected_origin and not _same_origin(expected_origin):
            abort(403)
        answers, errors, values = runner_form.read(request.form.to_dict(flat=False))

        def again(errors: dict[str, str], status: int = 400) -> Response:
            return _page(runner_form.render(values, errors, written=row["page"] is not None,
                                            plan_href=f"/plans/{link}/"), status)

        if answers is None:
            return again(errors)
        today = clock.today()
        try:
            plan = runner_plan.plan(runner_plan.runner(answers), today)
        except runner_plan.Refusal as refusal:
            return again(runner_form.refused(refusal.reason))
        written = plan_page.merged(row["page"], plan_page.page(plan))
        try:
            store.write_runner_plan(link, answers, written, today)
        except StorageError:
            log.exception("runner plan not written")
            return again({"efforts": text.UNAVAILABLE}, 503)
        return redirect(f"/plans/{link}/", code=303)
