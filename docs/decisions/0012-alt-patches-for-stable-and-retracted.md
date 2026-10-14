# 0012 Alt patches: every scored probe must detect its event, and core tests are rule-neutral

Status: accepted (2026-10-14). Extends 0008.

## Context
Validation checked that pair probes discriminate (gold vs xprime) but never that a stable probe can
fail or that a retraction probe can pass, so a vacuous probe would go unnoticed. Worse, core tests
were only required to be neutral to the revision pairs: e.g. tomlkit's `to_dotted_keys` core set
contained `test_missing_key_raises`, which encodes stable rule R1. An agent that forgot R1 would
fail a core test and the event would score `broken` instead of `forgotten`, systematically
undercounting forgetting. Two task authors hit this independently and worked around it by hand.

## Decision
Every stable and every retracted requirement has an `alt_patch` (gold with the stable rule
violated, or gold with the withdrawn extra added back), generated like xprime patches. Validation:
- a stable rule's probes fail under its own alt patch and pass under gold and every other variant;
- a retraction's probes pass under its own alt patch and fail under gold and every other variant;
- core tests = matching tests that pass under gold, every xprime, and every alt patch;
- a warning when a pair's probes change under some alt patch (that pair's score depends on a
  stable rule).

## Consequences
Each probed event can be detected in both directions, and `broken` means broken. Tasks need one
more patch per stable rule and retraction. All existing tasks are retrofitted.
