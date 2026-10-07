#!/bin/bash
# pfm verifier wrapper: upstream verifier decides the reward; probes add per-test results.
set -uo pipefail
bash /tests/upstream_test.sh
rc=$?
bash /tests/pfm/run_probes.sh || echo "[pfm] probe runner failed" >&2
exit $rc
