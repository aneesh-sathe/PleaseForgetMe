# Forget-Me-Now, revised proposal (v2)

**Where do coding agents keep their instructions? Context compression, the project as memory, and
requirement errors**

COMPSCI 621, Fall 2026. Aneesh Sathe, Akarsh Gupta. Revised 2026-10-17 after the pilot (ADR-0015).
The original proposal asked how context compression trades off forgetting active requirements
against following outdated ones. The pilot answered part of that question in an unexpected way, and
this revision follows the evidence.

## 1. What changed and why

The original hypothesis was that compressing a coding agent's history makes it forget requirements or
follow outdated ones. In 19 pilot runs on 3 real repositories (one model, DeepSeek-V4.1-Flash, in a
standard open-source agent), that mostly did not happen:

- **Forgetting a stable rule:** 0 times, under every condition.
- **Following an outdated rule:** one recurring item (tomlkit X2), present with full history and in
  the control too, so it is not a memory effect.
- **Pressure did not help:** a 500-token summary, and 3 extra rounds of unrelated work with 3 extra
  compressions before the scored code, changed nothing.

Two mechanisms explain it, and both are visible in the trajectories:

1. The compression summary keeps the rules (rule topics present in 60 of 66 checks).
2. The agent writes the rules into the project before its history is compressed: code it builds
   early (before being asked) and tests it writes for itself. After compression it re-reads those
   files. With a crude cut-off that dropped the developer's change-of-plan messages, the agent still
   followed the changed rules by re-reading its own test file.

The first and only memory error appeared where both channels failed: a cut-off dropped the message
withdrawing a feature, and no file recorded the withdrawal, so the agent kept the withdrawn feature.

**The question worth asking is therefore not "does compression make agents forget?" but "where do
coding agents keep their instructions, and when does that fail?"**

## 2. Prior work and the gap (details: `docs/research/coding-agent-requirement-memory.md`)

- **Compaction drops rules from the summary.** Governance Decay (arXiv 2606.22528) and Lost in Context
  Compaction (arXiv 2608.11242) show that compaction loses user constraints and that keeping
  constraints outside the summary fixes it.
- **The gap we fill.** In Lost in Context Compaction's coding scenario, summaries kept only 1-29% of
  constraints, yet the agent still followed 80-86%. The authors attribute this to the agent
  "repeating" constraints and do not test it. We test it causally.
- **Industry prescribes, nobody measures.** Anthropic, Manus, Cursor and Cognition all recommend
  keeping state in files; Cognition reports agents do it "without prompting". No study measures how
  much requirement retention the workspace carries.
- **No benchmark scores the three outcomes separately.** Followed the revised rule, followed the
  outdated rule, forgot a stable rule; and none tests withdrawn rules. EvoCode-Bench, MTAC-IFBench,
  SWE-Interact and StaminaBench are the closest; they score current behaviour only or label staleness
  after the fact.
- **Context-management studies measure solve rate, not requirements** (The Complexity Trap,
  ACON, Context-Folding, OpenHands condensers).

## 3. Research questions

- **RQ1 (where).** When a coding agent's conversation is compressed, how much do developer
  requirements (stable, revised and withdrawn) survive through the compressed context versus through
  the project (code, the agent's own tests and notes)?
- **RQ2 (when it fails).** Which combinations of compression method and project state produce
  requirement errors: forgetting a current rule, following an outdated rule, keeping a withdrawn one?
- **RQ3 (fix).** Does an explicit, system-maintained list of the current requirements prevent the
  errors that remain? (The original RQ3, now tested where errors actually occur.)
- **Secondary.** Does compression make the code itself worse (more units failing basic tests)?

## 4. Hypotheses (stated before the main runs)

- **H1.** With the project intact, requirement errors stay near zero under both summary and cut-off,
  within 5 points of full history.
- **H2.** Removing the agent's own tests, notes and scratch files at each compression point increases
  requirement errors under cut-off by at least 20 points, and by less under summary.
- **H3.** Errors occur almost only when the current version of a rule is absent from both the
  compressed context and the project.
- **H4.** Adding a list of current requirements to the cut-off condition with a cleaned project brings
  errors back to the intact level.
- **H5 (exploratory).** Compression increases the share of units that fail their basic tests.

**Kill criterion.** If H2 fails (cleaning the project does not increase errors under cut-off), the
workspace-memory claim is wrong, and the paper becomes a careful negative result (section 8).

## 5. Design

Same tasks, agent, model, hidden tests and scoring as before. One variable changes per condition.

| Condition | Conversation after each compression | Project at each compression |
|---|---|---|
| Full history (reference) | everything | intact |
| Summary, intact | the model's own summary | intact |
| Summary, cleaned | the model's own summary | agent's own tests, notes and scratch files removed |
| Cut-off, intact | first message plus the most recent work, same budget | intact |
| Cut-off, cleaned | first message plus the most recent work | cleaned |
| Cut-off, cleaned, plus list | as above, plus the current-requirements list | cleaned |

"Cleaned" removes only what the agent wrote for itself (new test files, notes and docs, scratch
scripts outside the project's packages; edited upstream tests are restored). The code it was asked to
write stays. Every removal is logged.

**Measures.**
- Per rule and unit, as before: followed the new rule, followed the old rule, kept, forgot, withdrawn
  feature dropped or still present, broken, incomplete.
- New, per rule at each compression point: is its current version in the compressed context? Is it in
  the project? (Project snapshots are saved automatically; a cheap model call checks each rule
  against our answer key.) This gives the in-context × in-project table for H3.
- Externalization rate: share of rules the agent had written into the project before compression.

**Scale.** Core experiment on the 3 pilot tasks with 2 runs each (36 runs). Then the key conditions
on about 12 tasks (from the 16 validated ones), and the critical conditions with a second model on 4
tasks, so the claim is not about one model.

## 6. Evidence so far

| Setup | Runs | Requirement errors |
|---|---|---|
| Full history vs summary (pilot) | 6 | one recurring non-memory item in both |
| Summary at 500 tokens | 3 | same item only |
| 3 extra work rounds and compressions | 3 | same item only |
| Cut-off, project intact (sqlite) | 1 | 2: withdrawn feature kept; no file recorded the withdrawal |
| Cut-off and summary, project cleaned (kill-test slice) | in progress | see section 6a |

### 6a. Kill-test slice (2026-10-17)

_Filled in when the runs finish; see `runs/sweeps/pivot-cleaned-slice/`._

## 7. Budget and timeline

Spent so far: about $30 of the $150 cap (including about $25 on test providers). Run cost on the
DeepSeek provider: about $0.30 per run off-peak (16:30-00:30 UTC), about $0.60 otherwise.

| Dates | Work | Cost | Gate |
|---|---|---|---|
| Oct 17 | Kill-test slice (cleaned project, 3 tasks) | ≈ $2.5 | does cleaning produce errors? |
| Oct 18-21 | Core experiment: 3 tasks × 6 conditions × 2 runs (`sweeps/pivot-core-*.yaml`); rule-level context/project detector | ≈ $14 | H1-H3 on pilot tasks |
| Oct 21 | Direction gate (replaces the week-2 gate) | | go, adjust, or fall back |
| Oct 20-24 | Review 9 more tasks (need about 12 reviewed) | $0 | |
| Oct 22-31 | Scale: about 12 tasks, key conditions and list rescue; second model on 4 tasks | ≈ $30 | H4, generality |
| Nov 2-6 | Analysis and figures; course mid check-in (first week of November) | | |
| Nov 6-12 | Write a 5-page workshop paper | | |
| Nov 13 or Nov 20 | Submit: AGENT@ICSE 2027 (Nov 13, archival) or AAAI-27 Agentic SE (Nov 20, likely non-archival) | | |
| by Dec 4 | Course final report (the extended paper) | | |
| about Feb 1, 2027 | Extended version to an ICLR 2027 workshop (dates estimated) | | |

Total expected spend: about $80 of the $150 cap. It needs about $50 of new OpenRouter credit.

## 8. Risks and fallback

- **Cleaning does not produce errors (H2 fails).** Fallback paper: "Compressing the conversation does
  not make coding agents forget requirements", with a precise near-zero estimate and confidence
  intervals on about 19 tasks (about $12), plus the mechanism evidence. Venue: a negative-results
  workshop (ICBINB at ICLR, if it runs again).
- **One model.** The second-model runs address this; without them, the title must say which model.
- **Cleaning is an intervention, not natural behaviour.** It is a causal ablation, like removing a
  memory store; we report natural externalization rates alongside it.
- **Fast-moving area.** Seven of the closest related works appeared between May and October 2026.
  Search arXiv again in the week before submission.
- **Small task count.** About 12 tasks supports only large effects (20 points or more); claims stay
  within that.

## 9. What stays from v1

The harness, all five original conditions, 16 validated tasks, per-rule hidden tests checked against
deliberately broken code, the no-revision control, network isolation, the sweep runner and the
metrics code. The original RQ1 (summary vs full history) becomes part of H1; the original RQ3 becomes
RQ3. The original RQ2 (all requirements vs current requirements) is dropped from the main paper,
because with near-zero baseline errors it cannot be tested.
