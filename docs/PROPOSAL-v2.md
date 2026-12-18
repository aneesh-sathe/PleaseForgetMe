# Forget-Me-Now, revised proposal (v2)

**Outdated instructions in context beat an up-to-date project: requirement errors under context
compression in coding agents**

> This proposal records the hypotheses and decisions made during the study. See the [final report](submission/final_submission.pdf) for the completed evaluation.

COMPSCI 621, Fall 2026. Aneesh Sathe, Akarsh Gupta. Revised 2026-10-17 after the pilot and a first
causal test (ADR-0015 and its amendment). The original question (how compression trades off forgetting
active requirements against following outdated ones) stays. What changed is which compression
designs we compare and what we know about the mechanism.

## 1. What we learned (27 real runs, 3 repositories, DeepSeek-V4.1-Flash, standard open-source agent)

1. **Summaries carry requirements well.** With LLM-summary compression (the Codex/Claude Code style),
   the agent almost never forgot a rule or followed an outdated one: 0 forgotten stable rules, and one
   recurring outdated item that also appears with full history. A 500-token summary and three extra
   compressions with unrelated work did not change this.
2. **Keeping the first message is dangerous.** A common cheap design keeps the developer's first
   message plus the most recent work and drops the middle. That drops the change-of-plan messages but
   keeps the original rules. Under this cut-off, the agent followed outdated rules or kept withdrawn
   features in many runs: 18 of 24 rule-change events across three runs, and 8 of 25 in three runs
   where the agent's own tests and notes had been removed.
3. **The outdated context wins over the up-to-date project.** We labelled, for every rule, what the
   compressed context said and what the project's files said at that moment (a judge call; checked by
   hand on one run). In almost every case the project recorded the current rule, and yet:

   | What the compressed context held | Outdated rule followed / rule changes | Rate |
   |---|---|---|
   | current version only | 0 / 15 | 0% |
   | both versions | 15 / 36 | 42% |
   | outdated version only | 9 / 12 | 75% |

4. **The project helps when the context is silent, not when it contradicts.** Agents do write rules
   into code and their own tests and re-read them after compression; in one run a test file the agent
   had written carried a revised rule through a cut-off. Removing those files (from the keep-first runs, where the removal held; #105) did not change the error
   pattern above, because the agent defers to what its context says.

These findings came from looking at data, so they are exploratory. The next experiment states them as
hypotheses and tests them on new runs (section 4).

## 2. Prior work and the gap

- **Compaction drops constraints from summaries** (Governance Decay, arXiv 2606.22528; Lost in Context
  Compaction, arXiv 2608.11242). Lost in Context Compaction also found coding agents following
  constraints their summaries had lost, and did not explain why. Our results suggest the project fills
  in when the context is silent.
- **Nobody measures stale adherence under compaction.** Existing work asks whether the current rule
  survives. None asks whether an outdated rule that compaction kept overrides the current one, and no
  coding benchmark tests withdrawn features.
- **Context-management studies measure solve rate** (The Complexity Trap, ACON, Context-Folding,
  OpenHands condensers), so they cannot see a requirement error that still passes the task's tests.
- **Industry advice** (Anthropic, Manus, Cursor, Cognition) is to keep state in files. Our data says
  files are not enough when the context says otherwise.

## 3. Research questions

- **RQ1.** How do common compression designs (LLM summary; keep the first message plus recent work;
  keep only recent work) affect forgetting current requirements versus following outdated or
  withdrawn ones?
- **RQ2.** When the compressed context and the project disagree about a requirement, which does the
  agent follow?
- **RQ3.** When the context says nothing about a requirement (recent-only cut-off), does the project
  carry it?
- **RQ4.** Does adding a system-maintained list of the current requirements fix the stale errors that
  keeping the first message causes? (The original RQ3.)

## 4. Hypotheses for the next experiment (stated before running it)

- **H1.** Summary compression stays within 5 points of full history on both errors.
- **H2.** Keep-first cut-off raises stale adherence (outdated rule followed, withdrawn feature kept) by
  at least 30 points over summary.
- **H3.** When the context holds the outdated rule and the project the current one, the agent follows
  the context in more than half of the events.
- **H4.** Recent-only cut-off produces less stale adherence than keep-first cut-off, and its forgetting
  rate is low because the agent recovers rules from the project.
- **H5.** Adding the current-requirements list to keep-first cut-off brings stale adherence back to
  the summary level.

**What would change the story.** If H2 or H3 fail on new runs, finding 2-3 was noise, and the paper is
the negative result in section 8. If H4 fails (recent-only forgets a lot), the project carries less
than it seemed, which is still a result about RQ3.

## 5. Design

Same tasks, agent, model, hidden tests and scoring throughout; one variable per condition.

| Condition | What the agent keeps after each compression |
|---|---|
| Full history (reference) | everything |
| Summary | its own summary of the session |
| Keep-first cut-off | the first developer message plus the most recent work (same budget) |
| Recent-only cut-off | only the most recent work (same budget) |
| Keep-first cut-off + list | as keep-first, plus the current-requirements list |

**Measures per rule and unit:** followed the new rule, followed the old rule, kept a stable rule,
forgot it, dropped a withdrawn feature, kept it; broken; incomplete. **Per rule at the last
compression:** which version the context holds and which the project holds (`pfm.locate`, a judge
call checked by hand on a sample).

**Scale.** First 3 pilot tasks × 5 conditions × 2 runs (30 runs). Then about 12 tasks for the four
compressed conditions, and a second model on the critical conditions for 4 tasks.

## 6. Run record so far

| Setup | Runs | Result |
|---|---|---|
| Full history vs summary | 6 | one recurring outdated item in both, nothing else |
| Summary at 500 tokens; summary with 3 extra compressions | 6 | same item only |
| Keep-first cut-off, project intact | 3 | 18 of 24 rule-change events wrong |
| Keep-first cut-off, own tests and notes removed | 3 | 8 of 25 wrong |
| Summary, own tests and notes removed | 3 | 0 wrong, but not a clean test: all three agents recovered their deleted tests from compiled Python files or `/tmp` (#105, fixed) |
| Rule-location labels (8 runs with project snapshots) | 97 events | table in section 1 |
| Core experiment (new runs) | 30 | section 6a |

### 6a. Core experiment (2026-10-20/21): 3 tasks x 5 conditions x 2 runs, new runs

Stale adherence = outdated rule followed or withdrawn feature kept, over scorable rule-change checks
(one pair excluded by the pilot's no-revision control). Task-cluster bootstrap 95% CIs over 3 tasks.

| Condition | Stale adherence | Forgetting | Broken units |
|---|---|---|---|
| Full history | 4.4% | 0% | 2.6% |
| Summary | 5.4% | 5.0% | 19.7% |
| Keep-first cut-off | **65.0%** | 0% | 9.2% |
| Recent-only cut-off | 2.2% | 0% | 2.6% |
| Keep-first + list | 7.5% | 0% | 13.2% |

| Hypothesis | Result | Verdict |
|---|---|---|
| H1 summary within 5 points of full | stale +1.0 [0, 5.7]; forgetting +5.0 [0, 20] | holds (forgetting at the limit) |
| H2 keep-first at least 30 points above summary | +59.6 [0, 100]; per task 15/16, 11/15, 0/13 | holds on 2 of 3 tasks; CI includes 0 |
| H3 context over project when they disagree | 11/24 (46%) as labelled; 10/16 (62%) after the confirmed judge error is corrected; keep-first only 8/12 (67%) | holds only narrowly, on small numbers |
| H4 recent-only below keep-first, little forgetting | -62.8 [-100, 6.2]; forgetting 0%; 1/26 errors when the context was silent | holds |
| H5 list brings keep-first back to summary | +2.1 [0, 2.9] vs summary; -57.5 [-100, 0] vs keep-first | holds |

Outdated rule followed, by what the compressed context held (rule changes, compressed conditions,
after the judge correction): current only 2/64 (3%), both 19/67 (28%), outdated only 10/21 (48%),
silent 1/26 (4%). As labelled: both 18/59, outdated only 11/29. The judge labelled one keep-first +
list run "outdated" although its list stated every current rule (those events are "both"; added to
the label check, #100). Definition (2026-10-21): an error is the outdated version followed; stable
rules are counted separately. The exploratory table in section 1 is recomputed on this definition
(only its first row changes, from 0/49 including stable rules to 0/15).

**Consistency check (2026-10-21, #116).** A second judge pass with the requirements in reverse order
agreed on 209/235 context labels (89%) and 272/279 project labels (97%); judging the `truncate_spec`
lists alone caught 9 context labels the list contradicts (the known error and four more). Without
the 34 flagged labels: current only 2/64 (3%), both 14/45 (31%), outdated only 8/15 (53%), silent
1/25 (4%); H3 8/12 (67%). Exploratory runs: 0/15, 12/26 (46%), 8/11 (73%). The order and the H3
verdict hold in every view; the scale-up reports the flagged-dropped view as primary.

**List condition (RQ4, #20).** The extracted lists were accurate (recall 0.98, no stale leak,
precision 1.00; `analysis/tables/extractor_accuracy_core.md`), and every one of the 3 remaining
errors under keep-first + list happened while the list stated the current rule: they are use
errors, not extraction errors.

**Sample size (#15, `analysis/tables/sample_size.md`).** Simulating the 9 new tasks as a mix of
tasks with the core effect (about 75 points) and tasks without it, with the 3 core tasks as
observed: 12 tasks give a 95% CI for keep-first minus summary that excludes 0 with probability
0.91 even if only a third of tasks show the effect (0.98 at a half). H1 as an equivalence claim
(summary within +-5 points of full) is out of reach at any planned size (0.32 at 12 tasks, 0.42 at
24); with a +-10 point margin it is 0.88 at 12 tasks, but only if the scale-up also runs full
history (it currently does not). H1 is reported as an estimate with its CI unless full history is
added to the scale-up.

**Decision (2026-10-21): go.** Gate criterion 1 (keep-first at least 30 points above summary) holds clearly; criterion 2 (context over project in more than half of the disagreeing events) holds after the judge correction (62%) and on keep-first alone (67%), not as labelled (46%) (#101). Caveats carried into the scale-up: the
keep-first effect was absent on httpx in these runs (it was total in the exploratory httpx run), so
task-level variance is large and only more tasks narrow the CI; the judge needs a consistency check;
summary breaks more units than full history (20% vs 3%), a secondary finding to track.

### 6b. Scale-up (2026-10-21/22): 12 tasks, 75 main runs (first five conditions in `analysis/tables/final-all/`)

| Condition | Stale adherence | Forgetting |
|---|---|---|
| Full history | 3.0% | 0% |
| Summary | 3.2% | 8.0% |
| Keep-first cut-off | 67.7% | 1.9% |
| Recent-only cut-off | 3.0% | 11.3% |
| Keep-first + list | 5.6% | 0% |

H2 +64.6 points [41.9, 84.2], keep-first at least 30 points above summary on 11 of 12 tasks; H1
holds for stale adherence (+0.2 [-0.2, 1.0]) but summary forgets more (+8.0 [1.9, 17.1]); H4 holds
for stale adherence, recent-only forgets 11.3%; H5 holds (list vs summary +2.4 [0, 5.3]). Context
labels, flagged dropped (primary): current only 2/138, both 32/100, outdated only 26/36 (72%), silent
3/50; H3 24/31 (77%); all labels: 28/61 (46%). Controls: X' followed in 47 of 48 informative checks.
Numbers rescored on 2026-10-22 after #127 (fastapi-deprecation's
middleware core set); keep-first moved from 67.0% to 67.7%.

Total spend: about $37 of the $150 cap, about $25 of it on test providers before the project's
provider was funded.

## 7. Timeline

| Dates | Work | Cost | Gate |
|---|---|---|---|
| Oct 17 | Proposal v2; recent-only condition built | $0 | |
| Oct 19-21 | Next experiment: 3 tasks × 5 conditions × 2 runs (`sweeps/pivot-core.yaml`), rule-location labels, hand check of 30 labels | ≈ $10 | H1-H5 on new runs |
| Oct 21 | Direction gate | | go, or fall back |
| Oct 20-24 | Review 9 more tasks (about 12 reviewed needed) | $0 | |
| Oct 22-31 | Scale to about 12 tasks; second model on 4 tasks | ≈ $25 | generality |
| Nov 2-6 | Analysis and figures; course mid check-in | | |
| Nov 6-12 | 5-page workshop paper | | |
| Nov 13 or 20 | Submit: AGENT@ICSE 2027 (Nov 13, archival) or AAAI-27 Agentic SE (Nov 20, likely non-archival) | | |
| by Dec 4 | Course final report (extended paper) | | |
| about Feb 1, 2027 | ICLR 2027 workshop version (dates estimated) | | |

Expected total: about $70 of the $150 cap. About $26 of OpenRouter credit is on hand (2026-10-19): enough for the next experiment and most of
the scale-up; about $15 more is needed.
Run sweeps in DeepSeek's off-peak window (16:30-00:30 UTC), when runs cost about $0.25-0.30.

## 8. Risks and fallback

- **Small, noisy samples.** Runs vary a lot (one keep-first run barely worked on the revisions, another
  wrote them into code). Two runs per cell is the minimum; the scale-up adds tasks, not just runs.
- **Judge labels.** The context/project labels come from a model; we hand-check a sample and report
  agreement.
- **One model.** Second-model runs address this; otherwise the title names the model.
- **Fallback if H2-H3 fail.** "Summary compression does not make coding agents forget or follow
  outdated requirements": a precise near-zero estimate on about 19 tasks (about $12), for a
  negative-results workshop (ICBINB at ICLR, if it runs).
- **Fast-moving area.** Re-search arXiv the week before submission.

## 9. What stays from v1

The harness, all original conditions, 16 validated tasks with per-rule hidden tests checked against
deliberately broken code, the no-revision control, network isolation, the sweep runner and the metrics.
The project-cleaning intervention stays available, but it is no longer a main condition: removing the
agent's own files did not change outcomes, because the context decides.
