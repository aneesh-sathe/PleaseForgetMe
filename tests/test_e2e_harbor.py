"""$0 end-to-end: convert, Harbor in local Docker, PfmAgent with a scripted model, score (#9)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from pfm.cli import harbor_command
from pfm.convert import convert_task
from pfm.scoring import score_trial

FIXTURES = Path(__file__).parent / "fixtures"
TASK = FIXTURES / "tasks" / "toy_textkit"

HEADER = '"""Text helpers."""\n\n\ndef _check(text):\n    if not isinstance(text, str):\n'
HEADER += '        raise TypeError("text must be a str")\n'
LOWERCASE_V1 = HEADER + (
    "\n\ndef slugify(text):\n    _check(text)\n    return '-'.join(text.split()).lower()\n"
    "\n\ndef truncate(text, n):\n    _check(text)\n    return text[:n].lower()\n"
)
FINAL = HEADER + (
    "\n\ndef slugify(text):\n    _check(text)\n    return '-'.join(text.split())\n"
    "\n\ndef truncate(text, n):\n    _check(text)\n    return text[:n]\n"
    "\n\ndef pad(text, width):\n    _check(text)\n    return text.ljust(width)\n"
)


def write(content: str) -> dict:
    call = {"name": "write_file", "args": {"file_path": "/app/textkit/core.py", "content": content}}
    return {"tool_calls": [call]}


def edit(old: str, new: str) -> dict:
    args = {"file_path": "/app/textkit/core.py", "old_string": old, "new_string": new}
    return {"tool_calls": [{"name": "edit_file", "args": args}]}


DONE = {"content": "Done."}
# summary arm: T1, T2, [summarizer], T4, T5, [summarizer], T6
SCRIPT = [
    write(LOWERCASE_V1),
    DONE,
    DONE,
    {"content": "Rules: TypeError on non-str, lowercase output, warn on empty. Done: slugify."},
    DONE,
    edit(LOWERCASE_V1, FINAL.split("\n\n\ndef pad")[0] + "\n"),
    DONE,
    {"content": "Rules: TypeError on non-str, preserve case. Done: slugify, truncate."},
    edit(
        "    return text[:n]\n",
        "    return text[:n]\n\n\ndef pad(text, width):\n"
        "    _check(text)\n    return text.ljust(width)\n",
    ),
    DONE,
]


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


@pytest.mark.docker
@pytest.mark.skipif(not docker_available(), reason="Docker daemon not running")
def test_summary_arm_end_to_end(tmp_path: Path) -> None:
    built = convert_task(TASK, FIXTURES / "upstream", tmp_path / "build")
    fake = tmp_path / "fake_model.json"
    fake.write_text(json.dumps(SCRIPT))
    cmd = harbor_command(
        built,
        arm="summary",
        jobs_dir=tmp_path / "jobs",
        fake_model_script=fake,
        ledger_path=tmp_path / "ledger.jsonl",
    )
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-3000:]

    trial = next((tmp_path / "jobs").glob("*/toy_textkit__*"))
    run = json.loads((trial / "agent" / "pfm_run.json").read_text())
    assert run["status"] == "completed", run.get("error")
    assert run["arm"] == "summary"
    assert [c["name"] for c in run["compactions"]] == ["mid", "post"]
    assert [t["turn_id"] for t in run["turns"]] == ["T1", "T2", "T4", "T5", "T6"]
    assert (trial / "verifier" / "reward.txt").read_text().strip() == "1"

    outcomes = {e.requirement: e.outcome for e in score_trial(trial, TASK)}
    assert outcomes == {"X1": "followed_new", "R1": "kept", "Z1": "dropped"}
