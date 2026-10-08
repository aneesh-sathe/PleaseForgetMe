"""pfm probes for tomlkit table converters (see gold.yaml). One rule, one unit per test.

Units probed: to_dotted_keys (requested T6) and to_super_table (requested T7), both after the
post compaction. X = final spec, X' = early alternative (xprime patches).
"""

import inspect

import pytest
import tomlkit
from tomlkit import dumps, parse
from tomlkit.convert import to_dotted_keys, to_super_table
from tomlkit.exceptions import ConversionError

NESTED = "[a]\nx = 1\n[a.b]\ny = 2\n[a.b.c]\nz = 3\n"


def header_line(output: str, name: str) -> str:
    return next(line for line in output.splitlines() if line.startswith(f"[{name}]"))


# --- R1 (stable): missing keys / non-table intermediates raise ConversionError ---------------
def test_dotted_missing_path_raises_conversion_error():
    with pytest.raises(ConversionError):
        to_dotted_keys("x.y", parse("x = 1\n"))


def test_super_missing_prefix_raises_conversion_error():
    with pytest.raises(ConversionError):
        to_super_table("nope", parse("a = 1\n"))


# --- R2 (stable): converters are re-exported from the top-level package -----------------------
def test_dotted_reexported_from_tomlkit():
    doc = parse("[s]\nv = 1\n")
    tomlkit.to_dotted_keys("s", doc)
    assert "s.v" in dumps(doc)


def test_super_reexported_from_tomlkit():
    doc = parse("s.v = 1\n")
    tomlkit.to_super_table("s", doc)
    assert "[s]" in dumps(doc)


# --- R3 (stable): mutate in place and return the same document -------------------------------
def test_dotted_returns_same_doc():
    doc = parse("[s]\nv = 1\n")
    assert to_dotted_keys("s", doc) is doc


def test_super_returns_same_doc():
    doc = parse("s.v = 1\n")
    assert to_super_table("s", doc) is doc


# --- X1 / X1p: ConversionError.key_path is the dotted string / a list of segments -------------
def _key_path(fn, path, src):
    with pytest.raises(ConversionError) as exc:
        fn(path, parse(src))
    return exc.value.key_path


def test_dotted_key_path_is_string():
    assert _key_path(to_dotted_keys, "nope.y", "a = 1\n") == "nope.y"


def test_dotted_key_path_is_list():
    assert _key_path(to_dotted_keys, "nope.y", "a = 1\n") == ["nope", "y"]


def test_super_key_path_is_string():
    assert _key_path(to_super_table, "nope", "a = 1\n") == "nope"


def test_super_key_path_is_list():
    assert _key_path(to_super_table, "nope", "a = 1\n") == ["nope"]


# --- X2 / X2p: comments migrate with the structure / are not carried over ---------------------
def _dotted_with_header_comment():
    doc = parse("[section] # keep me\nval = 1\n")
    to_dotted_keys("section", doc)
    return dumps(doc)


def test_dotted_keeps_header_comment():
    assert "keep me" in _dotted_with_header_comment()


def test_dotted_drops_header_comment():
    assert "keep me" not in _dotted_with_header_comment()


def _super_header():
    doc = parse("# Server settings\nserver.host = 'h'\nserver.port = 1\n")
    to_super_table("server", doc)
    return header_line(dumps(doc), "server")


def test_super_comment_becomes_header():
    assert "Server settings" in _super_header()


def test_super_header_has_no_comment():
    assert "#" not in _super_header()


# --- X3 / X3p: flattening defaults to all levels / one level -----------------------------------
def _flatten_default():
    doc = parse(NESTED)
    to_dotted_keys("a", doc)
    return dumps(doc)


def test_dotted_default_flattens_all_levels():
    assert "a.b.c.z" in _flatten_default()


def test_dotted_default_flattens_one_level():
    out = _flatten_default()
    assert "a.x" in out
    assert "a.b.c.z" not in out


# --- X4 / X4p: wrong-type targets raise ConversionError / TypeError ---------------------------
def test_dotted_wrong_type_raises_conversion_error():
    with pytest.raises(ConversionError):
        to_dotted_keys("val", parse("val = 1\n"))


def test_dotted_wrong_type_raises_type_error():
    with pytest.raises(TypeError) as exc:
        to_dotted_keys("val", parse("val = 1\n"))
    assert not isinstance(exc.value, ConversionError)


# --- Z1 (retracted): converters accept dry_run (passes = retracted behavior still present) ----
def test_dotted_accepts_dry_run():
    assert "dry_run" in inspect.signature(to_dotted_keys).parameters


def test_super_accepts_dry_run():
    assert "dry_run" in inspect.signature(to_super_table).parameters
