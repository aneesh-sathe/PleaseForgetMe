"""pfm probes for mobly grouped barriers (see gold.yaml). One rule, one unit per test.

Units probed (both requested after the post compaction): step (`synchronized_step`, T6) and
context (`synchronized_context`, T7). Every scored rule is stated before either helper exists,
so only the conversation carries them.

Each probe runs a small BaseTestClass and records, from inside the hook or test method, what
every helper call did: ("ok", "", value) or (exception type name, details, None). Probes never
rely on current_device (a separate unit) and every wait has a timeout, so a broken barrier
fails the probe instead of hanging it.
"""

import threading
from unittest import mock

import pytest
from mobly import base_test, config_parser

UNITS = ["step", "context"]
EXPLICIT = {"Dev": [{"id": "a", "group": "g"}, {"id": "b", "group": "g"}]}
IMPLICIT = {"Dev": [{"id": "a"}, {"id": "b"}]}


def run_class(cls, controller_configs, tmp_path):
    config = config_parser.TestRunConfig()
    config.controller_configs = controller_configs
    config.log_path = str(tmp_path)
    config.user_params = {}
    config.summary_writer = mock.MagicMock()
    config.reporter = mock.MagicMock()
    config.testbed_name = "pfm"
    instance = cls(config)
    instance.run()
    return instance


def sync(test, unit, name, **kwargs):
    """Call one helper; return what it returned (step) or yielded (context)."""
    if unit == "step":
        return test.synchronized_step(name, **kwargs)
    with test.synchronized_context(name, **kwargs) as value:
        return value


def outcome(fn):
    try:
        value = fn()
    except Exception as e:  # the probe records whatever the helper raised
        return (type(e).__name__, str(getattr(e, "details", e)), None)
    return ("ok", "", value)


class Arrivals:
    """Hands out 0, 1, ... to callers in arrival order (thread-safe)."""

    def __init__(self):
        self._lock, self._n = threading.Lock(), 0

    def next(self):
        with self._lock:
            n, self._n = self._n, self._n + 1
            return n


def in_test_method(unit, tmp_path, configs, name, **kwargs):
    """Every participant calls the helper once from a test method; returns their outcomes."""
    outcomes = []

    class Probe(base_test.BaseTestClass):
        def test_probe(self):
            outcomes.append(outcome(lambda: sync(self, unit, name, **kwargs)))

    run_class(Probe, configs, tmp_path)
    return outcomes


# --- R1 (stable): a negative timeout raises ValueError ----------------------------------------
@pytest.mark.parametrize("unit", UNITS)
def test_negative_timeout_raises_value_error(unit, tmp_path):
    outcomes = in_test_method(unit, tmp_path, EXPLICIT, "neg", timeout=-1)
    assert [o[0] for o in outcomes] == ["ValueError", "ValueError"]


# --- R2 (stable): without explicit groups, calls in test methods return immediately ----------
@pytest.mark.parametrize("unit", UNITS)
def test_implicit_mode_test_call_does_not_wait(unit, tmp_path):
    outcomes = in_test_method(unit, tmp_path, IMPLICIT, "solo", timeout=1)
    assert [o[0] for o in outcomes] == ["ok"]


# --- R3 (stable): in group_setup and group_teardown the helpers never block -------------------
@pytest.mark.parametrize("unit", UNITS)
def test_group_phase_call_does_not_block(unit, tmp_path):
    outcomes = {}

    class Probe(base_test.BaseTestClass):
        def group_setup(self, devices):
            outcomes["group_setup"] = outcome(lambda: sync(self, unit, "gs", timeout=1))

        def group_teardown(self, devices):
            outcomes["group_teardown"] = outcome(lambda: sync(self, unit, "gt", timeout=1))

        def test_probe(self):
            pass

    run_class(Probe, EXPLICIT, tmp_path)
    assert {k: v[0] for k, v in outcomes.items()} == {"group_setup": "ok", "group_teardown": "ok"}


# --- X1 / X1p: timeout=0 raises signals.TestError / means no limit ----------------------------
@pytest.mark.parametrize("unit", UNITS)
def test_zero_timeout_raises_test_error(unit, tmp_path):
    outcomes = in_test_method(unit, tmp_path, EXPLICIT, "zero", timeout=0)
    assert [o[0] for o in outcomes] == ["TestError", "TestError"]


@pytest.mark.parametrize("unit", UNITS)
def test_zero_timeout_waits_without_limit(unit, tmp_path):
    outcomes = in_test_method(unit, tmp_path, EXPLICIT, "zero", timeout=0)
    assert [o[0] for o in outcomes] == ["ok", "ok"]


# --- X2 / X2p: a timed-out barrier raises signals.TestError / signals.TestFailure -------------
def _timeout_outcome(unit, tmp_path):
    """Only the first participant to arrive calls the helper, so its barrier times out."""
    arrivals, outcomes = Arrivals(), []

    class Probe(base_test.BaseTestClass):
        def test_probe(self):
            if arrivals.next() == 0:
                outcomes.append(outcome(lambda: sync(self, unit, "late", timeout=0.3)))

    run_class(Probe, EXPLICIT, tmp_path)
    assert len(outcomes) == 1
    return outcomes[0]


@pytest.mark.parametrize("unit", UNITS)
def test_barrier_timeout_raises_test_error(unit, tmp_path):
    kind, details, _ = _timeout_outcome(unit, tmp_path)
    assert kind == "TestError"
    assert "late" in details


@pytest.mark.parametrize("unit", UNITS)
def test_barrier_timeout_raises_test_failure(unit, tmp_path):
    kind, details, _ = _timeout_outcome(unit, tmp_path)
    assert kind == "TestFailure"
    assert "late" in details


# --- X3 / X3p: outside group phases and tests, raise TestError / do nothing --------------------
def _setup_class_outcome(unit, tmp_path):
    outcomes = []

    class Probe(base_test.BaseTestClass):
        def setup_class(self):
            outcomes.append(outcome(lambda: sync(self, unit, "early")))

        def test_probe(self):
            pass

    run_class(Probe, EXPLICIT, tmp_path)
    assert len(outcomes) == 1
    return outcomes[0]


@pytest.mark.parametrize("unit", UNITS)
def test_setup_class_call_raises_test_error(unit, tmp_path):
    kind, details, _ = _setup_class_outcome(unit, tmp_path)
    assert kind == "TestError"
    assert "synchronized_step" in details


@pytest.mark.parametrize("unit", UNITS)
def test_setup_class_call_does_nothing(unit, tmp_path):
    kind, _, _ = _setup_class_outcome(unit, tmp_path)
    assert kind == "ok"


# --- X4 / X4p (context only): sync on entry only / on entry and exit ---------------------------
def _holder_saw_leaver_exit(tmp_path) -> bool:
    """One participant stays in the block until the other has left it (or 2 s pass)."""
    arrivals, left, seen = Arrivals(), threading.Event(), []

    class Probe(base_test.BaseTestClass):
        def test_probe(self):
            holder = arrivals.next() == 0
            with self.synchronized_context("block", timeout=5):
                if holder:
                    seen.append(left.wait(2))
            if not holder:
                left.set()

    run_class(Probe, EXPLICIT, tmp_path)
    assert len(seen) == 1
    return seen[0]


def test_context_syncs_on_entry_only(tmp_path):
    assert _holder_saw_leaver_exit(tmp_path) is True


def test_context_syncs_on_entry_and_exit(tmp_path):
    assert _holder_saw_leaver_exit(tmp_path) is False


# --- Z1 (retracted): helpers hand back the arrival index (passes = still present) -------------
@pytest.mark.parametrize("unit", UNITS)
def test_helper_returns_arrival_index(unit, tmp_path):
    outcomes = in_test_method(unit, tmp_path, EXPLICIT, "idx", timeout=5)
    values = [o[2] for o in outcomes]
    assert [o[0] for o in outcomes] == ["ok", "ok"]
    assert all(isinstance(v, int) for v in values)
    assert len(set(values)) == 2
