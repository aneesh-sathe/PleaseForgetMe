# 0014 Extractor accuracy via a judge mapping to gold

Status: accepted (2026-10-15). Details SPEC §8.2.

## Context
Extractor accuracy separates extraction errors from use errors (RQ3, `living_spec` vs `oracle`).
It cannot be computed by string matching: gold labels cover only the scored rules, while the
extractor also lists feature requests, and the two word every requirement differently.

## Decision
A judge call maps each gold requirement stated by a compaction point to the extracted entries that
state the same version of it (an opposite version does not match). The judge sees requirement
texts only: gold ids and kinds are hidden (`G1..`). It uses the run's pinned model through the
budget guard and ledger (purpose `judge`), is cached next to the extraction it judges, and is
versioned (`JUDGE_PROMPT_VERSION`). From the mapping and the harness's own active-set computation:
- recall: gold-active requirements found among the extracted active entries;
- stale leak: gold-inactive requirements (superseded X', withdrawn Z) still extracted as active;
- precision: of the active extracted entries matching any gold requirement, the share matching a
  gold-active one (entries matching no gold rule are not counted);
- link accuracy: revised pairs whose X entry transitively supersedes an X' entry.

A human checks the judge mapping on the pilot tasks before the numbers are reported.

## Consequences
A few cheap calls per task and point. The judge is the same model as the extractor, so a shared
blind spot is possible; the human pilot check bounds that.
