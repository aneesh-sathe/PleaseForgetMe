# PleaseForgetMe

**When a developer changes a requirement, does a coding agent follow the correction or the original request?**

[Read the report (PDF)](docs/submission/final_submission.pdf) · [Reproduce the results](#reproduce-the-results) · [Browse the tasks](tasks/) · [Download the data](https://github.com/aneesh-sathe/PleaseForgetMe/releases/tag/results-2026-12-03)

Coding agents often shorten long conversations by summarizing earlier work or keeping recent messages. We tested what happens when the agent also keeps the developer's opening request word for word, a practice called *pinning*.

On DeepSeek, pinning the opening request alongside a summary reduced violations of unchanged rules **from 8.0% to zero**. It also increased the share of checks that found outdated behavior **from 3.2% to 62.3%**. The same message preserved useful conventions and instructions the developer had since withdrawn.

## What we found

We ran **189 sessions** across **12 Python tasks** and **three models**, including 30 controls. Each task follows an eight-message conversation. The developer replaces four rules, cancels one feature and leaves two or three rules unchanged.

The table shows how often the final code followed a replaced rule or retained a canceled feature. Lower percentages mean fewer outdated behaviors.

| Conversation history | [DeepSeek](analysis/tables/final-all/) · 12 tasks | [GPT-5.6 Luna](analysis/tables/third-model/) · 6 tasks | [Qwen](analysis/tables/second-model/) · 12 tasks |
|:---|---:|---:|---:|
| Summary alone | 3.2% | 3.3% | 6.1% |
| Summary with opening request | 62.3% | 76.9% | Not tested |
| Recent messages with opening request | 67.7% | 92.6% | 18.0% |
| Same approach with requirements lists | 5.6% | 21.4% | 5.2% |

The lists helped DeepSeek and Luna follow revisions, but more checks involved broken code. We exclude those checks from the percentages above and report them separately.

Qwen showed a smaller difference between a summary and recent messages with the opening request. The estimated increase was 12.0 percentage points, with a 95% confidence interval of −0.6 to 26.8 points.

<details>
<summary><strong>Compare all seven approaches on DeepSeek</strong></summary>

Each check tests one requirement on one feature in one run. **Forgetting** measures violations of unchanged rules. **Broken** counts checks where the feature failed basic tests. The final column counts runs that passed the benchmark suite.

| History | Outdated behavior | Forgetting | Broken | Runs passed |
|:---|---:|---:|---:|---:|
| Full conversation | 3.0% | 0.0% | 4.3% | 8/15 |
| Summary alone | 3.2% | 8.0% | 9.2% | 4/15 |
| Summary with opening request | 62.3% | 0.0% | 4.0% | 4/12 |
| Recent messages alone | 3.0% | 11.3% | 4.3% | 7/15 |
| Recent messages with opening request | 67.7% | 1.9% | 7.4% | 0/15 |
| Add a warning about revisions | 69.1% | 0.0% | 15.2% | 1/12 |
| Add requirements lists instead | 5.6% | 0.0% | 14.1% | 7/15 |

Pinning alongside a summary increased outdated behavior on nine tasks, decreased it on one and left two unchanged. The pooled increase was 59.1 percentage points, with a 95% confidence interval of 33.4 to 83.9 points.

[Results by task](analysis/tables/final-all/per_task.md) · [Confidence intervals](analysis/tables/final-all/differences.csv) · [Error rates](analysis/figures/rates.png)

</details>

<details>
<summary><strong>What happened when the conversation contradicted the code?</strong></summary>

We saved the agent's changes before the second compression. A model then classified which version of each rule appeared in the files and in the shortened conversation. We flagged inconsistent classifications by repeating the assessment in reverse order and checking the extracted lists.

When the conversation contained only the old rule and the files contained the current one, DeepSeek followed the old rule in 24 of 31 checks after filtering. Including disputed cases changed that estimate from 77% to 46%. The answer depends on which classifications we accept. The main error rates above come from hidden tests and do not depend on these judgments.

[Classification method](docs/decisions/0018-rule-location-measure.md) · [Reviewer agreement](analysis/locate_handcheck/) · [Results by context](analysis/figures/context.csv)

</details>

## Reproduce the results

**No API key or Docker required.** Use macOS or Linux with Git, Python 3.13, [uv](https://docs.astral.sh/uv/) and a signed-in [GitHub CLI](https://cli.github.com/). Start in a fresh clone so the archive cannot overwrite local trials.

```bash
git clone https://github.com/aneesh-sathe/PleaseForgetMe.git
cd PleaseForgetMe
uv sync --locked
bash scripts/reproduce.sh --download
```

The [verification script](scripts/reproduce.sh) downloads the [December 3 archive](https://github.com/aneesh-sathe/PleaseForgetMe/releases/tag/results-2026-12-03), verifies its SHA-256 checksum and runs the code checks and 196 unit tests. It then rebuilds the tables and figures from saved results without calling a model. If the archive is already extracted, run `bash scripts/reproduce.sh`.

Look for this confirmation at the end of the run.

```text
ALL CHECKS PASSED: reproduced tables match committed tables byte-for-byte.
```

| Output | What to inspect |
|:---|:---|
| `runs/reproduced/final-all/` | DeepSeek rates and differences across seven conditions |
| `runs/reproduced/third-model/` | Luna rates and differences across four conditions |
| `runs/reproduced/rule_location_*.csv` | Which rules appeared in the conversation and files |
| [`analysis/figures/`](analysis/figures/) | Three figures, each with PDF, PNG and CSV files |

The script compares `rates.csv` and `differences.csv` for DeepSeek and Luna with the four committed files. The archive contains 16 of 48 Qwen runs. The other 32 ran on a second machine, so the comparison figure uses [published counts for all 12 tasks](analysis/tables/second-model/qwen_12t.csv). The archive alone cannot reproduce the full Qwen analysis.

<details>
<summary><strong>Download without GitHub CLI</strong></summary>

After cloning and running `uv sync --locked`, use these commands in the repository root in place of the download step. They require `curl`, `shasum` and `tar`.

```bash
tag=results-2026-12-03
base="https://github.com/aneesh-sathe/PleaseForgetMe/releases/download/$tag"
curl -fLO "$base/$tag.tar.gz" &&
curl -fLO "$base/$tag.tar.gz.sha256" &&
shasum -a 256 -c "$tag.tar.gz.sha256" &&
tar -xzf "$tag.tar.gz" &&
bash scripts/reproduce.sh
```

</details>

## Study design

We adapted tasks from [SWE-Interact](https://github.com/scaleapi/SWE-Interact/tree/b32f98c3b8f76ca65e84341d1f30e5af7135f85d) and used the same coding agent, shell tool and scripted requests across conditions. We shortened the conversation before messages 4 and 6, once before the revisions and once afterward. The agent could still read its files and tests. It could not access the internet, future requests or hidden evaluation tests.

| To inspect | Start here |
|:---|:---|
| Developer messages, reference patches and hidden tests | [Task files](tasks/) · [Authoring guide](docs/AUTHORING.md) |
| How the agent retains history | [Seven policies](src/pfm/agent/policies.py) · [Requirements extraction](src/pfm/extract.py) |
| How we score and compare runs | [Scoring](src/pfm/scoring.py) · [Metrics](src/pfm/metrics.py) · [Analysis scripts](analysis/) |
| Why we chose these comparisons | [Original hypotheses](docs/PROPOSAL-v2.md) · [Design decisions](docs/decisions/) · [Specification](docs/SPEC.md) |

<details>
<summary><strong>Model versions, prompts and repetitions</strong></summary>

We used Python 3.13. The [lockfile](uv.lock) pins mini-swe-agent 2.4.6, Harbor 0.24.0 and LiteLLM 1.103.4. We used the standard agent prompts and shell tool, with hooks for the scripted developer and history compression. OpenRouter routed each model to one provider with fallbacks disabled. We requested medium reasoning effort.

| Model ID | Provider | Experimental runs | Controls |
|:---|:---|---:|---:|
| `deepseek/deepseek-v4.1-flash-1017` | DeepSeek | 99 | 12 |
| `openai/gpt-5.6-luna` | OpenAI | 24 | 6 |
| `qwen/qwen3.8-27b` | DeepInfra | 36 | 12 |

Three DeepSeek controls used the earlier [September snapshot](docs/decisions/0020-model-snapshot.md). We used a 190,000-token limit on Qwen to leave room for output. See the [sweep configurations](sweeps/) for per-model limits and task selections.

- **History budget.** A summary or recent messages get about 3,500 tokens. With lists, the newest list gets 1,500 and recent messages get 2,000. The system prompt, pinned opening request and any earlier list sit outside this budget. The first list remains visible after the second compression.
- **Prompts.** Read the [summary instructions](src/pfm/agent/policies.py#L20-L38), [warning](src/pfm/agent/policies.py#L216-L235), [requirements prompt](src/pfm/extract.py#L23-L45) and [classification prompt](src/pfm/locate.py#L23-L42).
- **Repetitions.** We ran five DeepSeek conditions twice on three tasks using indices 0 and 1. All other task and condition pairs ran once with index 0. These indices distinguish runs and saved extractions. They do not fix model randomness.
- **Uncertainty.** We resample whole tasks together across conditions. The analysis uses 2,000 draws for paired differences and 4,000 for the individual rates in the figures, with random seed 0.

</details>

<details>
<summary><strong>Run new experiments with Docker and paid APIs</strong></summary>

The original study used about 45 hours of Docker execution and cost about US$105 in model calls, including exploratory work. New runs depend on provider availability and pricing. The original pilot snapshot is no longer available through the same provider, and repeated runs can produce different results.

### Prepare a separate checkout

Use a fresh clone with no archived `runs/` directory. Completed trials are skipped on resume. Install Docker Desktop and start Docker. On Apple Silicon, enable Rosetta for `linux/amd64` and allocate about 16 GB of memory.

```bash
uv sync --locked
cp .env.example .env
uv run pfm fetch-upstream
uv run pytest -m docker
for task in tasks/deepswe_*; do
  uv run pfm validate-task "${task##*/}" || break
done
uv run pfm sweep sweeps/pivot-core.yaml --dry-run
```

The dry run shows the planned trials and projected cost. Resolve any validation failures before continuing. Set `OPENROUTER_API_KEY` in the local `.env` file. Keep credentials out of version control.

### Run the study

The following commands incur API charges. Run them on one machine from the repository root. The US$150 budget guard uses the local `runs/ledger.jsonl` file. Independent machines do not share that limit. If a sweep pauses, rerun the same command to resume it.

```bash
for sweep in pilot pivot-core pivot-scaleup truncate-nudge summary-pin; do
  uv run pfm sweep "sweeps/$sweep.yaml" --launch-until 23:30 || break
done
```

Once the five DeepSeek sweeps finish, run the other two models.

```bash
uv run pfm sweep sweeps/second-model.yaml &&
uv run pfm sweep sweeps/third-model.yaml
```

The DeepSeek cutoff is in UTC. We started those runs between 16:30 and 23:30 UTC to use discounted pricing. Check current prices before running. The other sweep files record preliminary experiments and cost checks.

### Classify requirements and compute rates

The first two scripts call a model and cache the labels. The metrics script uses the scored trials locally. Save new results separately from the archived tables.

```bash
uv run python analysis/rule_location.py runs/sweeps/pivot-core runs/sweeps/pivot-scaleup
uv run python analysis/locate_consistency.py runs/sweeps/pivot-core runs/sweeps/pivot-scaleup
for sweep in truncate-nudge summary-pin second-model third-model; do
  uv run python analysis/rule_location.py "runs/sweeps/$sweep"
  uv run python analysis/locate_consistency.py "runs/sweeps/$sweep"
done

uv run python analysis/metrics.py runs/sweeps/pivot-core runs/sweeps/pivot-scaleup \
  runs/sweeps/truncate-nudge runs/sweeps/summary-pin \
  --controls runs/sweeps/pilot --out runs/live/deepseek
for sweep in second-model third-model; do
  uv run python analysis/metrics.py "runs/sweeps/$sweep" --out "runs/live/$sweep"
done
```

Use the new tables for comparison. Byte-for-byte verification applies only to the archived results.

</details>

## Authors

[Aneesh Sathe](https://github.com/aneesh-sathe) and [Akarsh Gupta](https://github.com/Akarsh-dundun)<br>
Manning College of Information and Computer Sciences, University of Massachusetts Amherst<br>
COMPSCI 621 · Fall 2026

The [report source](docs/submission/final_submission.tex) uses the NeurIPS 2026 preprint style. To rebuild the PDF with [Tectonic](https://tectonic-typesetting.github.io/), run `(cd docs/submission && tectonic final_submission.tex)`.
