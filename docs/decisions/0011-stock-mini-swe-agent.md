# 0011 Stock mini-swe-agent with a scripted user

Status: accepted (2026-10-13). Supersedes 0002.

## Context
The study manipulates one thing: what the agent sees after a compaction point. Reviewers must be
able to verify that nothing else differs from a standard agent, and results should speak for a
recognized agent rather than a bespoke one. ADR-0002's LangChain + deepagents loop worked but was a
custom harness with several hidden default behaviors we had to find and disable.

## Decision
Use stock mini-swe-agent 2.4.6 (the SWE-bench bash-only reference agent) as a library on the host:
- Stock `InteractiveAgent`, stock `mini.yaml` (system/instance templates, observation and
  format-error templates, env vars), stock `LitellmModel` (stock retries), stock tool-call format.
- Stock interactive mode already continues after a submit by injecting
  `The user added a new task: <text>`. We replace the human with the turn script by overriding the
  one method where stock reads human input (`_prompt_and_handle_slash_commands`).
- Compaction (the manipulation) is applied in an `add_messages` extension right before that
  new-task message, so every tool call stays paired with its result. A compacted history is
  `[stock system message, stock instance message with the compacted state as {{task}}]`.
- `mode: yolo`; stock `confirm_exit: true`; `step_limit` = 60 x number of user turns (global, as
  stock); stock `cost_limit` disabled because pfm's `BudgetGuard` enforces the budget.
- Commands run in the Harbor container through a `DockerEnvironment` subclass that changes only the
  transport (stock `bash -lc`, stderr merged, stock env vars and 30s timeout, stock submit check).
- Metering, budget, and the context ceiling live in a pass-through wrapper around the stock model;
  when they trip they raise stock `LimitsExceeded`, so stock code ends the run.
- Removed: our LangChain driver, deepagents tools, our retry layer, and the dependencies.

## Documented deviations from stock
1. The environment reports the container's OS. Stock reports the host's (`platform.uname()`), which
   on a macOS host makes the stock prompt prescribe BSD `sed -i ''` for a Linux container.
2. Turns end with the stock submit command, then the next scripted task is injected (stock
   interactive behavior); a per-turn call cap is replaced by stock's global `step_limit`.

## Verification (spike, 2026-10-13)
$0 Harbor run with stock `DeterministicToolcallModel`: 5 turns, two compactions, reward 1, events
scored correctly. Real free model (`dots-3-note-preview`) on the toy task, `summary` arm: all five
turns ended via submit, both compactions applied, 38 calls metered with OpenRouter-reported cost and
cache counts, model shown the container OS (Linux).

## Consequences
The agent is recognizable and auditable; arm differences live in `pfm.agent.policies`. Edits happen
through bash only; the pilot's `broken` rate measures whether that hurts, with adding one edit tool
as the fallback. Per-turn caps are no longer separate from the run's global step limit.
