# 0006 Requirement extraction from user turns only, shared cache

Status: accepted (2026-10-07)

## Decision
The extractor reads only scripted user turns up to the compaction point. Output is cached by
(task, compaction point, seed, prompt version, model) and shared by all arms of a seed. The harness,
not the model, computes the active set from `supersedes` and retraction links.

## Consequences
`pin_all` and `living_spec` differ only in rendering, cleanly separating RQ2 from RQ3. Extractor
accuracy is measured once per task and compaction point. Noise seeds re-extract.
