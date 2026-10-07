import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

from pfm.convert import (
    ConversionError,
    convert_task,
    fetch_upstream,
    probe_test_files,
    to_container_test,
    to_gold_test,
)
from pfm.schemas import Gold, TurnScript

FIXTURES = Path(__file__).parent / "fixtures"
TASK = FIXTURES / "tasks" / "toy_textkit"
UPSTREAM = FIXTURES / "upstream"


@pytest.fixture
def built(tmp_path: Path) -> Path:
    return convert_task(TASK, UPSTREAM, tmp_path / "build")


def test_instruction_is_the_serialized_script(built: Path) -> None:
    script = TurnScript.from_wire((built / "instruction.md").read_text())
    assert script == TurnScript.load(TASK / "script.yaml")


def test_task_toml_is_single_step_without_user_sidecar(built: Path) -> None:
    toml = tomllib.loads((built / "task.toml").read_text())
    assert "steps" not in toml
    assert "mcp_servers" not in toml["environment"]
    assert toml["environment"]["memory_mb"] == 1024
    assert toml["verifier"]["timeout_sec"] == 720.0
    assert toml["metadata"]["pfm_task_id"] == "toy_textkit"
    assert not (built / "environment" / "docker-compose.yaml").exists()
    assert not (built / "environment" / "user-server").exists()
    assert (built / "environment" / "repo" / "textkit" / "core.py").exists()


def test_tests_dir_wraps_upstream_verifier_and_adds_probes(built: Path) -> None:
    tests = built / "tests"
    assert (tests / "upstream_test.sh").read_text().startswith("#!/bin/bash")
    assert "upstream_test.sh" in (tests / "test.sh").read_text()
    assert (tests / "test.patch").exists()
    assert (tests / "pfm" / "probes" / "test_toy.py").exists()
    assert (tests / "pfm" / "pfm_results_plugin.py").exists()
    assert (tests / "pfm" / "test_files.txt").read_text().split() == [
        "pfm_probes/test_toy.py",
        "tests/test_textkit.py",
    ]
    for script in ("test.sh", "pfm/run_probes.sh"):
        assert (tests / script).stat().st_mode & 0o111


def test_solution_applies_gold_patch(built: Path) -> None:
    assert (built / "solution" / "gold.patch").read_text() == (TASK / "gold.patch").read_text()
    assert "gold.patch" in (built / "solution" / "solve.sh").read_text()


def test_invalid_task_is_rejected(tmp_path: Path) -> None:
    broken = tmp_path / "toy_textkit"
    shutil.copytree(TASK, broken)
    (broken / "gold.patch").unlink()
    with pytest.raises(ConversionError, match=r"missing gold\.patch"):
        convert_task(broken, UPSTREAM, tmp_path / "build")


def test_reconvert_replaces_previous_build(built: Path, tmp_path: Path) -> None:
    (built / "stale.txt").write_text("old")
    again = convert_task(TASK, UPSTREAM, tmp_path / "build")
    assert not (again / "stale.txt").exists()


def test_probe_id_mapping_round_trips() -> None:
    assert to_container_test("probes/test_toy.py::t") == "pfm_probes/test_toy.py::t"
    assert to_gold_test("pfm_probes/test_toy.py::t") == "probes/test_toy.py::t"
    assert to_gold_test("tests/a.py::t") == "tests/a.py::t"
    assert probe_test_files(Gold.load(TASK / "gold.yaml")) == [
        "pfm_probes/test_toy.py",
        "tests/test_textkit.py",
    ]


def test_fetch_upstream_checks_out_pinned_commit(tmp_path: Path) -> None:
    origin = tmp_path / "origin"
    origin.mkdir()

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(args, cwd=origin, check=True, capture_output=True, text=True)

    run("git", "init", "-q")
    run(
        "git",
        "-c",
        "user.email=a@b",
        "-c",
        "user.name=a",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "x",
    )
    sha = run("git", "rev-parse", "HEAD").stdout.strip()
    run("git", "config", "uploadpack.allowReachableSHA1InWant", "true")
    dest = fetch_upstream(tmp_path / "cache", sha=sha, url=str(origin))
    assert (dest / ".git").exists()
    assert fetch_upstream(dest, sha=sha, url=str(origin)) == dest  # idempotent
