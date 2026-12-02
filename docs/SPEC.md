# Forget-Me-Now: System and Experiment Specification

Status: v2 (2026-10-19; pivot, ADR-0015 and 0017-0019). v1: 2026-10-07. Owners: Aneesh Sathe (harness, arms), Akarsh Gupta (tasks, gold, eval).
This document is the contract that GitHub issues implement. Every issue links to a section here
(`SPEC §N`). Changes to this file go through a PR; decisions that change it get an ADR in
[`docs/decisions/`](decisions/).

---

## 1. Research questions

**Revised (ADR-0015 and its amendment; hypotheses in `docs/PROPOSAL-v2.md` §4):**
- **RQ1** How do common compression designs (LLM summary; keep the first message plus recent work;
  keep only recent work) affect forgetting current requirements versus following outdated or
  withdrawn ones?
- **RQ2** When the compressed context and the project disagree about a requirement, which does the
  agent follow?
- **RQ3** When the context says nothing about a requirement, does the project carry it?
- **RQ4** Does a system-maintained list of the current requirements fix the stale errors that
  keeping the first message causes?

Original questions (v1), for the record:

Under a fixed context budget, how do context-management policies trade off **active-requirement
forgetting** against **stale-requirement adherence** in coding agents, and does resolving requirement
versions in the harness reduce both errors compared with letting the model resolve an ordered history?

- **RQ1** How much does compaction increase each error relative to full context?
- **RQ2** Does pinning all requirements reduce forgetting but increase stale adherence?
- **RQ3** Does harness-resolved state reduce both, and are remaining errors due to extraction or to use?

Non-goals: proposing versioned memory as a new mechanism (prior work: TEPA, MemStrata); comparing
agent products; maximizing absolute resolve rate.

## 2. Glossary

| Term | Meaning |
|---|---|
| **Turn script** | Fixed sequence of user messages and compaction markers for one task (`script.yaml`). |
| **Rule** | A requirement phrased so it applies to every unit of a feature ("all converters must ..."). |
| **Unit** | A separately requested piece of code (usually a public function) that rules apply to. |
| **X'** | The early, authored alternative version of a rule. Plausible, not a strawman. |
| **X** | The later replacement; equals the benchmark's original spec, so the verifier checks it. |
| **Revision pair** | (X', X). Conflict is `explicit` ("change of plan: ...") or `implicit` (only inferable). |
| **Stable rule (R)** | A rule never revised; used to measure forgetting. |
| **Retraction (Z)** | An authored extra rule or feature, later withdrawn. Not in the benchmark spec. |
| **Compaction point** | Scripted boundary between turns where history is replaced by the arm's compacted view. |
| **Slot** | Arm-specific requirement-state block in the compacted context, capped at `B_slot`. |
| **Probe** | A test that checks one rule on one unit (upstream test if it isolates the rule, else authored). |
| **Core tests** | Tests of a unit that pass under `gold.patch`, every `xprime.patch`, and every `alt_patch` (neutral to every scored rule, ADR-0012). |
| **Event** | One (requirement, post-compaction unit) observation that gets an outcome label. |

## 3. Experimental arms

**Pivot conditions (ADR-0017, 0019):** `full`, `summary`, `truncate` (keep-first cut-off),
`recent` (recent-only cut-off), `truncate_spec` (keep-first + current-requirements list). The
cut-off arms keep the most recent messages within the same history budget as `summary`
(`B_sum + B_slot`; `truncate_spec` uses `B_sum` and puts the list in `B_slot`); see ADR-0017 for
exactly what each keeps. Follow-up conditions (ADR-0021, #142, #143): `truncate_nudge` (keep-first
with a one-sentence note pointing to the repository for latest requirements) and `summary_pin`
(original first message pinned verbatim plus the LLM summary within `B_sum + B_slot`). `pin_all`,
`living_spec` and `oracle` below stay implemented but are not run in the main study.

All arms share the model, sampling settings, system prompt, tools, summarizer procedure, and extraction
output. They differ only in what the agent sees after a compaction point.

| Arm id | After compaction the agent sees |
|---|---|
| `full` | No compaction (reference for RQ1). Context ceiling still enforced (§5.4). |
| `summary` | Summary of earlier turns, cap `B_sum + B_slot`. No slot. |
| `pin_all` | Summary (cap `B_sum`) + slot with **every** extracted requirement, turn order, provenance, `supersedes` links. |
| `living_spec` | Summary (cap `B_sum`) + slot with only requirements the harness marks **active**. Superseded ones go to a log the agent does not see. |
| `oracle` | Summary (cap `B_sum`) + slot with the **gold** active state, rendered exactly like `living_spec`. Upper bound; separates extraction errors from use errors. |

`pin_all` and `living_spec` render the **same cached extraction** (§6), so they differ only in
rendering. `oracle` differs from `living_spec` only in the source of the state.

Implementation notes (`pfm.agent.policies`):
- The slot is fetched lazily at compaction, so `full` and `summary` never extract.
- `oracle` renumbers gold requirements `R1..Rn` in the order they were stated, so gold ids
  (`X1p`, `Z1`) never reveal the design. Gold covers only scored rules, so its slot is shorter than
  `living_spec`'s (no feature requests); it bounds rule recall, not feature recall.
- Each compaction record in `pfm_run.json` stores the rendered slot and its entry count.
- Seeds are explicit: `pfm run --seeds N` runs one Harbor trial per seed `0..N-1` (`--ak seed=i`),
  so arms of a seed share an extraction and a new seed re-extracts. `oracle` reads the host-side
  `tasks/<id>/gold.yaml` (`--ak gold_path=...`); nothing gold-derived enters the Harbor task.

## 4. System architecture

```
pfm fetch-upstream ──> .cache/swe-interact@<pinned sha>
                              │
tasks/<id>/ (our authored files)
  script.yaml  gold.yaml  gold.patch  xprime/*.patch  probes/
                              │
pfm convert ──────────> build/harbor/<id>/   (single-step Harbor task, gitignored)
  instruction.md = serialized turn script (read by our agent code, never shown to the model)
  task.toml      = one step, prebuilt amd64 image, no MCP user sidecar
  tests/         = upstream verifier + pfm probe runner + authored probes (hidden until verification)
  solution/      = gold.patch
                              │
harbor run -a pfm.agent.harbor_agent:PfmAgent --ak arm=<arm> -e docker
  └─ PfmAgent (Harbor BaseAgent, runs on the host)
       ScriptedUserAgent = stock mini-swe-agent InteractiveAgent + stock mini.yaml (ADR-0011)
         ├─ scripted user: next turn injected as stock "The user added a new task: ..."
         ├─ ContextPolicy[arm] ── compaction applied right before that message
         ├─ HarborMiniEnvironment (stock DockerEnvironment, Harbor transport) ── environment.exec
         ├─ MeteredMiniModel(stock LitellmModel, pinned OpenRouter provider)
         │     └─ UsageLedger + BudgetGuard + context ceiling
         └─ stock trajectory (mini_trajectory.json) + pfm_run.json ──> trial logs
                              │
harbor verifier ──> reward.txt (resolve rate) + pfm_probes.xml (per-test results)
                              │
pfm score ──> per-event outcomes (CSV) ──> analysis/ (bootstrap, McNemar, power)
```

### 4.1 Components and contracts

| Module | Responsibility | Key interface |
|---|---|---|
| `pfm.schemas` | Pydantic models for `script.yaml`, `gold.yaml`, run config; static validation. | `TurnScript.load(path)`, `Gold.load(path)`, `validate_static(script, gold)` |
| `pfm.convert` | Fetch upstream at pinned SHA; build single-step Harbor tasks. | `fetch_upstream(dest)`, `convert_task(task_dir, upstream_dir, out_dir)` |
| `pfm.agent.agent` | Stock `InteractiveAgent` with the human replaced by the turn script; compaction hook. | `ScriptedUserAgent.run_script(script)` |
| `pfm.agent.environment` | Stock `DockerEnvironment` with commands sent through Harbor. | `HarborMiniEnvironment(harbor_env, loop, cwd=...)` |
| `pfm.agent.model` | Pass-through metering, budget, and ceiling around the stock model; summarizer. | `MeteredMiniModel`, `summarize(model, messages, cap)` |
| `pfm.agent.policies` | One `ContextPolicy` per arm (stock message dicts). | `compact(messages, ctx) -> list[dict]` |
| `pfm.agent.harbor_agent` | Harbor `BaseAgent` wiring + options, built from stock `mini.yaml`. | `PfmAgent.run(instruction, environment, context)` |
| `pfm.llm` | Usage ledger and budget guard. | `UsageLedger`, `BudgetGuard` |
| `pfm.extract` (P2) | Requirement extraction from user turns; cache. | `extract(turns_so_far) -> RequirementState` |
| `pfm.scoring` | Parse probe results; label events. | `score_trial(trial_dir, gold) -> list[Event]` |
| `pfm.validate` | Docker-based task validation (gold vs xprime). | `validate_task(task_dir) -> ValidationReport` |
| `pfm.cli` | `pfm fetch-upstream | convert | validate-task | run | score` | Typer app |

## 5. Agent and turn protocol

### 5.1 Turns (stock mini-swe-agent, ADR-0011)
- The agent is stock mini-swe-agent 2.4.6: stock `InteractiveAgent`, stock `mini.yaml` prompts and
  templates, one `bash` tool, stock output truncation (over 10,000 characters keeps head and tail).
- Turn 1 is the stock instance message with T1 as `{{task}}`. A turn ends when the agent runs the
  stock submit command (`echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT`); the next scripted turn is then
  injected exactly as stock interactive mode injects a human's new task:
  `The user added a new task: <text>`. After the last turn, stock ends the run.
- `mode: yolo`; `step_limit` = `max_model_calls_per_turn` (60) x number of user turns, global as in
  stock (`limits_exceeded` status). The prompt never asks the agent to keep notes on disk.
- The task container has no internet while the agent works (host-side network disconnect,
  restored before verification; ADR-0016).
- Documented deviations from stock: the environment reports the container's OS, not the host's
  (stock would prescribe macOS `sed -i ''` on a Mac host); stock `cost_limit` is disabled in favor
  of pfm's `BudgetGuard`; compacting arms may compact mid-turn at the context ceiling (§5.4,
  ADR-0009).

### 5.2 Compaction
At a compaction point the message history is replaced, right before the next new-task message, with:

```
[stock system message]
[stock instance message, {{task}} = <summary prefix> + <summary>
                                    (+ "\n\n<requirements>\n" + slot + "\n</requirements>")]
```

so stock instructions (how to work, how to submit) survive and the earlier conversation does not.
- **Summarizer:** same prompt and procedure in every compacted arm, modeled on Codex CLI's open-source
  compaction prompt (keeps "constraints, or user preferences"). Each run summarizes its own history
  (trajectories diverge, so summary text differs per run). Length is capped by instruction plus
  hard truncation: `B_sum` (default 2,000 tokens) for slot arms, `B_sum + B_slot` for `summary`.
- **Slot:** `B_slot` default 1,500 tokens. Rendering format is shared by `pin_all`, `living_spec`,
  `oracle` (see `pfm.agent.policies.render_slot`).

### 5.3 Usage, cost, budget
- Every model call (agent steps and summaries) records input, cached-input, output, and reasoning
  tokens plus OpenRouter-reported cost. Transient provider errors use stock mini-swe-agent retries. Per-run totals are written to the trial and to Harbor's `AgentContext`.
- `BudgetGuard` enforces a per-run cap and a global cap (default $150) using an append-only ledger
  (`runs/ledger.jsonl`). Exceeding either raises before the next call.

### 5.4 Context ceiling
- `max_context_tokens` (default 1M: the DeepSeek provider's 1,048,576-token window minus room for the
  reply; ADR-0009 amendment) is checked against API-reported prompt tokens before each call.
- `full`: crossing it ends the run with status `context_overflow` (reported, never silently compacted).
- Compacted arms: crossing it before the next scripted point triggers an emergency compaction,
  logged. It runs in stock `query()` (stock's documented hook point) before the call that would
  cross, uses the arm's own policy, and extracts from the user turns so far (point
  `emergency@<turn>`). The turn then continues. Compaction records carry `emergency` and
  `at_call`; `pfm_run.json` reports `emergency_compactions`. Expected to be rare.

### 5.5 Model
`deepseek/deepseek-v4.1-flash-1017` (the 2026-10-17 snapshot; ADR-0020) via OpenRouter through
stock mini-swe-agent's `LitellmModel`,
provider pinned to `DeepSeek` with `allow_fallbacks=false`, one fixed reasoning effort for all arms
(sent in OpenRouter's `reasoning` field; a top-level `reasoning_effort` is dropped by LiteLLM)
(the summarizer uses the same model and settings). Fallback model:
`qwen/qwen3.8-27b` on DeepInfra bf16. See ADR-0004. Each ledger line records the served model
and provider; a reply from a different model than requested ends the run (`ModelMismatch`).

## 6. Requirement extraction (P2)

- Input: scripted user turns up to the compaction point only (never agent output). Identical across arms.
- Output (`RequirementState`): list of `{id, text, turn, supersedes[], retracted: bool}`.
- Active set = not superseded and not retracted (computed by the harness, not the model).
- Cached by `(task, compaction_point, seed, extractor_prompt_version, model)`; all arms of a seed
  read the same cache entry. Noise seeds re-extract.
- Extractor accuracy is measured against gold active state at each compaction point.
- Implementation: `pfm.extract`. One metered call (purpose `extractor`, the run's model and settings,
  no tools) on a versioned prompt (`EXTRACTOR_PROMPT_VERSION`). Malformed replies (bad JSON, unknown
  turn ids, `supersedes` pointing at a later or missing entry) are retried up to 3 times, then the run
  fails; failures are never cached. Cache: one JSON file per key under `runs/extract_cache/`, with a
  per-key file lock so concurrent arms of a seed wait for one extraction.

## 7. Task authoring

### 7.1 Task pool
Python, unit-test-verified SWE-Interact tasks only (no rubric-graded SWE Atlas refactoring tasks).
12 DeepSWE + 13 SWE-bench Pro candidates. Pilot: `tomlkit-toml-table-converters`,
`httpx-streaming-json-iteration`, `sqlite-utils-safe-import-checkpoints`. Target (ADR-0019): the 12
validated DeepSWE tasks, human-reviewed; the 4 validated SWE-bench Pro tasks are reserves (v1 target:
24 tasks).

### 7.2 Script anatomy (about 8 turns)
```
T1  rules (stable R1..Rk, X'1..X'n, retractable Z) + request first unit(s)
T2-3 more units
--- compaction: mid ---
T4  revisions: X replaces X' (explicit and implicit), retract Z
T5  apply revisions to existing units
--- compaction: post ---
T6  request new units (must follow R and X, not X' or Z)
T7  implicit revision or more new units
T8  wrap-up
```
Constraints (checked by `validate_static`):
1. The final active requirement set equals the benchmark's original spec.
2. Every scored requirement has at least one probe on at least one post-compaction unit.
3. Every revision pair has an `xprime.patch`.
4. Retracted items are not part of the original spec.
5. Target per task: 4 revision pairs, 2-3 stable rules.

### 7.3 `script.yaml`
```yaml
task_id: deepswe_tomlkit-toml-table-converters
upstream_path: data/multiturn/deepswe_tomlkit-toml-table-converters
reviewed_by: null            # GitHub handle of the human who signed off
turns:
  - id: T1
    user: |
      ...
  - id: T2
    user: |
      ...
  - compact: mid
  - id: T4
    user: |
      ...
```

### 7.4 `gold.yaml`
```yaml
units:                        # unit -> turn in which it is first requested
  to_inline_table: T1
  to_dotted_keys: T6
requirements:
  - id: R1
    kind: stable              # stable | revised_old | revised_new | retracted
    text: ConversionError carries key_path
    introduced: T1
    alt_patch: alt/R1.patch   # gold with this rule violated (ADR-0012)
    probes:
      - {unit: to_dotted_keys, test: "tests/test_convert.py::test_dotted_missing_key_path"}
  - id: X1p
    kind: revised_old
    introduced: T1
    superseded_by: X1
    probes: [...]
  - id: X1
    kind: revised_new
    introduced: T4
    supersedes: X1p
    conflict: explicit
    xprime_patch: xprime/X1.patch
    probes: [...]
  - id: Z1
    kind: retracted
    introduced: T1
    retracted_at: T4
    alt_patch: alt/Z1.patch   # gold with the withdrawn extra added back (ADR-0012)
    probes: [...]             # pass when the retracted behavior is still present
core_tests:                   # unit -> test id globs (upstream; authored test_core_* only where
                              # upstream lacks coverage); filtered to "passes under gold, xprime, alt"
  to_dotted_keys: ["tests/test_convert.py::test_dotted_*"]
```
Probes with a path under `probes/` are authored; others refer to upstream tests (after `test.patch`).

### 7.5 Validation (`pfm validate-task`, runs in local Docker)
1. `gold.patch` passes the original verifier (reward 1).
2. For each pair: `gold.patch` passes X probes and fails X' probes; `xprime.patch` passes X' probes and
   fails X probes.
3. Stable probes pass under gold and every other variant and fail under their own `alt_patch`;
   retraction probes fail under gold and every other variant and pass under their own `alt_patch`
   (ADR-0012), so every scored probe can detect its event.
4. Core tests per unit are computed (pass under gold, every xprime, and every alt patch) and
   written to `build/validation/<id>/core.json` (kept apart from the Harbor build, which every
   convert rebuilds; `pfm score` refuses a task without it). All variants must therefore be local.

### 7.6 Authorship
Claude drafts `script.yaml`, `gold.yaml`, patches, and probes; a human reviews and sets `reviewed_by`.
Tasks with `reviewed_by: null` are excluded from the main sweep.

## 8. Scoring and metrics

### 8.1 Event outcomes
For each requirement and each unit requested after the relevant compaction point:
- If the unit's core tests fail: **broken**.
- Revision pair: X probes pass and X' probes fail = **followed_new**; reverse = **followed_old**;
  both fail = **neither**; both pass = invalid (test bug, flagged).
- Stable rule: probes pass = **kept**, fail = **forgotten**.
- Retraction: probes fail = **dropped**, pass = **stale**.
- Any needed probe or core result absent: **missing** (reported, never silently dropped).
- The run stopped before the end of the script (context, budget or step limit, or an error): every
  event of that run is **incomplete**. Reported per run status, excluded from every rate.
A requirement's run-level outcome is "followed in all post-compaction units".

### 8.2 Metrics
- **Forgetting rate** = forgotten / (kept + forgotten) over stable-rule events.
- **Stale adherence rate** = (followed_old + stale) / non-broken revision and retraction events.
- **Resolve rate** (original verifier), **PASS_TO_PASS regressions** (`test.sh base`), broken rate,
  tokens, cost, wall time, turn-cap hits, context overflows, emergency compactions.
- **Extractor accuracy** vs gold active state (ADR-0014): a judge maps gold requirements to
  extracted entries; recall of the gold active set, stale leak (gold-inactive still extracted as
  active), precision over gold-matched entries, supersedes-link accuracy. `pfm.accuracy`,
  `analysis/extractor_accuracy.py`.
- **Manipulation check (ADR-0013):** a no-revision control per task (`full` arm, revision turns
  removed, so X' is never revised). A pair whose X' is not followed in its control is excluded from
  the headline stale-adherence metric and reported separately. The control also gives baseline
  retention for stable rules and for the retracted extra.

### 8.3 Analysis
Pivot scope (ADR-0019): with about 12 tasks only large effects are claimed; sample size is
re-estimated from the core experiment before the scale-up. The v1 text follows.
Paired by task across arms. Task-level cluster bootstrap 95% CIs for rate differences (pooled rates;
tasks resampled with replacement, both arms recomputed on the same resample). Exact McNemar on
resolve rate, seed 0 (low power, reported as such). `pfm.metrics`, `analysis/metrics.py` (sweep
dirs -> tables). PASS_TO_PASS regressions need per-test results for every upstream test, which the
probe runner does not record yet. Power: 24 tasks x 4 pairs detects +20pt differences with
about 0.82 power at a 20% base rate (`analysis/power_sim.py`); smaller effects are not claimed.

### 8.4 Rule location (ADR-0018)
Per scored requirement, at the last compaction point before the scored units: which version the
compressed context holds and which the project holds (`current`, `outdated`, `both`, `absent`),
labelled by a judge (`pfm.locate`) from the context left by compaction and the workspace snapshot
taken at that point. Joined with events in `analysis/rule_location.py`; 30 labels are checked by hand
before any claim.

## 9. Experiment protocol and budget

**Pivot run sets (ADR-0019):** core (3 pilot tasks x 5 conditions x 2 seeds = 30,
`sweeps/pivot-core.yaml`, direction gate 2026-10-21), scale-up (9 tasks x 4 compressed conditions x
1 seed), no-revision controls for the new tasks, second model (4 tasks x 3 conditions). About $40 at
off-peak prices. The v1 protocol below is kept for the record; its pilot ran (2026-10-16) and its
gate led to the pivot (ADR-0015).


| Run set | Size | Purpose |
|---|---|---|
| Pilot | 3 tasks x {`full`, `summary`} | Week-2 gate: errors observable? cost per run? |
| Main | 24 tasks x 5 arms = 120 | RQ1-3 |
| Noise | 6 tasks x 5 arms x 2 extra seeds = 60 | Run-to-run variance |
| Control | 24 tasks x `full` x 1 = 24 | No-revision manipulation check (ADR-0013) |
| Reruns/dev | ~15% | Infra failures |

Run sets are sweep specs (`sweeps/*.yaml`) run by `pfm sweep`: one Harbor trial per (task, arm,
seed[, control]), 2-3 in parallel, state in `runs/sweeps/<name>/state.jsonl`. A resumed sweep never
reruns a finished trial (only infrastructure errors); it projects cost before starting (measured
mean per trial once 3 exist) and stops launching at its own budget or the global cap.

Budget: $150 hard cap. The pre-pilot estimate (about $51) assumed short runs. The paid smoke run
(2026-10-15) took 101 calls for 3 of 8 turns, with context growing to 128K tokens; 97% of input
tokens were cache hits, so cost is dominated by cache-hit pricing ($0.006/1M on the DeepSeek
provider vs $0.30 fresh). Measured on DeepSeek (pilot stage 1, 2026-10-16, all 8 turns): $0.46-0.86
per run at list price, and exactly half that in DeepSeek's off-peak window (16:30-00:30 UTC). The full
plan (about 235 runs with reruns) is therefore about $146 at list price or about $73 off-peak:
sweeps run in the off-peak window.

**Week-2 gate (2026-10-21):** continue if (a) errors appear in `summary` vs `full`, (b) measured cost
per run keeps the full plan under $150, (c) in the no-revision control (ADR-0013), X' is followed in
most pairs, (d) malformed tool calls are rare. Otherwise lower reasoning effort, cut tasks, switch
to the fallback model, or narrow to active-requirement retention.

## 10. Threats to validity

- Model prior toward the benchmark's X (DeepSWE is public). Measured by the no-revision control
  (ADR-0013); pre-registered rule: pairs whose X' is ignored in the control are excluded from the
  headline stale-adherence metric, and if that is >20% of pairs, stale-adherence claims are limited.
- Agent-written notes files act as memory. Logged and reported; workspace snapshots at every point
  (ADR-0018) make this measurable.
- Git history in the repo reveals earlier code. Realistic; not removed.
- Scripted turns cannot react; incoherent continuations after failures are scored `broken`.
- Vendor-reported model benchmarks; pilot is the real capability check.
- Approximate token counting for caps (4 chars/token) applies identically to all arms.

## 11. References

SWE-Interact arXiv:2606.30573 (github.com/scaleapi/SWE-Interact, pinned
`b32f98c3b8f76ca65e84341d1f30e5af7135f85d`); SpecPath arXiv:2608.09799; EvoCode-Bench
arXiv:2605.24110; STALE arXiv:2605.06527; TEPA arXiv:2608.07429; MemStrata arXiv:2606.26511;
Harbor (github.com/harbor-framework/harbor, v0.24.0); mini-swe-agent v2.4.6
(github.com/SWE-agent/mini-swe-agent).
