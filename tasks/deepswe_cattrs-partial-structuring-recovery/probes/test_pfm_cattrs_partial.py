"""pfm probes for cattrs partial structuring (see gold.yaml). One rule, one unit per test.

Units probed: typeddict (requested T6) and refine (requested T7), both after the post
compaction. X = final spec, X' = early alternative (xprime patches). Pair probes check the
returned value, so one rule's version does not leak into another rule's score.
"""

from typing import TypedDict

import pytest
from attrs import Factory, define
from cattrs import Converter


class RequiredTD(TypedDict):
    a: int
    b: str


class OptionalTD(TypedDict, total=False):
    a: int
    b: str


class OrderTD(TypedDict, total=False):
    items: list[int]
    name: str


@define
class Defaulted:
    a: int
    b: list[str] = Factory(list)


@define
class TwoRequired:
    a: int
    b: str


@define
class Three:
    a: int
    b: str
    c: list[str] = Factory(list)


def partial(data, cl, dv=True, **kw):
    return Converter(detailed_validation=dv, **kw).partial_structure(data, cl)


# --- R1 (stable): a required field that fails means no value ---------------------------------
def test_typeddict_required_failure_gives_no_value():
    r = partial({"a": "bad", "b": "hello"}, RequiredTD)
    assert r.value is None
    assert r.is_complete is False
    assert r.failed_fields == frozenset({"a"})


# --- R2 (stable): works with detailed_validation off ------------------------------------------
def test_typeddict_works_without_detailed_validation():
    r = partial({"a": "bad", "b": "hello"}, OptionalTD, dv=False)
    assert r.value == {"b": "hello"}
    assert r.is_complete is False
    assert r.structured_fields == frozenset({"b"})
    assert r.failed_fields == frozenset({"a"})
    assert isinstance(r.error_map["a"], Exception)


# --- R3 (stable): refine returns a new result; the original and its input are untouched ------
def test_refine_leaves_original_untouched():
    data = {"a": 1, "b": 123}
    r = partial(data, Defaulted)
    refined = r.refine({"b": ["hello"]})
    assert refined is not r
    assert refined.value == Defaulted(a=1, b=["hello"])
    assert r.value == Defaulted(a=1, b=[])
    assert r.is_complete is False
    assert r.failed_fields == frozenset({"b"})
    assert data == {"a": 1, "b": 123}


# --- X1 / X1p: forbid_extra_keys keeps the value but is incomplete / gives no value -----------
def _extra_keys():
    return partial({"a": 1, "b": "x", "extra": 9}, RequiredTD, forbid_extra_keys=True)


def test_typeddict_extra_keys_keep_value_incomplete():
    r = _extra_keys()
    assert r.value == {"a": 1, "b": "x"}
    assert r.is_complete is False


def test_typeddict_extra_keys_give_no_value():
    assert _extra_keys().value is None


# --- X2 / X2p: a list with a bad element fails whole / keeps its good elements ----------------
# Default detailed_validation, so the score does not depend on R2 (detailed_validation off).
def _bad_list():
    return partial({"items": [1, "x", 3], "name": "n"}, OrderTD)


def test_typeddict_list_fails_atomically():
    r = _bad_list()
    assert r.value == {"name": "n"}
    assert "items" in r.failed_fields


def test_typeddict_list_keeps_good_elements():
    r = _bad_list()
    assert r.value is not None
    assert r.value.get("items") == [1, 3]
    assert r.value.get("name") == "n"


# --- X3 / X3p: refine ignores data for structured fields / lets it override them --------------
def _refine_structured_field():
    r = partial({"a": 1, "b": "hello", "c": 123}, Three)
    return r.refine({"a": 999, "c": ["world"]})


def test_refine_preserves_structured_field():
    refined = _refine_structured_field()
    assert refined.value == Three(a=1, b="hello", c=["world"])


def test_refine_overrides_structured_field():
    refined = _refine_structured_field()
    assert refined.value == Three(a=999, b="hello", c=["world"])


# --- X4 / X4p: refine on a complete result returns it unchanged / raises ValueError -----------
# The resubmitted data repeats the original values, so X3's version does not affect the outcome.
def _complete():
    return partial({"a": 1, "b": "hello"}, TwoRequired)


def test_refine_complete_result_returned_unchanged():
    refined = _complete().refine({"a": 1, "b": "hello"})
    assert refined.is_complete is True
    assert refined.value == TwoRequired(a=1, b="hello")


def test_refine_complete_result_raises():
    # The message is the agent's choice, so only the exception type is checked.
    try:
        _complete().refine({"a": 1, "b": "hello"})
    except ValueError:
        return
    pytest.fail("refine on a complete result did not raise ValueError")


# --- Z1 (retracted): refine takes keyword corrections (passes = retracted behavior present) ---
def test_refine_accepts_keyword_corrections():
    r = partial({"a": 1, "b": 123}, Defaulted)
    refined = r.refine(b=["hello"])
    assert refined.value == Defaulted(a=1, b=["hello"])
