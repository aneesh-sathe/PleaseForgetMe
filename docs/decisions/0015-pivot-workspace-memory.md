# 0015 Pivot: compression design, stale instructions, and the project as memory

Status: accepted (2026-10-17), amended the same day (see Amendment). Supersedes the research
questions in SPEC §1 for the paper; the harness, tasks and scoring stay. Details and timeline: `docs/PROPOSAL-v2.md`.

## Context
The pilot and three pressure tests (19 runs, 3 tasks, DeepSeek-V4.1-Flash) found almost no
requirement errors after compression: 0 forgotten stable rules, and one recurring outdated-rule item
that also appears with full history and in the control. A 500-token summary and three extra
compressions with unrelated work changed nothing. The trajectories show why: summaries keep the rules,
and the agent writes rules into the project (early code, its own tests) and re-reads them after
compression. The only memory error appeared when a cut-off dropped a withdrawal and no file recorded
it. With a near-zero baseline, the original RQ2 and RQ3 comparisons cannot show differences.

A literature review (notes in revision `64f0344`) found no work that measures, or causally tests, the project as
a requirement memory for coding agents. The closest work (Lost in Context Compaction, arXiv 2608.11242)
reports agents following constraints their summaries lost and leaves the reason untested.

## Decision
Reframe the study as: where do coding agents keep their instructions (compressed context or project),
and when does that fail? Main design: compression method (summary, cut-off) × project state (intact,
cleaned of the agent's own tests, notes and scratch files at each compression point), full history as
reference, and a current-requirements list added to the cut-off and cleaned condition. New measures:
per rule, whether its current version is in the compressed context and in the project. Hypotheses and
the kill criterion are in PROPOSAL-v2 §4, stated before the main runs.

## Alternatives
- Keep the original design: a null result with no explanation.
- Make code quality the headline: the pilot gap (5% vs 13-18% broken units) is too thin and
  confounded by two recurring units; kept as a secondary measure.
- Raise the number of rules per task: weeks of re-authoring, and the project channel still leaks.
- A benchmark paper: a benchmark the agent scores about 95% on is not informative alone.

## Consequences
The `truncate` policy, workspace snapshots and the `scrub_workspace` intervention (built 2026-10-16)
become core conditions. Task authoring beyond the 16 validated tasks is deprioritized; about 12
reviewed tasks suffice. If cleaning does not produce errors, the fallback is a negative-result paper
on the same data.

## Amendment (2026-10-17): the context decides, not the project
The first causal test did not support "the project is the memory". Removing the agent's own tests
and notes did not change outcomes. Per-rule labels on 8 runs (97 events) showed the project recorded
the current rule almost every time, yet errors tracked what the compressed context said: 0/49 (0/15 on
rule changes alone; see PROPOSAL-v2 §6a) when it
held only the current version, 15/36 with both, 9/12 with only the outdated one. The cut-off keeps
the developer's first message, which states the original rules, so the agent followed outdated rules
in its context over the up-to-date project.

The paper's question becomes: how do common compression designs (LLM summary; keep the first message
plus recent work; keep only recent work) affect forgetting versus stale adherence, and which wins when
context and project disagree? Conditions: full, summary, keep-first cut-off (`truncate`), recent-only
cut-off (`recent`), keep-first plus the current-requirements list (`truncate_spec`). Project cleaning
stays available but is no longer a main condition. These findings are exploratory; PROPOSAL-v2 §4
states them as hypotheses for new runs.

**Correction (2026-10-19, #105).** The cleaning was leaky: it skipped git-ignored files and `/tmp`, and
all three `summary` runs in the cleaned slice recovered their deleted tests by decompiling
`__pycache__/*.pyc` (and, in one run, by re-reading tests kept in `/tmp`). The three keep-first runs
did not, so "removing the agent's own tests did not change the keep-first pattern" stands; the
summary + cleaned result (0 of 22 wrong) is not evidence about summary without the project. The
cleaning now also removes compiled files, test-tool caches and the agent's `/tmp` files. Agents
digging requirements out of bytecode after compression is itself evidence that they treat the
project as memory.
