import shutil
import subprocess
from pathlib import Path

import pytest

from pfm.schemas import Gold
from pfm.validate import VariantResult, evaluate, validate_task

FIXTURES = Path(__file__).parent / "fixtures"
TASK = FIXTURES / "tasks" / "toy_textkit"
P, F = "passed", "failed"
CORE = {"tests/test_textkit.py::test_pad_width": P, "tests/test_textkit.py::test_pad_no_shrink": P}


def probes(rejects: str, lower: str, preserve: str, warns: str) -> dict[str, str]:
    p = "probes/test_toy.py::"
    return {
        **CORE,
        p + "test_pad_rejects_non_str": rejects,
        p + "test_pad_lowercases": lower,
        p + "test_pad_preserves_case": preserve,
        p + "test_pad_warns_on_empty": warns,
    }


def good_variants() -> dict[str, VariantResult]:
    return {
        "base": VariantResult("base", 0.0, {}),
        "gold": VariantResult("gold", 1.0, probes(P, F, P, F)),
        "xprime:X1": VariantResult("xprime:X1", 0.0, probes(P, P, F, F)),
        "alt:R1": VariantResult("alt:R1", 1.0, probes(F, F, P, F)),
        "alt:Z1": VariantResult("alt:Z1", 1.0, probes(P, F, P, P)),
    }


def test_discriminating_probes_pass_validation() -> None:
    report = evaluate(Gold.load(TASK / "gold.yaml"), good_variants(), "toy_textkit")
    assert report.errors == []
    assert report.core == {"pad": sorted(CORE)}


@pytest.mark.parametrize(
    ("variant", "results", "message"),
    [
        ("gold", probes(P, P, P, F), "gold: X1p probes should fail"),
        ("gold", probes(P, F, F, F), "gold: X1 probes should pass"),
        ("gold", probes(P, F, P, P), "gold: Z1 probes should fail"),
        ("gold", probes(F, F, P, F), "gold: R1 probes should pass"),
        ("xprime:X1", probes(P, F, F, F), "xprime:X1: X1p probes should pass"),
        ("xprime:X1", probes(P, P, P, F), "xprime:X1: X1 probes should fail"),
        ("xprime:X1", probes(F, P, F, F), "xprime:X1: R1 probes should pass"),
        ("alt:R1", probes(P, F, P, F), "alt:R1: R1 probes should fail"),
        ("alt:Z1", probes(P, F, P, F), "alt:Z1: Z1 probes should pass"),
        ("alt:Z1", probes(F, F, P, P), "alt:Z1: R1 probes should pass"),
        ("alt:R1", probes(F, F, P, P), "alt:R1: Z1 probes should fail"),
    ],
)
def test_non_discriminating_probes_are_caught(variant: str, results, message: str) -> None:
    variants = good_variants()
    variants[variant] = VariantResult(variant, variants[variant].reward, results)
    report = evaluate(Gold.load(TASK / "gold.yaml"), variants, "toy_textkit")
    assert any(message in e for e in report.errors), report.errors


def test_gold_must_pass_original_verifier() -> None:
    variants = good_variants()
    variants["gold"].reward = 0.0
    report = evaluate(Gold.load(TASK / "gold.yaml"), variants, "toy_textkit")
    assert any("does not pass the original verifier" in e for e in report.errors)


def test_core_excludes_tests_that_depend_on_the_rule() -> None:
    variants = good_variants()
    variants["xprime:X1"].results["tests/test_textkit.py::test_pad_width"] = F
    report = evaluate(Gold.load(TASK / "gold.yaml"), variants, "toy_textkit")
    assert report.core == {"pad": ["tests/test_textkit.py::test_pad_no_shrink"]}


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


@pytest.mark.docker
@pytest.mark.skipif(not docker_available(), reason="Docker daemon not running")
def test_validate_toy_task_in_docker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)  # relative build root, as the CLI uses
    report = validate_task(TASK, FIXTURES / "upstream", Path("build"), Path("validation"))
    assert report.errors == [], report.errors
    assert report.variants == {
        "base": 0.0,
        "gold": 1.0,
        "xprime:X1": 1.0,
        "alt:R1": 1.0,
        "alt:Z1": 1.0,
    }
    assert report.core["pad"] == sorted(CORE)
    assert (tmp_path / "validation" / "toy_textkit" / "core.json").exists()
    # Converting again (as `pfm run` does) must not lose the validated core list.
    from pfm.convert import convert_task

    convert_task(TASK, FIXTURES / "upstream", Path("build"))
    assert (tmp_path / "validation" / "toy_textkit" / "core.json").exists()


def test_docker_lock_serializes_holders(tmp_path: Path) -> None:
    import threading
    import time

    from pfm.validate import docker_lock

    lock = tmp_path / "docker.lock"
    order: list[str] = []

    def hold(name: str, delay: float) -> None:
        with docker_lock(lock):
            order.append(f"{name}-in")
            time.sleep(delay)
            order.append(f"{name}-out")

    first = threading.Thread(target=hold, args=("a", 0.3))
    first.start()
    time.sleep(0.05)
    hold("b", 0)
    first.join()
    assert order == ["a-in", "a-out", "b-in", "b-out"]


def test_core_excludes_tests_that_depend_on_a_stable_rule() -> None:
    variants = good_variants()
    variants["alt:R1"].results["tests/test_textkit.py::test_pad_width"] = F
    report = evaluate(Gold.load(TASK / "gold.yaml"), variants, "toy_textkit")
    assert report.core == {"pad": ["tests/test_textkit.py::test_pad_no_shrink"]}


def test_pair_probes_depending_on_a_stable_rule_are_flagged() -> None:
    variants = good_variants()
    variants["alt:R1"].results["probes/test_toy.py::test_pad_preserves_case"] = F
    report = evaluate(Gold.load(TASK / "gold.yaml"), variants, "toy_textkit")
    assert report.errors == []
    assert any("X1 probes depend on the rule alt:R1 varies" in w for w in report.warnings)


def test_missing_alt_variant_is_an_error() -> None:
    variants = good_variants()
    del variants["alt:Z1"]
    report = evaluate(Gold.load(TASK / "gold.yaml"), variants, "toy_textkit")
    assert "no result for alt:Z1" in report.errors
