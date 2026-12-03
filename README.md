# PleaseForgetMe (Forget-Me-Now)

**Outdated Instructions Pinned in Context Beat an Up-to-Date Project: Requirement Errors under Context Compression in Coding Agents**
COMPSCI 621 (Fall 2026) research project by Aneesh Sathe and Akarsh Gupta, University of Massachusetts Amherst.

## Summary of Findings

We evaluate how seven context-compression designs affect **forgetting** active requirements versus **stale adherence** to revised or withdrawn requirements on 12 unit-test-verified Python feature tasks from SWE-Interact using stock `mini-swe-agent` across **three model families** (189 main and control runs: 99 main + 12 control runs on `deepseek/deepseek-v4.1-flash-1017`, 30 runs on first-party OpenAI `openai/gpt-5.6-luna`, and 48 runs on `qwen/qwen3.8-27b`, all with hidden symmetric per-rule probes and no-revision controls):

| Condition (DeepSeek-V4.1-Flash, 12 tasks) | Stale adherence [95% CI] | Forgetting [95% CI] | Broken | Upstream pass |
|---|---:|---:|---:|---:|
| Full history (`full`) | 3.0% [0.0, 6.8] | 0.0% | 4.3% | 53.3% |
| Summary (`summary`) | 3.2% [0.0, 7.5] | 8.0% [1.8, 17.1] | 9.2% | 26.7% |
| Summary + pinned msg 1 (`summary_pin`) | **62.3%** [36.6, 87.9] | 0.0% | 4.0% | 33.3% |
| Keep-first cut-off (`truncate`) | **67.7%** [43.5, 87.3] | 1.9% [0.0, 7.3] | 7.4% | 0.0% |
| Keep-first + nudge (`truncate_nudge`) | **69.1%** [50.0, 85.5] | 0.0% | 15.2% | 8.3% |
| Recent-only cut-off (`recent`) | 3.0% [0.0, 6.5] | 11.3% [1.9, 25.5] | 4.3% | 46.7% |
| Keep-first + list (`truncate_spec`) | 5.6% [0.0, 11.4] | 0.0% | 14.1% | 46.7% |

- **Pinning outdated instructions breaks both truncation and LLM summarization:** Keep-first causes 67.7% stale adherence (+64.6 pts over summary), and pinning message 1 verbatim above a full LLM summary (modeling an un-updated `CLAUDE.md`/`AGENTS.md` when rules change in chat) raises stale adherence from 3.2% to **62.3%** (+59.1 pts, CI [33.4, 83.9]).
- **A one-sentence "check the code" warning fails under compaction:** `truncate_nudge` stays at **69.1%** (+1.4 pts vs. `truncate`), with transcripts showing the agent reading its up-to-date code/tests and rewriting them back to the outdated pinned rules.
- **Withdrawn features are even stickier than revised rules:** 90.0% vs. 61.6% under `truncate`, 85.7% vs. 64.8% under `truncate_nudge`, 68.8% vs. 60.7% under `summary_pin`.
- **A harness-maintained current-requirements list fixes both errors:** `truncate_spec` cuts stale adherence to **5.6%** with **0.0%** forgetting.
- **Three-model replication and mechanistic spectrum:** First-party **OpenAI `gpt-5.6-luna`** (6 pre-selected tasks, 30 runs) replicates and strengthens every effect: **3.3%** stale under `summary` (14.3% forgetting) vs. **76.9%** under `summary_pin` (+73.6 pts [56.2, 90.9]) and **92.6%** under `truncate` (+89.3 pts [70.1, 100.0]), with `truncate_spec` cutting stale adherence by 71.2 pts to **21.4%** (0.0% forgetting) and 100% stale on withdrawn features under `truncate`. **Qwen3.8-27B** across all 12 tasks resists much more strongly (**18.0%** vs. **6.1%**, +12.0 pts [-0.6, 26.8]; list **5.2%**). Per-rule location labels explain the three-model spectrum: under context–project contradiction (H3), DeepSeek (**77%**) and GPT-5.6 Luna (**71%**) obey the outdated context whereas Qwen defers to the codebase (**33%**).

## Research Artifacts

- **Final Course Report:** [`docs/report/report.pdf`](docs/report/report.pdf) ([source](docs/report/report.tex))
- **Short IEEE Paper (5 pages):** [`paper/main.pdf`](paper/main.pdf) ([source](paper/main.tex))
- **Tables & Figures:** [`analysis/tables/final-all/`](analysis/tables/final-all/), [`analysis/tables/second-model/`](analysis/tables/second-model/), [`analysis/tables/third-model/`](analysis/tables/third-model/), [`analysis/figures/`](analysis/figures/)
- **Spec, Plan, ADRs, Setup:** [`CLAUDE.md`](CLAUDE.md) · [`docs/SPEC.md`](docs/SPEC.md) · [`docs/PLAN.md`](docs/PLAN.md) · [`docs/decisions/`](docs/decisions/)

## Reproducing Results Offline

```bash
uv sync
uv run ruff check . && uv run pyright && uv run pytest -m "not docker"

# Restore the latest results snapshot (trials, judge labels, spend ledger):
gh release download results-2026-10-29 && tar -xzf results-2026-10-29.tar.gz

# Reproduce tables and figures offline (no paid API calls):
uv run python analysis/metrics.py runs/sweeps/pivot-core runs/sweeps/pivot-scaleup \
    runs/sweeps/truncate-nudge runs/sweeps/summary-pin \
    --controls runs/sweeps/pilot --out analysis/tables/final-all
uv run python analysis/figures.py runs/sweeps/pivot-core runs/sweeps/pivot-scaleup \
    runs/sweeps/truncate-nudge runs/sweeps/summary-pin --controls runs/sweeps/pilot

# Rebuild PDFs:
(cd docs/report && tectonic report.tex) && (cd paper && tectonic main.tex)
```
