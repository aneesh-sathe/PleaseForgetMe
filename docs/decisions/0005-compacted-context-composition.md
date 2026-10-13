# 0005 Compacted context = shared summary + arm slot, equal caps

Status: accepted (2026-10-07)

## Context
The proposal says every arm reserves the same token slot for requirement state, but not what else a
compacted context contains. If slot arms got only requirements, they would also lose the progress
summary, and arms would differ in two ways.

## Decision
Compacted context = system prompt + progress summary + arm slot + next user turn. The summarizer uses
the same prompt and procedure in every compacted arm (modeled on Codex CLI's open-source
`codex-rs/prompts/templates/compact/prompt.md`, which keeps "constraints, or user preferences").
Caps: `B_sum` 2,000 tokens for slot arms; `summary` gets `B_sum + B_slot` = 3,500 so totals match;
`B_slot` 1,500. Tool outputs truncated to 8K tokens in all arms. Token counts for caps use 4 chars/token.

## Consequences
`summary` is a production-grade baseline, not a strawman. Each run summarizes its own history, so
summary text differs across runs while the procedure is identical. Caps are tuned in the pilot; a
change gets a new ADR.

## Update (2026-10-13, ADR-0011)
With stock mini-swe-agent, a compacted history is `[stock system message, stock instance message]`
with the summary (and slot) as the instance template's `{{task}}`, so stock instructions survive.
Tool output truncation is stock (outputs over 10,000 characters keep the first and last 5,000).
