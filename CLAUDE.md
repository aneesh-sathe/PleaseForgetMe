# PleaseForgetMe (Forget-Me-Now)

COMPSCI 621, Fall 2026. Team: Aneesh Sathe (@aneesh-sathe: harness, arms), Akarsh Gupta
(@Akarsh-dundun: task scripting, gold labels, eval).

**Question:** under a fixed context budget, how do context-management policies trade off
*active-requirement forgetting* against *stale-requirement adherence* in coding agents, and does
harness-resolved requirement state reduce both? We run a custom agent on SWE-Interact tasks with
scripted requirement revisions under five arms: `full`, `summary`, `pin_all`, `living_spec`, `oracle`.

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
```

## Commands
```bash
uv run ruff check . && uv run ruff format --check .   # lint + format
uv run pyright                                          # types
uv run pytest -m "not docker"                           # fast unit tests (what CI runs)
uv run pytest -m docker                                 # Docker integration tests (local, $0)
uv run pfm convert <task_id>                            # tasks/<id> -> build/harbor/<id>
uv run pfm validate-task <task_id>                      # gold vs xprime checks in Docker
uv run pfm run <task_id> --arm full                     # one trial via Harbor (budget-guarded)
uv run pfm run <task_id> --arm summary \
    --model dots-studio/dots-3-note-preview:free --provider AtlasCloud   # $0 flow check
uv run pfm score <trial_dir> --task-id <task_id>        # label events -> runs/events.csv
```

## Status (update when a phase gate passes)
P1 infra done (#1-#9): schemas, conversion, sandbox, ledger/budget, `full` + `summary` arms, turn
driver, probes, scoring, `validate-task`, $0 Harbor end-to-end test. Pilot task 1 (tomlkit) validates;
awaiting human review (#10). Next: pilot tasks 2-3 (#11, #12), then the paid smoke run (#13).

## Stack (pinned in `pyproject.toml` / `uv.lock`)
Python 3.13 · Harbor 0.24.0 (task runner, Docker env, verifier) · LangChain 1.4.3 `create_agent` ·
deepagents 0.7.23 (`FilesystemMiddleware`, `BaseSandbox` only) · langchain-openrouter 0.2.9 ·
Pydantic 2 · Typer · ruff · pyright · pytest. Model: `deepseek/deepseek-v4.1-flash` via OpenRouter,
provider pinned to DeepSeek. Upstream: scaleapi/SWE-Interact @ `b32f98c3`.

## Layout
```
src/pfm/        schemas/ convert/ agent/ (driver, policies, sandbox, harbor_agent) llm/ scoring/ validate/ cli.py
tasks/<id>/     script.yaml gold.yaml gold.patch xprime/*.patch probes/   (authored, committed)
tests/          unit tests (fake model, fake sandbox) + docker-marked integration tests
analysis/       power simulation, notebooks, small summary tables
docs/           SPEC.md PLAN.md decisions/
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
- No summarization middleware, subagents, todo lists, or file offloading in the agent (ADR-0002).
- The model never sees future turns, gold files, probes, or `xprime` patches. Probes live in `tests/`
  of the Harbor task, which is only copied in at verification.
- Every paid call goes through `BudgetGuard` and is recorded in `runs/ledger.jsonl`. Cap: $150 total.
- Always pin the OpenRouter provider (`allow_fallbacks=false`); third-party endpoints may be fp4.
- Never commit secrets, `.env`, `runs/`, `build/`, or `.cache/`.

## Key decisions (summary; ADRs are authoritative)
- Tasks are single Harbor steps; our agent plays a fixed turn script; compaction only at scripted turn
  boundaries (ADR-0001, 0009). Context ceiling 250K is a safety limit, not a trigger.
- Compacted context = system prompt + progress summary (Codex-style prompt) + arm slot; caps
  `B_sum` 2,000, `B_slot` 1,500, `summary` gets 3,500; tool output 8K (ADR-0005).
- Extraction reads user turns only and is cached and shared across arms (ADR-0006).
- Scripts use cross-cutting rules with units requested in phases (ADR-0007).
- Probes per requirement and unit, validated against `gold.patch` and `xprime.patch`; core-test
  failures score `broken` (ADR-0008).
- Python, unit-test-verified tasks only; pilot = tomlkit, httpx-json, sqlite-utils (ADR-0003).
- 24 tasks x 4 revision pairs; claims limited to effects of 20 points or more (SPEC §8.3).
- Local Docker on Apple Silicon is the only compute (ADR-0010).

## Agent tooling in this repo
- `.claude/skills/`: vendored official LangChain skills (`langchain-middleware`, `deep-agents-core`,
  `deep-agents-memory`, `langchain-fundamentals`, `langchain-dependencies`). Use them before writing
  LangChain/deepagents code.
- `.mcp.json`: LangChain docs MCP server (`https://docs.langchain.com/mcp`) for current API docs.

## Pitfalls
- SWE-Interact `task.toml` `language` metadata can be wrong (httpx-cookie-store says typescript; it is Python).
- deepagents `FilesystemMiddleware` evicts large tool results **and large human messages** to files by
  default; both limits must be `None` for this study.
- deepagents `BaseSandbox` async methods route through `aexecute`/`aupload_files`/`adownload_files`;
  implement those natively over Harbor's async environment.
- `ChatOpenRouter(timeout=...)` is in **milliseconds** (maps to SDK `timeout_ms`); seconds silently
  become sub-second timeouts that retry for minutes.
- `docker run -v` needs absolute host paths; resolve paths before building docker commands.
- X' variants must be local (change one observable behavior). A global X' (e.g. "return a copy")
  breaks most upstream tests and leaves no rule-neutral core tests (see `docs/AUTHORING.md`).
- The usage ledger defaults to `runs/ledger.jsonl` relative to where `harbor`/`pfm run` is launched;
  always launch from the repo root so every run lands in the same ledger.
- Harbor's verifier reward is a single 0/1; per-test results come from our probe runner's junit XML.
