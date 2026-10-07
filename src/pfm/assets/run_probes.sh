#!/bin/bash
# Runs pfm probe and core test files after the upstream verifier (SPEC §8.1).
# Authored probes are copied to /app/pfm_probes only now, after the agent has finished.
set -uo pipefail
mkdir -p /logs/verifier
cd /app || exit 1
rm -rf /app/pfm_probes
if [ -d /tests/pfm/probes ]; then
    cp -r /tests/pfm/probes /app/pfm_probes
fi
mapfile -t FILES < /tests/pfm/test_files.txt
PFM_RESULTS=/logs/verifier/pfm_results.json \
PYTHONPATH="/tests/pfm${PYTHONPATH:+:$PYTHONPATH}" \
    python -m pytest -p pfm_results_plugin -p no:cacheprovider -o addopts="" -q "${FILES[@]}" \
    > /logs/verifier/pfm_pytest.log 2>&1
echo "[pfm] probe run exit code $?"
