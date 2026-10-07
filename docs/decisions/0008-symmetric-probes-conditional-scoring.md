# 0008 Symmetric probes and conditional scoring

Status: accepted (2026-10-07). Deviation from the proposal (verifier tests for X).

## Context
Scoring X with the benchmark verifier mixes the rule with core functionality: an ordinary bug looks
like "followed old" or "neither", and forgetting has the same confound.

## Decision
Every scored requirement gets probes per unit (upstream tests where they isolate the rule, authored
otherwise). Each revision pair has an `xprime.patch`. `validate-task` requires gold to pass X probes and
fail X' probes and xprime to do the reverse. Core tests (pass under both patches) are auto-derived;
events count only when the unit's core tests pass, else `broken`. The original verifier is used only
for resolve rate and PASS_TO_PASS.

## Consequences
More authoring (drafted by Claude, reviewed by a human). Outcomes become objective and test bugs are
caught before any paid run.
