# 0009 Context ceiling is a safety limit, not the compaction trigger

Status: accepted (2026-10-07); ceiling amended 2026-10-16 (see Amendment)

## Decision
`max_context_tokens` (default 250K) is a driver setting checked against API-reported prompt tokens.
`full` crossing it ends the run as `context_overflow`; compacted arms crossing it before the next
scripted point get a logged emergency compaction. Compaction otherwise happens only at scripted points.

## Alternatives
Token-triggered compaction (like Codex or Claude Code): realistic, but fires at different points per
arm and run, may never fire in short sessions, and breaks placement between X' and X. Possible stretch
robustness check.

## Consequences
250K keeps the protocol portable to the Qwen3.8-27B fallback (262K window). Window size itself does
not affect cost. The pilot reports peak context per run.

## Amendment (2026-10-16): 1M tokens, not 250K
The 250K ceiling assumed it would rarely be hit. In the first pilot stage both full-history runs
reached it at turn 5-6 of 8, before the scored turns, and produced no data. On the DeepSeek
provider (1,048,576-token window) the same runs finished all 8 turns, peaking at 292K and 368K
tokens. The ceiling is now 1,000,000 tokens (the window minus room for the reply), still a safety
limit, never a trigger. Portability to the Qwen fallback (262K window) would need shorter
sessions; that is a fallback-only concern.
