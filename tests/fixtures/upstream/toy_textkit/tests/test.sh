#!/bin/bash
set -uo pipefail
mkdir -p /logs/verifier
cd /app || exit 1
git apply --whitespace=nowarn /tests/test.patch || { echo 0 > /logs/verifier/reward.txt; exit 1; }
if python -m pytest -q -p no:cacheprovider tests/test_textkit.py; then
    echo 1 > /logs/verifier/reward.txt
else
    echo 0 > /logs/verifier/reward.txt
fi
