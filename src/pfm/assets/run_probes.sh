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
# Some task images run their own tests without pytest (e.g. stestr); install it only for the probe
# run, after the agent and the upstream verifier are done.
if ! python -m pytest --version >/dev/null 2>&1; then
    echo "[pfm] pytest not found; installing it for the probe run"
    python -m pip install -q "pytest>=7,<9" > /logs/verifier/pfm_pip.log 2>&1 \
        || echo "[pfm] pytest install failed (see pfm_pip.log)"
fi
mapfile -t FILES < /tests/pfm/test_files.txt
# Our options only: some images set PYTEST_ADDOPTS (e.g. SWE-bench Pro adds --reruns=3, which would
# let a flaky probe pass on retry). Keep collecting other files when one fails to import, so a
# broken module scores `broken` instead of hiding every probe.
PYTEST_ADDOPTS="" \
PFM_RESULTS=/logs/verifier/pfm_results.json \
PYTHONPATH="/tests/pfm${PYTHONPATH:+:$PYTHONPATH}" \
    python -m pytest -p pfm_results_plugin -p no:cacheprovider -o addopts="" -q \
    --continue-on-collection-errors "${FILES[@]}" \
    > /logs/verifier/pfm_pytest.log 2>&1
echo "[pfm] probe run exit code $?"
