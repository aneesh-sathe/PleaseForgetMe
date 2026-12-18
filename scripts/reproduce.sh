#!/usr/bin/env bash
# End-to-end offline verification and reproduction script ($0, no paid API calls).
# Usage:
#   bash scripts/reproduce.sh             # verify using existing local runs/
#   bash scripts/reproduce.sh --download  # download results-2026-12-03 from GitHub Releases first
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

RELEASE_TAG="results-2026-12-03"
ARCHIVE="${RELEASE_TAG}.tar.gz"

if [[ "${1:-}" == "--download" ]]; then
  echo "==> Downloading ${RELEASE_TAG} from GitHub Releases..."
  base="https://github.com/aneesh-sathe/PleaseForgetMe/releases/download/$RELEASE_TAG"
  curl -fLsS -o "$ARCHIVE" "$base/$ARCHIVE"
  curl -fLsS -o "$ARCHIVE.sha256" "$base/$ARCHIVE.sha256"
  shasum -a 256 -c "${ARCHIVE}.sha256"
  tar -xzf "$ARCHIVE"
fi

echo "==> 1/5 Code quality and unit tests (incl. \$0 fake-model end-to-end harness tests)..."
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest -m "not docker" -q

REQUIRED_SWEEPS=(
  "runs/sweeps/pilot"
  "runs/sweeps/pivot-core"
  "runs/sweeps/pivot-scaleup"
  "runs/sweeps/truncate-nudge"
  "runs/sweeps/summary-pin"
  "runs/sweeps/second-model"
  "runs/sweeps/third-model"
)
missing=0
for d in "${REQUIRED_SWEEPS[@]}"; do
  if [[ ! -f "$d/events.csv" ]]; then
    echo "MISSING: $d/events.csv"
    missing=1
  fi
done
if [[ "$missing" -ne 0 ]]; then
  echo ""
  echo "Raw trial data not found locally. Re-run with:"
  echo "  bash scripts/reproduce.sh --download"
  echo "(or download ${ARCHIVE} from https://github.com/aneesh-sathe/PleaseForgetMe/releases/tag/${RELEASE_TAG})"
  exit 1
fi

OUT_DIR="runs/reproduced"
mkdir -p "$OUT_DIR"

echo "==> 2/5 Reproducing 7-arm DeepSeek-V4.1-Flash tables (12 tasks, 99 main runs)..."
uv run python analysis/metrics.py \
  runs/sweeps/pivot-core runs/sweeps/pivot-scaleup \
  runs/sweeps/truncate-nudge runs/sweeps/summary-pin \
  --controls runs/sweeps/pilot \
  --out "$OUT_DIR/final-all"

echo "==> 3/5 Reproducing OpenAI GPT-5.6 Luna tables (6 tasks, 30 runs)..."
uv run python analysis/metrics.py \
  runs/sweeps/third-model \
  --out "$OUT_DIR/third-model"

echo "==> 4/5 Reproducing offline rule-location tables from cached judge labels (\$0)..."
echo "--- DeepSeek pivot (4 compressed arms, primary --drop-flagged) ---"
uv run python analysis/rule_location.py \
  runs/sweeps/pivot-core runs/sweeps/pivot-scaleup \
  --offline --drop-flagged --out "$OUT_DIR/rule_location_deepseek_primary.csv"
echo "--- DeepSeek truncate_nudge (primary --drop-flagged) ---"
uv run python analysis/rule_location.py \
  runs/sweeps/truncate-nudge \
  --offline --drop-flagged --out "$OUT_DIR/rule_location_nudge_primary.csv"
echo "--- DeepSeek summary_pin (primary --drop-flagged & all labels) ---"
uv run python analysis/rule_location.py \
  runs/sweeps/summary-pin \
  --offline --drop-flagged --out "$OUT_DIR/rule_location_summary_pin_primary.csv"
uv run python analysis/rule_location.py \
  runs/sweeps/summary-pin \
  --offline --out "$OUT_DIR/rule_location_summary_pin_all.csv"
echo "--- OpenAI GPT-5.6 Luna (primary --drop-flagged) ---"
uv run python analysis/rule_location.py \
  runs/sweeps/third-model \
  --offline --drop-flagged --out "$OUT_DIR/rule_location_gpt56_primary.csv"
echo "--- Qwen3.8-27B (4 tasks with local snapshots, primary --drop-flagged) ---"
uv run python analysis/rule_location.py \
  runs/sweeps/second-model \
  --offline --drop-flagged --out "$OUT_DIR/rule_location_qwen_primary.csv"

echo "==> Checking matched outcomes, task weights and label sensitivity..."
uv run python analysis/robustness.py | tee "$OUT_DIR/robustness.txt"
diff -u analysis/tables/robustness.txt "$OUT_DIR/robustness.txt"

echo "==> 5/5 Reproducing all three paper figures (rates, context, models)..."
uv run python analysis/figures.py \
  runs/sweeps/pivot-core runs/sweeps/pivot-scaleup \
  runs/sweeps/truncate-nudge runs/sweeps/summary-pin \
  --context-sweeps runs/sweeps/pivot-core runs/sweeps/pivot-scaleup \
  --controls runs/sweeps/pilot \
  --second-model-csv analysis/tables/second-model/qwen_12t.csv \
  --third-model runs/sweeps/third-model

echo ""
echo "==> Verifying reproduced tables match committed analysis/tables/..."
diff -u analysis/tables/final-all/rates.csv "$OUT_DIR/final-all/rates.csv"
diff -u analysis/tables/final-all/differences.csv "$OUT_DIR/final-all/differences.csv"
diff -u analysis/tables/third-model/rates.csv "$OUT_DIR/third-model/rates.csv"
diff -u analysis/tables/third-model/differences.csv "$OUT_DIR/third-model/differences.csv"
echo "ALL CHECKS PASSED: reproduced tables match committed tables byte-for-byte."
