# Plan

Phases map 1:1 to GitHub milestones. Each phase lists exit criteria; an issue is "done" only when its
acceptance criteria are met and CI is green. Dates are deadlines, not start dates.

| Phase | Milestone | Due | Owner |
|---|---|---|---|
| P0 | Scaffold | 2026-10-09 | Aneesh |
| P1 | Pilot infra + week-2 gate | 2026-10-21 | Aneesh (infra), Akarsh (pilot tasks) |
| P2 | All arms + extractor | 2026-10-30 | Aneesh |
| P3 | Task authoring (24) | 2026-11-06 | Akarsh |
| P4 | Main sweep | 2026-11-20 | Both |
| P5 | Analysis + report | 2026-12-04 | Both |

Course checkpoints: **mid check-in first week of November (target 2026-11-04)**, **final due first week
of December (target 2026-12-04)**.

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
