# 0019 Scope after the pivot: tasks, conditions, run sets, budget

Status: accepted (2026-10-19). Supersedes the scope parts of SPEC §7.1, §8.3, §9 (24 tasks,
5 original arms, noise seeds). Proposal: `docs/PROPOSAL-v2.md`.

## Context
The original plan was 24 tasks x 5 arms (`full`, `summary`, `pin_all`, `living_spec`, `oracle`)
plus noise seeds and controls (about 235 runs). The pilot showed almost no errors under summary
compression (ADR-0015), so the summary-based arms would all look alike. The pivot needs different
conditions, and the paper deadline (workshop, mid-November) and the budget ($150 cap, about $32
spent) favour fewer, better-reviewed tasks.

## Decision
- **Conditions:** `full`, `summary`, `truncate`, `recent`, `truncate_spec` (ADR-0017).
- **Tasks:** about 12 human-reviewed DeepSWE tasks: the 3 pilot tasks (reviewed) and the 9 other
  validated DeepSWE tasks once reviewed (`reviewed_by`). SWE-bench Pro authoring stops; its 4
  validated tasks stay as unreviewed reserves.
- **Run sets:**

  | Run set | Size | Purpose |
  |---|---|---|
  | Core | 3 pilot tasks x 5 conditions x 2 seeds = 30 | H1-H5 on new runs; direction gate 2026-10-21 |
  | Scale-up | 9 tasks x 5 conditions x 1 seed = 45 (full added 2026-10-21) | generality across tasks; H1 on 12 tasks |
  | Controls | 1 no-revision control per new task = 9 (ADR-0013) | exclude pairs whose X' is ignored |
  | Second model | 4 tasks x {`summary`, `truncate`, `truncate_spec`} = 12 | not one model's quirk |
  | Reruns | about 10% | infrastructure failures |

  More tasks rather than more seeds, because analysis resamples tasks (SPEC §8.3).
- **Claims:** task-level bootstrap CIs; with about 12 tasks only large effects are claimed (the
  pre-stated H2 threshold is 30 points); sample size is re-estimated from core-experiment rates
  before the scale-up.
- **Budget:** about $40 for the runs above at off-peak prices, about $70-75 in total with what is
  spent. Every run goes through the existing budget guard.
- **Kept, not run:** `pin_all`, `living_spec`, `oracle`, project cleaning (`scrub_workspace`),
  the distance variant and the pressure-test specs stay in the code and tests.

## Alternatives
- Keep the 24-task plan with new conditions: about 2x the cost and authoring time, past the
  workshop deadline.
- Two seeds on every scale-up task: halves the number of tasks for the same money; tasks vary more
  than seeds.
- Finish the SWE-bench Pro tasks: they take the longest to author and review, and the DeepSWE pool
  covers 12 tasks.

## Consequences
GitHub milestones P3-P5 are replaced by P3' (core + gate), P4' (scale-up), P5' (writing). The
second model is chosen with the advisor (default: ADR-0004's fallback, Qwen3.8-27B on DeepInfra
bf16). If the direction gate fails, the scale-up becomes the negative-result data set (summary vs
full on the same tasks) and this ADR is amended.
