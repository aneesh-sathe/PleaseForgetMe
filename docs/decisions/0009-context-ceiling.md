# 0009 Context ceiling is a safety limit, not the compaction trigger

Status: accepted (2026-10-07)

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
