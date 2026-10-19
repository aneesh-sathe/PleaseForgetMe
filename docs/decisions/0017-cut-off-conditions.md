# 0017 Cut-off conditions: keep-first, recent-only, keep-first + list

Status: accepted (2026-10-19). Extends 0005 and 0015; details SPEC §3.

## Context
ADR-0015 and its amendment make cut-off compression (dropping old messages instead of summarizing
them) a main condition. The policies were built during the pivot (`truncate` 2026-10-16,
`truncate_spec` and `recent` 2026-10-17) but their exact content, and how they keep budgets equal to
`summary`, was recorded only in code. ADR-0005 describes summary-based compaction only.

## Decision
Three cut-off conditions, all in `pfm.agent.policies`, all applied at the scripted compaction points:

| Condition | Arm id | Context after compaction |
|---|---|---|
| Keep-first cut-off | `truncate` | stock system message, the original first instance message (T1 rules and task), most recent messages within `B_sum + B_slot` |
| Recent-only cut-off | `recent` | stock system message, stock instance message whose task is a fixed neutral text ("Continue the work in this repository. The developer's earlier messages are no longer available; the repository holds the work so far."), most recent messages within `B_sum + B_slot` |
| Keep-first + list | `truncate_spec` | as `truncate`, but the recent messages fill `B_sum` and the current-requirements list (the `living_spec` view of the shared extraction, ADR-0006, rendered by `render_slot` within `B_slot`) is appended to the first instance message in `<requirements>` tags |

- "Most recent messages" (`_recent_tail`): walk back from the newest message while the serialized
  content and tool calls fit the character budget (4 chars/token, as every cap); never start the
  tail with a tool result whose call was dropped.
- Budgets match every other compacted arm: `B_sum + B_slot` = 3,500 tokens of history in total.
  The keep-first conditions additionally keep T1, which `summary` replaces by its summary; T1 is
  part of the design (it is what such agents keep), not counted against the budget.
- `recent` keeps the stock instance message so stock instructions (how to work, how to submit)
  survive, as in every arm (ADR-0011). Its neutral task text tells the agent that earlier messages
  are gone, which is what a recent-only agent would know.

## Alternatives
- Count T1 against the tail budget: the keep-first tail would shrink with T1's length and differ
  across tasks. Rejected; T1 is reported per task instead.
- Keep-first + the gold list (an oracle for the list condition): separates a wrong list from an
  ignored list cleanly, but adds a sixth condition. Deferred: extractor accuracy on the list runs
  (ADR-0014) answers the same question at no run cost.
- Summary + list (`living_spec`) as the list condition: tests the list where summary already has
  almost no errors (pilot), so it cannot show a rescue.

## Consequences
The five pivot conditions are `full`, `summary`, `truncate`, `recent`, `truncate_spec`. The arms
invariant still holds: they differ only in policy output. `pin_all`, `living_spec` and `oracle`
stay implemented and tested but are not run in the main study (ADR-0019).
