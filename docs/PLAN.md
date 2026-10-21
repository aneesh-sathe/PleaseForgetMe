# Plan

Phases map 1:1 to GitHub milestones. Each phase lists exit criteria; an issue is "done" only when its
acceptance criteria are met and CI is green. Dates are deadlines, not start dates.

**Revised 2026-10-17 (ADR-0015): the study pivots to "where coding agents keep their instructions".
Scope: ADR-0019. Phases P0-P2 are done; P3'-P5' below replace the original authoring, sweep and analysis phases. Full
proposal and timeline: `docs/PROPOSAL-v2.md`.**

| Phase | Milestone | Due | Owner |
|---|---|---|---|
| P0 | Scaffold | 2026-10-09 (done) | Aneesh |
| P1 | Pilot infra + pilot | 2026-10-21 (done 2026-10-16) | Aneesh (infra), Akarsh (pilot tasks) |
| P2 | All arms + extractor | 2026-10-30 (done 2026-10-16) | Aneesh |
| P3' | Core pivot experiment + direction gate | 2026-10-21 | Aneesh |
| P4' | Scale-up: about 12 tasks, list rescue, second model | 2026-10-31 | Both (Akarsh: task reviews) |
| P5' | Analysis, workshop paper, course report | 2026-11-13 / 2026-12-04 | Both |

Course checkpoints: **mid check-in first week of November (target 2026-11-04)**, **final due first week
of December (target 2026-12-04)**. Workshop target: AGENT@ICSE 2027 (2026-11-13, archival) or AAAI-27
Agentic SE (2026-11-20, likely non-archival).

## P3' Core pivot experiment (due 2026-10-21; done 2026-10-21, go)
- Kill-test slice done (2026-10-17, see ADR-0015 amendment). Next: 3 tasks × 5 conditions × 2 runs
  (`sweeps/pivot-core.yaml`): full, summary, keep-first cut-off, recent-only cut-off, keep-first plus
  the current-requirements list.
- Per-rule detector: which version the compressed context and the project hold (`pfm.locate`,
  `analysis/rule_location.py`), with a hand check of 30 labels.
- Exit (direction gate): H1-H3 checked (PROPOSAL-v2 §4). Go, adjust, or fall back to the
  negative-result paper. Outcome recorded in REPORT and an ADR if the design changes.

## P4' Scale-up (due 2026-10-31)
- About 12 reviewed tasks (9 more reviews needed): 9 new tasks x the four compressed conditions x 1
  seed, plus a no-revision control per new task (ADR-0019).
- Second model on 4 tasks x {summary, keep-first cut-off, keep-first + list}.
- Exit: all runs scored; per-rule location table; ledger under cap.

## P5' Analysis and writing (due 2026-11-13 for the workshop, 2026-12-04 for the course)
- Figures, confidence intervals, the in-context × in-project table; 5-page workshop paper; course
  final report as the extended paper. Re-search arXiv for related work the week before submission.

---
Original phases, for the record:

## P0 Scaffold (due 2026-10-09)
- Repo, tooling (uv, ruff, pyright, pytest, pre-commit, CI), shared `CLAUDE.md`, SPEC, PLAN, ADRs,
  labels, milestones, issues.
- Exit: CI green on `main`; every P1 issue has acceptance criteria and a SPEC link.

## P1 Pilot infra + week-2 gate (due 2026-10-21)
- Schemas and static validation; upstream fetch and task conversion; Harbor sandbox backend; turn
  driver; `full` and `summary` policies; usage ledger and budget guard; probe runner and scoring;
  Docker-based `validate-task`; integration test with a scripted fake model ($0).
- Pilot tasks: tomlkit (worked example), httpx-json, sqlite-utils, all passing `validate-task` and
  human-reviewed.
- One paid smoke run (tomlkit, `full`), then the pilot: 3 tasks x {`full`, `summary`}.
- Exit (gate, SPEC §9): errors observable, cost fits, manipulation check passes, tool calls reliable.
  Gate outcome recorded as an ADR.

## P2 All arms + extractor (due 2026-10-30)
- Extractor with cache; `pin_all`, `living_spec`, `oracle` policies; emergency compaction;
  no-revision control (manipulation check, ADR-0013); extractor-accuracy report.
- Exit: all 5 arms run end to end on the 3 pilot tasks.

## P3 Task authoring (due 2026-11-06; at least 12 by 2026-11-04)
- 21 more tasks to reach 24 (DeepSWE Python first, then SWE-bench Pro Python), each passing
  `validate-task` and reviewed.
- Exit: 24 reviewed tasks; power re-estimated with pilot base rates.

## P4 Main sweep (due 2026-11-20)
- 24 tasks x 5 arms, plus noise seeds (6 tasks x 5 arms x 2). Budget guard active.
- Exit: all runs scored; infra failures rerun; ledger under cap.

## P5 Analysis + report (due 2026-12-04)
- Bootstrap CIs, McNemar, extraction-vs-use breakdown (RQ3), figures, write-up.

## Mid check-in deliverables (2026-11-04)
Pilot results and gate decision; all 5 arms working; at least 12 validated tasks; early results on
completed tasks.
