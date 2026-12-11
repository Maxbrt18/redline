"""Editorial notices on a published work, from the Crossref REST API.

Free and keyless. A retraction, a correction or an expression of concern is a work of
its own whose `update-to` names the DOI it updates; `filter=updates:<doi>` finds them,
the retraction notices Crossref merged from the Retraction Watch database included.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass

from redline.model.errors import ExternalError

URL = "https://api.crossref.org/works"
#: A generic client name: Crossref asks automated clients to identify themselves.
USER_AGENT = "redline-evidence-check (https://api.crossref.org)"
MIN_INTERVAL_S = 0.2
ATTEMPTS = 3


@dataclass(frozen=True)
class Notice:
    """A work that updates another one: its kind (`retraction`, `correction`,
    `expression_of_concern`...), its DOI and its date (ISO, or empty when undated)."""

    kind: str
    doi: str
    date: str


def notices(doi: str, *, opener: Callable = urllib.request.urlopen,
            sleep: Callable[[float], None] = time.sleep) -> list[Notice]:
    """Every notice Crossref holds on `doi`."""
    query = urllib.parse.urlencode({"filter": f"updates:{doi}", "rows": 50})
    request = urllib.request.Request(f"{URL}?{query}", headers={"User-Agent": USER_AGENT})
    items = _get(request, opener, sleep)
    sleep(MIN_INTERVAL_S)
    found = []
    for item in items:
        for update in item.get("update-to") or ():
            if str(update.get("DOI", "")).lower() != doi.lower():
                continue
            parts = (update.get("updated") or {}).get("date-parts") or [[]]
            date = "-".join(f"{part:02d}" for part in parts[0])
            found.append(Notice(kind=str(update.get("type", "")), doi=str(item.get("DOI", "")),
                                date=date))
    return found


def _get(request: urllib.request.Request, opener: Callable,
         sleep: Callable[[float], None]) -> list[dict]:
    last: Exception | None = None
    for attempt in range(ATTEMPTS):
        try:
            with opener(request, timeout=30) as response:
                return list(json.loads(response.read())["message"]["items"])
        except (urllib.error.URLError, TimeoutError, KeyError, TypeError, ValueError) as exc:
            last = exc
            sleep(2.0 * (attempt + 1))
    raise ExternalError(f"Crossref unavailable: {last}")
