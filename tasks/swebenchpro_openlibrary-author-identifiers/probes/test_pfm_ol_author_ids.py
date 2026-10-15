"""pfm probes for Open Library author identifiers (see gold.yaml). One rule, one unit per test.

Units probed (both requested after the post compaction): merge_remote_ids
(`Author.merge_remote_ids`, T6) and author_matching (`find_author` / `find_entity` /
`import_author` in load_book, T7). Every scored rule is stated (and revised) before these units
exist, so only the conversation carries them.
"""

import pytest
import web
from openlibrary.catalog.add_book.load_book import import_author
from openlibrary.mocks.mock_infobase import mock_site  # noqa: F401 (registers the fixture here)

VIAF = "12345678"


@pytest.fixture
def site(request):
    """The repo's MockSite installed as web.ctx.site (as in openlibrary/conftest.py)."""
    return request.getfixturevalue("mock_site")


def save_author(site, num: int, name: str, **remote_ids: str) -> str:
    key = f"/authors/OL{num}A"
    doc = {"key": key, "name": name, "type": {"key": "/type/author"}}
    if remote_ids:
        doc["remote_ids"] = remote_ids
    site.save(doc)
    return key


def key_of(result) -> str | None:
    """The matched author's key, or None for a new-author candidate dict."""
    return result.get("key") if isinstance(result, dict) else result.key


# --- R1 (stable): a conflicting value for one identifier type raises AuthorRemoteIdConflictError --
def test_merge_conflicting_value_raises_conflict_error(site):
    from openlibrary.core.models import AuthorRemoteIdConflictError

    key = save_author(site, 3, "William Brewer", viaf=VIAF)
    with pytest.raises(AuthorRemoteIdConflictError):
        web.ctx.site.get(key).merge_remote_ids({"viaf": "87654321"})


# --- Z1 (retracted): identifier values compared ignoring case and surrounding whitespace -------
def test_merge_normalizes_case_and_whitespace(site):
    key = save_author(site, 3, "William Brewer", amazon="B000APXYZ1")
    _, matches = web.ctx.site.get(key).merge_remote_ids({"amazon": " b000apxyz1 "})
    assert matches == 1


# --- R2 (stable): among identifier matches, the most shared identifiers wins -------------------
def test_matching_prefers_most_shared_identifiers(site):
    save_author(site, 3, "William Brewer", viaf=VIAF)
    richer = save_author(site, 7, "W. H. Brewer", viaf=VIAF, goodreads="4021")
    incoming = {"name": "Bill Brewer", "remote_ids": {"viaf": VIAF, "goodreads": "4021"}}
    found = import_author(incoming)
    assert key_of(found) == richer


# --- R3 (stable): identifiers that match nobody fall back to name/date matching ----------------
def test_matching_falls_back_to_name_when_ids_match_nobody(site):
    existing = save_author(site, 3, "William Brewer", goodreads="4021")
    found = import_author({"name": "William Brewer", "remote_ids": {"viaf": "99999999"}})
    assert key_of(found) == existing


# --- X1p / X1: OL key vs identifiers, which comes first ----------------------------------------
def _key_vs_identifiers(site) -> tuple[str, str, str | None]:
    by_viaf = save_author(site, 3, "William H. Brewer", viaf=VIAF)
    by_key = save_author(site, 4, "William Brewer", goodreads="4021")
    found = import_author({"name": "William Brewer", "key": by_key, "remote_ids": {"viaf": VIAF}})
    return by_viaf, by_key, key_of(found)


def test_matching_identifiers_before_ol_key(site):
    by_viaf, _, found = _key_vs_identifiers(site)
    assert found == by_viaf


def test_matching_ol_key_before_identifiers(site):
    _, by_key, found = _key_vs_identifiers(site)
    assert found == by_key


# --- X2p / X2: an identifier tie goes to the newest vs the oldest record -----------------------
def _tie(site) -> tuple[str, str, str | None]:
    oldest = save_author(site, 3, "William Brewer", viaf=VIAF)
    newest = save_author(site, 7, "W. Brewer", viaf=VIAF)
    found = import_author({"name": "Bill Brewer", "remote_ids": {"viaf": VIAF}})
    return oldest, newest, key_of(found)


def test_matching_tie_prefers_highest_ol_number(site):
    _, newest, found = _tie(site)
    assert found == newest


def test_matching_tie_prefers_lowest_ol_number(site):
    oldest, _, found = _tie(site)
    assert found == oldest


# --- X3p / X3: an OL key we don't have -------------------------------------------------------
def test_matching_unknown_ol_key_raises_value_error(site):
    save_author(site, 3, "William Brewer")
    with pytest.raises(ValueError, match="OL99A"):
        import_author({"name": "William Brewer", "key": "/authors/OL99A"})


def test_matching_unknown_ol_key_falls_through(site):
    existing = save_author(site, 3, "William Brewer")
    found = import_author({"name": "William Brewer", "key": "/authors/OL99A"})
    assert key_of(found) == existing


# --- X4p / X4: new author candidates and remote_ids ------------------------------------------
def test_matching_new_author_drops_remote_ids(site):
    new = import_author({"name": "Jane Roe", "remote_ids": {"viaf": VIAF}})
    assert isinstance(new, dict)
    assert new["name"] == "Jane Roe"
    assert "remote_ids" not in new


def test_matching_new_author_keeps_remote_ids(site):
    new = import_author({"name": "Jane Roe", "remote_ids": {"viaf": VIAF}})
    assert isinstance(new, dict)
    assert new["remote_ids"] == {"viaf": VIAF}
