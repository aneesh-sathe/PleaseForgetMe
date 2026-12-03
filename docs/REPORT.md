# Forget-Me-Now: Research Progress Report

**Do Coding Agents Keep Following Requirements the Developer Has Replaced?**
COMPSCI 621, Fall 2026 · Aneesh Sathe, Akarsh Gupta
Repository: github.com/aneesh-sathe/PleaseForgetMe

This is a living, high-level log from earlier phases. **For the finalized Fall 2026 research
report and short IEEE paper (all 7 DeepSeek conditions, 12-task Qwen replication, and follow-ups
#141--#143), see [`docs/report/report.pdf`](report/report.pdf) and
[`paper/main.pdf`](../paper/main.pdf).** The **Progress log** at the end is append-only.

---

## 1. The project in one paragraph

In long coding sessions, developers add, revise, and retract requirements. When the conversation
outgrows the model's context budget, the agent's harness must decide what to keep. Summarizing can
**drop requirements that still apply** (forgetting), while pinning everything can **keep
requirements the developer replaced** (stale adherence). We measure this trade-off on real,
executable coding tasks: an agent works through a scripted multi-turn session in which some
requirements are later replaced or withdrawn, its context is compacted at controlled points, and
tests check which version of each requirement the final code follows.

## 2. Research questions

- **RQ1** How much does compaction increase each error compared with keeping the full context?
- **RQ2** Does pinning every extracted requirement reduce forgetting but increase stale adherence?
- **RQ3** Does letting the harness resolve which requirements are still active ("LivingSpec")
  reduce both errors, and are the remaining errors caused by extraction or by use?

## 3. Approach (high level)

- **Tasks.** We start from SWE-Interact, a benchmark of multi-turn coding tasks on real repositories
  with executable tests. We use Python tasks graded by unit tests, and turn each into a fixed script
  of developer messages (about 8 turns).
- **Scripted revisions.** Early in a session the developer asks for a plausible alternative X';
  later they replace it with X, the behavior the benchmark tests check. Some replacements are
  explicit ("change of plan"), some implicit (a new request that contradicts the old one). Some
  requirements never change (to measure forgetting), and some are withdrawn (to measure staleness).
- **Controlled compaction.** Context is compacted at two scripted points: between X' and X, and after
  X. New code is requested after compaction, so it shows which rules the agent still applies.
- **Agent.** Stock mini-swe-agent, a widely used reference agent for SWE-bench. A script takes the
  place of the human in its built-in interactive mode; we change nothing else about the agent.
- **Five arms**, identical except for what the agent sees after compaction:
  Full context · Summary only · Pin-all (every extracted requirement, ordered) · LivingSpec (only
  requirements the harness marks active) · Oracle (hand-labeled active state; upper bound).
- **Measurement.** Small targeted tests ("probes") check each requirement on each piece of code
  written after compaction, and label it: followed the new version, followed the old one, neither,
  kept or forgotten, dropped or stale. Failures of basic functionality are labeled "broken" so that
  ordinary bugs are not counted as memory errors.
- **Scale and statistics.** 24 tasks x 5 arms, plus repeated runs on 6 tasks to estimate noise.
  Comparisons are paired by task with task-level bootstrap confidence intervals. A power simulation
  shows the design can detect differences of about 20 percentage points or more; we will not claim
  smaller effects.

## 4. Where we deviate from the proposal, and why

| Proposal | What we do | Why |
|---|---|---|
| Fork SWE-Interact's setup, including its simulated user | Replace the simulated user with fixed scripts our own agent plays | The original user speaks only when the agent asks, so compaction could not be placed reliably; its plan file would also act as hidden memory in every arm |
| Off-the-shelf agent CLIs | Stock mini-swe-agent (the SWE-bench reference agent), unmodified except that a script plays the user and compaction is applied between turns | CLIs compact context internally, which would confound the arms; a standard agent lets reviewers verify that only the context changes |
| GPT-5.6 Sol | DeepSeek-V4.1-Flash (open weights, served unquantized) | Budget of about $150 total; it is also the strongest affordable open model on the closest benchmark |
| Benchmark tests score the final behavior | Targeted probe tests per requirement, validated against a reference and an alternative implementation | Separates "followed the old requirement" from ordinary bugs |
| Compaction "between introduction and replacement" | Compaction both before and after the replacement, with new code requested afterwards | Code written before compaction persists in the repository, so errors only become observable in code written after it |

## 5. Current status

- **Phase:** P1 (pilot infrastructure), due 2026-10-21 (week-2 gate).
- The experiment pipeline works end to end on a laptop (Apple Silicon, local Docker).
- All three pilot tasks are authored and validated; tomlkit is reviewed, the other two await review.
- No paid model runs yet; all runs so far used free models or scripted test models ($0 spent).
- Free models cannot complete a full-size task: OpenRouter allows 50 free requests per day without
  credits, and one task needs well over 100. The next real run needs either OpenRouter credits or
  the planned paid smoke run.

## 6. Future scope

- **Next (P1, by Oct 21):** two more pilot tasks; a small paid pilot (3 tasks x Full and Summary)
  to confirm the errors appear and measure cost per run; go/no-go gate decision.
- **P2 (by Oct 30):** requirement extraction, then the Pin-all, LivingSpec, and Oracle arms.
- **P3 (by Nov 6):** 24 validated tasks (at least 12 by the Nov 4 check-in).
- **P4 (by Nov 20):** main runs (24 tasks x 5 arms) and noise runs.
- **P5 (by Dec 4):** analysis and final report.
- **Stretch:** replicate on a second model family (Qwen3.8-27B); test compaction triggered by token
  count instead of scripted points.

## 7. Risks and open questions

- **Model capability.** If the model rarely completes the tasks, most outcomes are "broken" and the
  errors cannot be observed. The pilot checks this before the main runs.
- **Model priors.** The model may favor the benchmark's original behavior regardless of what it was
  told. We measure this in the pilot and have a pre-registered plan (counterbalancing) if it is large.
- **Statistical power.** 24 tasks detect only large effects (about 20 points or more).
- **Code as memory.** When earlier code is updated to follow a revised rule, the agent can copy
  that convention into new code without remembering the conversation. This is realistic but may
  shrink the measurable errors in every arm. The pilot checks this; later tasks can favor rules
  that existing code does not reveal.
- **Scripted users cannot react** to the agent; incoherent continuations after failures are labeled
  and reported.

## 8. Where we would value feedback

1. Is replacing the benchmark's interactive simulated user with fixed scripts an acceptable
   trade of realism for control?
2. Is a 20-point minimum detectable effect acceptable for a course project, or should we narrow the
   study (fewer arms, more tasks) to gain power?
3. Are explicit vs implicit replacements, plus retractions, the right taxonomy of revisions?

---

## Progress log

### 2026-10-07: Scoping, design, and pilot infrastructure
- Turned the proposal into a specification, a dated plan, and ten design-decision records, and set
  up a shared repository with a 38-issue backlog split between the two of us.
- Checked feasibility: SWE-Interact tasks run on an Apple Silicon laptop through emulation (a
  verifier run takes about 10 seconds); no cloud compute is needed.
- Chose the model under a ~$150 budget: DeepSeek-V4.1-Flash (estimated ~$50 for the full study,
  ~$120 in a heavy case), with Qwen3.8-27B as a fallback.
- Ran a power simulation: 24 tasks x 4 revision pairs detects 20-point differences with ~0.8 power.
- Built the pipeline: task conversion, the agent and its compaction arms (Full, Summary), budget
  tracking, probe-based scoring, and an automatic check that each task's probes really distinguish
  the old and new requirement. 91 automated tests pass.
- First end-to-end run with a real (free) model on a small practice task: the agent completed all
  turns across two compactions and every requirement was scored correctly, at $0.
- Authored and validated the first pilot task (tomlkit table converters): 4 requirement
  replacements (2 explicit, 2 implicit), 3 unchanging rules, 1 withdrawn rule.
- Design lesson: the early alternative (X') must change one local behavior. A global alternative
  (for example "return a copy instead of editing in place") breaks most of the benchmark's own tests
  and makes it impossible to tell memory errors from broken code.
- Re-ran the full-size task to confirm the retry fix: retries now happen automatically, and runs
  that end early are scored as "missing" rather than crashing the analysis. The run itself stopped
  at OpenRouter's free-tier daily limit (50 requests/day without credits), so free models are only
  suitable for small flow checks; full-size runs need credits or the paid model.

### 2026-10-13: Switched to a standard agent (mini-swe-agent)
- Replaced our custom agent with stock mini-swe-agent, the reference agent behind the SWE-bench
  bash-only leaderboard, so reviewers can compare against a standard agent. Its built-in
  interactive mode already lets a user add a new task after the agent finishes one; our script
  simply plays that user. The only experimental change is what the agent's history contains after
  a compaction point.
- Checked it end to end before committing: in a free test run on a small task, a real model
  completed all five scripted turns, both compactions were applied, and every model call was
  logged with its cost.
- Found and documented one quirk of the standard agent: on a Mac host it tells the model it is on
  macOS even though commands run in Linux, which would suggest the wrong command syntax. We report
  the container's operating system instead.
- The first pilot task (tomlkit) passed human review and is cleared for the experiment. The review
  surfaced a design risk now listed in Section 7: updated earlier code can carry revised rules
  forward on its own ("code as memory").

### 2026-10-14: All three pilot tasks validated
- Authored the httpx streaming-JSON and sqlite-utils safe-import pilot tasks; both pass the
  automatic check that every probe tells the old and new requirement apart.
- Applied the "code as memory" lesson in two different ways, which gives the pilot a useful
  spread: in httpx every scored rule lives in each format's own parser, so new code cannot simply
  inherit it; in sqlite-utils every scored rule is stated and revised before any code that uses
  it exists, so only the conversation carries it.

### 2026-10-14: A measurement fix, and eight more tasks drafted
- Found and fixed a flaw in how outcomes were scored. "Basic functionality" checks, used to tell
  ordinary bugs apart from memory errors, sometimes also tested a rule the agent was supposed to
  remember. An agent that forgot such a rule would have been labeled "broken" rather than
  "forgot", undercounting forgetting. Every rule now comes with a deliberately broken variant, and
  the functionality checks keep only tests that pass whether or not any scored rule is followed.
  The same variants prove that every check can actually detect the error it is meant to catch.
- Confirmed that all 13 Python candidates from SWE-bench Pro run reliably on the laptop.
- Eight more tasks were drafted in parallel and checked against the same standard; they await
  human review. Several used a cleaner design in which every scored rule is stated, and revised,
  before any code it applies to exists, so only the conversation carries it.

### 2026-10-15: All five conditions run end to end; a better check on model priors
- All five ways of managing context now run end to end on test tasks: full history, a summary,
  and summary plus a requirement list in three versions (every requirement with its history, only
  the currently active ones, and the true active list as an upper bound). The requirement list is
  extracted once per task from the developer's messages and shared by all conditions, so they
  differ only in what the agent is shown.
- The planned check "did the agent follow the original rule before it was changed?" could not
  work with our task design: the scored code is only written after the last change. We replaced
  it with a control run per task in which the rules are never changed. If the agent ignores a rule
  even then, that rule's results say nothing about memory and are reported separately. This adds
  about 20% to the run cost.
- SWE-bench Pro tasks: the first drafts are in review; one candidate was rejected because the
  upstream change only moves code, so there is nothing for the agent to remember.

### 2026-10-15: First paid run, and two lessons
- The full pipeline ran against a real paid model for the first time (a test provider). Everything
  worked mechanically, but the run used its whole $2 test budget in the first 3 of 8 developer
  messages: the agent re-sends its growing history on every step, and that provider charges full
  price for repeated input. The provider we plan to use charges about 50 times less for repeated
  input, which puts a complete run at roughly $0.50 and the whole study near $80-110.
- The agent tried to search the web for the code it was asked to write. The tasks' reference
  solutions are public, so a successful search would let it skip remembering. The agent's
  container now has no internet while it works.

### 2026-10-17: The study changes direction
- With summary-based compression the agent almost never lost or misapplied a requirement, so the
  original comparison would have shown nothing. We looked for why, and for when it does fail.
- It fails when the compressed context keeps the developer's first message but drops later changes of
  plan, a common cheap design. The agent then follows the original, outdated rules, even though its
  own code and tests already reflect the new ones. When the context held only the current rule, the
  agent made no errors (0 of 49); when it held only the outdated rule, it erred 9 times out of 12.
- The study now compares compression designs on this axis and tests whether a list of current
  requirements fixes it. A workshop paper is planned for mid-November. Details: `docs/PROPOSAL-v2.md`.

### 2026-10-19: The "delete the agent's tests" condition leaked
- While checking the rule-location labels, we found that in all three summary runs where the agent's
  own tests had been deleted, the agent got them back: Python keeps compiled copies of test files,
  and the agent decompiled them; one agent also re-read tests it had left in `/tmp`.
- So the "summary still works without its tests" result does not hold up and is withdrawn. The
  keep-first cut-off runs did not recover anything, so their results stand.
- The cleaning now removes compiled files, caches and the agent's `/tmp` files (#105). It is no
  longer a main condition (ADR-0019), so the core experiment is unaffected.

### 2026-10-21: The core experiment confirms the direction
- 30 new runs on the three pilot tasks under five conditions. With the cut-off that keeps the
  developer's first message, the agent followed outdated rules in 65% of the rule changes, against 5%
  with a summary and 4% with the full history. Adding a list of the current requirements brought it
  back to 7.5%; dropping the first message entirely brought it to 2%.
- When the compressed memory held only the current rule, the agent almost never erred (2 of 64); when
  it held the outdated one, it often did, even though its own code had the current rule.
- The effect showed on two of the three tasks, not on the third, so the next step adds tasks rather
  than repeats. Decision: go ahead to the scale-up and the workshop paper.
- Correction: the "0 of 49" in the 2026-10-17 entry counted stable rules that were kept; on rule
  changes alone it is 0 of 15. The point stands, and the new runs replicate it (2 of 64).

### 2026-10-22: Twelve tasks confirm it, and show a trade-off
- Across 12 tasks, the cut-off that keeps the first message made the agent follow outdated rules in
  67% of rule changes, against 3% with a summary or the full history. A list of current
  requirements brought it to 6% with nothing forgotten.
- Summaries and recent-only cut-offs avoid outdated rules but forget some rules that never changed
  (8-11%): each design trades one error for the other, and the list avoids both.
- Errors follow what the compressed memory says: 1% when it held only the current rule, 72% when it
  held only the outdated one, although the code held the current rule in 97% of cases.
- Progress report: `docs/report/report.tex`.

### 2026-12-02: Follow-up experiments (#141, #142, #143), 12-task Qwen merge, and final write-ups
- **Second model on all 12 tasks (#140, PR #150 merged):** Qwen3.8-27B across all 12 tasks showed
  18.0% keep-first vs 6.1% summary (+12.0 points, 95% CI [-0.6, 26.8]; list 5.2%), failing the
  pre-registered >=20-pt cross-model bar -> reported honestly as model-dependent.
- **Qwen rule-location labels (#141, $0.16):** On the 16 local Qwen runs (100% project current;
  83/90 context, 118/120 project consistency), Qwen followed outdated context over up-to-date code
  in only 4/12 events (33% primary; 4/17 = 24% all labels) vs DeepSeek's 24/31 (77%), explaining
  the cross-model gap (`analysis/tables/second-model/rule_location.md`).
- **Causal test: keep-first + "check the code" note (`truncate_nudge`, #142, ADR-0021, $1.19):**
  Across all 12 DeepSeek tasks, stale adherence was 69.1% (+1.4 pts [-19.8, 25.6] vs `truncate`;
  +65.9 pts [47.6, 82.6] vs `summary`; H3 = 32/37 = 86% primary). In `returns`, the agent read its
  up-to-date code and tests, dismissed them as bugs, and rewrote both back to message 1.
- **Realistic case: LLM summary + pinned message 1 (`summary_pin`, #143, ADR-0021, $2.90):**
  Across all 12 DeepSeek tasks, pinning message 1 verbatim above the LLM summary raised stale
  adherence from 3.2% to 62.3% (+59.1 pts [33.4, 83.9]; 0% forgetting; 4% broken). In `bandit`,
  `<handoff_summary>` explicitly listed every revised rule right below message 1, yet the agent
  called its own revised code/tests "pre-spec behavior" and reverted them to message 1.
- **Revision vs. withdrawal asymmetry:** Across every pinned condition, withdrawn features suffered
  higher stale adherence than revised rules (90.0% vs 61.6% under `truncate`; 85.7% vs 64.8% under
  `truncate_nudge`; 68.8% vs 60.7% under `summary_pin`).
- **Final deliverables compiled:** `docs/report/report.pdf` (14-page final course report),
  `paper/main.pdf` (4-page IEEE conference paper), updated `analysis/tables/final-all/`,
  `analysis/figures/rates.*`, `docs/research/coding-agent-requirement-memory.md` (Dec 2026 arXiv
  refresh incl. Xu & Wu arXiv:2610.30571), and `README.md`.

### 2026-12-03: Third model family — OpenAI GPT-5.6 Luna (ADR-0022) and final paper polish
- **Third model family (`openai/gpt-5.6-luna`, OpenAI provider, 6 pre-selected tasks, 30 runs, $3.25):**
  Replicates and strengthens every key finding from DeepSeek: `summary` 3.3% stale (14.3% forgetting),
  `summary_pin` **76.9%** stale (+73.6 pts [56.2, 90.9] vs `summary`), `truncate` **92.6%** stale
  (+89.3 pts [70.1, 100.0]; 0.0% forgetting), `truncate_spec` **21.4%** stale (−71.2 pts [−96.4, −36.6]
  vs `truncate`; 0.0% forgetting). Withdrawal asymmetry also replicates (100.0% stale under `truncate`,
  83.3% under `summary_pin`).
- **Three-model H3 spectrum:** Rule-location labels on all 30 GPT-5.6 Luna runs ($0.26; 153/180
  context, 215/225 project consistency) yield **H3 = 15/21 (71%)** primary (24/35 = 69% all labels),
  matching DeepSeek (77%) and contrasting sharply with Qwen3.8-27B (33%).
- **Final write-ups updated:** Rebuilt 3-model `analysis/figures/models.*`, added Implications for
  Coding-Agent Harnesses and Reviewer #2 preemptive analyses (bimodal `summary_pin` pass rate, Codex
  `SUMMARY_PREFIX` framing flaw, wording contrast vs. Xu & Wu) to both `paper/main.pdf` and
  `docs/report/report.pdf`.
