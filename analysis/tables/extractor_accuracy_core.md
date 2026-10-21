# Extractor accuracy on the core experiment's extractions (#20, ADR-0014)

`uv run python analysis/extractor_accuracy.py <3 pilot tasks> --seed {0,1}` (2026-10-21; judge $0.016).
The same table for both seeds:

| task | point | recall | stale leak | precision | link accuracy |
|---|---|---|---|---|---|
| tomlkit | mid | 1.00 | - | 1.00 | - |
| tomlkit | post | 1.00 | 0.00 | 1.00 | 1.00 |
| httpx | mid | 1.00 | - | 1.00 | - |
| httpx | post | 0.83 | 0.00 | 1.00 | 0.75 |
| sqlite-utils | mid | 1.00 | - | 1.00 | - |
| sqlite-utils | post | 1.00 | 0.00 | 1.00 | 1.00 |
| **all** | | 0.98 | 0.00 | 1.00 | 0.92 |

Keep-first + list (`analysis/list_errors.py runs/sweeps/pivot-core`): in all 44 scorable rule
changes the judged list stated the current rule; the agent still followed the outdated version 3
times (tomlkit: X2 once, the withdrawn Z1 twice). Remaining list-condition errors are use errors,
not extraction errors.
