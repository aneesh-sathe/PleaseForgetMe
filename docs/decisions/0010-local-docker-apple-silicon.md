# 0010 Local Docker on Apple Silicon as the only compute

Status: accepted (2026-10-07)

## Context
No Modal credits or cluster. Task images are linux/amd64 only.

## Decision
Run everything in local Docker Desktop with Rosetta emulation. Verified on an M4 Pro (24GB):
httpx-json verifier base reward 0 and gold reward 1 in about 10s; Harbor 0.24.0 oracle on a converted
single-step task reward 1.0 in 22s. Docker Desktop memory must be raised to about 16GB (default about
7.6GB is below the 8GB DeepSWE tasks request). Run 2-3 trials in parallel.

## Consequences
Wall clock about 20-40 min per run (LLM latency dominated); full study about 30-40 hours unattended.
