# PleaseForgetMe (Forget-Me-Now)

**How context compression affects coding agents when software requirements change**

COMPSCI 621 (Fall 2026) research study by Aneesh Sathe (`@aneesh-sathe`) and Akarsh Gupta (`@Akarsh-dundun`), Manning College of Information and Computer Sciences, University of Massachusetts Amherst.

## Main findings

We tested how shortening a conversation changes the code an agent writes after a developer revises a request. We used 12 Python tasks and 189 experimental and control runs across three models. Hidden tests check whether the code follows an old rule or retains a canceled feature (stale adherence) and whether it violates an unchanged rule (forgetting). The broken column reports the percentage of checks affected by a failure of basic functionality. We exclude those checks from both error rates.

| Condition (DeepSeek-V4.1-Flash, 12 tasks) | Stale adherence [95% CI] | Forgetting [95% CI] | Broken | Upstream pass |
|---|---:|---:|---:|---:|
| Full history (`full`) | 3.0% [0.0, 6.8] | 0.0% | 4.3% | 53.3% |
| Summary (`summary`) | 3.2% [0.0, 7.5] | 8.0% [1.8, 17.1] | 9.2% | 26.7% |
| Summary + pinned msg 1 (`summary_pin`) | **62.3%** [36.6, 87.9] | 0.0% | 4.0% | 33.3% |
| Keep-first cut-off (`truncate`) | **67.7%** [43.5, 87.3] | 1.9% [0.0, 7.3] | 7.4% | 0.0% |
| Keep-first + nudge (`truncate_nudge`) | **69.1%** [50.0, 85.5] | 0.0% | 15.2% | 8.3% |
| Recent-only cut-off (`recent`) | 3.0% [0.0, 6.5] | 11.3% [1.9, 25.5] | 4.3% | 46.7% |
| Keep-first + list (`truncate_spec`) | 5.6% [0.0, 11.4] | 0.0% | 14.1% | 46.7% |

Adding the opening request to a summary increased outdated behavior by 59.1 percentage points on DeepSeek and 73.6 points on GPT-5.6 Luna. Luna ran on six tasks. On Qwen3.8-27B, keeping the opening request with recent messages instead of a summary increased outdated behavior by 12.0 points across 12 tasks. The 95% interval spans -0.6 to 26.8 points. We did not test pinned summaries on Qwen.

A list of current requirements reduced outdated behavior on DeepSeek and Luna compared with keeping the opening request and recent messages. More checks involved broken code under the list policy. The conflict analysis also depends on the model labels we accept. When the conversation contradicted current files, DeepSeek followed the outdated rule in 24 of 31 checks after filtering and 28 of 61 with all labels.

---

## Research Documents & Main Outputs

- **Gradescope Final Submission (All 5 Parts):** [`docs/submission/final_submission.pdf`](docs/submission/final_submission.pdf) ([source](docs/submission/final_submission.tex))
- **Standalone 5-Page IEEE Paper:** [`paper/main.pdf`](paper/main.pdf) ([source](paper/main.tex))
- **Extended Technical Report:** [`docs/report/report.pdf`](docs/report/report.pdf) ([source](docs/report/report.tex))
- **Committed Tables:**
  - DeepSeek-V4.1-Flash 7-arm rates & CIs (12 tasks): [`analysis/tables/final-all/`](analysis/tables/final-all/)
  - OpenAI GPT-5.6 Luna 4-arm rates & CIs (6 tasks): [`analysis/tables/third-model/`](analysis/tables/third-model/)
  - Qwen3.8-27B 3-arm rates & CIs (12 tasks, PR #150): [`analysis/tables/second-model/`](analysis/tables/second-model/)
- **Committed Paper Figures:** [`analysis/figures/rates.pdf`](analysis/figures/rates.pdf), [`analysis/figures/context.pdf`](analysis/figures/context.pdf), [`analysis/figures/models.pdf`](analysis/figures/models.pdf) (plus `.png` and `.csv` companions)
- **Archived Raw Trials & Judge Labels (GitHub Release):** [`results-2026-12-03`](https://github.com/aneesh-sathe/PleaseForgetMe/releases/tag/results-2026-12-03) (`results-2026-12-03.tar.gz`, 53 MB, SHA-256 `84ddff35414c4b9be69894e3205e8480eddf476bc542f7746ddfdd00ee68f857`)

---

## What the Artifact Contains

```
src/pfm/            Experimental harness, CLI (`pfm`), schemas, Harbor converter, validator,
                    scoring engine, rule-location judge, extractor, sweep runner, metrics, ledger
src/pfm/agent/      Stock mini-swe-agent integration (scripted user hook, Harbor env transport,
                    metered LiteLLM wrapper, and all 7 context policies in `policies.py`)
tasks/<id>/         All 12 reviewed DeepSWE tasks (`script.yaml`, `gold.yaml`, `gold.patch`,
                    single-rule `xprime/*.patch` variants, hidden `probes/`), plus 4 reserve tasks
sweeps/             YAML sweep manifests (`pilot`, `pivot-core`, `pivot-scaleup`, `truncate-nudge`,
                    `summary-pin`, `second-model`, `third-model`, etc.)
analysis/           Metric aggregation (`metrics.py`), rule-location tabulation (`rule_location.py`),
                    judge consistency (`locate_consistency.py`), figure generation (`figures.py`),
                    sample-size script, committed `tables/` and `figures/`
scripts/            End-to-end offline verification script (`scripts/reproduce.sh`)
tests/              196 unit tests (incl. $0 fake-model end-to-end harness tests) + Docker tests
docs/               SPEC.md, PLAN.md, AUTHORING.md, 22 ADRs (`docs/decisions/`),
                    extended report (`docs/report/`), and Gradescope bundle (`docs/submission/`)
paper/              Standalone 5-page IEEE paper (`main.tex`, `main.pdf`)
```

---

## Requirements, Dependencies, and Setup

### Software & System Requirements
- **OS:** macOS (Apple Silicon or Intel) or Linux.
- **Offline verification (`$0`, recommended):** Python 3.13, [`uv`](https://docs.astral.sh/uv/), `git`, and GitHub CLI (`gh`, or direct HTTPS download of `results-2026-12-03.tar.gz`).
- **PDF rebuilding (optional):** [`tectonic`](https://tectonic-typesetting.github.io/).
- **Full live reproduction from scratch (paid APIs):** Docker Desktop (on Apple Silicon, enable Rosetta for `linux/amd64` emulation and allocate **16 GB RAM**) and an OpenRouter API key in `.env`.

### Install dependencies

Use a fresh clone. Sign in to GitHub CLI with access to the repository and release. The revision below contains the verified experiment code. The submission PDF and README have since been revised.
```bash
gh repo clone aneesh-sathe/PleaseForgetMe
cd PleaseForgetMe
git checkout b04a495e19bb26d918fdfa55e06b9fe8069b40e5  # tested experiment revision
uv sync --locked
```

---

## Software, Model, and Configuration Versions

All package versions are pinned in [`pyproject.toml`](pyproject.toml) and [`uv.lock`](uv.lock):

| Component | Exact Version / Setting |
|---|---|
| Python | 3.13 |
| Agent | **Stock `mini-swe-agent` 2.4.6** (`InteractiveAgent` + stock `mini.yaml` prompts/bash tool; ADR-0011) |
| Task Runner / Sandbox | **Harbor 0.24.0** (Docker container execution, network disconnected at runtime; ADR-0016) |
| LLM Transport | **LiteLLM 1.103.4** (`openrouter/<model>`, `allow_fallbacks=false`, `cost_tracking=ignore_errors`) |
| Upstream Benchmark | `scaleapi/SWE-Interact` pinned at commit `b32f98c3` (all 12 DeepSWE Python feature tasks) |
| Primary Model | `deepseek/deepseek-v4.1-flash-1017` (dated snapshot, provider pinned to `DeepSeek`, 1M window, `reasoning_effort=medium`; ADR-0020) |
| Third Model | `openai/gpt-5.6-luna` (provider pinned to `OpenAI`, 1.05M window, `reasoning_effort=medium`; ADR-0022) |
| Second Model | `qwen/qwen3.8-27b` (provider pinned to `DeepInfra` bf16, `max_context_tokens=190000` to reserve 65K output tokens) |
| Compaction Budget | 3,500 tokens for the summary or recent history and list, excluding the system prompt, pinned opening text and any previous list (`B_sum = 2,000`, `B_slot = 1,500`; `summary` and `truncate` get 3,500; ADR-0005, 0017) |
| Compaction Trigger | Fixed scripted boundaries before turn 4 (*mid*) and before turn 6 (*post*) (ADR-0001, 0009) |
| Prompts (exact code) | Summarizer (`codex-compact-v1`): [`SUMMARIZER_PROMPT` & `SUMMARY_PREFIX`](src/pfm/agent/policies.py#L20-L38); Extractor (`extract-v1`): [`EXTRACTOR_PROMPT`](src/pfm/extract.py#L23-L45); Judge (`locate-v1`): [`LOCATE_PROMPT`](src/pfm/locate.py#L23-L42); Nudge sentence: [`TruncateNudge`](src/pfm/agent/policies.py) |
| Seeds & Repetitions | DeepSeek core: 3 tasks × 5 arms × 2 seeds (0, 1); DeepSeek scale-up: 9 tasks × 5 arms × 1 seed (0); `truncate_nudge`, `summary_pin`, Qwen, GPT-5.6 Luna: 1 seed (0). Run seeds identify repeats and cached extractions. They do not fix model randomness. Intervals use 2,000 task resamples for differences and 4,000 for individual rates in figures (`seed=0`). |
| Budget Guard & Total Spend | Hard cap `$150` enforced by `BudgetGuard` (`runs/ledger.jsonl`). Total study spend across both machines: **~$104.60** (`$79.64` primary ledger incl. early pilot runs + `$24.96` on Akarsh's machine for the 32 scale-up Qwen runs). Per-run cost: DeepSeek `$0.10–$0.24`, GPT-5.6 Luna `~$0.11`, Qwen3.8-27B `~$1.00`. |

---

## Closest Practical Verification (Offline, $0 — Recommended)

Because full live re-execution of all 189 trials requires paid third-party LLM API calls (~$105) and ~45 hours of amd64 Docker execution, we archive the DeepSeek and Luna trials, 16 Qwen trials, scored `events.csv` files, workspace snapshots, extraction caches, spend ledger, and cached rule-location judge labels in GitHub Release [`results-2026-12-03`](https://github.com/aneesh-sathe/PleaseForgetMe/releases/tag/results-2026-12-03) and provide an end-to-end offline verification script:

```bash
bash scripts/reproduce.sh --download
```

*(If `runs/` is already extracted locally, omit `--download` and run `bash scripts/reproduce.sh`.)*

### What `scripts/reproduce.sh` Executes and Verifies
1. **Downloads & SHA-256 checks** `results-2026-12-03.tar.gz` (when `--download` is passed).
2. **Code quality & unit/harness tests:** Runs `ruff check`, `ruff format --check`, `pyright` (0 errors), and all **196 unit tests** (`pytest -m "not docker"`), including end-to-end `$0` fake-model/fake-sandbox tests of all seven context policies, budget guarding, probe scoring, extraction caching, and bootstrap metrics.
3. **Recomputes 7-arm DeepSeek-V4.1-Flash tables** (12 tasks, 99 main runs + 12 controls) into `runs/reproduced/final-all/`.
4. **Recomputes 4-arm OpenAI GPT-5.6 Luna tables** (6 tasks, 30 runs) into `runs/reproduced/third-model/`.
5. **Recomputes the filtered rule-location tables and the unfiltered DeepSeek pinned summary table** (`--offline` mode guarantees `$0` and refuses any uncached LLM call) for DeepSeek pivot, `truncate_nudge`, `summary_pin`, GPT-5.6 Luna, and Qwen3.8-27B.
6. **Regenerates all three paper figures** (`analysis/figures/rates.*`, `context.*`, `models.*`).
7. **Byte-for-byte table check:** Runs `diff -u` comparing rates.csv and differences.csv for DeepSeek and Luna against the committed tables in [`analysis/tables/final-all/`](analysis/tables/final-all/) and [`analysis/tables/third-model/`](analysis/tables/third-model/).

### Expected Output
The script finishes in ~20 seconds with `$0.0000` API cost and ends with:
```
196 passed, 8 deselected
...
H3 (context outdated, project current): 24/31 followed the context    # DeepSeek pivot (77%)
H3 (context outdated, project current): 32/37 followed the context    # DeepSeek truncate_nudge (86%)
H3 (context outdated, project current): 17/23 followed the context    # DeepSeek summary_pin primary (74%)
H3 (context outdated, project current): 15/21 followed the context    # OpenAI GPT-5.6 Luna (71%)
H3 (context outdated, project current): 4/12 followed the context     # Qwen3.8-27B (33%)
...
ALL CHECKS PASSED: reproduced tables match committed tables byte-for-byte.
```

> **Note on Qwen3.8-27B scale-up raw logs:** The 32 additional Qwen3.8-27B scale-up runs (tasks 5–12) were executed on Akarsh's machine in PR #150; their scored metrics and task-cluster bootstrap summaries are committed in [`analysis/tables/second-model/`](analysis/tables/second-model/) (`rates.csv`, `differences.csv`, `qwen_12t.csv`), while `results-2026-12-03.tar.gz` contains the 16 local Qwen runs (4 tasks with workspace snapshots used for the Qwen H3 rule-location analysis).

### Rebuilding the PDFs
```bash
(cd paper && tectonic main.tex)                        # 5-page IEEE paper -> paper/main.pdf
(cd docs/submission && tectonic final_submission.tex)  # Gradescope 5-part PDF -> docs/submission/final_submission.pdf
(cd docs/report && tectonic report.tex)                # Extended report -> docs/report/report.pdf
```

---

## Full Reproduction from Scratch (Docker + Paid APIs)

Use a separate fresh checkout without archived runs. Sweeps resume completed trials. Model outputs can vary, and the original September pilot snapshot is no longer available through the same provider. The archived results preserve the three pilot controls used in the DeepSeek analysis.

1. **Configure API credentials:**
   ```bash
   cp .env.example .env
   # Set OPENROUTER_API_KEY=... in .env (do not commit .env; it is gitignored)
   ```
2. **Fetch upstream SWE-Interact data at the pinned commit (`b32f98c3`):**
   ```bash
   uv run pfm fetch-upstream
   ```
3. **Validate tasks and symmetric probes in Docker (`$0`, no API calls):**
   ```bash
   uv run pytest -m docker                         # Docker integration tests
   uv run pfm validate-task deepswe_tomlkit-toml-table-converters        # verifies gold.patch vs. xprime/*.patch & probes
   ```
4. **Optional `$0` end-to-end dry run (no paid model):**
   ```bash
   uv run pfm sweep sweeps/pivot-core.yaml --dry-run
   ```
5. **Run live sweeps (paid, resumable, budget-guarded; always launch from repo root):**
   ```bash
   # DeepSeek-V4.1-Flash (use --launch-until 23:30 UTC for DeepSeek's 50% off-peak window):
   uv run pfm sweep sweeps/pilot.yaml --launch-until 23:30
   uv run pfm sweep sweeps/pivot-core.yaml --launch-until 23:30
   uv run pfm sweep sweeps/pivot-scaleup.yaml --launch-until 23:30
   uv run pfm sweep sweeps/truncate-nudge.yaml --launch-until 23:30
   uv run pfm sweep sweeps/summary-pin.yaml --launch-until 23:30

   # Second and third model families:
   uv run pfm sweep sweeps/second-model.yaml
   uv run pfm sweep sweeps/third-model.yaml
   ```
6. **Run rule-location judge and consistency checks (paid, cached per trial):**
   ```bash
   uv run python analysis/rule_location.py runs/sweeps/pivot-core runs/sweeps/pivot-scaleup
   uv run python analysis/locate_consistency.py runs/sweeps/pivot-core runs/sweeps/pivot-scaleup
   for sweep in truncate-nudge summary-pin second-model third-model; do
     uv run python analysis/rule_location.py "runs/sweeps/$sweep"
     uv run python analysis/locate_consistency.py "runs/sweeps/$sweep"
   done
   ```

7. Calculate fresh rates and differences. Use the new tables for comparison. The byte comparisons in the offline script apply only to the archived results.
   ~~~bash
   uv run python analysis/metrics.py runs/sweeps/pivot-core runs/sweeps/pivot-scaleup \
     runs/sweeps/truncate-nudge runs/sweeps/summary-pin --controls runs/sweeps/pilot --out runs/live/deepseek
   for sweep in second-model third-model; do
     uv run python analysis/metrics.py "runs/sweeps/$sweep" --out "runs/live/$sweep"
   done
   ~~~

> **macOS Docker note:** With a locked macOS Keychain, `"credsStore": "desktop"` in `~/.docker/config.json` can hang `docker pull` on public ECR images. Run live sweeps with a temporary `DOCKER_CONFIG` directory containing `{"auths":{}}` plus a symlink to `~/.docker/cli-plugins` and `DOCKER_HOST=unix://$HOME/.docker/run/docker.sock`.

---

## Secrets & Data Hygiene

No API keys, passwords, credentials, or private tokens are stored in this repository or in `results-2026-12-03.tar.gz` (`.env` and `.cache/` are gitignored). This study uses only public open-source software benchmarks and involves no human-subject or personally identifiable data.
