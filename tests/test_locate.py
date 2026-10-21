import json
from pathlib import Path

import pytest

from pfm.extract import ExtractionError
from pfm.locate import (
    check_list,
    flag_labels,
    judge_text,
    locate_trial,
    requirement_lines,
    scored_requirements,
    trial_texts,
)
from pfm.schemas import Gold, TurnScript

TOY = Path(__file__).parent / "fixtures" / "tasks" / "toy_textkit"


def toy() -> tuple[TurnScript, Gold]:
    return TurnScript.load(TOY / "script.yaml"), Gold.load(TOY / "gold.yaml")


def make_trial(tmp_path: Path, arm: str, with_snapshot: bool = True) -> Path:
    trial = tmp_path / f"toy__{arm}"
    agent = trial / "agent"
    (agent / "workspace").mkdir(parents=True)
    workspace = []
    if with_snapshot:
        (agent / "workspace" / "post.txt").write_text("NOTES: preserve case")
        workspace = [{"name": "mid"}, {"name": "post", "snapshot": "workspace/post.txt"}]
    (agent / "pfm_run.json").write_text(json.dumps({"arm": arm, "workspace": workspace}))
    messages = [
        {"role": "system", "content": "stock system"},
        {"role": "user", "content": "SUMMARY: helpers lowercase output"},
        {"role": "user", "content": "Add pad", "extra": {"interrupt_type": "UserNewTask"}},
        {"role": "assistant", "content": "later work"},
    ]
    (agent / "mini_trajectory.json").write_text(json.dumps({"messages": messages}))
    return trial


def test_judge_sees_versions_but_not_gold_ids() -> None:
    _, gold = toy()
    lines = requirement_lines(scored_requirements(gold), gold)
    text = "\n".join(lines)
    assert "Current: Helpers preserve the input's case. Outdated: Helpers return lowercase" in text
    assert "Withdrawn feature" in text
    for leak in ("X1", "Z1", "stable", "revised"):
        assert leak not in text


def test_context_is_what_compaction_left_before_the_next_task(tmp_path: Path) -> None:
    script, _ = toy()
    texts = trial_texts(make_trial(tmp_path, "summary"), script)
    assert texts.point == "post"
    assert texts.context == "SUMMARY: helpers lowercase output"
    assert texts.project == "NOTES: preserve case"


def test_locate_labels_and_caches(tmp_path: Path) -> None:
    trial = make_trial(tmp_path, "truncate")
    calls: list[str] = []

    def complete(messages: list[dict]) -> str:
        prompt = messages[0]["content"]
        calls.append(prompt)
        # G1 = R1 (stable), G2 = X1 (pair), G3 = Z1 (withdrawn), in gold order
        if "after compaction" in prompt:
            return json.dumps({"G1": "current", "G2": "outdated", "G3": "outdated"})
        return json.dumps({"G1": "absent", "G2": "current", "G3": "absent"})

    out = locate_trial(trial, TOY, complete)
    assert out["X1"] == {"context": "outdated", "project": "current"}
    assert out["Z1"] == {"context": "outdated", "project": "absent"}
    assert len(calls) == 2
    again = locate_trial(trial, TOY, complete)
    assert again == out
    assert len(calls) == 2  # cached


def test_full_history_context_counts_as_current(tmp_path: Path) -> None:
    trial = make_trial(tmp_path, "full", with_snapshot=False)
    out = locate_trial(trial, TOY, lambda _m: pytest.fail("no judge call needed"))
    assert all(v == {"context": "current", "project": None} for v in out.values())


def test_invalid_judge_replies_fail_after_retries() -> None:
    _, gold = toy()
    reqs = scored_requirements(gold)
    with pytest.raises(ExtractionError, match="after 5 attempts"):
        judge_text("text", "kind", reqs, gold, lambda _m: json.dumps({"G1": "maybe"}))


def test_second_pass_shuffles_order_and_ids_but_maps_back(tmp_path: Path) -> None:
    trial = make_trial(tmp_path, "truncate")
    prompts: list[str] = []

    def complete(messages: list[dict]) -> str:
        prompt = messages[0]["content"]
        prompts.append(prompt)
        # Answer by requirement wording, so the label follows the rule wherever it is listed.
        lines = [ln for ln in prompt.splitlines() if ln.startswith("[G")]
        out = {}
        for ln in lines:
            gid = ln[1 : ln.index("]")]
            out[gid] = "outdated" if "lowercase" in ln else "current"
        return json.dumps(out)

    first = locate_trial(trial, TOY, complete)
    second = locate_trial(trial, TOY, complete, second_pass=True)
    assert first == second  # same answers per rule, despite different ids
    req_lines = [[ln for ln in p.splitlines() if ln.startswith("[G")] for p in prompts]
    assert [ln.split("] ", 1)[1] for ln in req_lines[0]] != [
        ln.split("] ", 1)[1] for ln in req_lines[2]
    ]  # pass 2 lists the rules in another order
    assert (trial / "agent" / "locate.locate-v1.p2.json").exists()


def test_list_check_flags_a_context_label_the_list_contradicts(tmp_path: Path) -> None:
    trial = make_trial(tmp_path, "truncate_spec")
    run = json.loads((trial / "agent" / "pfm_run.json").read_text())
    run["compactions"] = [{"slot": "- Helpers preserve the input's case."}]
    (trial / "agent" / "pfm_run.json").write_text(json.dumps(run))
    listed = check_list(
        trial, TOY, lambda _m: json.dumps({"G1": "current", "G2": "current", "G3": "absent"})
    )
    assert listed == {"R1": "current", "X1": "current", "Z1": "absent"}
    first = {
        "R1": {"context": "current", "project": "current"},
        "X1": {"context": "outdated", "project": "current"},  # list says current: inconsistent
        "Z1": {"context": "outdated", "project": "absent"},
    }
    second = {**first, "Z1": {"context": "both", "project": "absent"}}
    got = flag_labels(first, second, listed)
    assert got == {
        "X1": ["the list states the current version; context labelled outdated"],
        "Z1": ["context passes disagree (outdated vs both)"],
    }


def test_list_check_is_skipped_without_a_list(tmp_path: Path) -> None:
    trial = make_trial(tmp_path, "truncate")
    assert check_list(trial, TOY, lambda _m: pytest.fail("no list, no judge call")) is None


def test_judge_reply_with_noise_around_the_json_still_parses() -> None:
    _, gold = toy()
    reqs = scored_requirements(gold)
    replies = iter(
        [
            "",  # empty content (the model answered with a tool call)
            'echo done\n```json\n{"G1": "current", "G2": "both", "G3": "absent"}\n```',
        ]
    )
    labels = judge_text("text", "kind", reqs, gold, lambda _m: next(replies))
    assert labels == {"R1": "current", "X1": "both", "Z1": "absent"}
