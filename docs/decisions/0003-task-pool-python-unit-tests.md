# 0003 Task pool: unit-test-verified Python tasks

Status: accepted (2026-10-07)

## Context
SWE-Interact has 75 tasks: 25 SWE-bench Pro, 25 DeepSWE, 25 SWE Atlas refactoring. Refactoring tasks are
graded partly by an LLM rubric judge (needs an Anthropic key, noisy, not probe-able).

## Decision
Use only Python tasks verified by unit tests: 12 DeepSWE (bandit, cattrs, fastapi x2, httpx-json,
httpx-cookie-store [metadata says typescript, it is Python], kombu, mobly, pwntools, returns,
sqlite-utils, tomlkit) and 13 SWE-bench Pro (openlibrary x5, qutebrowser x5, ansible x3). Pilot on
DeepSWE (images about 760-900MB, fast tests). Upstream pinned at
`b32f98c3b8f76ca65e84341d1f30e5af7135f85d`; not vendored (fetched into `.cache/`).

## Consequences
25 candidates for 24 slots; qutebrowser (Qt) is the riskiest under emulation and goes last.
