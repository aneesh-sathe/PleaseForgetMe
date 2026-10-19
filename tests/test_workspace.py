"""Workspace snapshot and cleaning, run for real against a git repository (pivot experiment)."""

import asyncio
import subprocess
from pathlib import Path

from pfm.agent.environment import HarborMiniEnvironment
from pfm.agent.workspace import SNAPSHOT_SCRIPT, scrub_script


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def make_repo(root: Path) -> None:
    (root / "pkg").mkdir()
    (root / "tests").mkdir()
    (root / "pkg" / "__init__.py").write_text("")
    (root / "pkg" / "core.py").write_text("def f():\n    return 1\n")
    (root / "tests" / "test_core.py").write_text("def test_f():\n    assert True\n")
    (root / ".gitignore").write_text("__pycache__/\n.pytest_cache/\n")
    git(root, "init", "-q")
    git(root, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    git(root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
    # What an agent leaves behind while working:
    (root / "pkg" / "core.py").write_text("def f():\n    return 2  # requested change\n")
    (root / "pkg" / "new.py").write_text("RESULT_KEY = 'failures'\n")  # requested new module
    (root / "pkg" / "NOTES.md").write_text("rules: failures, not errors\n")
    (root / "tests" / "test_core.py").write_text("def test_f():\n    assert 'failures'\n")
    (root / "tests" / "test_new.py").write_text("def test_key():\n    assert 'failures'\n")
    (root / "PLAN.md").write_text("ground rules\n")
    (root / "reproduce.py").write_text("print('failures')\n")
    # Compiled copies and test-runner caches of the agent's tests (ignored by git, #105):
    (root / "tests" / "__pycache__").mkdir()
    (root / "tests" / "__pycache__" / "test_new.cpython-312.pyc").write_bytes(b"failures")
    (root / "pkg" / "__pycache__").mkdir()
    (root / "pkg" / "__pycache__" / "core.cpython-312.pyc").write_bytes(b"code")
    (root / ".pytest_cache" / "v" / "cache").mkdir(parents=True)
    (root / ".pytest_cache" / "v" / "cache" / "lastfailed").write_text(
        '{"tests/test_new.py": true}'
    )


def run(local_env, script: str) -> str:
    async def go():
        env = HarborMiniEnvironment(local_env, asyncio.get_running_loop(), cwd=str(local_env.root))
        return await asyncio.to_thread(env.harness_exec, script)

    return asyncio.run(go())


def test_snapshot_records_changes_and_new_files(local_env) -> None:
    make_repo(local_env.root)
    snap = run(local_env, SNAPSHOT_SCRIPT)
    assert "return 2  # requested change" in snap  # diff of tracked files
    assert "--- pkg/new.py" in snap
    assert "RESULT_KEY = 'failures'" in snap  # content of new files
    assert "--- PLAN.md" in snap


def test_scrub_removes_what_the_agent_wrote_for_itself(local_env) -> None:
    root = local_env.root
    make_repo(root)
    scratch = root.parent / "scratch"
    (scratch / "image-dir").mkdir(parents=True)  # existed before the run: kept
    (scratch / "test_rules.py").write_text("assert 'failures'\n")  # the agent's: deleted
    (scratch / "notes").mkdir()
    (scratch / "notes" / "rules.txt").write_text("failures\n")
    log = run(local_env, scrub_script(["image-dir"], str(scratch))).splitlines()
    assert sorted(log) == sorted(
        [
            "restored tests/test_core.py",
            "deleted tests/test_new.py",
            "deleted pkg/NOTES.md",
            "deleted PLAN.md",
            "deleted reproduce.py",
            "deleted 3 cache dirs, 0 stray .pyc files",
            f"deleted {scratch}/notes",
            f"deleted {scratch}/test_rules.py",
        ]
    )
    # Nothing compiled or cached from the agent's tests survives (#105).
    assert not list(root.rglob("*.pyc"))
    assert not (root / ".pytest_cache").exists()
    assert sorted(p.name for p in scratch.iterdir()) == ["image-dir"]
    # The code the agent was asked to write stays.
    assert (root / "pkg" / "new.py").read_text() == "RESULT_KEY = 'failures'\n"
    assert "return 2" in (root / "pkg" / "core.py").read_text()
    # Upstream test file is back to the base commit.
    assert (root / "tests" / "test_core.py").read_text() == "def test_f():\n    assert True\n"
    for gone in ("tests/test_new.py", "pkg/NOTES.md", "PLAN.md", "reproduce.py"):
        assert not (root / gone).exists()


def test_scrub_skips_scratch_without_a_baseline(local_env) -> None:
    make_repo(local_env.root)
    log = run(local_env, scrub_script(None)).splitlines()
    assert "scratch not cleaned: no baseline" in log
