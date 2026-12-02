"""`knowledge-search --read`: the sections found, whole within bounds, each read once."""

from conftest import load_script

from redline.model.knowledge_search import Section

knowledge_search = load_script("knowledge-search")


def _found(path, heading, start, lines, level=2):
    section = Section(path, heading, level, start, tuple(lines))
    return ({"path": path, "line": start, "heading": heading, "score": 9,
             "excerpt": lines[0]}, section)


def test_a_section_inside_one_already_read_is_not_read_again():
    parent = _found("coaching/protocols.md", "Batterie", 8, ["## Batterie", "### Ordre", "x"])
    child = _found("coaching/protocols.md", "Ordre", 9, ["### Ordre", "x"], level=3)

    lines = knowledge_search._read([parent, child])

    assert lines == ["── coaching/protocols.md:8-10 | § Batterie", "## Batterie\n### Ordre\nx"]


def test_a_long_section_is_cut_and_says_where_it_goes_on(monkeypatch):
    monkeypatch.setattr(knowledge_search, "SECTION_CHARS", 35)
    long = _found("coaching/decisions.md", "Seuil", 100,
                  ["## Seuil", "une ligne assez longue", "encore une", "la fin"])

    lines = knowledge_search._read([long])

    assert lines[1] == "## Seuil\nune ligne assez longue"
    assert lines[2] == "… coupée ici ; la suite : lignes 102-103."


def test_sections_past_the_budget_are_only_spotted(monkeypatch):
    monkeypatch.setattr(knowledge_search, "READ_CHARS", 20)
    first = _found("coaching/a.md", "Un", 1, ["## Un", "x" * 30])
    second = _found("coaching/b.md", "Deux", 1, ["## Deux", "y"])

    lines = knowledge_search._read([first, second])

    assert lines[-2] == "Aussi trouvées, à lire seulement si utile :"
    assert lines[-1].startswith("coaching/b.md:1 | § Deux | score 9")


def test_a_passing_mention_is_listed_while_the_section_it_names_is_read():
    named = _found("coaching/protocols.md", "Batterie", 160, ["## Batterie", "trois questions"])
    mention = _found("coaching/protocols.md", "Réveil", 60, ["## Réveil", "voir la batterie"])
    named[0]["score"], mention[0]["score"] = 19, 9

    lines = knowledge_search._read([named, mention])

    assert lines[0] == "── coaching/protocols.md:160-161 | § Batterie"
    assert lines[-1].startswith("coaching/protocols.md:60 | § Réveil | score 9")


def test_a_subsection_past_the_cut_of_its_parent_is_still_read(monkeypatch):
    monkeypatch.setattr(knowledge_search, "SECTION_CHARS", 12)
    parent = _found("coaching/protocols.md", "Batterie", 8, ["## Batterie", "### Ordre", "x"])
    child = _found("coaching/protocols.md", "Ordre", 9, ["### Ordre", "x"], level=3)

    lines = knowledge_search._read([parent, child])

    assert lines[0] == "── coaching/protocols.md:8-10 | § Batterie"
    assert "── coaching/protocols.md:9-10 | § Ordre" in lines
