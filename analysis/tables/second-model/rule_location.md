# Rule location: Qwen3.8-27B (4 tasks with local workspace snapshots, 16 runs; #141)

Judge: `deepseek/deepseek-v4.1-flash-1017` (same judge and prompt `locate-v1` as DeepSeek runs;
pass-1 cost $0.0806 over 32 calls, consistency-pass cost $0.0767 over 34 calls).
Consistency check: context passes agreed on 83/90 labels (92.2%), project passes agreed on
118/120 labels (98.3%), list contradicted context label on 4 requirements (9 requirements flagged
total).

The project held the current rule in **100%** of scorable rule-change events (67/67 primary; 76/76
all labels).

## Rule changes (outdated version followed / events)

| What the compressed context held | Flagged labels dropped (primary) | All labels |
|---|---|---|
| Current version only | 1 / 29 (3%) | 1 / 29 (3%) |
| Both versions | 4 / 26 (15%) | 4 / 30 (13%) |
| Outdated version only | 4 / 12 (33%) | 4 / 17 (24%) |
| Neither (silent) | 0 / 0 (-) | 0 / 0 (-) |
| **H3 (context outdated, project current)** | **4 / 12 (33%)** | **4 / 17 (24%)** |

## Stable rules

- In context = True: 0 / 34 forgotten (0%)
- In context = False: 1 / 3 forgotten (33%)

## Requirements list (`truncate_spec`)

- List stated the current rule in 21 / 21 scored rule-change events (100%); the 1 remaining stale
  error (`tomlkit`, `X2`, `to_super_table`) occurred while the list stated the current rule (use
  error, not extraction error).
