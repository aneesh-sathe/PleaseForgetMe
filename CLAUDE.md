# PleaseForgetMe (Forget-Me-Now)

COMPSCI 621, Fall 2026. Team: Aneesh Sathe (@aneesh-sathe: harness, arms), Akarsh Gupta
(@Akarsh-dundun: task scripting, gold labels, eval). **Picking up work? Read "Resume here" below.**

**Question (revised, ADR-0015):** how do common context-compression designs affect forgetting current
requirements versus following outdated or withdrawn ones, and which wins when the compressed context
and the project (code, the agent's own tests) disagree? Originally: how compaction trades off
*active-requirement forgetting* against *stale-requirement adherence*. We run stock mini-swe-agent on SWE-Interact tasks with
scripted requirement revisions under five conditions (ADR-0017, 0019): `full`, `summary`, `truncate`
(keep-first cut-off), `recent` (recent-only cut-off), `truncate_spec` (keep-first + requirements list).
The original arms `pin_all`, `living_spec`, `oracle` stay implemented but are not run.

This file is the shared brain for humans and coding agents (`AGENTS.md` is a symlink to it).
Keep it short, true, and current. The details live in:

- [`docs/SPEC.md`](docs/SPEC.md): what we build and measure (the contract issues implement)
- [`docs/PLAN.md`](docs/PLAN.md): phases, milestones, dates, gates
- [`docs/decisions/`](docs/decisions/): ADRs (why things are the way they are)
- GitHub Issues + Milestones: the backlog (source of truth for work)

## Prerequisites
- macOS (Apple Silicon fine) or Linux, `git`, `gh` (logged in), [`uv`](https://docs.astral.sh/uv/).
- Docker Desktop running. On Apple Silicon enable Rosetta for amd64 emulation and set memory to
  about **16GB** (Settings -> Resources); the default (~7.6GB) is below what tasks request.
- An OpenRouter API key in `.env` (only needed for real runs; never for tests or CI).

## Setup
```bash
git clone git@github.com:aneesh-sathe/PleaseForgetMe.git && cd PleaseForgetMe
uv sync                                   # Python 3.13 venv with pinned deps
uv run pre-commit install
cp .env.example .env                      # add OPENROUTER_API_KEY for paid runs only
uv run pfm fetch-upstream                 # SWE-Interact at the pinned commit into .cache/
gh release download results-2026-10-29 && tar -xzf results-2026-10-29.tar.gz
    # past results (use the newest results-* release): trials, judge labels, extraction cache,
    # sweep resume state, the spend ledger, build/validation/ (#148). Without it a clone cannot
    # reproduce the tables or figures, and the budget guard thinks $0 is spent.
```

## Commands
```bash
uv run ruff check . && uv run ruff format --check .   # lint + format
uv run pyright                                          # types
uv run pytest -m "not docker"                           # fast unit tests (what CI runs)
uv run pytest -m docker                                 # Docker integration tests (local, $0)
uv run pfm convert <task_id>                            # tasks/<id> -> build/harbor/<id>
uv run pfm validate-task <task_id>                      # gold vs xprime checks in Docker
uv run pfm run <task_id> --arm full --seeds 1           # one trial per seed via Harbor (budget-guarded)
uv run pfm run <task_id> --arm summary \
    --model dots-studio/dots-3-note-preview:free --provider AtlasCloud   # $0 flow check
uv run pfm score <trial_dir> --task-id <task_id>        # label events -> runs/events.csv
uv run pfm sweep sweeps/pilot.yaml --dry-run            # plan + projected cost; drop --dry-run to run
                                                        # (resumable: finished trials never rerun)
uv run pfm sweep <spec> --launch-until 23:30            # paid sweeps: start in the 16:30-00:30 UTC window
# Pivot analysis (no model calls unless noted; run from the repo root):
uv run python analysis/metrics.py runs/sweeps/pivot-core --controls runs/sweeps/pilot  # rates, CIs
uv run python analysis/rule_location.py <sweeps>        # judge labels per rule (paid, cached)
uv run python analysis/locate_consistency.py <sweeps>   # 2nd judge pass + list check (paid, cached)
uv run python analysis/rule_location.py <sweeps> --drop-flagged   # report both views
uv run python analysis/figures.py runs/sweeps/pivot-core runs/sweeps/pivot-scaleup \
    --controls runs/sweeps/pilot --second-model runs/sweeps/second-model     # paper figures
uv run python analysis/sample_size.py                   # tasks needed for the claims (#15)
# After each sweep, publish a results snapshot (runs/ is gitignored and lives on one machine):
d=$(date +%F); tar -czf results-$d.tar.gz runs build/validation && shasum -a 256 results-$d.tar.gz \
    > results-$d.tar.gz.sha256 && gh release create results-$d results-$d.tar.gz* --notes "<sweeps added>"
```

## Status (update when a phase gate passes)
Complete for the Fall 2026 research artifact (Dec 7), spanning **three model families** (189 main
and control runs). Across 12 reviewed DeepSWE tasks on DeepSeek-V4.1-Flash-1017 (99 main runs),
pinning outdated opening instructions causes large stale adherence under both keep-first truncation
(67.7%) and LLM summary + pinned message 1 (`summary_pin` #143: 62.3% vs summary 3.2%, +59.1 pts).
Adding a one-sentence "check the code" warning (`truncate_nudge` #142) fails completely (69.1%).
First-party **OpenAI GPT-5.6 Luna** (ADR-0022, 6 pre-selected tasks, 30 runs) replicates and
strengthens every effect: 3.3% stale under `summary` (14.3% forgetting) vs **76.9%** under
`summary_pin` (+73.6 pts [56.2, 90.9]) and **92.6%** under `truncate` (+89.3 pts [70.1, 100.0]),
with `truncate_spec` cutting stale adherence by 71.2 pts to 21.4% (0% forgetting). On Qwen3.8-27B
(12 tasks, PR #150), the keep-first gap is smaller (18.0% vs 6.1%, +12.0 [-0.6, 26.8]). Rule-location
labels explain the three-model spectrum: under context-project contradiction, DeepSeek (77%) and
GPT-5.6 Luna (71%) obey outdated context whereas Qwen defers to the codebase (33%).

## Resume here (as of 2026-12-17; update when you finish or pick up work)
Phase P5' complete for the Dec 18 Gradescope Final Report & Artifact submission (all 3 model
families done, archived, and merged).
- **Done:** 12-task DeepSeek pivot (#31), 12-task Qwen3.8-27B replication (#140, PR #150), Qwen
  rule-location labels (#141), causal `truncate_nudge` (#142), realistic `summary_pin` (#143),
  third-model **OpenAI GPT-5.6 Luna** replication (ADR-0022, 30 runs + rule-location labels,
  `analysis/tables/third-model/`), 3-model `analysis/figures/models.*`, GitHub release
  `results-2026-12-03`, `$0` offline verification script (`scripts/reproduce.sh`), finalized
  Gradescope 5-part submission (`docs/submission/final_submission.pdf`), 5-page IEEE paper
  (`paper/main.pdf`), extended report (`docs/report/report.pdf`), and full reproducibility `README.md`.
- **Remaining manual chores:** make `aneesh-sathe/PleaseForgetMe` **Public** (or add course staff
  as collaborators) before Dec 18, upload `docs/submission/final_submission.pdf` to Gradescope,
  rotate/revoke the OpenRouter key (#146), and optionally submit `paper/main.pdf` to a Spring 2027
  workshop (e.g., ICLR 2027).
  Task sign-off (`reviewed_by`) is always a human's own handle; an agent never sets it alone.
- **Rules that bite:** no paid run without the team's OK; launch from the repo root (ledger path);
  keep the machine on power during sweeps (a sleeping Mac pauses runs). Only one machine runs paid
  sweeps (the ledger that enforces the cap is per machine; two ledgers can overspend it), and it
  publishes a results release after each sweep.

## Stack (pinned in `pyproject.toml` / `uv.lock`)
Python 3.13 · Harbor 0.24.0 (task runner, Docker env, verifier) · **mini-swe-agent 2.4.6 (stock
`InteractiveAgent` + stock `mini.yaml`, ADR-0011)** · LiteLLM 1.103.4 · Pydantic 2 · Typer · ruff ·
pyright · pytest. Model: `deepseek/deepseek-v4.1-flash-1017` (dated snapshot, ADR-0020) via OpenRouter,
provider pinned to DeepSeek. Upstream: scaleapi/SWE-Interact @ `b32f98c3`.

## Layout
```
src/pfm/        schemas convert scoring validate llm config cli extract accuracy sweep metrics locate
src/pfm/agent/  agent (scripted user) environment (Harbor transport) model (metering) policies harbor_agent
tasks/<id>/     script.yaml gold.yaml gold.patch xprime/*.patch probes/   (authored, committed)
tests/          unit tests (fake model, fake sandbox) + docker-marked integration tests
analysis/       metrics, rule location + consistency, figures, sample size, small tables
sweeps/         sweep specs (tasks x arms x seeds, budget) for `pfm sweep`
docs/           SPEC.md PLAN.md PROPOSAL-v2.md REPORT.md AUTHORING.md decisions/ research/ report/
paper/          workshop paper draft (main.tex; build with tectonic)
.cache/ build/ runs/                                                       (gitignored)
```

## Working on an issue (humans and agents)
1. Read the issue and the SPEC section it links. If they conflict, stop and ask in the issue.
2. Branch: `<github-handle>/<issue-number>-<short-slug>`. Never commit to `main` directly.
3. Test first where practical. No test, CI job, or default code path may call a paid API.
4. Commits: under 10 words, tagged `feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `delete:`, `chore:`.
5. PR body: what and why, `Closes #N`, how it was verified. CI (lint, types, unit tests) must be green.
6. A decision that changes SPEC behavior needs an ADR in the same PR.
7. Learned something durable (a pitfall, a command)? Add it here, concisely, in the same PR.
8. Bug fixes: reproduce end to end first (as a user would hit it), then fix.

## Invariants (do not break)
- Arms differ **only** in `pfm.agent.policies` output. Same model, prompts, tools, caps, summarizer.
- The agent is **stock mini-swe-agent**. Do not change its prompts, templates, tools, or control flow;
  the only overrides are the scripted-user input hook and the compaction hook (ADR-0011). Any new
  deviation from stock needs an ADR and a line in SPEC §5.1.
- The agent has no internet (ADR-0016): the upstream spec and solution are public. Never run the
  sweep with `allow_network`.
- The model never sees future turns, gold files, probes, or `xprime` patches. Probes live in `tests/`
  of the Harbor task, which is only copied in at verification.
- Every paid call goes through `BudgetGuard` and is recorded in `runs/ledger.jsonl`. Cap: $150 total.
- Always pin the OpenRouter provider (`allow_fallbacks=false`); third-party endpoints may be fp4.
- Never commit secrets, `.env`, `runs/`, `build/`, or `.cache/`.

## Key decisions (summary; ADRs are authoritative)
- The agent is stock mini-swe-agent; the human in its interactive mode is replaced by the turn
  script (ADR-0011). Tasks are single Harbor steps; compaction only at scripted turn boundaries
  (ADR-0001, 0009). Context ceiling 1M (the provider's window) is a safety limit, not a trigger.
- Compacted context = stock system message + stock instance message whose task is the summary
  (Codex-style prompt) + arm slot; caps `B_sum` 2,000, `B_slot` 1,500, `summary` gets 3,500
  (ADR-0005).
- Extraction reads user turns only and is cached and shared across arms (ADR-0006).
- Scripts use cross-cutting rules with units requested in phases (ADR-0007).
- Probes per requirement and unit, validated against `gold.patch` and `xprime.patch`; core-test
  failures score `broken` (ADR-0008).
- Python, unit-test-verified tasks only; pilot = tomlkit, httpx-json, sqlite-utils (ADR-0003).
- Pivot scope (ADR-0019): about 12 reviewed DeepSWE tasks; core 3 tasks x 5 conditions x 2 seeds,
  scale-up 9 tasks x 4 compressed conditions x 1 seed, controls, second model on 4 tasks.
- Cut-off conditions keep recent messages within the summary's budget (ADR-0017). Rule location =
  workspace snapshot + judge labels, hand-checked before claims (ADR-0018).
- Local Docker on Apple Silicon is the only compute (ADR-0010).

## Pitfalls
- Run seeds identify repeats and cache entries. They do not fix model randomness. In all 25
  archived `truncate_spec` trials the second compression retained both requirement lists.
- The Gradescope PDF uses the NeurIPS 2026 preprint style. Rebuild with
  ~~~
  (cd docs/submission && tectonic final_submission.tex)
  ~~~
  Revision b04a495 and release results-2026-12-03 passed offline reproduction. The script compares
  rates and differences for DeepSeek and Luna. Only 16 of 48 Qwen trials are archived.
- Paired differences use 2,000 task resamples. Figure rates use 4,000. The 27/30 label agreement
  was between two models, with human adjudication of the three disagreements only.
- SWE-Interact `task.toml` `language` metadata can be wrong (httpx-cookie-store says typescript; it is Python).
- Stock mini-swe-agent `DockerEnvironment` reports the **host** OS to the model; on a Mac that makes
  the prompt prescribe `sed -i ''` for a Linux container. `HarborMiniEnvironment` reports the
  container's OS.
- Stock `OpenRouterModel` hard-codes a 60s request timeout; we use stock `LitellmModel`
  (`openrouter/<model>`) with a configurable timeout instead.
- Stock cost tracking raises on models LiteLLM cannot price; we set `cost_tracking: ignore_errors`
  and take cost from OpenRouter's reported usage in the pfm ledger.
- mini-swe-agent is synchronous and Harbor is async: the agent runs in a worker thread and
  environment calls are scheduled on Harbor's loop (`run_coroutine_threadsafe`).
- OpenRouter free models allow 50 requests/day on accounts without credits; a full task needs more.
- LiteLLM rejects a top-level `reasoning_effort` for `openrouter/deepseek/deepseek-v4.1-flash` and
  stock `drop_params: true` silently drops it; pfm sends it as OpenRouter's `reasoning: {effort}`.
- DeepSeek bills half price in its off-peak window (16:30-00:30 UTC, OpenRouter passes it through);
  start sweeps inside it with `pfm sweep <spec> --launch-until 23:30` (a run takes about 0.4-0.7 h),
  and rerun the same command the next evening to resume.
- OpenRouter keys can carry their own spending limit, separate from account credit; a key at its
  limit returns 403 "Key limit exceeded" on every call. Check both before a sweep; `pfm sweep` stops
  after 3 errored trials in a row (rerun to retry them).
- Rule-location labels come from a judge and can be wrong: run `analysis/locate_consistency.py`
  on a sweep before `rule_location.py --drop-flagged`, and report both views (ADR-0018).
- Editing a post-compaction turn to remove a hint: keep everything the upstream tests check, or
  the agent builds something else in every condition (#124: dropping "per-path" turned the stats
  spec into a global counter). `validate-task` checks patches, not how the agent reads the text.
- Providers reserve the request's output budget inside the context window (DeepInfra Qwen3.8-27B:
  65,536 of 262,144), so `max_context_tokens` must be window minus that reservation, or requests
  are refused mid-run instead of compacting.
- OpenRouter can route a model id to a newer snapshot without notice (`deepseek-v4.1-flash` served
  `-1017` from 2026-10-19 on; ADR-0020). Request dated ids; the ledger's `served_model` and the
  `ModelMismatch` stop catch a change.
- An OpenRouter account that blocks providers which may train on paid prompts filters out
  DeepSeek's endpoint: 404 "No endpoints found ... Paid model training violation (account settings)".
- GitHub milestone `due_on` given as `T00:00:00Z` or `T23:59:59Z` can land on the wrong day; pass
  midday UTC (`T12:00:00Z`).
- `docker run -v` needs absolute host paths; resolve paths before building docker commands.
- Harbor's `network_mode = "no-network"` is rejected on Docker Desktop (its kernel lacks
  `CONFIG_NFT_FIB_INET`); pfm isolates the agent by disconnecting the container instead.
- Prefer rules implemented inside each unit (e.g. per-format parser code) over rules in shared code:
  a new unit that reuses shared code inherits the rule for free, so nothing can be forgotten.
- X' variants must be local (change one observable behavior). A global X' (e.g. "return a copy")
  breaks most upstream tests and leaves no rule-neutral core tests (see `docs/AUTHORING.md`).
- The usage ledger defaults to `runs/ledger.jsonl` relative to where `harbor`/`pfm run` is launched;
  always launch from the repo root so every run lands in the same ledger.
- Harbor's verifier reward is a single 0/1; per-test results come from our pytest plugin
  (`pfm_results.json` in the trial's verifier logs).
- SWE-bench Pro upstream tasks keep the reference patch in `tests/config.json` (`patch`, same as the
  `solve.sh` heredoc) and check out their test files at verify time (`before_repo_set_cmd`); there is
  no `solution.patch` / `test.patch`. Ignore their `steps/` directory.
- Parallel `validate-task` runs serialize on a machine-wide Docker lock (`$TMPDIR/pfm-docker.lock`);
  "waiting for the Docker lock" is normal.
- Task images may set `PYTEST_ADDOPTS` (SWE-bench Pro images built from their Dockerfile add
  `--reruns=3`); the probe runner clears it and passes its own options, so a flaky probe cannot pass
  on retry. Without `--continue-on-collection-errors`, one test file that fails to import aborts
  the whole probe session.
- Probes run in the same pytest session as upstream core tests: a probe that changes global import
  state (e.g. ansible's collection finder) must restore it in teardown, or core tests break.
- On macOS with a locked Keychain, `"credsStore": "desktop"` in `~/.docker/config.json` can hang
  `docker pull` indefinitely on public ECR images (triggering Harbor's 30-min start timeout). Run
  sweeps with a temporary `DOCKER_CONFIG` containing `{"auths":{}}` plus a symlink to
  `~/.docker/cli-plugins` and `DOCKER_HOST=unix://$HOME/.docker/run/docker.sock`.
