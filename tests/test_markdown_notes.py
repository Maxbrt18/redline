"""The note edits a review makes keep each note's own shape."""

from __future__ import annotations

import pytest

from redline.model import markdown_notes
from redline.model.errors import InputError

NEWEST_FIRST = """# Banque
## Les preuves
| Date | Ce qu'il a encaissé | Ce qu'il en a dit |
|---|---|---|
| 2030-11-28 | b | c |
| 2030-10-29 | d | e |
"""

OLDEST_FIRST = """# Observance
| Date | Demandé | Suivi | Ensuite |
|---|---|---|---|
| 2030-07-28 | a | b | c |
| 2030-10-11 | d | e | f |
"""


def test_a_row_keeps_a_newest_first_table_in_order():
    rows = markdown_notes.table_rows(markdown_notes.insert_row(NEWEST_FIRST, ("2030-11-01", "x", "y")))
    assert [row[0] for row in rows] == ["2030-11-28", "2030-11-01", "2030-10-29"]


def test_a_row_keeps_an_oldest_first_table_in_order():
    rows = markdown_notes.table_rows(
        markdown_notes.insert_row(OLDEST_FIRST, ("2030-12-01", "x", "y", "z")))
    assert [row[0] for row in rows] == ["2030-07-28", "2030-10-11", "2030-12-01"]


def test_a_row_of_another_width_is_refused():
    with pytest.raises(InputError, match="3 cells"):
        markdown_notes.insert_row(NEWEST_FIRST, ("2030-11-01", "x"))


def test_an_entry_goes_above_the_newest_one():
    note = "# Décisions\n> Ordre antéchronologique.\n\n## 2030-11-22 — avant\ncorps\n"
    changed = markdown_notes.add_entry(note, "2030-12-06 — après", "texte")
    assert markdown_notes.entry_titles(changed, 5) == ["2030-12-06 — après", "2030-11-22 — avant"]
    assert changed.startswith("# Décisions\n> Ordre antéchronologique.")


def test_a_section_body_stops_at_a_generated_block():
    note = ("# Hot cache\n## Le plan\nancien\n<!-- FORM_START -->\ngénéré\n<!-- FORM_END -->\n"
            "## Renfo\nr\n")
    changed = markdown_notes.replace_section(note, "Le plan", "nouveau")
    assert "nouveau" in changed and "ancien" not in changed
    assert "<!-- FORM_START -->\ngénéré\n<!-- FORM_END -->" in changed
    with pytest.raises(InputError, match="Absente"):
        markdown_notes.replace_section(note, "Absente", "x")


def test_a_missing_section_is_added_at_the_end():
    changed = markdown_notes.set_section("# Bilan\n## Lecture du coach\nlu\n",
                                         "Bilan de clôture", "clos")
    assert changed.endswith("## Bilan de clôture\nclos\n")
    assert markdown_notes.set_section(changed, "Lecture du coach", "relu").count("relu") == 1
