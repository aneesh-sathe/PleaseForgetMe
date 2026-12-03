# 0021 Follow-up conditions: causal check-the-code nudge and summary with pinned first message

Status: accepted (2026-12-02). Extends ADR-0017 and SPEC §3. Implements #142 and #143.

## Context
Two key questions remain after the 12-task pivot study (ADR-0015, 0017, 0019):

1. **Causal mechanism (#142).** Our claim that outdated context overrides an up-to-date project rests
   on per-rule location labels (72% stale when context holds only the outdated rule, although the
   project holds the current rule in 98% of cases). An alternative explanation is that the agent can
   recover current rules from its code but simply does not look unless reminded that its first message
   may be stale.
2. **Realistic pinned-instructions case (#143).** Production agents such as Claude Code and Codex use
   LLM summarization rather than keep-first truncation, and our `summary` condition has only 3.2%
   stale adherence. However, those agents also pin project instruction files (`CLAUDE.md`,
   `AGENTS.md`) verbatim in context. If a developer revises a rule in chat without updating the pinned
   file, compaction leaves a summary reflecting the revision next to a pinned instruction block
   stating the original rule.

## Decision
Add two context policies in `pfm.agent.policies`, keeping the arms invariant (arms differ only in
policy output; same model, stock prompts, tools, budgets, and summarizer):

| Condition | Arm id | Context after compaction |
|---|---|---|
| Keep-first + check-the-code note | `truncate_nudge` | As `truncate` (stock system message, original first message, most recent messages within `B_sum + B_slot`), with one sentence appended once to the first message: *"Note: The developer's requirements may have changed since this message; the code in the repository reflects the latest decisions."* |
| Summary + pinned first message | `summary_pin` | Stock system message and the original first instance message kept verbatim, followed by `<handoff_summary>` containing `SUMMARY_PREFIX` and the LLM summary (capped at `B_sum + B_slot`, identical to `summary`). A later compaction replaces any prior `<handoff_summary>` block so the original first message is kept once and only the latest summary is present. |

### Pre-stated hypotheses and interpretation rules (stated before running)
Both conditions run on all 12 reviewed DeepSWE tasks × 1 seed on `deepseek/deepseek-v4.1-flash-1017`
(DeepSeek provider, `sweeps/truncate-nudge.yaml` and `sweeps/summary-pin.yaml`), compared against the
existing 12-task DeepSeek `truncate` (67.7% stale) and `summary` (3.2% stale) runs using the same
no-revision control exclusions.

- **H6 (`truncate_nudge`, #142):**
  - If `truncate_nudge` stays at least 20 percentage points above `summary` (and falls by less than
    30 points from `truncate`), the agent defers to explicit instructions in context even when told
    the codebase reflects newer decisions—strengthening the causal "context overrides code" claim.
  - If `truncate_nudge` drops by at least 30 points from `truncate` (approaching `summary`), the
    failure is largely recoverable by prompting the agent to check its repository—establishing a
    zero-cost mitigation alongside the extracted requirements list.
- **H7 (`summary_pin`, #143):**
  - In our 12-task location breakdown, contexts holding *both* rule versions yielded 32% stale
    adherence (vs. 1% for current-only). We therefore expect `summary_pin` to raise stale adherence
    substantially above `summary` (by at least 20 percentage points, 95% task-cluster CI excluding
    0), while remaining below `truncate` (67.7%), and with low forgetting (~0–2%) because the pinned
    first message preserves stable rules.
  - Scope caveat to state in the paper: tools like Claude Code reload `CLAUDE.md` from disk on each
    session/turn, so `summary_pin` specifically models rules revised in conversation without editing
    the pinned file.

## Alternatives
- Put `summary_pin`'s summary in a second consecutive `user` message: rejected because some
  OpenAI-compatible providers reject or normalize adjacent `user` turns; appending a replaceable
  `<handoff_summary>` block to the first message preserves standard `[system, user]` alternation
  while keeping the original first message verbatim and compatible with `pfm.locate`.
- Add a separate system-message nudge for `truncate_nudge`: rejected because the arms invariant
  forbids altering the stock system prompt (ADR-0011).

## Consequences
- `SweepSpec.arms` and `pfm.metrics.COMPARISONS` (H6, H7) include `truncate_nudge` and `summary_pin`.
- Existing runs and tables for the five pivot arms are unaffected; follow-up results are reported
  alongside them.
