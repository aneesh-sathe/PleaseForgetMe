# 0007 Scripts built from cross-cutting rules with phased units

Status: accepted (2026-10-07)

## Context
Code persists across compaction. A requirement already implemented before compaction cannot be
forgotten or stale-followed. "Do this later" deferral is unreliable (agents implement everything they
hear about), and artificial "touch" turns look scripted.

## Decision
Requirements are rules that apply to every unit of a feature. Units are requested in phases so that
some are written only after compaction. Two compaction points: mid (between X' and X) and post (after X,
before new units). Final active set must equal the benchmark spec. Template in SPEC §7.2.

## Consequences
Post-compaction units are natural probes for both forgetting and staleness; pre- vs post-compaction
units give a within-task contrast. Requires tasks with several units sharing rules, which drove the
pilot choice (tomlkit, httpx-json, sqlite-utils; `returns` dropped).
