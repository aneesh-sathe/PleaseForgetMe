# Follow-up rule-location tables (`truncate_nudge` #142 and `summary_pin` #143)

Judge: `deepseek/deepseek-v4.1-flash-1017` (`locate-v1`), same judge and consistency procedure as
the main pivot runs (ADR-0018).

## `truncate_nudge` (#142, 12 tasks)
- Judge cost: $0.0597 pass 1 (25 calls) + $0.0508 pass 2 (26 calls) = $0.1105.
- Consistency: context passes agreed on **92/92 (100.0%)**, project passes agreed on **89/92 (96.7%)**; 3 requirements flagged.

| What the compressed context held | Flagged labels dropped (primary) | All labels |
|---|---|---|
| Current version only | 0 / 0 (-) | 0 / 0 (-) |
| Both versions | 15 / 27 (56%) | 15 / 30 (50%) |
| Outdated version only | 33 / 39 (85%) | 34 / 40 (85%) |
| Neither (silent) | 0 / 0 (-) | 0 / 0 (-) |
| **H3 (context outdated, project current)** | **32 / 37 (86%)** | **33 / 38 (87%)** |

Stable rules: 0 / 36 forgotten (0%).

## `summary_pin` (#143, 12 tasks)
- Judge cost: $0.1169 pass 1 (26 calls) + $0.0978 pass 2 (26 calls) = $0.2147.
- Consistency: context passes agreed on **58/92 (63.0%)** (oscillation between `both` and `outdated` because the pinned first message sits directly above `<handoff_summary>`), project passes agreed on **91/92 (98.9%)**; 35 requirements flagged.

| What the compressed context held | Flagged labels dropped (primary) | All labels |
|---|---|---|
| Current version only | 0 / 0 (-) | 0 / 0 (-) |
| Both versions | 0 / 0 (-) | 12 / 19 (63%) |
| Outdated version only | 19 / 26 (73%) | 36 / 60 (60%) |
| Neither (silent) | 0 / 0 (-) | 0 / 0 (-) |
| **H3 (context outdated, project current)** | **17 / 23 (74%)** | **34 / 57 (60%)** |

Stable rules: 0 / 41 forgotten (0%).
