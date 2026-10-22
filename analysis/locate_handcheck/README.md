# Rule-location labels: second-rater check (ADR-0018, #100)

**Sample.** 30 of the 118 judge labels from the 8 exploratory runs with workspace snapshots
(`pivot-cleaned-slice`, `pivot-intact-cutoff`): 15 context labels and 15 project labels, rarer
label classes first (`analysis/locate_handcheck.py sample`, seed 621). `sample.csv` has no judge
labels; `judge.csv` holds them.

**Rater.** Claude (the coding agent working on this repo, not the judge model), labelling blind to
`judge.csv` from the full context text and from targeted reads of the snapshot, with a reason per
label (`rater.csv`). This is a second, independent rater, not yet the human check ADR-0018 asks
for: a person adjudicates the disagreements.

**Result (2026-10-19).**

| | Agreement |
|---|---|
| Exact label | 27/30 |
| Context labels | 13/15 |
| Project labels | 14/15 |
| Current rule present (current/both vs not), the variable `rule_location.py` uses | 29/30 |

No label class with three or more items is below 80%. The disagreements are borderline:
- H03 (project, sqlite X4): the command exits 0 by default and reports failures (current) but adds a
  `--strict` flag that exits 1; the judge said `both`.
- H29 (summary context, tomlkit Z1): the summary says `dry_run` was removed and mentions the old
  `dry_run` tests only as overridden; the judge said `both`.
- H30 (keep-first context, tomlkit X4): the first message says TypeError; the tail says the code
  "keeps ConversionError / TypeError-free behavior"; the judge said `outdated`, the rater `both`
  (low confidence). This is the only disagreement on the analysis variable.

**Limits.**
- Project labels are almost all `current` (58 of 59), so the sample cannot check how well the
  judge spots an outdated project.
- For withdrawn features, "not implemented anywhere" can be read as `current` or `absent`; both
  raters chose `current` here (H08, H28). The prompt should say which.
- Labels from the core runs are added when they finish.

**Human adjudication (2026-10-22, `human.csv`).** Aneesh Sathe ruled on the three disagreements and
sided with the second rater each time: H03 `current`, H29 `current`, H30 `both`. Against these
rulings the judge is right on 27 of 30 labels (90%) and on 29 of 30 for the analysis variable
(current rule present or not). The 27 agreements were not separately re-checked by a person. Labels
from the core and scale-up runs are covered by the consistency check (#116) rather than by a larger
hand sample; the primary results leave out every label that check flags.
