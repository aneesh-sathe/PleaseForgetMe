# 0013 No-revision control replaces the between-turn manipulation check

Status: accepted (2026-10-15). Amends SPEC §8.2, §9, §10.

## Context
`followed_new` only shows memory if the agent would otherwise have followed X'. If the model prefers
upstream's X regardless (prior from public benchmarks, or X simply being the more natural design),
a revision pair measures nothing. SPEC §8.2 planned to check this by silently running X' probes
between T3 and T4. That cannot work for our tasks: every probe targets a unit requested after the
`post` compaction (T6-T7), so at T3 no probed code exists, and most pairs are forward-looking by
design (X' is stated and revised before any code it governs exists, so it cannot be inherited from
code). Adding probes on earlier units would mean extra authoring per task and would measure a
different unit than the one scored.

## Decision
Measure the prior with a **no-revision control**: the same task with every revision turn removed
(the turns that state an X or withdraw a retraction), run in the `full` arm, one seed per task.
X' is then stated and never changed, so X' probes on the post-compaction units show whether the
agent follows X' when nothing tells it otherwise.
- `TurnScript.control(gold)` builds the control script; static validation requires that revision
  turns state only revisions (no units, no other rules), so removing them changes nothing else.
- `pfm run --control` (full arm only); trials record `variant: control`; scoring reuses the main
  script's units, so a control pair scored `followed_old` means "X' followed".
- Pre-registered rule: a pair whose X' is not followed in its control run is excluded from the
  headline stale-adherence metric and reported separately. If more than 20% of pairs are excluded,
  stale-adherence claims are reported as limited.
- Gate (c) of the week-2 gate uses the control on the pilot tasks.

## Consequences
One extra `full` run per task (24 runs, about +20% cost). The control also gives baselines for
stable-rule retention and for keeping the retracted extra (Z stays active in the control) without
any revision pressure. The between-turn probe mechanism (#19's original scope) is not built.
