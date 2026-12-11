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

POSITIONS = {
    "inside": "dans la fourchette publiée",
    "edge": "au bord de la fourchette publiée",
    "outside": "hors de la fourchette publiée",
    "no_range": "sans fourchette publiée",
}

READINGS = {"full_text": "texte intégral lu", "abstract": "résumé seulement"}

CLAIM = "{key}{entries} : {grade}, {position}{range}"
ENTRIES = " ({entries})"
RANGE = " [{low} à {high}]"
IN_FORCE = "  en vigueur : {values}"
VALUE = "{value}"
VALUE_STANDING = "{value} ({standing})"
ENTRY_VALUE = "{entry} = {value}"
SOURCES = "  sources : {sources}"
AGAINST = "  contre : {sources}"
SOURCE = "{cite}{doi} ({reading})"
DOI = ", doi:{doi}"
NOTE = "  note : {note}"
NOTHING = "Aucune affirmation du registre ne correspond à « {key} »."
TOO_MANY = ("{count} affirmations correspondent à « {key} » ; précise la clé. "
            "Les clés trouvées :")
