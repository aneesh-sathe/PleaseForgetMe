# 0015 Pivot: where coding agents keep their instructions

Status: accepted (2026-10-17). Supersedes the research questions in SPEC §1 for the paper; the
harness, tasks and scoring stay. Details and timeline: `docs/PROPOSAL-v2.md`.

## Context
The pilot and three pressure tests (19 runs, 3 tasks, DeepSeek-V4.1-Flash) found almost no
requirement errors after compression: 0 forgotten stable rules, and one recurring outdated-rule item
that also appears with full history and in the control. A 500-token summary and three extra
compressions with unrelated work changed nothing. The trajectories show why: summaries keep the rules,
and the agent writes rules into the project (early code, its own tests) and re-reads them after
compression. The only memory error appeared when a cut-off dropped a withdrawal and no file recorded
it. With a near-zero baseline, the original RQ2 and RQ3 comparisons cannot show differences.

A literature review (`docs/research/`) found no work that measures, or causally tests, the project as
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
