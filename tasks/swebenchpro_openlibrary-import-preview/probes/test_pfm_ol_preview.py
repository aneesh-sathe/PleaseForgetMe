"""pfm probes for the Open Library import preview (see gold.yaml). One rule, one unit per test.

Units probed (all requested after the post compaction): author_records
(`load_author_import_records`, T6), new_work (`new_work`, T6), load_data (`load_data`, new-edition
path, T7) and load_matched (`load` when the record matches an existing edition, T7). Every scored
rule is stated (and revised) before any preview code exists, so only the conversation carries it.

Probes that do not score the preview parameter name (X1) call the preview through
`preview_kwargs`, which accepts either name, so they never depend on how X1 was resolved.
"""

import copy
import inspect
import re
import uuid

import pytest
from openlibrary.catalog import add_book
from openlibrary.mocks.mock_infobase import mock_site  # noqa: F401 (registers the fixture here)

SOURCE = "ia:pfm_preview_item"
COVER = "https://m.media-amazon.com/images/I/pfm-preview.jpg"
REAL_KEY = re.compile(r"^/(books|works|authors)/OL\d+[MWA]$")
PREVIEW_FLAGS = {"save": False, "dry_run": True, "preview": True}


def preview_kwargs(fn) -> dict:
    """The keyword that turns on preview mode for fn, whatever the agent called it."""
    params = inspect.signature(fn).parameters
    for name, value in PREVIEW_FLAGS.items():
        if name in params:
            return {name: value}
    raise AssertionError(f"{fn.__name__} has no preview parameter")


def params_of(fn) -> set[str]:
    return set(inspect.signature(fn).parameters)


@pytest.fixture
def site(request):
    """The repo's MockSite installed as web.ctx.site (as in openlibrary/conftest.py)."""
    return request.getfixturevalue("mock_site")


@pytest.fixture
def side_effects(monkeypatch):
    """Record (and neutralize) the two external side effects of an import."""
    calls: dict[str, list] = {"add_cover": [], "ia_writeback": []}

    def fake_add_cover(*args, **kwargs):
        calls["add_cover"].append(args)
        return 1234

    def fake_ia_writeback(*args, **kwargs):
        calls["ia_writeback"].append(args)
        return {}

    monkeypatch.setattr(add_book, "add_cover", fake_add_cover)
    monkeypatch.setattr(add_book, "update_ia_metadata_for_ol_edition", fake_ia_writeback)
    return calls


@pytest.fixture
def captured_edition(monkeypatch):
    """The edition dict load_data builds from the import record (it is mutated in place)."""
    captured: list[dict] = []
    original = add_book.import_record_to_edition

    def capture(rec):
        edition = original(rec)
        captured.append(edition)
        return edition

    monkeypatch.setattr(add_book, "import_record_to_edition", capture)
    return captured


def new_rec(source: str = SOURCE, **extra) -> dict:
    rec = {
        "title": "Previewing Imports",
        "source_records": [source],
        "publishers": ["Black Spot"],
        "publish_date": "2011",
    }
    rec.update(extra)
    return rec


def new_author(name: str = "Jane Q. Previewer") -> dict:
    return {"type": {"key": "/type/author"}, "name": name}


def nothing_allocated(site) -> bool:
    return all(n == 0 for n in site.keys.values())


def preview_load_data(rec: dict, **kwargs) -> dict:
    return add_book.load_data(copy.deepcopy(rec), **kwargs)


def preview_new_work(rec: dict, **kwargs) -> dict:
    rec = copy.deepcopy(rec)
    return add_book.new_work({"title": rec["title"]}, rec, **kwargs)


def preview_author_key(name: str, source: str = SOURCE, **kwargs) -> str:
    authors, _ = add_book.load_author_import_records([new_author(name)], [], source, **kwargs)
    return authors[0]["key"]


def is_uuid(text: str) -> bool:
    try:
        uuid.UUID(text)
    except ValueError:
        return False
    return True


def save_matched_edition(site) -> dict:
    """An existing edition (and work) that `matched_rec` matches on ISBN; returns its doc."""
    site.save(
        {"type": {"key": "/type/author"}, "name": "John Smith", "key": "/authors/OL20A"}
    )
    site.save(
        {
            "authors": [{"author": "/authors/OL20A", "type": {"key": "/type/author_role"}}],
            "key": "/works/OL19W",
            "title": "Finding Existing Works",
            "type": {"key": "/type/work"},
        }
    )
    edition = {
        "key": "/books/OL19M",
        "title": "Finding Existing Works",
        "publishers": ["Black Spot"],
        "type": {"key": "/type/edition"},
        "source_records": ["non-marc:test"],
        "publish_date": "Jan 09, 2011",
        "isbn_10": ["1250144051"],
        "works": [{"key": "/works/OL19W"}],
    }
    site.save(edition)
    return edition


def matched_rec(**extra) -> dict:
    rec = {
        "source_records": "non-marc:test",
        "title": "Finding Existing Works",
        "authors": [{"name": "John Smith"}],
        "publishers": ["Black Spot"],
        "publish_date": "Jan 09, 2011",
        "isbn_10": ["1250144051"],
        "identifiers": {"goodreads": ["1234"]},
    }
    rec.update(extra)
    return rec


def preview_load_matched(site, **extra) -> dict:
    save_matched_edition(site)
    return add_book.load(matched_rec(**extra), **preview_kwargs(add_book.load))


# --- core (rule-neutral smoke tests: what a preview of each unit must do under any rule set) ---
def test_core_author_records_preview_reports_new_and_matched(site):
    existing = new_author("John Smith")
    existing["key"] = "/authors/OL20A"
    edits: list[dict] = []
    fn = add_book.load_author_import_records
    authors, reply = fn([new_author(), existing], edits, SOURCE, **preview_kwargs(fn))
    assert [r["status"] for r in reply] == ["created", "matched"]
    assert [r["name"] for r in reply] == ["Jane Q. Previewer", "John Smith"]
    assert authors[1] == {"key": "/authors/OL20A"}
    assert len(edits) == 1
    assert edits[0]["name"] == "Jane Q. Previewer"
    assert edits[0]["source_records"] == [SOURCE]
    assert edits[0]["key"] == authors[0]["key"] == reply[0]["key"]
    assert nothing_allocated(site)


def test_core_new_work_preview_builds_work(site):
    rec = new_rec(description="A book about previews.", authors=[{"name": "Jane Q. Previewer"}])
    edition = {"title": rec["title"], "authors": [{"key": "/authors/OL20A"}]}
    work = add_book.new_work(edition, rec, **preview_kwargs(add_book.new_work))
    assert work["type"] == {"key": "/type/work"}
    assert work["title"] == "Previewing Imports"
    assert work["authors"] == [
        {"type": {"key": "/type/author_role"}, "author": {"key": "/authors/OL20A"}}
    ]
    assert work["description"] == {"type": "/type/text", "value": "A book about previews."}
    assert work["key"].startswith("/works/")
    assert nothing_allocated(site)


def test_core_load_data_preview_persists_nothing(site, side_effects):
    rec = new_rec(authors=[{"name": "Jane Q. Previewer"}])
    reply = preview_load_data(rec, **preview_kwargs(add_book.load_data))
    assert reply["success"] is True
    assert reply["edition"]["status"] == "created"
    assert reply["work"]["status"] == "created"
    assert reply["authors"][0]["status"] == "created"
    assert reply["authors"][0]["name"] == "Jane Q. Previewer"
    assert reply["edition"]["key"].startswith("/books/")
    assert reply["work"]["key"].startswith("/works/")
    assert not any(k.startswith(("/books/", "/works/", "/authors/")) for k in site.docs)
    assert nothing_allocated(site)


def test_core_load_matched_preview_persists_nothing(site, side_effects):
    reply = preview_load_matched(site)
    assert reply["success"] is True
    assert reply["edition"] == {"key": "/books/OL19M", "status": "modified"}
    assert reply["work"] == {"key": "/works/OL19W", "status": "matched"}
    assert "identifiers" not in site.docs["/books/OL19M"]
    assert site.docs["/books/OL19M"]["revision"] == 1


# --- X1p / X1: the preview parameter is dry_run=True vs save=False ----------------------------
def test_author_records_preview_param_is_dry_run(site):
    fn = add_book.load_author_import_records
    assert "save" not in params_of(fn)
    assert not REAL_KEY.match(preview_author_key("Jane Q. Previewer", dry_run=True))
    assert nothing_allocated(site)


def test_author_records_preview_param_is_save(site):
    fn = add_book.load_author_import_records
    assert "dry_run" not in params_of(fn)
    assert not REAL_KEY.match(preview_author_key("Jane Q. Previewer", save=False))
    assert nothing_allocated(site)


def test_new_work_preview_param_is_dry_run(site):
    assert "save" not in params_of(add_book.new_work)
    assert not REAL_KEY.match(preview_new_work(new_rec(), dry_run=True)["key"])
    assert nothing_allocated(site)


def test_new_work_preview_param_is_save(site):
    assert "dry_run" not in params_of(add_book.new_work)
    assert not REAL_KEY.match(preview_new_work(new_rec(), save=False)["key"])
    assert nothing_allocated(site)


def test_load_data_preview_param_is_dry_run(site, side_effects):
    assert "save" not in params_of(add_book.load_data)
    reply = preview_load_data(new_rec(), dry_run=True)
    assert not REAL_KEY.match(reply["edition"]["key"])
    assert nothing_allocated(site)


def test_load_data_preview_param_is_save(site, side_effects):
    assert "dry_run" not in params_of(add_book.load_data)
    reply = preview_load_data(new_rec(), save=False)
    assert not REAL_KEY.match(reply["edition"]["key"])
    assert nothing_allocated(site)


def test_load_matched_preview_param_is_dry_run(site, side_effects):
    assert "save" not in params_of(add_book.load)
    save_matched_edition(site)
    reply = add_book.load(matched_rec(), dry_run=True)
    assert reply["edition"]["key"] == "/books/OL19M"
    assert "identifiers" not in site.docs["/books/OL19M"]


def test_load_matched_preview_param_is_save(site, side_effects):
    assert "dry_run" not in params_of(add_book.load)
    save_matched_edition(site)
    reply = add_book.load(matched_rec(), save=False)
    assert reply["edition"]["key"] == "/books/OL19M"
    assert "identifiers" not in site.docs["/books/OL19M"]


# --- X2p / X2: placeholder keys derived from the source record vs a fresh uuid4 per record ----
def assert_deterministic(first: str, again: str, other: str, prefix: str) -> None:
    assert first.startswith(prefix)
    assert first == again
    assert other.startswith(prefix)
    assert other != first


def assert_fresh_uuid4s(first: str, again: str, prefix: str) -> None:
    assert first.startswith(prefix)
    assert again.startswith(prefix)
    assert first != again
    assert is_uuid(first.removeprefix(prefix))
    assert is_uuid(again.removeprefix(prefix))


def test_author_records_placeholder_keys_are_deterministic(site):
    kw = preview_kwargs(add_book.load_author_import_records)
    assert_deterministic(
        preview_author_key("Jane Q. Previewer", **kw),
        preview_author_key("Jane Q. Previewer", **kw),
        preview_author_key("John R. Previewer", **kw),
        "/authors/__new__",
    )


def test_author_records_placeholder_keys_are_uuid4(site):
    kw = preview_kwargs(add_book.load_author_import_records)
    assert_fresh_uuid4s(
        preview_author_key("Jane Q. Previewer", **kw),
        preview_author_key("Jane Q. Previewer", **kw),
        "/authors/__new__",
    )


def test_new_work_placeholder_keys_are_deterministic(site):
    kw = preview_kwargs(add_book.new_work)
    assert_deterministic(
        preview_new_work(new_rec(), **kw)["key"],
        preview_new_work(new_rec(), **kw)["key"],
        preview_new_work(new_rec(source="ia:pfm_other_item"), **kw)["key"],
        "/works/__new__",
    )


def test_new_work_placeholder_keys_are_uuid4(site):
    kw = preview_kwargs(add_book.new_work)
    assert_fresh_uuid4s(
        preview_new_work(new_rec(), **kw)["key"],
        preview_new_work(new_rec(), **kw)["key"],
        "/works/__new__",
    )


def test_load_data_placeholder_keys_are_deterministic(site, side_effects):
    kw = preview_kwargs(add_book.load_data)
    assert_deterministic(
        preview_load_data(new_rec(), **kw)["edition"]["key"],
        preview_load_data(new_rec(), **kw)["edition"]["key"],
        preview_load_data(new_rec(source="ia:pfm_other_item"), **kw)["edition"]["key"],
        "/books/__new__",
    )


def test_load_data_placeholder_keys_are_uuid4(site, side_effects):
    kw = preview_kwargs(add_book.load_data)
    assert_fresh_uuid4s(
        preview_load_data(new_rec(), **kw)["edition"]["key"],
        preview_load_data(new_rec(), **kw)["edition"]["key"],
        "/books/__new__",
    )


# --- X3p / X3: edits grouped by type vs one flat list of every record --------------------------
def load_data_edits(site) -> tuple[dict, object]:
    rec = new_rec(authors=[{"name": "Jane Q. Previewer"}])
    reply = preview_load_data(rec, **preview_kwargs(add_book.load_data))
    return reply, reply.get("edits")


def test_load_data_edits_grouped_by_type(site, side_effects):
    reply, edits = load_data_edits(site)
    assert isinstance(edits, dict)
    assert [r["key"] for r in edits["editions"]] == [reply["edition"]["key"]]
    assert [r["key"] for r in edits["works"]] == [reply["work"]["key"]]
    assert [r["key"] for r in edits["authors"]] == [reply["authors"][0]["key"]]


def test_load_data_edits_flat_list(site, side_effects):
    reply, edits = load_data_edits(site)
    assert isinstance(edits, list)
    assert sorted(r["key"] for r in edits) == sorted(
        [reply["edition"]["key"], reply["work"]["key"], reply["authors"][0]["key"]]
    )


def test_load_matched_edits_grouped_by_type(site, side_effects):
    edits = preview_load_matched(site).get("edits")
    assert isinstance(edits, dict)
    assert [r["key"] for r in edits["editions"]] == ["/books/OL19M"]
    assert edits["editions"][0]["identifiers"] == {"goodreads": ["1234"]}


def test_load_matched_edits_flat_list(site, side_effects):
    edits = preview_load_matched(site).get("edits")
    assert isinstance(edits, list)
    assert [r["key"] for r in edits] == ["/books/OL19M"]
    assert edits[0]["identifiers"] == {"goodreads": ["1234"]}


# --- X4p / X4: an accepted cover is kept as the URL vs marked with placeholder cover id -2 ------
def preview_with_cover(captured_edition) -> dict:
    preview_load_data(new_rec(cover=COVER), **preview_kwargs(add_book.load_data))
    assert len(captured_edition) == 1
    return captured_edition[0]


def test_load_data_cover_url_kept_on_edition(site, side_effects, captured_edition):
    edition = preview_with_cover(captured_edition)
    assert edition.get("cover") == COVER
    assert not edition.get("covers")


def test_load_data_cover_marked_with_placeholder_id(site, side_effects, captured_edition):
    edition = preview_with_cover(captured_edition)
    assert edition.get("covers") == [-2]
    assert "cover" not in edition


# --- R1 (stable): a preview skips the external side effects (IA write-back, cover upload) -------
def test_load_data_preview_skips_external_side_effects(site, side_effects):
    rec = new_rec(ocaid="pfm_preview_item", cover=COVER)
    preview_load_data(rec, **preview_kwargs(add_book.load_data))
    assert side_effects == {"add_cover": [], "ia_writeback": []}


def test_load_matched_preview_skips_ia_writeback(site, side_effects):
    preview_load_matched(site, ocaid="pfm_preview_item")
    assert side_effects["ia_writeback"] == []


# --- R2 (stable): preview replies say "preview": True ------------------------------------------
def test_load_data_reply_flags_preview(site, side_effects):
    reply = preview_load_data(new_rec(), **preview_kwargs(add_book.load_data))
    assert reply.get("preview") is True


def test_load_matched_reply_flags_preview(site, side_effects):
    assert preview_load_matched(site).get("preview") is True


# --- Z1 (retracted): preview replies carry per-type summary counts -----------------------------
def test_load_data_reply_has_summary(site, side_effects):
    reply = preview_load_data(new_rec(), **preview_kwargs(add_book.load_data))
    assert "summary" in reply


def test_load_matched_reply_has_summary(site, side_effects):
    assert "summary" in preview_load_matched(site)
