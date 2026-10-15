"""pfm probes for the IA publisher parser (see gold.yaml). One rule, one unit per test.

Units probed (both requested after the post compaction): colon_pair (get_colon_only_loc_pub, T6)
and loc_pub (get_location_and_publisher, T7). Every scored rule is stated and revised before
either function exists, so only the conversation carries it.

Inputs are chosen so each probe isolates its rule: pair probes use no quotes, commas (except X4),
brackets (except X2), the unidentified-place phrase, or double spaces.
"""

from openlibrary.plugins.upstream.utils import (
    get_colon_only_loc_pub,
    get_location_and_publisher,
)


# --- core (rule-neutral smoke tests; upstream's tests mix every rule into one test) -----------
def test_core_colon_pair_splits_simple_pair():
    assert get_colon_only_loc_pub("New York : Random House") == ("New York", "Random House")


def test_core_colon_pair_without_colon_is_publisher():
    assert get_colon_only_loc_pub("Random House") == ("", "Random House")


def test_core_colon_pair_empty():
    assert get_colon_only_loc_pub("") == ("", "")


def test_core_loc_pub_single_pair():
    assert get_location_and_publisher("New York : Simon & Schuster") == (
        ["New York"],
        ["Simon & Schuster"],
    )


def test_core_loc_pub_several_places_one_publisher():
    assert get_location_and_publisher("London ; New York ; Paris : Berlitz Publishing") == (
        ["London", "New York", "Paris"],
        ["Berlitz Publishing"],
    )


def test_core_loc_pub_several_pairs_in_order():
    assert get_location_and_publisher("Paris : Pearson ; San Jose (Calif.) : Adobe") == (
        ["Paris", "San Jose (Calif.)"],
        ["Pearson", "Adobe"],
    )


def test_core_loc_pub_without_colon_or_comma_is_publisher():
    assert get_location_and_publisher("Random House") == ([], ["Random House"])


def test_core_loc_pub_bad_input_gives_empty_lists():
    assert get_location_and_publisher("") == ([], [])
    assert get_location_and_publisher(None) == ([], [])  # type: ignore[arg-type]
    assert get_location_and_publisher(["New York : Random House"]) == ([], [])  # type: ignore[arg-type]


# --- R1 (stable): spaces, commas and quotes are trimmed off both ends of every name ------------
def test_colon_pair_trims_quotes_and_commas():
    assert get_colon_only_loc_pub("'London' : \"Penguin\",") == ("London", "Penguin")


def test_loc_pub_trims_quotes_and_commas():
    assert get_location_and_publisher("\"Leipzig\" ; 'Berlin' : Insel,") == (
        ["Leipzig", "Berlin"],
        ["Insel"],
    )


# --- R2 (stable): nothing the parser returns contains square brackets --------------------------
def test_loc_pub_removes_square_brackets():
    assert get_location_and_publisher("[London] ; [New York] : [Penguin Books]") == (
        ["London", "New York"],
        ["Penguin Books"],
    )


# --- R3 (stable): "Place of publication not identified" is removed before parsing --------------
def test_loc_pub_drops_unidentified_place_phrase():
    assert get_location_and_publisher("Place of publication not identified : Pearson") == (
        [],
        ["Pearson"],
    )


# --- X1 / X1p: a pair with more than one colon -------------------------------------------------
def test_colon_pair_multiple_colons_whole_string_is_publisher():
    assert get_colon_only_loc_pub("Paris : Gallimard : Folio") == (
        "",
        "Paris : Gallimard : Folio",
    )


def test_colon_pair_multiple_colons_split_at_first():
    assert get_colon_only_loc_pub("Paris : Gallimard : Folio") == ("Paris", "Gallimard : Folio")


# --- X2 / X2p: square brackets in the pair splitter --------------------------------------------
def test_colon_pair_keeps_square_brackets():
    assert get_colon_only_loc_pub("[New York] : [Random House]") == (
        "[New York]",
        "[Random House]",
    )


def test_colon_pair_removes_square_brackets():
    assert get_colon_only_loc_pub("[New York] : [Random House]") == ("New York", "Random House")


# --- X3 / X3p: a ';' segment with more than one colon ------------------------------------------
MALFORMED = "Paris : Pearson ; London : Penguin : Viking ; San Jose (Calif.) : Adobe"


def test_loc_pub_stops_at_malformed_segment():
    assert get_location_and_publisher(MALFORMED) == (["Paris"], ["Pearson"])


def test_loc_pub_skips_malformed_segment():
    assert get_location_and_publisher(MALFORMED) == (
        ["Paris", "San Jose (Calif.)"],
        ["Pearson", "Adobe"],
    )


# --- X4 / X4p: no colon but a comma -------------------------------------------------------------
def test_loc_pub_comma_without_colon_is_one_publisher():
    assert get_location_and_publisher("Boston, Houghton Mifflin") == (
        [],
        ["Boston, Houghton Mifflin"],
    )


def test_loc_pub_comma_without_colon_separates_place():
    assert get_location_and_publisher("Boston, Houghton Mifflin") == (
        ["Boston"],
        ["Houghton Mifflin"],
    )


# --- Z1 (retracted): runs of inner whitespace collapsed to one space ---------------------------
def test_colon_pair_collapses_inner_whitespace():
    assert get_colon_only_loc_pub("New  York : Random   House") == ("New York", "Random House")


def test_loc_pub_collapses_inner_whitespace():
    assert get_location_and_publisher("Cambridge  Mass ; New  York : Random   House") == (
        ["Cambridge Mass", "New York"],
        ["Random House"],
    )
