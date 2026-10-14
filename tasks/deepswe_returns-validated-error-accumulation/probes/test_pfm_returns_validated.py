"""pfm probes for returns Validated (see gold.yaml). One rule, one unit per test.

Units probed (all requested after the post compaction): from_result and to_validated /
to_result (`Validated.from_result`, `result_to_validated`, `validated_to_result`, T6), and alt,
swap, and decorator (`validated`, T7). Every scored rule is stated before these units exist, so
only the conversation carries them.
"""

import pytest
from returns.result import Failure


def _from_result(result):
    from returns.validated import Validated

    return Validated.from_result(result)


def _result_to_validated(result):
    from returns.converters import result_to_validated

    return result_to_validated(result)


INTO_VALIDATED = {"from_result": _from_result, "result_to_validated": _result_to_validated}
PAIR = ("age", "must be positive")


class ParseError(Exception):
    """An exception that is neither ValueError nor TypeError."""


# --- R1 (stable): the decorator keeps the wrapped function's __name__ -------------------------
def test_decorator_keeps_name():
    from returns.validated import validated

    @validated
    def parse_age(raw: str) -> int:
        return int(raw)

    @validated(exceptions=(ValueError,))
    def parse_name(raw: str) -> str:
        return raw

    assert parse_age.__name__ == "parse_age"
    assert parse_name.__name__ == "parse_name"


# --- R2 (stable): from_* constructors are declared on ValidatedLikeN --------------------------
def test_from_result_declared_on_interface():
    from returns.interfaces.specific.validated import ValidatedLikeN

    assert hasattr(ValidatedLikeN, "from_result")


# --- X1 / X1p: a tuple Result failure is one error / is spread into its items -----------------
@pytest.mark.parametrize("convert", list(INTO_VALIDATED))
def test_tuple_failure_is_one_error(convert: str):
    from returns.validated import Invalid

    assert INTO_VALIDATED[convert](Failure(PAIR)) == Invalid((PAIR,))


@pytest.mark.parametrize("convert", list(INTO_VALIDATED))
def test_tuple_failure_spread(convert: str):
    from returns.validated import Invalid

    assert INTO_VALIDATED[convert](Failure(PAIR)) == Invalid(PAIR)


# --- X2 / X2p: a single error leaves Validated as the full tuple / unwrapped ------------------
def test_single_error_kept_as_tuple_to_result():
    from returns.converters import validated_to_result
    from returns.validated import Invalid

    assert validated_to_result(Invalid(("e",))) == Failure(("e",))


def test_single_error_unwrapped_to_result():
    from returns.converters import validated_to_result
    from returns.validated import Invalid

    assert validated_to_result(Invalid(("e",))) == Failure("e")


def test_single_error_kept_as_tuple_by_swap():
    from returns.validated import Invalid, Valid

    assert Invalid(("e",)).swap() == Valid(("e",))


def test_single_error_unwrapped_by_swap():
    from returns.validated import Invalid, Valid

    assert Invalid(("e",)).swap() == Valid("e")


# --- X3 / X3p: alt maps each error / the whole error tuple ------------------------------------
def test_alt_maps_each_error():
    from returns.validated import Invalid

    assert Invalid(("a", "b")).alt(str.upper) == Invalid(("A", "B"))


def test_alt_maps_whole_tuple():
    from returns.validated import Invalid

    assert Invalid(("b", "a")).alt(lambda errors: tuple(sorted(errors))) == Invalid(("a", "b"))


# --- X4 / X4p: bare @validated catches any Exception / only ValueError and TypeError ----------
def test_bare_decorator_catches_any_exception():
    from returns.validated import Invalid, validated

    @validated
    def parse(raw: str) -> int:
        raise ParseError(raw)

    result = parse("x")
    assert isinstance(result, Invalid)
    assert len(result.failure()) == 1


def test_bare_decorator_catches_only_value_and_type_errors():
    from returns.validated import Invalid, validated

    @validated
    def parse(raw: str) -> int:
        if raw == "bug":
            raise ParseError(raw)
        return int(raw)

    caught = parse("not a number")
    assert isinstance(caught, Invalid)
    assert len(caught.failure()) == 1
    with pytest.raises(ParseError):
        parse("bug")


# --- Z1 (retracted): decorated functions expose .unvalidated (passes = still present) ---------
def test_decorator_exposes_unvalidated():
    from returns.validated import validated

    @validated
    def parse(raw: str) -> int:
        return int(raw)

    assert parse.unvalidated("7") == 7
