# 0018 Rule location: workspace snapshots and a judge, checked by hand

Status: accepted (2026-10-19). Details SPEC §8.4; hypotheses in PROPOSAL-v2 §4 (H3, H4).

## Context
The pivot's central claim is about where a requirement was when the agent wrote the scored code: in
the compressed context, in the project (code, the agent's own tests and notes), both, or neither.
Event outcomes (SPEC §8.1) say what the agent did, not where the rule was. We need a per-rule label
for both places at the moment that matters.

## Decision
- **Snapshots.** At every scripted compaction point, before compaction and before any cleaning,
  the harness saves a workspace snapshot (`git status`, `git diff HEAD`, and the contents of new
  files capped at 20 KB each) to `agent/workspace/<point>.txt` (`snapshot_workspace`, default on).
  Harness-only commands; the model never sees them.
- **Texts.** Context = what the last compaction before the scored units left the agent with (the
  saved trajectory's messages before its first new-task message, system message excluded). Project
  = the snapshot at that point. A `full` run keeps everything, so its context counts as `current`.
- **Labels.** One judge call per text (`pfm.locate`, prompt `locate-v1`; the run's pinned model,
  metered and budget-guarded) labels every scored requirement `current`, `outdated`, `both` or
  `absent`. The judge sees each requirement's current and outdated wording under neutral ids
  (`G1..`); gold ids and kinds never appear. Invalid replies are retried twice, then fail. Labels
  are cached next to the trial (`agent/locate.locate-v1.json`); a prompt change bumps the version.
- **Analysis.** `analysis/rule_location.py` joins labels with events: a rule is "in context" or "in
  project" when the label is `current` or `both`. Errors are tabulated by context x project.
- **Hand check.** Before any claim, 30 labels (stratified over conditions and labels) are checked
  by hand against the texts; agreement is reported, and a label class below 80% agreement is not
  used for claims.

- **Consistency (amended 2026-10-21, #116).** A second pass labels every text with the
  requirements in reverse order (`locate_trial(second_pass=True)`); for `truncate_spec` runs the
  list is also judged alone (`check_list`). Labels where the passes disagree, or that the list
  contradicts, are flagged (`analysis/locate_consistency.py`); results are reported with and
  without them (`rule_location.py --drop-flagged`).

## Alternatives
- String matching on rule keywords: brittle across paraphrases, and code implements rules without
  naming them.
- Labelling every point and every message: more cost, and only the last point governs the scored
  units.
- Asking the agent where it got a rule: changes the run and is not reliable.

## Consequences
About $0.005 per labelled run. Labels describe what the texts say, not what the agent read; the
judge can err, hence the hand check. The 2026-10-17 exploratory table (8 runs, 97 events) predates
the hand check and is reported as exploratory.
