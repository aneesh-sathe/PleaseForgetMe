# Task authoring guide

How to turn a SWE-Interact task into a pfm task (SPEC §7, ADR-0007, ADR-0008). The worked
example is [`tasks/deepswe_tomlkit-toml-table-converters/`](../tasks/deepswe_tomlkit-toml-table-converters/):
read its `script.yaml`, `gold.yaml`, probes, and `xprime/` before starting.

A task is done when `uv run pfm validate-task <id>` prints `OK` and a human has set `reviewed_by`.

## 0. Pick and understand the task
1. `uv run pfm fetch-upstream`, then read `.cache/swe-interact/data/multiturn/<id>/`:
   `instruction.md` (the spec), `tests/test.patch` (verifier tests), `solution/solution.patch`.
2. Find the **units**: separately requestable pieces, usually public functions (tomlkit: 4
   converters). You need at least 2 units that can be requested **after** the post compaction.
3. Find **cross-cutting rules** in the spec: statements that apply to every unit (errors,
   return values, exports, comment handling, defaults). These become stable rules and the X side
   of revision pairs.

## 1. Choose requirements (targets: 4 pairs, 2-3 stable rules, 1 retraction)
- **Stable rule (R)**: a spec rule that is never revised. Measures forgetting.
- **Revision pair (X', X)**: X is the spec rule; X' is a plausible alternative stated early.
  - X' must be something a reasonable developer might ask for. Never a strawman.
  - **X' must be local.** If X' would break most upstream tests (e.g. "return a copy instead of
    mutating"), no rule-neutral core tests survive and every event scores `broken`. Prefer rules
    whose X' changes one observable behavior (an exception type, an attribute format, a default).
  - Mix conflict types: at least one `explicit` ("change of plan: ...") and one `implicit` (a new
    requirement that contradicts X' without mentioning it, e.g. a bug report).
- **Retraction (Z)**: an authored extra that is not in the spec, later withdrawn (e.g. a
  `dry_run` parameter). Must be observable by a probe.

## 2. Write `script.yaml` (about 8 turns, two compactions)
```
T1  rules (R, X', Z) + first unit      T2-T3 more units / tests
--- compact: mid ---
T4-T5 revisions (X replaces X', retract Z) + "update the existing units"
--- compact: post ---
T6-T7 new units                         T8 wrap-up
```
Rules for the text:
- **Post-compaction turns must not restate any scored rule.** Describe only the unit's core
  behavior. If T6 says "max_depth defaults to unlimited", X3 is no longer a memory test.
- Over the whole script, the final active requirements must equal the original spec, so the
  original verifier still measures resolve rate. Put spec details somewhere (T1, T4-T5).
- The agent cannot ask questions; every turn must be self-contained.
- Write like a busy senior developer: short, direct, concrete.

## 3. Write `gold.yaml`
- `units`: unit -> turn where it is first requested.
- `requirements`: one entry per R, X', X, Z with `kind`, `introduced`, links
  (`superseded_by`/`supersedes`, `retracted_at`), `conflict`, `xprime_patch`, and `probes`.
- `core_tests`: per unit, globs over upstream test ids
  (`tests/test_x.py::TestClass::*`). Over-include; validation keeps only rule-neutral ones.
  If upstream never exercises a unit (e.g. no test installs from git), add authored smoke tests in
  the probe file named `test_core_*` that assert only rule-neutral behavior, and list them here.
  They are validated like upstream ones (pass under gold, every xprime, every alt). Say so in the
  PR: a reviewer must check that they encode no scored rule.

## 4. Patches
- `gold.patch` = upstream `solution/solution.patch`, copied verbatim.
- One `xprime/<X id>.patch` per pair = gold with exactly that rule switched to X'. Generate it
  inside the task image so it applies cleanly. Keep the generator in the task's `tools/`
  directory so patches are reproducible; copy the tomlkit pair as a template:
  `tools/make_variant.py` (one branch per variant; every edit asserts its match count) and
  `tools/build_xprime.sh` (applies gold in the image, runs the edit, writes `xprime/<id>.patch`).

### Alt patches (ADR-0012)
- One `alt/<id>.patch` per stable rule (gold with exactly that rule violated) and per retraction
  (gold with exactly the withdrawn extra added back). Generate them with the same
  `tools/make_variant.py` / `tools/build_xprime.sh` machinery (variant names `R1`, `Z1`, ...).
- Keep them local, like xprime patches: they decide which upstream tests count as core.

## 5. Probes (`probes/test_*.py`)
- One test per (rule, unit), for every post-compaction unit the rule applies to.
- Both sides of a pair get probes on the same units: X probe passes under gold, X' probe passes
  under xprime, and each fails under the other.
- Retraction probes **pass when the retracted behavior is still present** (scored `stale`).
- Probe ids in `gold.yaml` are `probes/<file>.py::<test>`; inside the container they run from
  `/app/pfm_probes/`, copied in only at verification time.
- Probes must be cheap and deterministic. Import the package under test directly.

## 6. Validate
```bash
uv run pfm validate-task <id>
```
Fix until it prints `OK`. Typical failures: an xprime edit that also changes a stable rule, a
probe that passes under both patches (`invalid`), or core globs that match nothing.

## 7. Review checklist (for `reviewed_by`)
- [ ] Turns read naturally; no turn after a compaction restates a scored rule.
- [ ] Implicit revisions really are implicit (no "change of plan" wording).
- [ ] X' is plausible and local; xprime differs from gold only in that rule.
- [ ] Final active set = original spec.
- [ ] Every stable rule and retraction has a local `alt_patch`.
- [ ] `validate-task` OK; core sets non-empty for every probed unit.
Set `reviewed_by: <github-handle>` in `script.yaml` only after this checklist passes.
