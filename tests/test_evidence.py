"""The evidence register covers every number of the default declarations, and only them."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from redline.model import evidence

MODEL = Path(evidence.__file__).parent


def _default(name: str) -> dict:
    return tomllib.loads((MODEL / f"{name}.default.toml").read_text(encoding="utf-8"))


def _keys() -> list[tuple[str, str | None]]:
    found: list[tuple[str, str | None]] = []
    for name in evidence.DOCUMENTS:
        document = _default(name)
        found += [(key, value.entry) for key, value in evidence.keyed(name, document)]
    found += [(evidence.RULE_KEY.format(id=rule["id"]), None)
              for rule in _default("rulebook")["rules"]]
    return found


def test_every_default_number_and_rule_has_a_claim() -> None:
    register = evidence.load()
    missing = sorted({f"{key} <{entry}>" for key, entry in _keys()
                      if register.claim(key, entry) is None})
    assert not missing, "values without a claim in evidence.toml:\n" + "\n".join(missing)


def test_no_claim_points_at_a_value_that_does_not_exist() -> None:
    present: dict[str, set[str | None]] = {}
    for key, entry in _keys():
        present.setdefault(key, set()).add(entry)
    dead = [claim.key for claim in evidence.load().claims if claim.key not in present]
    stray = [f"{claim.key} <{name}>" for claim in evidence.load().claims
             for name in claim.applies_to if name not in present.get(claim.key, set())]
    assert not dead, f"claims of unknown keys: {dead}"
    assert not stray, f"claims naming entries without that value: {stray}"


def test_each_source_is_cited() -> None:
    register = evidence.load()
    cited = {source for claim in register.claims
             for source in claim.sources + claim.contradicted_by}
    cited |= {source.superseded_by for source in register.sources.values()}
    assert not set(register.sources) - cited, "sources no claim cites"


def test_two_claims_never_cover_the_same_value() -> None:
    register = evidence.load()
    doubled = [f"{key} <{entry}>" for key, entry in set(_keys())
               if sum(claim.covers(key, entry) for claim in register.claims) > 1]
    assert not doubled, f"values claimed twice: {doubled}"


def _register(claim: str) -> str:
    return """
[[source]]
id = "doe-2020"
cite = "Doe et al. 2020, J Test"
doi = "10.1000/test.1"
design = "rct"
read = "abstract"
checked_year = 2026
""" + claim


@pytest.mark.parametrize(("claim", "problem"), [
    ('[[claim]]\nkey = "rulebook:x"\ngrade = "weak"\nposition = "no_range"\nnote = "n"\n',
     "cites no source"),
    ('[[claim]]\nkey = "rulebook:x"\ngrade = "weak"\nposition = "no_range"\n'
     'sources = ["roe-2021"]\nnote = "n"\n', "unknown source roe-2021"),
    ('[[claim]]\nkey = "rulebook:x"\ngrade = "convention"\nposition = "inside"\n'
     'range = [5, 1]\nnote = "n"\n', "range bounds reversed"),
])
def test_an_inconsistent_register_is_refused(claim: str, problem: str) -> None:
    with pytest.raises(evidence.RegisterError, match=problem):
        evidence.parse(_register(claim), Path("evidence.toml"))


def test_a_malformed_doi_is_refused() -> None:
    text = _register('[[claim]]\nkey = "rulebook:x"\ngrade = "convention"\n'
                     'position = "no_range"\nnote = "n"\n')
    with pytest.raises(evidence.RegisterError, match="doi"):
        evidence.parse(text.replace('"10.1000/', '"doi:10.1000/'), Path("evidence.toml"))


CLAIM = evidence.Claim(key="rulebook:x", grade=evidence.Grade.MODERATE,
                       position=evidence.Position.INSIDE, note="n", range=(41.0, 60.0),
                       sources=("doe-2020",))


@pytest.mark.parametrize(("value", "grade"), [
    ([41, 60], evidence.Grade.MODERATE),
    ([45, 55], evidence.Grade.MODERATE),
    (50, evidence.Grade.MODERATE),
    ([30, 50], evidence.Grade.CONVENTION),
    (65, evidence.Grade.CONVENTION),
])
def test_an_instance_value_keeps_the_grade_only_inside_the_range(value: object, grade: evidence.Grade) -> None:
    assert evidence.standing(CLAIM, value, default=[41, 60]) is grade


def test_without_a_range_only_the_default_keeps_the_grade() -> None:
    claim = evidence.Claim(key="rulebook:x", grade=evidence.Grade.WEAK,
                           position=evidence.Position.NO_RANGE, note="n", sources=("d",))
    assert evidence.standing(claim, 3, default=3) is evidence.Grade.WEAK
    assert evidence.standing(claim, 4, default=3) is evidence.Grade.CONVENTION
