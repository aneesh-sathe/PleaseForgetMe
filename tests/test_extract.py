import json
import threading
import time
from pathlib import Path

import pytest

from pfm.extract import (
    EXTRACTOR_PROMPT_VERSION,
    CacheKey,
    ExtractionCache,
    ExtractionError,
    RequirementState,
    extract,
    extraction_messages,
    parse_state,
)
from pfm.schemas import TurnScript

TOY = Path(__file__).parent / "fixtures" / "tasks" / "toy_textkit" / "script.yaml"


def req(id: str, turn: str, supersedes: list[str] | None = None, retracted: bool = False) -> dict:
    return {
        "id": id,
        "text": f"text of {id}",
        "turn": turn,
        "supersedes": supersedes or [],
        "retracted": retracted,
    }


# Toy script at the post point: T1 states R1-R4, T4 replaces lowercase (R2) and withdraws R3.
POST_STATE = {
    "requirements": [
        req("R1", "T1"),  # TypeError on non-str
        req("R2", "T1"),  # lowercase output
        req("R3", "T1", retracted=True),  # empty-input warning
        req("R4", "T1"),  # slugify
        req("R5", "T2"),  # truncate
        req("R6", "T4", supersedes=["R2"]),  # preserve case
    ]
}


class FakeModel:
    def __init__(self, *replies: str, delay: float = 0.0) -> None:
        self.replies = list(replies)
        self.calls: list[list[dict]] = []
        self.delay = delay

    def __call__(self, messages: list[dict]) -> str:
        self.calls.append(messages)
        time.sleep(self.delay)
        return self.replies[min(len(self.calls), len(self.replies)) - 1]


@pytest.fixture
def toy_turns():
    script = TurnScript.load(TOY)
    post = next(p for p in script.compaction_points if p.name == "post")
    return script.user_turns[: post.n_before]


def test_prompt_holds_only_user_turns_tagged_by_id(toy_turns) -> None:
    (message,) = extraction_messages(toy_turns)
    assert message["role"] == "user"
    assert "[T1]\nWe're building small text helpers" in message["content"]
    assert "[T5]\nUpdate slugify and truncate accordingly." in message["content"]
    assert "[T6]" not in message["content"]  # nothing after the compaction point


def test_parse_accepts_fenced_json() -> None:
    text = "```json\n" + json.dumps(POST_STATE) + "\n```"
    state = parse_state(text, ["T1", "T2", "T4", "T5"])
    assert [r.id for r in state.requirements] == ["R1", "R2", "R3", "R4", "R5", "R6"]


@pytest.mark.parametrize(
    ("reqs", "message"),
    [
        ([req("R1", "T9")], "cites turn T9"),
        ([req("R1", "T1", ["R2"]), req("R2", "T1")], "not an earlier entry"),
        ([req("R1", "T1", ["R1"])], "not an earlier entry"),
        ([req("R1", "T1"), req("R1", "T1")], "duplicate id"),
        ([{"id": "X1", "text": "t", "turn": "T1"}], "malformed"),
    ],
)
def test_parse_rejects_bad_links_and_turns(reqs: list[dict], message: str) -> None:
    with pytest.raises(ExtractionError, match=message):
        parse_state(json.dumps({"requirements": reqs}), ["T1"])


def test_parse_rejects_non_json() -> None:
    with pytest.raises(ExtractionError, match="malformed"):
        parse_state("Here are the requirements: R1 ...", ["T1"])


def test_harness_computes_active_set() -> None:
    state = RequirementState.model_validate(POST_STATE)
    assert [r.id for r in state.active()] == ["R1", "R4", "R5", "R6"]


def test_supersession_chain_keeps_only_latest() -> None:
    state = RequirementState.model_validate(
        {"requirements": [req("R1", "T1"), req("R2", "T2", ["R1"]), req("R3", "T4", ["R2"])]}
    )
    assert [r.id for r in state.active()] == ["R3"]
    assert state.superseded_by() == {"R1": "R2", "R2": "R3"}


def test_slot_views_share_one_extraction() -> None:
    state = RequirementState.model_validate(POST_STATE)
    everything = {e.id: e for e in state.slot_entries("all")}
    assert everything["R2"].status == "superseded"
    assert everything["R2"].superseded_by == "R6"
    assert everything["R3"].status == "retracted"
    assert everything["R6"].supersedes == ("R2",)
    active = state.slot_entries("active")
    assert [e.id for e in active] == ["R1", "R4", "R5", "R6"]
    assert all(e.status == "active" for e in active)


def test_extract_retries_malformed_output(toy_turns) -> None:
    model = FakeModel("not json", json.dumps(POST_STATE))
    state = extract(toy_turns, model)
    assert len(model.calls) == 2
    assert len(state.requirements) == 6


def test_extract_gives_up_after_attempts(toy_turns) -> None:
    model = FakeModel("not json")
    with pytest.raises(ExtractionError, match="after 3 attempts"):
        extract(toy_turns, model)
    assert len(model.calls) == 3


def key(seed: int = 0, **kw: str) -> CacheKey:
    return CacheKey(task_id="toy_textkit", point="post", seed=seed, model="openrouter/x/y", **kw)


def test_cache_reuses_extraction_across_arms_and_reruns(tmp_path: Path, toy_turns) -> None:
    model = FakeModel(json.dumps(POST_STATE))
    first = ExtractionCache(tmp_path).get_or_extract(key(), toy_turns, model)
    # Another arm of the same seed, and a re-run of the sweep with a fresh cache object.
    again = ExtractionCache(tmp_path).get_or_extract(key(), toy_turns, model)
    assert again == first
    assert len(model.calls) == 1


def test_cache_key_separates_seed_prompt_version_and_model(tmp_path: Path, toy_turns) -> None:
    model = FakeModel(json.dumps(POST_STATE))
    cache = ExtractionCache(tmp_path)
    cache.get_or_extract(key(), toy_turns, model)
    cache.get_or_extract(key(seed=1), toy_turns, model)  # noise seed re-extracts
    cache.get_or_extract(key(prompt_version="extract-v2"), toy_turns, model)
    cache.get_or_extract(CacheKey("toy_textkit", "post", 0, "openrouter/other"), toy_turns, model)
    assert len(model.calls) == 4
    record = json.loads(cache.path(key()).read_text())
    assert record["key"]["prompt_version"] == EXTRACTOR_PROMPT_VERSION
    assert cache.path(key()).name == "openrouter_x_y.json"


def test_concurrent_arms_wait_for_one_extraction(tmp_path: Path, toy_turns) -> None:
    model = FakeModel(json.dumps(POST_STATE), delay=0.2)
    results: list[RequirementState] = []

    def arm() -> None:
        results.append(ExtractionCache(tmp_path).get_or_extract(key(), toy_turns, model))

    threads = [threading.Thread(target=arm) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(model.calls) == 1
    assert len(results) == 4
    assert all(r == results[0] for r in results)


def test_failed_extraction_is_not_cached(tmp_path: Path, toy_turns) -> None:
    cache = ExtractionCache(tmp_path)
    with pytest.raises(ExtractionError):
        cache.get_or_extract(key(), toy_turns, FakeModel("not json"))
    assert cache.get(key()) is None
