# 0020 Model snapshot: pin the dated DeepSeek id; record and check the served model

Status: accepted (2026-10-23). Amends ADR-0004 and SPEC §5.5.

## Context
We requested `deepseek/deepseek-v4.1-flash` (the 2026-09-10 release) on the DeepSeek provider. On
2026-10-23 that id no longer had a DeepSeek endpoint: DeepSeek's API now serves the 2026-10-17
snapshot, listed on OpenRouter as `deepseek/deepseek-v4.1-flash-1017`. The saved transcripts show
the switch happened earlier and silently: every reply in runs up to 2026-10-16 22:02 UTC (the
pilot) names the 09-10 model, and every reply from 2026-10-19 19:07 UTC on (pivot core, scale-up,
controls: 84 runs, and the rule-location judge labels made on 2026-10-21/22) names `-1017`, though
the request still said `deepseek-v4.1-flash`. The ledger recorded only the requested id, so nothing
flagged it.

## Decision
- The default model is the dated id `deepseek/deepseek-v4.1-flash-1017`: the snapshot behind every
  pivot result and label, so new runs and labels match them.
- Every ledger line records `served_model` and `provider` from the reply.
- A reply whose `model` differs from the requested id ends the run (`ModelMismatch`, after billing),
  so a later re-routing stops a sweep instead of mixing snapshots.
- Papers and reports name the snapshot. Pilot results (09-10) are reported as such and are not
  pooled with pivot results (10-17).

## Alternatives
- Request the 09-10 model from another provider: all of them serve fp8 or fp4 copies (ADR-0004
  wants first-party weights), and it would change the model mid-study.
- Rerun the pivot on 09-10: impossible first-party, and the pivot is already internally consistent.

## Consequences
The pivot's conditions compare runs of one snapshot, so the main results stand. The pilot-to-pivot
comparison in the progress report mixes two snapshots; the pivot's core sweep reran the three pilot
tasks on 10-17, so no claim depends on the pilot runs. An OpenRouter account that blocks providers
which may train on paid prompts filters out DeepSeek's endpoint (404 "Paid model training
violation"); the account behind the key must allow it.
