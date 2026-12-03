# Rule location: OpenAI GPT-5.6 Luna (6 pre-selected tasks, 30 runs; ADR-0022)

Judge: `deepseek/deepseek-v4.1-flash-1017` (same judge and prompt `locate-v1` as DeepSeek and Qwen
runs; total judge cost $0.2643 across pass 1 and pass 2 + list check).
Consistency check: context passes agreed on **153/180 (85.0%)**, project passes agreed on
**215/225 (95.6%)**, list contradicted context label on 4 requirements (36 requirements flagged
total).

## Rule changes (outdated version followed / events)

| What the compressed context held | Flagged labels dropped (primary) | All labels |
|---|---|---|
| Current version only | 1 / 24 (4%) | 1 / 27 (4%) |
| Both versions | 17 / 33 (52%) | 21 / 49 (43%) |
| Outdated version only | 21 / 28 (75%) | 30 / 42 (71%) |
| Neither (silent) | 0 / 0 (-) | 0 / 0 (-) |
| **H3 (context outdated, project current)** | **15 / 21 (71%)** | **24 / 35 (69%)** |

## Stable rules

- In context = True: 1 / 46 forgotten (2%)
- In context = False: 2 / 5 forgotten (40%)

## Requirements list (`truncate_spec`)

- List stated the current rule in 28 / 29 scored rule-change events (97%; 1 omission: withdrawn
  feature `Z1` in `returns` was absent from the list -> stale).
- Five of the six remaining stale errors under `truncate_spec` (all on `tomlkit`) occurred while
  the list stated the current rule (use errors, not extraction errors).
