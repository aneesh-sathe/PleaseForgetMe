# 0001 Single-step tasks driven by a scripted turn driver

Status: accepted (2026-10-07)

## Context
SWE-Interact tasks use an LLM user simulator exposed as an MCP `ask_user` tool (the agent decides when
to talk) and split each task into 5 Harbor steps (plan, implement, handoff, write tests, handoff). The
plan step writes `/tmp/plan.md`, which the implement step reads back. The proposal needs fixed turn
scripts and compaction at scripted points.

## Decision
Convert each task to one Harbor step. Our agent plays a fixed turn script internally: user message,
agent works until it replies without a tool call (or hits 60 model calls), next message. Compaction
fires only at scripted turn boundaries. No user sidecar, no `plan.md`, no instruction to keep notes.

## Alternatives
- Keep the pull-based simulator: turn timing becomes agent-dependent, so compaction cannot be placed
  between X' and X reliably.
- Map each turn to a Harbor step: depends on Harbor step-resume semantics; no benefit over owning the loop.

## Consequences
- `/tmp/plan.md` would have been on-disk requirement memory in every arm; removing it removes a confound.
- Agents cannot get answers to questions; scripts must be self-contained and the system prompt says so.
- Agent-created note files are possible; they are logged and reported as a threat to validity.
