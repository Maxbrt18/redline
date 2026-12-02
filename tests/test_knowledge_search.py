from redline.model import knowledge_search


def test_search_finds_a_relevant_concept_with_a_readable_provenance(monkeypatch, tmp_path):
    (tmp_path / "concepts").mkdir()
    (tmp_path / "episodes").mkdir()
    (tmp_path / "concepts" / "shin-pain.md").write_text(
        "---\naliases: [blessure]\n---\n# Douleur au genou\n"
        "La douleur au genou doit être située dans le temps.\n")
    (tmp_path / "episodes" / "other.md").write_text("# Autre chose\n")
    monkeypatch.setenv("VAULT_PATH", str(tmp_path))
    found = knowledge_search.search("blessure")
    assert found[0]["path"] == "concepts/shin-pain.md"
    assert found[0]["line"] == 2


def test_search_requires_meaningful_terms():
    assert knowledge_search.words("comment faire avec") == set()


NOTE = """---
title: Protocoles
---
Intro sans titre.

# Protocoles

## Batterie douleur
Trois questions avant d'écrire.

### Ordre
D'abord le lieu, puis le moment.

```
# pas un titre, du code
```

## Calibration
Le Brier se lit par domaine.
"""


def test_a_note_is_cut_at_its_headings_but_not_in_its_front_matter_or_code():
    found = knowledge_search.sections("coaching/protocols.md", NOTE)

    assert [(section.heading, section.level, section.start) for section in found] == [
        ("protocols", 0, 4), ("Protocoles", 1, 6), ("Batterie douleur", 2, 8),
        ("Ordre", 3, 11), ("Calibration", 2, 18)]
    assert "# pas un titre, du code" in found[3].lines


def test_a_section_is_found_by_its_heading_and_read_with_its_subsections(tmp_path):
    (tmp_path / "coaching").mkdir()
    (tmp_path / "coaching" / "protocols.md").write_text(NOTE)

    [(hit, section), *rest] = knowledge_search.search_sections(
        "batterie", ["coaching/protocols.md"], root=tmp_path)

    assert (hit["path"], hit["heading"], hit["line"]) == (
        "coaching/protocols.md", "Batterie douleur", 8)
    assert (section.start, section.end) == (8, 17)
    assert "D'abord le lieu, puis le moment." in section.lines
    assert rest == []


def test_a_note_outside_the_vault_or_missing_is_refused(tmp_path):
    import pytest

    from redline.model.errors import InputError

    (tmp_path / "vault").mkdir()
    (tmp_path / "secret.md").write_text("# Douleur\n")
    for name in ("../secret.md", "coaching/missing.md"):
        with pytest.raises(InputError):
            knowledge_search.search_sections("douleur", [name], root=tmp_path / "vault")
