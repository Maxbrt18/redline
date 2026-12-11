"""How the coach names the strength of the evidence behind a number or a rule."""

from __future__ import annotations

#: By `redline.model.evidence.Grade` value.
GRADES = {
    "strong": "preuve forte",
    "moderate": "preuve modérée",
    "weak": "preuve faible",
    "convention": "convention",
}

#: A value the instance declares where the register's range does not reach, or a rule
#: the register does not know.
INSTANCE_CONVENTION = "convention de l'instance"
