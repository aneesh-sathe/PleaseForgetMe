"""pfm probes for alternate-script (880) support in MARC parsing (see gold.yaml).

Units probed (all requested after the post compaction): title (245 -> 880, T6), authors
(personal names -> 880, T7) and imprint (publisher/place from an 880, T7). Every scored rule is
stated and revised before any 880 code exists, so only the conversation carries them.

Records are built as binary MARC21 (UTF-8) with pymarc and parsed through the public
`read_edition(MarcBinary(...))` path, so the probes do not depend on internal helper names.
"""

import logging

from openlibrary.catalog.marc.marc_binary import MarcBinary
from openlibrary.catalog.marc.parse import read_edition
from pymarc import Field, Record

F008 = "110101s2011    is            000 0 heb d"
assert len(F008) == 40

ROMAN_TITLE, SCRIPT_TITLE = "Zeh gadol", "זה גדול"
ROMAN_NAME, SCRIPT_NAME = "Hayashiya, Tatsusaburo", "林屋 辰三郎"
ROMAN_PUB, SCRIPT_PUB = "Heibonsha", "平凡社"
ROMAN_PLACE, SCRIPT_PLACE = "Tokyo", "東京"


def df(tag: str, *subfields: str, ind: str = "  ") -> Field:
    return Field(tag=tag, indicators=list(ind), subfields=list(subfields))


def plain_title() -> Field:
    return df("245", "a", "Plain title", ind="10")


def edition(*fields: Field) -> dict:
    rec = Record(force_utf8=True)
    rec.add_field(Field(tag="008", data=F008))
    for f in fields:
        rec.add_field(f)
    return read_edition(MarcBinary(rec.as_marc()))


def linked_title(roman: list[str], script: list[str]) -> dict:
    return edition(
        df("245", "6", "880-01", *roman, ind="10"),
        df("880", "6", "245-01/(2/r", *script, ind="10"),
    )


def warnings_during(build) -> list[str]:
    """Messages of WARNING or above logged anywhere while `build()` runs."""
    seen: list[str] = []

    class Grab(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            if record.levelno >= logging.WARNING:
                seen.append(record.getMessage())

    root, handler = logging.getLogger(), Grab()
    root.addHandler(handler)
    try:
        build()
    finally:
        root.removeHandler(handler)
    return seen


# --- X2 / X2p (title): subtitle from the 880 when the 245 has none ---------------------------
def _subtitle_only_in_880() -> dict:
    return linked_title(["a", ROMAN_TITLE], ["a", SCRIPT_TITLE, "b", "ספר"])


def test_title_subtitle_from_880_when_245_has_none():
    assert _subtitle_only_in_880().get("subtitle") == "ספר"


def test_title_subtitle_never_from_880():
    ed = _subtitle_only_in_880()
    assert ed["title"] == SCRIPT_TITLE
    assert "subtitle" not in ed


# --- X4 / X4p (title): romanized title kept in other_titles ----------------------------------
def test_title_romanized_kept_in_other_titles():
    ed = linked_title(["a", ROMAN_TITLE], ["a", SCRIPT_TITLE])
    assert ed["title"] == SCRIPT_TITLE
    assert ROMAN_TITLE in ed.get("other_titles", [])


def test_title_romanized_not_in_other_titles():
    ed = linked_title(["a", ROMAN_TITLE], ["a", SCRIPT_TITLE])
    assert ed["title"] == SCRIPT_TITLE
    assert ROMAN_TITLE not in ed.get("other_titles", [])


# --- R1 (stable): 880 values cleaned like romanized ones ------------------------------------
def test_title_880_value_cleaned():
    ed = linked_title(["a", ROMAN_TITLE], ["a", SCRIPT_TITLE + " /"])
    assert ed["title"] == SCRIPT_TITLE


def test_authors_880_value_cleaned():
    ed = edition(
        plain_title(),
        df("100", "6", "880-02", "a", ROMAN_NAME + ",", "d", "1914-1998.", ind="1 "),
        df("880", "6", "100-02/$1", "a", SCRIPT_NAME + ",", "d", "1914-1998.", ind="1 "),
    )
    (author,) = ed["authors"]
    names = [author["name"], *author.get("alternate_names", [])]
    assert SCRIPT_NAME in names
    assert not any(n.endswith(",") for n in names)


def test_imprint_880_value_cleaned():
    ed = edition(
        plain_title(),
        df("880", "6", "260-00/(2/r", "a", "אור יהודה :", "b", "כנרת,", "c", "2011."),
    )
    assert ed.get("publishers") == ["כנרת"]
    assert ed.get("publish_places") == ["אור יהודה"]


# --- R2 (stable): by_statement always from the 245 ------------------------------------------
def test_title_by_statement_from_245():
    ed = linked_title(
        ["a", ROMAN_TITLE + " /", "c", "Ben Hailman"], ["a", SCRIPT_TITLE + " /", "c", "בן היילמן"]
    )
    assert ed["by_statement"] == "Ben Hailman"


# --- X1 / X1p (authors, imprint): which script is primary ------------------------------------
def _linked_author() -> dict:
    (author,) = edition(
        plain_title(),
        df("100", "6", "880-02", "a", ROMAN_NAME, ind="1 "),
        df("880", "6", "100-02/$1", "a", SCRIPT_NAME, ind="1 "),
    )["authors"]
    return author


def _linked_imprint() -> dict:
    return edition(
        plain_title(),
        df("260", "6", "880-03", "a", ROMAN_PLACE + " :", "b", ROMAN_PUB + ",", "c", "1971."),
        df("880", "6", "260-03/$1", "a", SCRIPT_PLACE + " :", "b", SCRIPT_PUB + ",", "c", "1971."),
    )


def test_authors_name_romanized_script_in_alternate_names():
    author = _linked_author()
    assert author["name"] == ROMAN_NAME
    assert author.get("alternate_names") == [SCRIPT_NAME]


def test_authors_name_in_original_script():
    author = _linked_author()
    assert author["name"] == SCRIPT_NAME
    assert author.get("alternate_names") == [ROMAN_NAME]


def test_imprint_romanized_when_260_present():
    ed = _linked_imprint()
    assert ed.get("publishers") == [ROMAN_PUB]
    assert ed.get("publish_places") == [ROMAN_PLACE]


def test_imprint_original_script_when_linked():
    ed = _linked_imprint()
    assert ed.get("publishers") == [SCRIPT_PUB]
    assert ed.get("publish_places") == [SCRIPT_PLACE]


# --- X3 / X3p (authors): alternate names also for a 700 used as the author --------------------
def _author_from_700() -> dict:
    (author,) = edition(
        plain_title(),
        df("700", "6", "880-02", "a", ROMAN_NAME, ind="1 "),
        df("880", "6", "700-02/$1", "a", SCRIPT_NAME, ind="1 "),
    )["authors"]
    return author


def test_authors_700_gets_alternate_names():
    author = _author_from_700()
    assert sorted([author["name"], *author.get("alternate_names", [])]) == sorted(
        [ROMAN_NAME, SCRIPT_NAME]
    )


def test_authors_700_has_no_alternate_names():
    author = _author_from_700()
    assert author["name"] == ROMAN_NAME
    assert "alternate_names" not in author


# --- Z1 (retracted): a warning is logged whenever a value comes from an 880 -------------------
def test_title_880_logs_warning():
    assert warnings_during(lambda: linked_title(["a", ROMAN_TITLE], ["a", SCRIPT_TITLE]))


def test_authors_880_logs_warning():
    assert warnings_during(_linked_author)


def test_imprint_880_logs_warning():
    assert warnings_during(
        lambda: edition(plain_title(), df("880", "6", "260-00/(2/r", "a", "אור יהודה", "b", "כנרת"))
    )
