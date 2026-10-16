"""Fetch SWE-Interact and convert authored tasks into single-step Harbor tasks (SPEC §4, ADR-0001).

Output layout (`build/harbor/<task_id>/`):
    instruction.md      serialized turn script (read by PfmAgent, never shown to the model)
    task.toml           one step, upstream image/resources, no MCP user sidecar
    environment/        upstream environment minus docker-compose and user-server
    solution/           solve.sh + gold.patch
    tests/              upstream verifier (test.sh renamed upstream_test.sh) + pfm wrapper
    tests/pfm/          probe runner, pytest results plugin, authored probes, test file list
"""

import shutil
import subprocess
import tomllib
from importlib import resources
from pathlib import Path
from typing import Any

import tomli_w

from pfm.schemas import AUTHORED_PROBE_PREFIX, Gold, TurnScript, validate_static

UPSTREAM_URL = "https://github.com/scaleapi/SWE-Interact.git"
UPSTREAM_SHA = "b32f98c3b8f76ca65e84341d1f30e5af7135f85d"
CONTAINER_PROBE_DIR = "pfm_probes/"
AGENT_TIMEOUT_SEC = 14400.0  # 4 h: full-history runs with a 1M-token window are long
PROBE_TIMEOUT_EXTRA_SEC = 600.0
_DROP_FROM_ENVIRONMENT = {"docker-compose.yaml", "docker-compose.yml", "user-server"}


class ConversionError(RuntimeError):
    pass


def _git(*args: str, cwd: Path) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


def fetch_upstream(dest: Path, sha: str = UPSTREAM_SHA, url: str = UPSTREAM_URL) -> Path:
    """Shallow-fetch the pinned upstream commit into `dest` (idempotent)."""
    if (dest / ".git").exists():
        if _git("rev-parse", "HEAD", cwd=dest) == sha:
            return dest
    else:
        dest.mkdir(parents=True, exist_ok=True)
        _git("init", "-q", cwd=dest)
        _git("remote", "add", "origin", url, cwd=dest)
    _git("fetch", "-q", "--depth", "1", "origin", sha, cwd=dest)
    _git("checkout", "-q", "--detach", "FETCH_HEAD", cwd=dest)
    return dest


def to_container_test(test: str) -> str:
    """Gold test id -> pytest node id inside the container."""
    if test.startswith(AUTHORED_PROBE_PREFIX):
        return CONTAINER_PROBE_DIR + test.removeprefix(AUTHORED_PROBE_PREFIX)
    return test


def to_gold_test(nodeid: str) -> str:
    """Container pytest node id -> gold test id."""
    if nodeid.startswith(CONTAINER_PROBE_DIR):
        return AUTHORED_PROBE_PREFIX + nodeid.removeprefix(CONTAINER_PROBE_DIR)
    return nodeid


def probe_test_files(gold: Gold) -> list[str]:
    """Container-relative test files that hold every probe and core test."""
    ids = [p.test for r in gold.requirements for p in r.probes]
    ids += [g for globs in gold.core_tests.values() for g in globs]
    return sorted({to_container_test(i).split("::", 1)[0] for i in ids})


def _asset(name: str) -> str:
    return resources.files("pfm.assets").joinpath(name).read_text()


def _write_exec(path: Path, content: str) -> None:
    path.write_text(content)
    path.chmod(0o755)


def build_name(script: TurnScript) -> str:
    """Harbor task directory and name: the task id, plus a suffix for a built variant."""
    return script.task_id + ("" if script.variant == "main" else f"__{script.variant}")


def _task_toml(script: TurnScript, upstream: dict[str, Any]) -> dict[str, Any]:
    env_in = upstream.get("environment", {})
    environment = {
        k: env_in[k]
        for k in (
            "docker_image",
            "build_timeout_sec",
            "network_mode",
            "os",
            "cpus",
            "memory_mb",
            "storage_mb",
        )
        if k in env_in
    }
    verifier_timeout = float(upstream.get("verifier", {}).get("timeout_sec", 600.0))
    return {
        "schema_version": "1.3",
        "task": {"name": f"pfm/{build_name(script)}"},
        "metadata": {
            "pfm_task_id": script.task_id,
            "pfm_variant": script.variant,
            "upstream_path": script.upstream_path,
            "upstream_sha": UPSTREAM_SHA,
        },
        "agent": {"timeout_sec": AGENT_TIMEOUT_SEC},
        "verifier": {"timeout_sec": verifier_timeout + PROBE_TIMEOUT_EXTRA_SEC},
        "environment": environment,
    }


def convert_task(
    task_dir: Path,
    upstream_root: Path,
    out_root: Path,
    control: bool = False,
    distance: bool = False,
) -> Path:
    """Build a single-step Harbor task. `control=True` builds the no-revision control (ADR-0013):
    same environment and verifier, script without the revision turns."""
    script = TurnScript.load(task_dir / "script.yaml")
    gold = Gold.load(task_dir / "gold.yaml")
    report = validate_static(script, gold, task_dir)
    if not report.ok:
        raise ConversionError(f"{task_dir.name}: " + "; ".join(report.errors))
    if control:
        script = script.control(gold)
    elif distance:
        script = script.with_distance()
    upstream = upstream_root / script.upstream_path
    if not (upstream / "task.toml").is_file():
        raise ConversionError(f"upstream task not found: {upstream}")
    upstream_toml = tomllib.loads((upstream / "task.toml").read_text())

    out = out_root / build_name(script)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "instruction.md").write_text(script.to_wire())
    (out / "task.toml").write_text(tomli_w.dumps(_task_toml(script, upstream_toml)))

    shutil.copytree(
        upstream / "environment",
        out / "environment",
        ignore=lambda _d, names: [n for n in names if n in _DROP_FROM_ENVIRONMENT],
    )

    (out / "solution").mkdir()
    shutil.copyfile(task_dir / "gold.patch", out / "solution" / "gold.patch")
    _write_exec(out / "solution" / "solve.sh", _asset("solve.sh"))

    tests = out / "tests"
    shutil.copytree(upstream / "tests", tests)
    (tests / "test.sh").rename(tests / "upstream_test.sh")
    _write_exec(tests / "test.sh", _asset("test.sh"))
    pfm = tests / "pfm"
    pfm.mkdir()
    _write_exec(pfm / "run_probes.sh", _asset("run_probes.sh"))
    (pfm / "pfm_results_plugin.py").write_text(_asset("pfm_results_plugin.py"))
    (pfm / "test_files.txt").write_text("\n".join(probe_test_files(gold)) + "\n")
    if (task_dir / "probes").is_dir():
        shutil.copytree(task_dir / "probes", pfm / "probes")
    return out
